"""确定性 Live 启动器：用项目 .venv 启动并打印带 token 的真实访问地址。

用法（在项目根目录）：
    .venv/bin/python scripts/run_live.py

它会：
  1. 用真实 ~/.codingagent/config.json 启动本地服务；
  2. 打印带 token 的完整 URL（在浏览器打开就是真实 Live 模式）；
  3. 自检该页面实际返回的 app-live.js 是否还含演示假模型。
按 Ctrl+C 退出。
"""

from __future__ import annotations

import sys
import time
import urllib.request
from pathlib import Path

from codingagent.app.settings import Settings
from codingagent.server.runner import start

FAKE = ("grok-4", "kimi-k2", "qwen3-max", "claude-sonnet-4-5")


def main() -> None:
    settings = Settings.load(Path.home() / ".codingagent" / "config.json")
    controller, _bridge, server, base_url, token = start(settings)
    live_url = f"{base_url}/?token={token}"
    print("\n" + "=" * 64)
    print("真实 Live 地址（在浏览器打开这个，带 token）：")
    print(live_url)
    print("=" * 64)
    print(f"当前配置模型: {settings.resolved_model}")

    # 自检：直接拉服务实际返回的脚本，确认假模型已被清除。
    try:
        js = urllib.request.urlopen(f"{base_url}/app-live.js", timeout=5).read().decode()
        # 只检测真实模型数组里的假选项，注释中提到的名字不算。
        import re

        m = re.search(r"const MODELS=\[(.*?)\]", js, re.S)
        demo_array = m.group(1) if m else ""
        leaked = [x for x in FAKE if f'"{x}"' in demo_array]
        has_clear = "MODELS.splice(0, MODELS.length);" in js
        print(f"Live 清空演示模型逻辑: {'有' if has_clear else '缺失！'}")
        print(f"app-live.js 残留假模型: {leaked if leaked else '无'}")
        html = urllib.request.urlopen(f"{base_url}/", timeout=5).read().decode()
        print("入口页指纹 URL:", "app-live.js?v=" in html and "已注入" or "未注入")
    except Exception as exc:  # noqa: BLE001
        print("自检失败（不影响服务）：", exc)

    print("\n判断标准：浏览器地址栏必须含 ?token= ，且页面顶部无红色“演示原型”条。\n")
    try:
        while not server.should_exit:
            time.sleep(0.3)
    except KeyboardInterrupt:
        pass
    finally:
        controller.shutdown()


if __name__ == "__main__":
    sys.exit(main())
