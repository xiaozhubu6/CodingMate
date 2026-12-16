"""Browser: 通过 ego-browser CLI 操控 Ego Lite 浏览器。

Ego Lite 是面向人与 AI 协作的 Chromium 浏览器，Agent 可以复用用户已登录的
网站上下文。控制通道是本机的 ``ego-browser nodejs`` 命令：每次调用起一个
独立 Node 进程执行一段包装脚本，TaskSpace/标签页在浏览器侧持久化，因此工具
本身保持无状态，跨调用靠任务空间名（goal）续接。

只读动作（状态/快照/截图）在只读权限模式下直接执行；打开网址、点击、填表、
按键、页面内 JS、交接控制等会改变页面状态的动作走审批。
"""

from __future__ import annotations

import json
import shutil
import subprocess
import uuid
from typing import Any

from codingagent.app.paths import attachments_dir
from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema, truncate

CLI = "ego-browser"
MAX_TIMEOUT = 300
DEFAULT_TIMEOUT = 120
MAX_SELECTOR = 1000
MAX_GOAL = 120
MAX_EVAL = 20_000
RESULT_MARKER = "__EGO_RESULT__"

# navigate 会改变标签页状态并可能触发站点副作用，不算只读。
READ_ACTIONS = ("status", "snapshot", "screenshot")
WRITE_ACTIONS = ("navigate", "click", "fill", "press", "eval", "handoff")
ACTIONS = READ_ACTIONS + WRITE_ACTIONS

# ego-browser --ego-server-name 允许的字符（见 CLI --help）。
SERVER_NAME_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.")

# 包装脚本：把动作结果用标记行打印出来，与 ego-browser 自身的通知/日志区分。
_WRAPPER = """// codingagent -> ego-browser 包装脚本（自动生成，勿手改）
const __action = __ACTION__;
const __goal = __GOAL__;
const __extra = __EXTRA__;

function __emit(obj) {
  console.log(__MARKER__ + JSON.stringify(obj));
}

(async () => {
  try {
    const task = await taskSpace(__goal);
    let page = (await task.pages())[0];
    if (!page) {
      const tabs = await task.tabs();
      if (!tabs.length) throw new Error("任务空间里没有可用标签页");
      page = await task.adopt(tabs[0].page);
    }
    let output = "";
    switch (__action) {
      case "status": {
        const tabs = await task.tabs();
        output = JSON.stringify({
          spaceId: task.spaceId,
          tabs: tabs.map((t) => ({
            label: t.label ?? null, title: t.title, url: t.url,
            active: t.active, openedBy: t.openedBy,
          })),
        }, null, 2);
        break;
      }
      case "snapshot":
        output = await page.snapshot(__extra.full_page ? { scope: "full_page" } : {});
        break;
      case "navigate":
        await page.goto(__extra.url, { timeout: __extra.timeout_ms });
        output = JSON.stringify({ url: await page.url(), title: await page.title() });
        break;
      case "click":
        await page.click(__extra.selector, __extra.label ? { label: __extra.label } : {});
        output = `已点击 ${__extra.selector}`;
        break;
      case "fill":
        await page.fill(__extra.selector, __extra.value);
        output = `已填写 ${__extra.selector}`;
        break;
      case "press":
        await page.press(__extra.selector, __extra.key);
        output = `已在 ${__extra.selector} 按下 ${__extra.key}`;
        break;
      case "eval":
        output = JSON.stringify(await page.evaluate(__extra.js), null, 2);
        break;
      case "screenshot": {
        const shot = await page.screenshot({
          path: __extra.path,
          fullPage: __extra.full_page,
        });
        output = `截图已保存：${shot}`;
        break;
      }
      case "handoff":
        await task.handOff();
        output = "已把浏览器控制权交给用户，等待用户操作完成后再继续";
        break;
      default:
        throw new Error(`未知动作：${__action}`);
    }
    __emit({ ok: true, output });
  } catch (err) {
    __emit({ ok: false, error: String((err && err.message) || err) });
  }
})();
"""


def _build_script(action: str, goal: str, extra: dict[str, Any]) -> str:
    return (
        _WRAPPER.replace("__ACTION__", json.dumps(action, ensure_ascii=False))
        .replace("__GOAL__", json.dumps(goal, ensure_ascii=False))
        .replace("__EXTRA__", json.dumps(extra, ensure_ascii=False))
        .replace("__MARKER__", json.dumps(RESULT_MARKER))
    )


def _parse_output(stdout: str) -> dict[str, Any] | None:
    for line in reversed(stdout.splitlines()):
        if line.startswith(RESULT_MARKER):
            try:
                return json.loads(line[len(RESULT_MARKER):])
            except json.JSONDecodeError:
                return None
    return None


class BrowserTool(BaseTool):
    name = "Browser"
    read_only = False
    description = (
        "操控 Ego Lite 浏览器（复用用户已登录的网站）。同一 goal 的多次调用复用同一个"
        "任务空间与标签页：先 navigate 打开网址，再用 snapshot 获取带 ref 的无障碍快照，"
        "之后用快照里的 @ref 或 CSS/role 选择器 click/fill。status/snapshot/screenshot "
        "为只读；navigate/click/fill/press/eval/handoff 需要用户批准。需要用户登录或过验证码时用 handoff。"
    )
    input_schema = schema(
        {
            "action": {
                "type": "string",
                "enum": list(ACTIONS),
                "description": (
                    "status=看空间与标签页；snapshot=页面语义快照；screenshot=截图存文件（只读）；"
                    "navigate=打开网址；click/fill/press=操作元素；eval=页面内执行 JS；"
                    "handoff=把控制权交给用户登录（写操作需批准）"
                ),
            },
            "goal": {
                "type": "string",
                "description": "任务空间名，同一目标保持一致以复用标签页与登录态，默认 codingagent",
            },
            "url": {"type": "string", "description": "navigate 的 http/https 网址"},
            "selector": {
                "type": "string",
                "description": "快照 @ref、text=、loc=css:/loc=role:/loc=href:、xpath= 或原生 CSS",
            },
            "value": {"type": "string", "description": "fill 要输入的文本"},
            "key": {"type": "string", "description": "press 的按键，Playwright 语法如 Enter、ControlOrMeta+A"},
            "js": {"type": "string", "description": "eval 在页面内执行的 JavaScript 表达式或函数体"},
            "label": {"type": "string", "description": "click 的 3-6 词动作描述，会显示在浏览器的可见光标旁"},
            "full_page": {"type": "boolean", "description": "snapshot/screenshot 是否截取整个可滚动页面"},
            "server_name": {"type": "string", "description": "可选的命名浏览器服务（--ego-server-name）"},
            "timeout": {"type": "integer", "description": f"超时秒数，默认 {DEFAULT_TIMEOUT}，最大 {MAX_TIMEOUT}"},
        },
        ["action"],
    )

    def read_only_for(self, args: dict[str, Any]) -> bool:
        return str(args.get("action", "")) in READ_ACTIONS

    def validate(self, args: dict[str, Any]) -> str | None:
        action = str(args.get("action", ""))
        if action not in ACTIONS:
            return f"未知 action：{action}"
        goal = str(args.get("goal") or "codingagent").strip()
        if len(goal) > MAX_GOAL:
            return f"goal 最长 {MAX_GOAL} 字符"
        server_name = str(args.get("server_name") or "").strip()
        if server_name and (
            len(server_name) > 64 or any(ch not in SERVER_NAME_CHARS for ch in server_name)
        ):
            return "server_name 只能含字母数字与 - _ .，最长 64"
        if action == "navigate":
            url = str(args.get("url") or "").strip()
            if not url:
                return "navigate 需要 url"
            if not url.startswith(("http://", "https://")):
                return "只支持 http/https 网址"
        if action in ("click", "fill", "press"):
            selector = str(args.get("selector") or "").strip()
            if not selector:
                return f"{action} 需要 selector"
            if len(selector) > MAX_SELECTOR:
                return f"selector 最长 {MAX_SELECTOR} 字符"
        if action == "fill" and not str(args.get("value") or ""):
            return "fill 需要 value"
        if action == "press" and not str(args.get("key") or "").strip():
            return "press 需要 key"
        if action == "eval" and not str(args.get("js") or "").strip():
            return "eval 需要 js"
        if len(str(args.get("js") or "")) > MAX_EVAL:
            return f"js 最长 {MAX_EVAL} 字符"
        return None

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        if shutil.which(CLI) is None:
            return ToolResult(
                "未找到 ego-browser CLI：请先安装并启动 Ego Lite 浏览器"
                "（参见 ego-browser 技能的 install 指南）",
                is_error=True,
            )
        action = str(args["action"])
        goal = str(args.get("goal") or "codingagent").strip() or "codingagent"
        timeout = min(max(int(args.get("timeout") or DEFAULT_TIMEOUT), 1), MAX_TIMEOUT)
        extra = self._build_extra(action, args, timeout)

        script = _build_script(action, goal, extra)
        argv = [CLI]
        server_name = str(args.get("server_name") or "").strip()
        if server_name:
            argv.append(f"--ego-server-name={server_name}")
        argv.append("nodejs")
        try:
            proc = subprocess.run(
                argv,
                input=script,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return ToolResult(f"Ego Lite 操作超时（>{timeout}s）", is_error=True)
        except OSError as exc:
            return ToolResult(f"无法启动 ego-browser：{exc}", is_error=True)

        result = _parse_output(proc.stdout or "") or _parse_output(proc.stderr or "")
        if result is None:
            detail = (proc.stdout or proc.stderr or "").strip()
            return ToolResult(
                truncate(f"ego-browser 没有返回结构化结果：{detail}") or "ego-browser 调用失败",
                is_error=True,
            )
        if not result.get("ok"):
            return ToolResult(f"浏览器操作失败：{result.get('error', '未知错误')}", is_error=True)
        head = f"Ego Lite · {goal} · {action}"
        return ToolResult(truncate(f"{head}\n{result.get('output', '')}"))

    @staticmethod
    def _build_extra(action: str, args: dict[str, Any], timeout: int) -> dict[str, Any]:
        if action == "navigate":
            return {"url": str(args["url"]).strip(), "timeout_ms": timeout * 1000}
        if action == "click":
            return {"selector": str(args["selector"]).strip(), "label": str(args.get("label") or "")}
        if action == "fill":
            return {"selector": str(args["selector"]).strip(), "value": str(args.get("value") or "")}
        if action == "press":
            return {"selector": str(args["selector"]).strip(), "key": str(args["key"]).strip()}
        if action == "eval":
            return {"js": str(args["js"])}
        if action in ("snapshot",):
            return {"full_page": bool(args.get("full_page"))}
        if action == "screenshot":
            directory = attachments_dir()
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / f"ego-{uuid.uuid4().hex}.png"
            return {"path": str(path), "full_page": bool(args.get("full_page"))}
        # status / handoff 不需要额外参数
        return {}
