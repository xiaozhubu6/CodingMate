/* Live 模式：原型只复用组件，所有产品状态和操作由本地后端驱动。 */
(() => {
"use strict";

const TOKEN = new URLSearchParams(location.search).get("token") || "";
const LIVE = !!TOKEN;
if (!LIVE) {
  // 无令牌 = 纯演示原型。明确警示，避免把假数据/假模型当成真实产品。
  const bar = document.createElement("div");
  bar.textContent = "演示原型 · 未连接本地后端，页面内均为模拟数据。请通过 codingagent 应用启动（自动带 token）以使用真实功能。";
  bar.style.cssText =
    "position:fixed;top:0;left:0;right:0;z-index:9999;background:#b0342e;color:#fff;" +
    "padding:6px 12px;font:12px -apple-system,sans-serif;text-align:center;box-shadow:0 1px 4px rgba(0,0,0,.3)";
  document.body?.prepend(bar);
  return;
}
window.LS_TOKEN = TOKEN;
document.title = "CodeMate";

// 在任何接管函数调用原型渲染器之前，先抹掉全部演示状态和入口。
ACTIVITY.splice(0, ACTIVITY.length, { id: "explorer", icon: "files", label: "Explorer" },
  { id: "assistant", icon: "spark", label: "AI Assistant", agent: true },
  { id: "runtime", icon: "play", label: "Runtime" });
PTABS.splice(0, PTABS.length, ["output", "输出", "logs"], ["tasks", "任务", "tasks"], ["logs", "日志", "logs"]);
AI_TABS.splice(0, AI_TABS.length, ["chat", "对话", "spark"], ["activity", "活动", "clock"]);
S.view = "explorer";
S.panel = false;
S.panelTab = "tasks";
S.aiTab = "chat";
S.tabs = [];
S.active = null;
// 原型 MODELS 是硬编码的演示模型（grok/kimi 等），Live 只保留后端真实模型。
MODELS.splice(0, MODELS.length);
// 服务端已把真实模型注入 window.__LIVE_BOOT__：在任何 fetch/SSE 之前同步生效，
// 杜绝后续请求被长连接阻塞时下拉退回演示假模型。
const LIVE_BOOT = window.__LIVE_BOOT__ || {};
if (LIVE_BOOT.resolved_model) {
  S.model = LIVE_BOOT.resolved_model;
  MODELS.push(LIVE_BOOT.resolved_model);
}
if (LIVE_BOOT.permission_mode) S.perm = LIVE_BOOT.permission_mode;
// 原型 init() 已渲染 README 标签和编辑器视图，只清状态会留下假内容 DOM，一并移除。
$("#tabs").innerHTML = "";
$("#editor-host").innerHTML = "";
// 同步立即渲染模型下拉，确保首帧就是真实模型，不等待任何异步请求。
for (const sel of [$("#tb-model"), $("#ai-model")]) {
  if (sel && LIVE_BOOT.resolved_model) {
    sel.innerHTML = `<option value="${esc(LIVE_BOOT.resolved_model)}">${esc(LIVE_BOOT.resolved_model)}</option>`;
    sel.value = LIVE_BOOT.resolved_model;
  }
}
const stModel = $("#st-model");
if (stModel && LIVE_BOOT.resolved_model) stModel.textContent = LIVE_BOOT.resolved_model;
S.sessions = {};
S.problems = [];
S.terminals = [];
S.tasks = [];
S.logs = [];
S.context = [];
S.activity = [];
S.checkpoints = [];
S.notifs = [];
S.approvals = [];
S.docker = { containers: [], images: [] };
S.connections = [];
S.mcp = [];
S.providers = [];
S.plugins = [];
S.skills = [];
S.hooks = [];
S.tokens = [];
S.outputLogs = {};
S.outputChannel = "git";
S.activeTerm = null;
S.review = { round: 0, base: {}, full: {}, hunks: {}, files: {}, history: [], awaiting: null };

const chromeStyle = document.createElement("style");
chromeStyle.textContent = `
#tb-proj{cursor:pointer;padding:3px 6px;border-radius:var(--r-ctl)}
#tb-proj:hover{background:var(--hover)}
#tb-proj-path{display:none}
#tb-agent,#tb-branch,#st-agent,#st-sync,#st-problems,#st-perm{display:none}
#st-lang:empty,#st-tokens:empty{display:none}
#ai-head .row2{align-items:center}
#ai-head #ai-agent{margin-left:auto}
#cp-wrap,#plan-mode-wrap,#btn-ctx{display:none}
#composer-hint{font-size:11px;color:var(--muted)}
.live-status{color:var(--muted);font-size:10px;white-space:nowrap}
.live-status.ok{color:var(--ok)}
.live-status.err{color:var(--err)}
.live-note{margin:0 0 12px;padding:9px 11px;border:1px solid var(--border);border-radius:var(--r-card);color:var(--muted);font-size:12px;line-height:1.6}
.live-note b{color:var(--text)}
@media(max-width:1100px){#tb-model{max-width:120px}#tb-proj{max-width:160px}}
`;
document.head.appendChild(chromeStyle);
$("#tb-demo").remove();
// 标题栏显示当前 app-live.js 的版本指纹，便于一眼判断窗口是否加载了最新前端。
const LIVE_VERSION = (document.querySelector('script[src*="app-live.js"]')?.getAttribute("src") || "").split("v=")[1] || "dev";
const verChip = document.createElement("span");
verChip.className = "demo-tag";
verChip.textContent = "v" + LIVE_VERSION.slice(0, 7);
verChip.title = "前端版本指纹 · 与窗口内其它实例不一致说明本窗口是旧缓存";
$("#titlebar").prepend(verChip);
$("#tb-proj").setAttribute("role", "button");
$("#tb-proj").setAttribute("tabindex", "0");
$("#tb-proj").title = "打开工作区";
$("#composer-hint").innerHTML = "<span>↵ 发送 · ⇧↵ 换行 · / 快捷命令</span>";
$("#ai-model").title = "当前模型";
$("#ai-perm").title = "权限模式";
$("#st-lang").textContent = "";
$("#st-tokens").textContent = "";
$("#st-backend-label").textContent = "本地服务 · 连接中…";
$("#st-backend").title = "本地服务连接状态";
$("#cp-wrap").remove();
$('.aibody[data-ai="plan"]').remove();
$('.aibody[data-ai="context"]').remove();
setPanel(false);

async function api(path, opts = {}) {
  const sep = path.includes("?") ? "&" : "?";
  const res = await fetch(path + sep + "token=" + encodeURIComponent(TOKEN), {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) {
    let detail = "";
    try { detail = (await res.json()).detail || ""; } catch { /* no body */ }
    throw new Error(detail || "HTTP " + res.status);
  }
  return res.json();
}

// 把上游模型错误翻成可行动的中文提示；原文保留在详情里。
function humanModelError(raw) {
  const text = String(raw || "");
  const status = text.match(/返回\s*(\d{3})/)?.[1] || "";
  const lower = text.toLowerCase();
  let head = "模型调用失败";
  if (status === "401" || lower.includes("api key") || lower.includes("unauthorized")) {
    head = "API Key 缺失或无效";
  } else if (status === "403" || lower.includes("permission")) {
    head = "当前 Key 无权访问该模型";
  } else if (status === "404" || lower.includes("not found")) {
    head = "Base URL 或模型名不正确";
  } else if (status === "429" || lower.includes("rate limit")) {
    head = "请求受限或额度不足，请稍后再试";
  } else if (lower.includes("timed out") || lower.includes("timeout")) {
    head = "连接模型网关超时";
  } else if (lower.includes("failed to fetch") || lower.includes("network")) {
    head = "无法连接模型网关，请检查 Base URL 和网络";
  }
  return { head, detail: text.length > 240 ? text.slice(0, 240) + "…" : text };
}

/* ---- 状态与事件流 ---- */
const beLabel = $("#st-backend-label");
beLabel.textContent = "连接中…";
$("#firstrun").classList.remove("show");

// 窄屏自动隐藏的侧栏，在窗口恢复宽度时自动还原，避免面板“消失”后找不到入口。
window.addEventListener("resize", () => {
  if (innerWidth > 760) {
    const sb = $("#sidebar");
    if (sb.classList.contains("mob-hide")) {
      sb.classList.remove("mob-hide");
      $("#sb-handle").style.display = "";
    }
  }
});

/* ---- 事件流 ---- */
let streamEl = null;
let thinkEl = null;
let thinkBuf = "";
let rafPending = false;
const toolCards = new Map();
// tool_result 事件只带 id，名称/参数在这里按 id 关联（见 onmessage）。
const toolCalls = new Map();
const HTML_PATH_RE = /\.html?$/i;

// AI 写入 HTML 后，用编辑器已有的真实文件预览展示结果。
function autoOpenHtmlFromTool(name, args, isError) {
  if (isError || !/write|edit/i.test(name)) return;
  const rel = String(args?.path || args?.file_path || "").replace(/^\.\//, "");
  if (!HTML_PATH_RE.test(rel)) return;
  delete FILE_CONTENT[rel];
  openPreview(rel);
}

/* marked v12 不带消毒；白名单清洗模型/工具返回的 HTML，守住 XSS 边界。 */
const MD_ALLOWED = new Set("A B BLOCKQUOTE BR CODE DEL DIV EM H1 H2 H3 H4 H5 H6 HR I IMG INPUT KBD LI MARK OL P PRE SPAN STRONG TABLE TBODY TD TH THEAD TR UL".split(" "));
const MD_ATTRS = new Set(["href", "title", "alt", "src", "class", "type", "checked", "disabled"]);
const MD_DROP_TAGS = new Set("SCRIPT STYLE IFRAME OBJECT EMBED LINK META FORM TEMPLATE".split(" "));

function sanitizeHtml(html) {
  const tpl = document.createElement("template");
  tpl.innerHTML = html;
  const walker = document.createTreeWalker(tpl.content, NodeFilter.SHOW_ELEMENT);
  const nodes = [];
  let cur = walker.nextNode();
  while (cur) { nodes.push(cur); cur = walker.nextNode(); }
  for (const el of nodes) {
    const tag = el.tagName;
    if (MD_DROP_TAGS.has(tag)) { el.remove(); continue; }
    if (!MD_ALLOWED.has(tag)) { el.replaceWith(...el.childNodes); continue; }
    for (const attr of [...el.attributes]) {
      const name = attr.name.toLowerCase();
      const unsafeUrl = (name === "href" || name === "src") && /^\s*javascript:/i.test(attr.value);
      if (name.startsWith("on") || unsafeUrl || !MD_ATTRS.has(name)) el.removeAttribute(attr.name);
    }
    if (tag === "INPUT" && el.getAttribute("type") !== "checkbox") el.remove();
    if (tag === "A") { el.setAttribute("target", "_blank"); el.setAttribute("rel", "noopener noreferrer"); }
  }
  return tpl.content;
}

function renderMarkdown(text) {
  if (!window.marked) return esc(text);
  const wrap = document.createElement("div");
  wrap.appendChild(sanitizeHtml(marked.parse(text, { async: false })));
  return wrap.innerHTML;
}
// 本地调试/验证钩子（页面本身有 token 才可达，不对外暴露）。
window.__ca = { renderMarkdown, sanitizeHtml, appendText, appendThinking, closeStream, get streamEl() { return streamEl; } };

function scheduleRender() {
  if (rafPending) return;
  rafPending = true;
  requestAnimationFrame(() => {
    rafPending = false;
    if (streamEl) streamEl.innerHTML = renderMarkdown(streamEl._buf);
    if (thinkEl) thinkEl.querySelector(".think-body").textContent = thinkBuf;
    scrollMsgs();
  });
}

function closeStream() {
  if (rafPending) { rafPending = false; }
  if (streamEl) streamEl.innerHTML = renderMarkdown(streamEl._buf); // 终态完整渲染
  if (thinkEl) thinkEl.querySelector(".think-body").textContent = thinkBuf;
  streamEl = null;
  thinkEl = null;
  thinkBuf = "";
}

function appendText(text) {
  if (!streamEl) {
    streamEl = document.createElement("div");
    streamEl.className = "md chat-md";
    streamEl._buf = "";
    addMsgEl("agent", streamEl);
  }
  streamEl._buf += text;
  scheduleRender();
}

function appendThinking(text) {
  if (!thinkEl) {
    thinkEl = document.createElement("details");
    thinkEl.className = "think-block";
    thinkEl.innerHTML = "<summary>思考过程</summary><div class=\"think-body\"></div>";
    addMsgEl("agent", thinkEl);
    thinkBuf = "";
  }
  thinkBuf += text;
  scheduleRender();
}

const KIND_OF = name => {
  const n = name.toLowerCase();
  if (n.includes("bash") || n.includes("shell")) return "bash";
  if (n === "read" || n.includes("glob")) return "read";
  if (n.includes("grep") || n.includes("search")) return "search";
  if (n.includes("write") || n.includes("edit")) return "edit";
  if (n.includes("git")) return "git";
  if (n.startsWith("mcp")) return "mcp";
  if (n.includes("task") || n.includes("cron")) return "task";
  if (n.includes("worker") || n.includes("agent")) return "worker";
  if (n.includes("web")) return "web";
  return "info";
};

function toolSummary(name, args) {
  if (args.command) return String(args.command).slice(0, 80);
  if (args.path || args.file_path || args.pattern) return String(args.path || args.file_path || args.pattern).slice(0, 80);
  return JSON.stringify(args).slice(0, 80);
}

function liveApproval(ev) {
  closeStream();
  setAgentState("waitingapproval");
  const card = document.createElement("div");
  card.className = "mcard decision-card appr-card risk-low";
  const target = ev.args.path || ev.args.command || ev.args.url || "";
  card.innerHTML = `<div class="ac-head">${ic("shield", 14)}<span>${esc(ev.tool)} · 需要批准</span></div>
    <div class="ac-body">
      <div class="kv"><span>原因</span><b>${esc(ev.reason)}</b></div>
      ${target ? `<div class="kv"><span>目标</span><b class="mono">${esc(String(target).slice(0, 200))}</b></div>` : ""}
    </div><div class="ac-actions"></div>`;
  const acts = card.querySelector(".ac-actions");
  for (const [decision, label, primary] of [["once", "本次", true], ["session", "本会话", false], ["always", "永久", false], ["deny", "拒绝", false]]) {
    const b = document.createElement("button");
    b.className = "mini-btn" + (primary ? " primary" : "");
    b.textContent = label;
    b.onclick = async () => {
      card.querySelectorAll("button").forEach(x => (x.disabled = true));
      try {
        await api(`/api/approvals/${ev.id}/decide`, {
          method: "POST",
          body: JSON.stringify({ decision }),
        });
        card.classList.add("decided");
        const line = document.createElement("div");
        line.className = "ac-confirm";
        line.style.color = decision === "deny" ? "var(--err)" : "var(--ok)";
        line.textContent = "✓ 已选择：" + label;
        card.appendChild(line);
        logActivity("appr", "shield", "审批决定 · " + ev.tool, label);
      } catch (e) {
        toast("审批提交失败：" + e.message, "err");
        card.querySelectorAll("button").forEach(x => (x.disabled = false));
      }
    };
    acts.appendChild(b);
  }
  addMsgEl("agent", card);
  logActivity("appr", "shield", "审批请求 · " + ev.tool, ev.reason);
}

const es = new EventSource(`/api/events?token=${encodeURIComponent(TOKEN)}`);
es.onopen = () => { beLabel.textContent = "本地服务已连接"; };
es.onerror = () => { beLabel.textContent = "本地服务断开 · 重连中"; };
es.onmessage = (e) => {
  const ev = JSON.parse(e.data);
  switch (ev.type) {
    case "turn_start":
      closeStream();
      setAgentState("planning");
      break;
    case "text":
      setAgentState("running");
      appendText(ev.text);
      break;
    case "thinking":
      appendThinking(ev.text);
      break;
    case "tool_start": {
      closeStream();
      setAgentState("running");
      const card = toolCard({
        kind: KIND_OF(ev.name),
        name: ev.name,
        sum: toolSummary(ev.name, ev.args),
        state: "running",
        time: clock(),
      });
      addMsgEl("agent", card);
      toolCards.set(ev.id, card);
      toolCalls.set(ev.id, { name: ev.name, args: ev.args });
      break;
    }
    case "tool_result": {
      const call = toolCalls.get(ev.id);
      if (call) autoOpenHtmlFromTool(call.name, call.args, ev.is_error);
      const card = toolCards.get(ev.id);
      if (card) {
        card._setState(ev.is_error ? "failed" : "done");
        card._append(String(ev.output).slice(0, 4000));
      }
      closeStream();
      break;
    }
    case "approval":
      liveApproval(ev);
      break;
    case "approval_decided":
      break;
    case "notice":
      closeStream();
      notice(ev.text);
      break;
    case "usage":
      S.tokensUsed.up += ev.usage.input_tokens || 0;
      S.tokensUsed.down += ev.usage.output_tokens || 0;
      syncStatus();
      break;
    case "turn_end":
      closeStream();
      if (ev.summary?.stop_reason === "error" || ev.summary?.error) {
        setAgentState("failed");
        notice("模型调用失败：" + (ev.summary?.error || "见上方重试/降级提示"), "err");
      } else {
        setAgentState("completed");
      }
      addLog("info", "agent", "回合结束 · " + (ev.summary?.stop_reason || ""));
      loadSessionList().catch(() => {});
      loadGitStatus().catch(() => {});
      loadTree().catch(() => {}); // 新建/删除的文件要在侧栏出现
      break;
    case "error":
      closeStream();
      notice(ev.error, "err");
      setAgentState("failed");
      break;
    case "idle":
      if (S.agentState !== "failed") setAgentState("idle");
      break;
  }
};

/* ---- 发送 / 停止 ---- */
const AGENT_LABELS = { idle: "空闲", planning: "规划中", running: "运行中", waitingapproval: "等待批准", waitinginput: "等待输入", paused: "已暂停", completed: "已完成", failed: "失败", cancelled: "已取消" };
// 记录模型可用性，供空状态和错误通知给出可行动入口。
const liveModel = { keyConfigured: false };
notice = function (text, kind = "info") {
  const el = document.createElement("div");
  el.className = "mcard decision-card notice-line " + kind;
  const isModelError = kind === "err" && text.includes("模型调用失败");
  if (isModelError) {
    const h = humanModelError(text.replace(/^模型调用失败：?/, ""));
    el.innerHTML = `<span class="n-ic">${ic("err", 13)}</span><span class="live-err-text"></span>`;
    el.querySelector(".live-err-text").textContent = h.head + (h.detail ? `：${h.detail}` : "");
    const btn = document.createElement("button");
    btn.className = "mini-btn primary";
    btn.style.marginLeft = "8px";
    btn.textContent = "打开模型设置";
    btn.onclick = () => openTab({ id: "settings", kind: "settings", title: "设置", icon: "gear" });
    el.appendChild(btn);
  } else {
    el.innerHTML = `<span class="n-ic">${ic(kind === "err" ? "err" : kind === "ok" ? "check" : "info", 13)}</span><span></span>`;
    el.querySelector("span:last-child").textContent = text;
  }
  return addMsgEl("agent", el);
};
setAgentState = function (state) {
  S.agentState = state;
  S.running = ["planning", "running", "waitingapproval", "waitinginput"].includes(state);
  const badge = $("#ai-agent");
  badge.className = `agent-badge st-${state}${state === "running" || state === "planning" ? " pulse" : ""}`;
  $("#ai-agent-label").textContent = AGENT_LABELS[state] || state;
  const sendBtn = $("#btn-send");
  if (sendBtn) {
    sendBtn.classList.toggle("stop", S.running);
    sendBtn.innerHTML = ic(S.running ? "stop" : "send", 14);
    sendBtn.setAttribute("aria-label", S.running ? "停止" : "发送");
  }
  const codey = $("#ai-codey");
  if (codey) codey.src = buckSrc(20, state);
};

curSession = function () {
  return S.sessions[S.sessionId] || { title: "新会话", msgs: [], plan: null, todos: [], state: "idle" };
};
renderCheckpoint = function () {};
syncPlan = function () {};
renderMsgs = function () {
  const host = $("#msgs");
  host.innerHTML = "";
  for (const m of curSession().msgs || []) host.appendChild(msgWrap(m));
  if (!(curSession().msgs || []).length) {
    host.innerHTML = `<div class="empty" style="padding:30px 16px"><img class="e-codey" src="${buckSrc(88, "idle")}" alt="Buck">描述一个任务开始<br><span style="font-size:12px">可用 @ 引用工作区文件，或直接描述要解决的问题</span></div>`;
    if (!liveModel.keyConfigured) {
      const cta = document.createElement("div");
      cta.className = "live-note";
      cta.style.margin = "0 16px";
      cta.innerHTML = `<b>还未配置可用模型</b><br><span style="font-size:11.5px">填写 API Key、Base URL 并测试连接后即可开始委托任务。</span>`;
      const btn = document.createElement("button");
      btn.className = "mini-btn primary";
      btn.style.marginTop = "8px";
      btn.textContent = "配置模型";
      btn.onclick = () => openTab({ id: "settings", kind: "settings", title: "设置", icon: "gear" });
      cta.appendChild(btn);
      host.appendChild(cta);
    }
  }
  scrollMsgs();
};
syncAiTabs = function () {
  const bar = $("#ai-tabs");
  if (!bar) return;
  bar.innerHTML = "";
  const waiting = S.approvals.filter(a => a.decided == null).length;
  for (const [id, label, icon] of AI_TABS) {
    const b = document.createElement("button");
    b.className = "aitab" + (S.aiTab === id ? " on" : "");
    b.setAttribute("role", "tab");
    b.innerHTML = ic(icon, 12) + esc(label) + (id === "chat" && waiting ? `<span class="cnt warn">${waiting}</span>` : "");
    b.onclick = () => setAiTab(id);
    bar.appendChild(b);
  }
};
setAiTab = function (id) {
  S.aiTab = AI_TABS.some(t => t[0] === id) ? id : "chat";
  $$(".aibody").forEach(b => b.classList.toggle("show", b.dataset.ai === S.aiTab));
  if (S.aiTab === "activity") renderActivityTab(); else renderMsgs();
  syncAiTabs();
};
syncStatus = function () {
  const project = $("#tb-proj-name");
  if (project) project.textContent = S.ws.name;
  const branch = $("#st-branch-name");
  if (branch) branch.textContent = S.git.branch;
  const lang = $("#st-lang");
  if (lang) {
    const act = S.tabs.find(t => t.id === S.active);
    lang.textContent = act?.kind === "file" ? FILE_LANG(act.path) : "";
  }
  const token = $("#st-tokens");
  if (token) token.textContent = S.tokensUsed.up || S.tokensUsed.down ? `↑ ${kt(S.tokensUsed.up)} ↓ ${kt(S.tokensUsed.down)}` : "";
  // 状态栏模型名同步为后端真实模型，避免残留原型硬编码的 claude-sonnet-4-5。
  const stModel = $("#st-model");
  if (stModel && S.model) stModel.textContent = S.model;
};

function readAsDataURL(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(reader.error || new Error("读取失败"));
    reader.readAsDataURL(file);
  });
}

// 附件先进后端换 id，/api/send 再把 id 变成模型块；失败时不发送、不丢附件。
async function uploadAttachments() {
  const ids = [];
  for (const a of S.attach) {
    const body = a.file
      ? { name: a.name, kind: "media", data: await readAsDataURL(a.file) }
      : { name: a.name, kind: "text", data: a.text };
    const r = await api("/api/attach", { method: "POST", body: JSON.stringify(body) });
    ids.push(r.id);
  }
  return ids;
}

async function liveSend() {
  const inp = $("#input");
  const text = inp.value.trim();
  if (!text) return;
  closeAt(); closeSlash();
  let ids;
  try {
    ids = await uploadAttachments();
  } catch (e) {
    toast("附件上传失败：" + e.message, "err");
    return;
  }
  userMsg(text, S.attach);
  inp.value = "";
  autoGrow();
  setAgentState("running");
  S.attach.length = 0;
  renderAttach();
  try {
    await api("/api/send", {
      method: "POST",
      body: JSON.stringify({ text, attachments: ids }),
    });
  } catch (e) {
    setAgentState("idle");
    toast("发送失败：" + e.message, "err");
  }
}
sendCurrent = liveSend;
$("#btn-send").onclick = () => {
  if (S.running) {
    api("/api/stop", { method: "POST" }).catch(e => toast(e.message, "err"));
  } else {
    liveSend();
  }
};

/* ---- 附件：图片/PDF 保留 File 发送时读 dataURL；文本直接读入 ---- */
const MEDIA_ATTACH_RE = /\.(png|jpe?g|gif|webp|pdf)$/i;

function stashAttachFile(f) {
  S.attach.push({ name: f.name, img: /\.(png|jpe?g|gif|webp)$/i.test(f.name), file: f });
  renderAttach();
}

$("#file-input").onchange = async e => {
  for (const f of e.target.files) {
    if (MEDIA_ATTACH_RE.test(f.name)) {
      if (f.size > 20 * 1024 * 1024) { toast(f.name + " 超过 20MB，已跳过", "warn"); continue; }
      stashAttachFile(f);
      continue;
    }
    if (f.size > 512 * 1024) { toast(f.name + " 超过 512KB，已跳过", "warn"); continue; }
    S.attach.push({ name: f.name, text: await f.text() });
    renderAttach();
  }
  e.target.value = "";
};

$("#img-input").onchange = e => {
  let added = 0;
  for (const f of e.target.files) {
    if (f.size > 20 * 1024 * 1024) { toast(f.name + " 超过 20MB，已跳过", "warn"); continue; }
    stashAttachFile(f);
    added++;
  }
  e.target.value = "";
  if (added) toast("已附加 · 发送时随消息上传", "ok");
};

/* ---- 文件树 / 打开文件 ---- */
const baseRenderSidebar = function () {
  $("#sb-title").textContent = SB_TITLES[S.view] || "";
  $("#sb-acts").innerHTML = "";
  $("#sb-body").innerHTML = "";
  SB_RENDER[S.view]?.($("#sb-body"), (icon, label, fn) => {
    const b = document.createElement("button");
    b.className = "icon-btn"; b.title = label; b.setAttribute("aria-label", label);
    b.innerHTML = ic(icon, 13); b.onclick = fn; $("#sb-acts").appendChild(b);
  });
};
renderSidebar = baseRenderSidebar;
async function loadTree() {
  const r = await api("/api/files/tree");
  TREE.length = 0;
  TREE.push(...r.tree);
  renderSidebar();
}

openFile = function (rel) {
  const tab = openTab({
    id: "file:" + rel,
    kind: "file",
    title: rel.split("/").pop(),
    icon: "read",
    path: rel,
  });
  if (!(rel in FILE_CONTENT)) {
    FILE_CONTENT[rel] = "";
    api("/api/files/content?path=" + encodeURIComponent(rel))
      .then(r => {
        FILE_CONTENT[rel] = r.content;
        if (S.active === "file:" + rel) renderActiveFile();
      })
      .catch(e => {
        FILE_CONTENT[rel] = "// 加载失败：" + e.message;
        renderActiveFile();
      });
  }
  return tab;
};

window.saveFileLive = async (rel, content) => {
  await api("/api/files/content?path=" + encodeURIComponent(rel), {
    method: "PUT",
    body: JSON.stringify({ content }),
  });
  loadGitStatus().catch(() => {});
  for (const t of S.tabs) {
    if (t.kind === "preview" && t.path === rel) renderPreviewTab(t);
  }
};

/* ---- 文件操作：新建 / 重命名 / 删除 / 全局搜索走真实端点 ---- */
function closeTabsForPath(path) {
  for (const id of ["file:" + path, "preview:" + path, "diff:" + path, "br:file:" + path]) {
    closeTab(id);
  }
}

async function liveRenameFile(path) {
  const next = prompt("重命名 / 移动到（相对路径）", path);
  if (!next || !next.trim() || next.trim() === path) return;
  const newPath = next.trim();
  try {
    await api("/api/files/rename", {
      method: "POST",
      body: JSON.stringify({ path, new_path: newPath }),
    });
    closeTabsForPath(path);
    await loadTree();
    loadGitStatus().catch(() => {});
    toast("已重命名为 " + newPath, "ok");
    openFile(newPath);
  } catch (e) {
    toast("重命名失败：" + e.message, "err");
  }
}

async function liveDeleteFile(path) {
  if (!confirm(`删除「${path}」？此操作不可恢复。`)) return;
  try {
    await api("/api/files/delete", {
      method: "POST",
      body: JSON.stringify({ path }),
    });
    closeTabsForPath(path);
    await loadTree();
    loadGitStatus().catch(() => {});
    toast("已删除 " + path, "ok");
  } catch (e) {
    toast("删除失败：" + e.message, "err");
  }
}

newFileDialog = function (isDir) {
  openDrawer(`<div class="ov-title">${ic(isDir ? "folder" : "read", 15)} 新建${isDir ? "文件夹" : "文件"}</div>
   <div class="ov-sub">创建于当前工作区 ${esc(S.ws.path)}</div>
   <div class="fr-field"><label>名称${isDir ? "" : "（含相对路径）"}</label><input id="nf-name" placeholder="${isDir ? "app/utils" : "app/utils/helpers.py"}"></div>
   <div style="display:flex;gap:8px;justify-content:flex-end"><button class="mini-btn" id="nf-cancel">取消</button><button class="mini-btn primary" id="nf-ok">创建</button></div>`);
  $("#nf-cancel").onclick = closeDrawer;
  $("#nf-ok").onclick = async () => {
    const v = $("#nf-name").value.trim();
    if (!v) { toast("请输入名称", "warn"); return; }
    try {
      await api("/api/files/create", {
        method: "POST",
        body: JSON.stringify({ path: v, kind: isDir ? "dir" : "file" }),
      });
      closeDrawer();
      await loadTree();
      loadGitStatus().catch(() => {});
      toast("已创建 " + v, "ok");
      if (!isDir) openFile(v);
    } catch (e) {
      toast("创建失败：" + e.message, "err");
    }
  };
  setTimeout(() => $("#nf-name")?.focus(), 30);
};

// 原 fileMenu 是纯前端菜单；Live 下补上真实的重命名/删除。
fileMenu = function (x, y, path) {
  openMenu(x, y, [
    { label: "Open", icon: "read", fn: () => openFile(path) },
    { label: "Open to Side", icon: "split", fn: () => { openFile(path); S.split = true; renderActiveFile(); } },
    { sep: true },
    { label: "Copy Path", icon: "copy", fn: () => copyText(S.ws.path + "/" + path, "绝对路径已复制") },
    { label: "Copy Relative Path", icon: "copy", fn: () => copyText(path, "相对路径已复制") },
    { sep: true },
    { label: "Ask AI About This File", icon: "spark", fn: () => { gotoView("assistant"); setAiTab("chat"); const inp = $("#input"); inp.value = "解释 @" + path + " 的职责与潜在风险"; inp.focus(); } },
    { sep: true },
    { label: "重命名 / 移动…", icon: "edit", fn: () => liveRenameFile(path) },
    { label: "删除", icon: "trash", danger: true, fn: () => liveDeleteFile(path) },
  ]);
};

// 侧栏「全局搜索内容」在原型里只扫已打开的 FILE_CONTENT 缓存；Live 换成后端磁盘搜索。
let explorerSearchTimer = null;
let explorerSearchSeq = 0;

async function runExplorerSearch(input) {
  const box = input.nextElementSibling;
  if (!box || !box.classList) return;
  const q = input.value.trim();
  const seq = ++explorerSearchSeq;
  if (!q) { box.innerHTML = ""; return; }
  try {
    const r = await api("/api/files/search?q=" + encodeURIComponent(q));
    if (seq !== explorerSearchSeq || !box.isConnected) return;
    box.innerHTML = "";
    for (const m of r.matches) {
      const row = document.createElement("div");
      row.className = "sb-row";
      row.innerHTML = `<span style="color:var(--accent);display:flex">${ic("search", 12)}</span><span class="grow mono" style="font-size:10.5px">${esc(m.path)}${m.line ? ":" + m.line : ""}</span>`;
      row.title = m.text || m.path;
      row.onclick = () => { if (m.line) openFileAt(m.path, m.line); else openFile(m.path); };
      box.appendChild(row);
    }
    if (!r.matches.length) box.innerHTML = `<div class="sb-empty">无匹配</div>`;
  } catch (e) {
    if (seq === explorerSearchSeq && box.isConnected) {
      box.innerHTML = `<div class="sb-empty">搜索失败：${esc(e.message)}</div>`;
    }
  }
}

$("#sb-body").addEventListener("input", e => {
  if (S.view !== "explorer" || !e.target.classList?.contains("sb-input")) return;
  const input = e.target;
  const box = input.nextElementSibling;
  // 原型的 oninput 扫 FILE_CONTENT（Live 下已清空）会写一行假提示，这里立刻盖掉。
  if (box) box.innerHTML = input.value.trim() ? `<div class="sb-empty">搜索中…</div>` : "";
  clearTimeout(explorerSearchTimer);
  explorerSearchTimer = setTimeout(() => runExplorerSearch(input), 250);
});

/* ---- Markdown / HTML 可视化预览 ---- */
const PREVIEW_RE = /\.(md|markdown|html?)$/i;
const previewStyle = document.createElement("style");
previewStyle.textContent = `
.pv-body{flex:1;min-height:0;position:relative}
.preview-frame{position:absolute;inset:0;width:100%;height:100%;border:0;background:#fff}
.preview-bar{display:flex;align-items:center;gap:8px;padding:7px 12px;border-bottom:1px solid var(--border)}
.preview-bar .fr-help{margin:0}
`;
document.head.appendChild(previewStyle);

/* 对话气泡的 marked 渲染样式（原型 .md 只覆盖了段落/列表/代码）。 */
const chatStyle = document.createElement("style");
chatStyle.textContent = `
.chat-md{font-size:12.5px;line-height:1.7}
.chat-md h1,.chat-md h2,.chat-md h3,.chat-md h4{margin:12px 0 6px;line-height:1.35;font-weight:600}
.chat-md h1{font-size:1.4em}.chat-md h2{font-size:1.25em}.chat-md h3{font-size:1.12em}.chat-md h4{font-size:1em}
.chat-md h1,.chat-md h2{padding-bottom:.25em;border-bottom:1px solid var(--border-soft)}
.chat-md blockquote{margin:7px 0;padding:2px 11px;border-left:3px solid var(--accent);color:var(--muted);background:var(--surface);border-radius:0 6px 6px 0}
.chat-md table{border-collapse:collapse;width:100%;margin:8px 0;font-size:11.5px;display:block;overflow-x:auto}
.chat-md th,.chat-md td{border:1px solid var(--border);padding:5px 9px;text-align:left}
.chat-md th{background:var(--surface);font-weight:600}
.chat-md tr:nth-child(2n) td{background:rgba(255,255,255,.02)}
.chat-md hr{border:none;border-top:1px solid var(--border);margin:12px 0}
.chat-md input[type=checkbox]{margin-right:5px;vertical-align:-1px}
.chat-md a{color:var(--accent);text-decoration:none}.chat-md a:hover{text-decoration:underline}
.think-block{margin:6px 0;border:1px solid var(--border-soft);border-radius:var(--r-card);background:var(--surface);font-size:11.5px;color:var(--muted)}
.think-block summary{cursor:pointer;padding:6px 11px;font-weight:600;user-select:none;list-style:none}
.think-block summary::before{content:"▸ ";color:var(--accent)}
.think-block[open] summary::before{content:"▾ "}
.think-block .think-body{padding:0 11px 9px;white-space:pre-wrap;line-height:1.65;max-height:280px;overflow:auto}
`;
document.head.appendChild(chatStyle);

if (window.marked) marked.use({ gfm: true, breaks: false });

const docTheme = t => t === "dark" ? {
  bg: "#0d1117", fg: "#e6edf3", muted: "#9198a1", border: "#30363d",
  code: "#161b22", quote: "#21262d", accent: "#58a6ff",
} : {
  bg: "#ffffff", fg: "#1f2328", muted: "#59636e", border: "#d1d9e0",
  code: "#f6f8fa", quote: "#f3f4f6", accent: "#0969da",
};

function mdDocCSS(c, dark) {
  return `:root{color-scheme:${dark ? "dark" : "light"}}
body{margin:0;padding:34px 44px;background:${c.bg};color:${c.fg};font:14px/1.75 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;-webkit-text-size-adjust:100%}
.md-inner{max-width:860px;margin:0 auto}
h1,h2,h3,h4,h5,h6{line-height:1.3;margin:22px 0 12px;font-weight:600}
h1{font-size:1.9em;padding-bottom:.3em;border-bottom:1px solid ${c.border}}
h2{font-size:1.45em;padding-bottom:.3em;border-bottom:1px solid ${c.border}}
h3{font-size:1.2em}h4{font-size:1.05em}
p{margin:0 0 13px}
a{color:${c.accent};text-decoration:none}a:hover{text-decoration:underline}
code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.88em;background:${c.code};border:1px solid ${c.border};border-radius:5px;padding:1.5px 5px}
pre{background:${c.code};border:1px solid ${c.border};border-radius:8px;padding:13px 16px;overflow:auto;margin:13px 0;line-height:1.55}
pre code{background:none;border:none;padding:0;font-size:.86em}
blockquote{margin:13px 0;padding:4px 16px;border-left:3px solid ${c.border};color:${c.muted};background:${c.quote};border-radius:0 6px 6px 0}
table{border-collapse:collapse;margin:13px 0;display:block;max-width:100%;overflow:auto}
th,td{border:1px solid ${c.border};padding:7px 14px}
th{background:${c.code};font-weight:600}
img{max-width:100%;border-radius:6px}
ul,ol{padding-left:1.7em;margin:0 0 13px}
li+li{margin-top:.25em}
input[type=checkbox]{margin-right:.45em;accent-color:${c.accent}}
hr{border:none;border-top:1px solid ${c.border};margin:24px 0}
del{color:${c.muted}}`;
}

const dirOf = rel => { const i = rel.lastIndexOf("/"); return i < 0 ? "" : rel.slice(0, i + 1); };
const baseTag = rel => `<base href="/ws/${dirOf(rel)}">`;

function joinRel(dir, href) {
  const parts = (dir ? dir.split("/") : []).concat(String(href).split("/"));
  const out = [];
  for (const p of parts) {
    if (!p || p === ".") continue;
    if (p === "..") { out.pop(); continue; }
    out.push(p);
  }
  return out.join("/");
}

function injectBase(src, tag) {
  if (/<base\b/i.test(src)) return src;
  const m = /<head[^>]*>/i.exec(src) || /<html[^>]*>/i.exec(src);
  if (m) return src.slice(0, m.index + m[0].length) + tag + src.slice(m.index + m[0].length);
  return tag + src;
}

async function ensureContent(rel) {
  if (rel in FILE_CONTENT) return FILE_CONTENT[rel];
  const r = await api("/api/files/content?path=" + encodeURIComponent(rel));
  FILE_CONTENT[rel] = r.content;
  return r.content;
}

function openPreview(rel) {
  const tab = openTab({
    id: "preview:" + rel,
    kind: "preview",
    title: rel.split("/").pop() + " · 预览",
    icon: "image",
    path: rel,
  });
  renderPreviewTab(tab);
  return tab;
}

async function renderPreviewTab(t) {
  const v = t.el;
  const isMd = !!t.path.toLowerCase().match(/\.(md|markdown)$/);
  v.innerHTML = `<div class="preview-bar"><b>${esc(t.path)}</b>
    <span class="fr-help">${isMd ? "Markdown 渲染" : "HTML 沙箱预览（脚本可运行，与主应用隔离）"}</span>
    <span class="grow"></span>
    <button class="mini-btn" id="pv-edit">编辑</button>
    <button class="mini-btn" id="pv-refresh">刷新</button></div>
  <div class="pv-body" id="pv-body"><div class="fr-help">加载中…</div></div>`;
  v.querySelector("#pv-refresh").onclick = () => renderPreviewTab(t);
  v.querySelector("#pv-edit").onclick = () => openFile(t.path);
  const body = v.querySelector("#pv-body");
  let content;
  try {
    content = await ensureContent(t.path);
  } catch (e) {
    body.innerHTML = `<div class="fr-help" style="color:var(--err)">加载失败：${esc(e.message)}</div>`;
    return;
  }
  const frame = document.createElement("iframe");
  frame.className = "preview-frame";
  frame._pvRel = t.path;
  if (isMd) {
    const html = window.marked ? marked.parse(content) : `<pre>${esc(content)}</pre>`;
    const dark = S.theme === "dark";
    const c = docTheme(S.theme);
    frame.setAttribute("sandbox", "allow-scripts allow-popups");
    frame.srcdoc = `<!doctype html><html><head><meta charset="utf-8">${baseTag(t.path)}
<style>${mdDocCSS(c, dark)}</style></head><body><div class="md-inner">${html}</div>
<script>document.addEventListener("click",function(e){var a=e.target.closest("a");if(!a)return;var h=a.getAttribute("href")||"";if(!h||/^(https?:|mailto:|data:|javascript:|#)/i.test(h))return;e.preventDefault();parent.postMessage({__pv:1,href:h},"*");});<\/script>
</body></html>`;
  } else {
    frame.setAttribute("sandbox", "allow-scripts allow-forms allow-modals allow-popups");
    frame.srcdoc = injectBase(content, baseTag(t.path));
  }
  body.replaceChildren(frame);
}

// 沙箱 iframe 里的相对链接点击 → 在应用内打开目标文件。
window.addEventListener("message", e => {
  const d = e.data;
  if (!d || d.__pv !== 1) return;
  const frame = [...document.querySelectorAll("iframe.preview-frame")].find(f => f.contentWindow === e.source);
  if (!frame || !frame._pvRel) return;
  const next = joinRel(dirOf(frame._pvRel), d.href);
  if (PREVIEW_RE.test(next)) openPreview(next); else openFile(next);
});

// renderTabView 的分发表是函数内局部变量，外包一层接管 preview 类型。
const _renderTabView = renderTabView;
renderTabView = function (t) {
  if (t.kind === "preview") return renderPreviewTab(t);
  return _renderTabView(t);
};

// 给 .md/.html 编辑器顶部注入「预览」按钮。
const _renderFileTab = renderFileTab;
renderFileTab = function (t) {
  _renderFileTab(t);
  if (!PREVIEW_RE.test(t.path || "")) return;
  const acts = t.el.querySelector(".ed-top .acts");
  if (!acts || acts.querySelector("#pv-btn")) return;
  const btn = document.createElement("button");
  btn.className = "icon-btn";
  btn.id = "pv-btn";
  btn.title = "可视化预览";
  btn.setAttribute("aria-label", "可视化预览");
  btn.innerHTML = ic("image", 13);
  btn.onclick = () => openPreview(t.path);
  acts.prepend(btn);
};

/* ---- 工作区：原生文件夹选择器（不手输路径） ---- */
openFolderPicker = async function () {
  if (S.running) { toast("任务运行中，无法切换工作区", "warn"); return; }
  toast("请在系统弹窗中选择文件夹…", "info");
  let picked;
  try {
    picked = await api("/api/workspace/pick", { method: "POST" });
  } catch (e) {
    toast("打开选择器失败：" + e.message, "err");
    return;
  }
  if (!picked.path) return; // 用户取消
  const name = picked.path.split("/").filter(Boolean).pop() || "workspace";
  await switchWorkspace(name, picked.path);
};
// 原型用 onclick=openFolderPicker 绑定了旧函数对象，必须重新绑定。
$("#tb-proj").onclick = openFolderPicker;

switchWorkspace = async function (name, path) {
  try {
    const r = await api("/api/workspace", {
      method: "POST",
      body: JSON.stringify({ path }),
    });
    for (const k of Object.keys(FILE_CONTENT)) delete FILE_CONTENT[k];
    for (const t of [...S.tabs]) closeTab(t.id);
    S.ws = { name, path: r.workspace };
    await loadTree();
    syncStatus();
    // 会话按工作区隔离：切换后拉新工作区的会话与当前空会话。
    const state = await api("/api/state");
    liveSessions.currentId = state.session_id;
    await loadSessionList();
    await openLoadedSession(state.session_id);
    toast("工作区：" + name, "ok");
  } catch (e) {
    toast("工作区切换失败：" + e.message, "err");
  }
};

const _applyTheme = applyTheme;
applyTheme = function () {
  _applyTheme();
  for (const t of S.tabs) {
    if (t.kind === "preview") renderPreviewTab(t);
  }
};

/* ---- 会话管理：真实列表/搜索/切换/重命名/删除/导出 ---- */
const liveSessions = { meta: [], currentId: null };
let sessionSearchTimer = null;
let sessionListSeq = 0;

function fmtSessionTime(ts) {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  return d.toDateString() === new Date().toDateString()
    ? d.toTimeString().slice(0, 5)
    : `${d.getMonth() + 1}月${d.getDate()}日`;
}

// 后端消息块 → 原型 {role, el} 消息；全部走消毒/转义，不拼可信 HTML。
function blockMsgs(m, toolCards) {
  const role = m.role === "user" ? "user" : "agent";
  const out = [];
  for (const b of m.blocks || []) {
    if (b.type === "text" && b.text) {
      const el = document.createElement("div");
      el.className = "md chat-md";
      el.innerHTML = renderMarkdown(b.text);
      out.push({ role, el });
    } else if (b.type === "thinking" && b.thinking) {
      const d = document.createElement("details");
      d.className = "think-block";
      d.innerHTML = `<summary>思考过程</summary><div class="think-body"></div>`;
      d.querySelector(".think-body").textContent = b.thinking;
      out.push({ role: "agent", el: d });
    } else if (b.type === "tool_use") {
      const card = toolCard({
        kind: KIND_OF(b.name), name: b.name,
        sum: toolSummary(b.name, b.input || {}), state: "running", time: "",
      });
      toolCards.set(b.id, card);
      out.push({ role: "agent", el: card });
    } else if (b.type === "tool_result") {
      const card = toolCards.get(b.id);
      if (card) {
        card._setState(b.is_error ? "failed" : "done");
        card._append(String(b.content || "").slice(0, 4000));
      }
    } else if (b.type === "image") {
      const chip = document.createElement("span");
      chip.className = "attach-chip";
      chip.style.cursor = "default";
      chip.innerHTML = `${ic("image", 10)} ${esc(String(b.media_path || "image").split("/").pop())}`;
      out.push({ role: "user", el: chip });
    }
  }
  return out;
}

// 拉详情并把原型 S.sessions 替换成单一真实会话，复用原型渲染链。
async function openLoadedSession(id) {
  const r = await api("/api/sessions/" + encodeURIComponent(id));
  const toolCards = new Map();
  const msgs = (r.messages || []).flatMap(m => blockMsgs(m, toolCards));
  const localId = "live-" + r.id;
  S.sessions = {
    [localId]: { id: localId, title: r.title, msgs, plan: null, todos: [], created: "", state: "idle" },
  };
  S.sessionId = localId;
  liveSessions.currentId = r.id;
  setAgentState("idle");
  renderAiHead(); renderMsgs(); renderCheckpoint(); syncPlan(); renderSidebar(); syncAiTabs();
  setAiTab("chat");
}

function drawSessionList() {
  // 实时查询可见节点：原型 renderSidebar 会清空重建侧栏，缓存引用会指向脱节节点。
  const list = document.querySelector("#sb-body .live-session-list");
  if (!list) return;
  list.innerHTML = "";
  if (!liveSessions.meta.length) {
    list.innerHTML = `<div class="sb-empty">无匹配会话</div>`;
    return;
  }
  for (const s of liveSessions.meta) {
    const row = document.createElement("div");
    row.className = "sb-row" + (s.id === liveSessions.currentId ? " on" : "");
    row.innerHTML = `<span class="dot ${s.id === liveSessions.currentId ? "agent" : "idle"}"></span>
      <span class="grow" title="${esc(s.title)}">${esc(s.title)}</span>
      <span class="sub">${esc(fmtSessionTime(s.created_at))}</span>`;
    row.onclick = () => liveSwitchSession(s.id);
    row.oncontextmenu = e => { e.preventDefault(); liveSessionMenu(e.clientX, e.clientY, s.id); };
    list.appendChild(row);
  }
}

async function loadSessionList() {
  const seq = ++sessionListSeq;
  const q = document.querySelector("#sb-body .sb-input")?.value.trim() || "";
  const path = q ? "/api/sessions/search?q=" + encodeURIComponent(q) : "/api/sessions";
  const r = await api(path);
  if (seq !== sessionListSeq) return; // 旧请求晚到，丢弃，防止覆盖最新结果
  liveSessions.meta = r.sessions;
  drawSessionList();
}

function scheduleSessionSearch() {
  clearTimeout(sessionSearchTimer);
  sessionSearchTimer = setTimeout(
    () => loadSessionList().catch(e => toast("会话搜索失败：" + e.message, "err")),
    250
  );
}

// 委托挂在永不重建的 #sb-body 上（renderSidebar 只清空它的子节点）：
// 侧栏重建出的新输入框自动获得监听，杜绝缓存引用脱节导致搜索静默失效。
$("#sb-body").addEventListener("input", e => {
  if (S.view === "assistant" && e.target.classList?.contains("sb-input")) {
    scheduleSessionSearch();
  }
});

async function liveSwitchSession(id) {
  if (id === liveSessions.currentId || S.running) {
    if (S.running) toast("运行中 · 请先停止或等待完成", "warn");
    return;
  }
  try {
    await api(`/api/sessions/${encodeURIComponent(id)}/load`, { method: "POST" });
    await openLoadedSession(id);
  } catch (e) {
    toast("会话切换失败：" + e.message, "err");
  }
}

newSession = async function () {
  if (S.running) { toast("运行中 · 请先停止当前任务", "warn"); return; }
  try {
    const r = await api("/api/sessions", { method: "POST" });
    await openLoadedSession(r.id);
    await loadSessionList();
    toast("已新建会话", "ok");
  } catch (e) {
    toast("新建会话失败：" + e.message, "err");
  }
};

async function liveRename(id) {
  const meta = liveSessions.meta.find(s => s.id === id);
  const title = prompt("会话标题", meta?.title || "");
  if (!title || !title.trim()) return;
  try {
    await api(`/api/sessions/${encodeURIComponent(id)}/rename`, {
      method: "POST", body: JSON.stringify({ title: title.trim() }),
    });
    if (liveSessions.currentId === id) {
      curSession().title = title.trim();
      renderAiHead();
    }
    await loadSessionList();
    toast("已重命名", "ok");
  } catch (e) {
    toast("重命名失败：" + e.message, "err");
  }
}

async function liveExport(id) {
  const meta = liveSessions.meta.find(s => s.id === id);
  if (!meta) { toast("会话已不存在", "err"); return; }
  const url = `/api/sessions/${encodeURIComponent(id)}/export?token=${encodeURIComponent(TOKEN)}`;
  // 先验状态（404 能给出错误提示），再用隐藏 iframe 触发附件下载。
  // WKWebView 桌面壳默认取消 blob 下载；attachment 响应 + ALLOW_DOWNLOADS
  // 会走系统保存对话框，Chrome 则直接进下载栏。
  const probe = await fetch(url, { method: "GET" });
  if (!probe.ok) { toast("导出失败：HTTP " + probe.status, "err"); return;
  }
  const frame = document.createElement("iframe");
  frame.style.display = "none";
  frame.src = url;
  document.body.appendChild(frame);
  setTimeout(() => frame.remove(), 60000);
  toast("已导出 Markdown，请在保存对话框中确认", "ok");
}

async function liveDelete(id) {
  const meta = liveSessions.meta.find(s => s.id === id);
  if (!confirm(`删除会话「${meta?.title || id}」？此操作不可恢复。`)) return;
  try {
    const r = await api(`/api/sessions/${encodeURIComponent(id)}/delete`, { method: "POST" });
    if (liveSessions.currentId === id) await openLoadedSession(r.current_id);
    await loadSessionList();
    toast("会话已删除", "ok");
  } catch (e) {
    toast("删除失败：" + e.message, "err");
  }
}

async function liveFork(id) {
  if (S.running) { toast("运行中 · 请先停止或等待完成", "warn"); return; }
  try {
    const r = await api(`/api/sessions/${encodeURIComponent(id)}/fork`, {
      method: "POST", body: JSON.stringify({}),
    });
    await openLoadedSession(r.id);
    await loadSessionList();
    toast("已创建分支会话", "ok");
  } catch (e) {
    toast("分支失败：" + e.message, "err");
  }
}

function liveSessionMenu(x, y, id) {
  openMenu(x, y, [
    { label: "重命名", icon: "edit", fn: () => liveRename(id) },
    { label: "分支会话", icon: "fork", fn: () => liveFork(id) },
    { label: "导出 Markdown", icon: "download", fn: () => liveExport(id) },
    { sep: true },
    { label: "删除", icon: "trash", danger: true, fn: () => liveDelete(id) },
  ]);
}

// AI 头部「更多」菜单在原型里被二次绑定为内联 mock 菜单，Live 下整体换成真实操作。
// 暂停/终止是 Demo 流程控件，Live 的停止走发送按钮 → /api/stop。
$("#ai-more").onclick = e => {
  const r = e.currentTarget.getBoundingClientRect();
  if (liveSessions.currentId) liveSessionMenu(r.left - 170, r.bottom + 4, liveSessions.currentId);
};

const _exportSession = exportSession;
exportSession = function () {
  if (liveSessions.currentId) return liveExport(liveSessions.currentId);
  return _exportSession();
};

/* ---- Runtime：后台任务 / Worker / 定时任务 / Team 接真实状态 ---- */
const TASK_STATE_LABEL = { running: "运行中", completed: "完成", failed: "失败", stopped: "已停止" };

function taskStateShort(status) {
  return { running: "running", completed: "done", failed: "failed", stopped: "cancelled" }[status] || status;
}

function fmtClock(ts) {
  if (!ts) return "-";
  const d = new Date(ts * 1000);
  const pad = n => String(n).padStart(2, "0");
  const sameDay = d.toDateString() === new Date().toDateString();
  return sameDay ? `${pad(d.getHours())}:${pad(d.getMinutes())}` : `${d.getMonth() + 1}/${d.getDate()}`;
}

function fmtInterval(sec) {
  sec = Math.round(sec || 0);
  if (sec >= 3600 && sec % 3600 === 0) return sec / 3600 + "h";
  if (sec >= 60 && sec % 60 === 0) return sec / 60 + "m";
  return sec + "s";
}

let runtimeSeq = 0;

async function loadRuntime() {
  const seq = ++runtimeSeq;
  const r = await api("/api/runtime");
  if (seq !== runtimeSeq) return;
  S.runtime = r;
  S.tasks = (r.tasks || []).map(t => ({
    id: t.id,
    cmd: t.command,
    state: taskStateShort(t.status),
    since: fmtClock(t.started_at),
    worker: t.team_id || "-",
    out: t.output || "",
    reason: t.status === "failed" ? "exit " + (t.exit_code ?? "?") : "",
  }));
  if (S.view === "runtime") renderSidebar();
  if (S.panel && S.panelTab === "tasks") renderTasksPanel();
  renderPanelTabs();
}

function openWorkerDrawer(w) {
  openDrawer(`<div class="ov-title">${ic("worker", 15)} Worker ${esc(w.worker_id)}</div>
   <div class="ov-sub">cwd ${esc(w.cwd)} · 状态 ${esc(w.state)}${w.trusted ? "" : " · 未建立信任"} · 尝试 ${w.attempts} 次 · 输出 tokens ${w.tokens_output}</div>
   <div class="fr-field"><label>最近输出</label><pre class="mono" style="max-height:180px;overflow:auto;background:var(--surface);border:1px solid var(--border);border-radius:var(--r-ctl);padding:8px;font-size:11px;white-space:pre-wrap">${esc(w.last_output || "（暂无输出）")}</pre></div>
   ${w.last_error ? `<div class="fr-field"><label>最近错误</label><div style="color:var(--err);font-size:12px">${esc(w.last_error)}</div></div>` : ""}
   <div style="display:flex;gap:8px;justify-content:flex-end">
     <button class="mini-btn" id="wk-restart">重启</button>
     <button class="mini-btn danger" id="wk-terminate">终止</button>
     <button class="mini-btn primary" id="wk-close">关闭</button>
   </div>`);
  $("#wk-close").onclick = closeDrawer;
  $("#wk-restart").onclick = async () => {
    try {
      await api(`/api/workers/${encodeURIComponent(w.worker_id)}/restart`, { method: "POST" });
      closeDrawer();
      await loadRuntime();
      toast("Worker 已重启", "ok");
    } catch (e) {
      toast("重启失败：" + e.message, "err");
    }
  };
  $("#wk-terminate").onclick = async () => {
    try {
      await api(`/api/workers/${encodeURIComponent(w.worker_id)}/terminate`, { method: "POST" });
      closeDrawer();
      await loadRuntime();
      toast("Worker 已终止", "ok");
    } catch (e) {
      toast("终止失败：" + e.message, "err");
    }
  };
}

SB_RENDER.runtime = function (body, addAct) {
  addAct("refresh", "刷新运行状态", () => {
    loadRuntime().then(() => toast("运行状态已刷新", "ok")).catch(e => toast("刷新失败：" + e.message, "err"));
  });
  const rt = S.runtime || { workers: [], cron: [], teams: [] };
  body.appendChild(collapsible("后台任务", S.tasks.length, c => {
    if (!S.tasks.length) { c.innerHTML = `<div class="sb-empty">暂无后台任务</div>`; return; }
    for (const t of S.tasks) {
      const r = document.createElement("div"); r.className = "sb-row";
      r.innerHTML = `<span class="dot ${t.state === "running" ? "run" : t.state === "failed" ? "err" : "ok"}"></span><span class="grow mono" style="font-size:10.5px">${esc(t.cmd)}</span><span class="sub">${TASK_STATE_LABEL[t.state] || t.state}</span>`;
      r.onclick = () => { setPanel(true); setPanelTab("tasks"); };
      c.appendChild(r);
    }
  }));
  // Worker / 定时任务 / Team 属于高级能力：无数据时不占位，减少空模块噪音。
  if (rt.workers.length) body.appendChild(collapsible("Worker", rt.workers.length, c => {
    for (const w of rt.workers) {
      const r = document.createElement("div"); r.className = "sb-row";
      const dot = w.state === "failed" ? "err" : w.state === "prompt_running" || w.state === "ready" ? "run" : "idle";
      r.innerHTML = `<span class="dot ${dot}"></span><span class="grow mono" style="font-size:10.5px">${esc(w.worker_id)}</span><span class="sub">${esc(w.state)}</span>`;
      r.onclick = () => openWorkerDrawer(w);
      c.appendChild(r);
    }
  }));
  if (rt.cron.length) body.appendChild(collapsible("定时任务", rt.cron.length, c => {
    for (const job of rt.cron) {
      const r = document.createElement("div"); r.className = "sb-row";
      r.innerHTML = `<span class="dot ${job.running ? "run" : "idle"}"></span><span class="grow" style="font-size:11px">${esc(job.name)}</span><span class="sub">${fmtInterval(job.interval)}</span>`;
      r.title = (job.prompt || "").slice(0, 200) + (job.last_status ? "\n最近：" + job.last_status : "");
      const x = document.createElement("button"); x.className = "icon-btn"; x.style.width = "20px"; x.style.height = "20px"; x.title = "删除定时任务"; x.innerHTML = ic("x", 10);
      x.onclick = async e => {
        e.stopPropagation();
        if (!confirm(`删除定时任务「${job.name}」？`)) return;
        try {
          await api(`/api/cron/${encodeURIComponent(job.id)}/delete`, { method: "POST" });
          await loadRuntime();
          toast("已删除定时任务", "ok");
        } catch (err) {
          toast("删除失败：" + err.message, "err");
        }
      };
      r.appendChild(x);
      c.appendChild(r);
    }
  }));
  if (rt.teams.length) body.appendChild(collapsible("Team", rt.teams.length, c => {
    for (const team of rt.teams) {
      const r = document.createElement("div"); r.className = "sb-row";
      r.innerHTML = `<span class="dot idle"></span><span class="grow" style="font-size:11px">${esc(team.name)}</span><span class="sub">${team.task_count} 任务</span>`;
      r.title = team.task_ids.join(" · ");
      c.appendChild(r);
    }
  }));
};

renderTasksPanel = function () {
  const host = $('.pbody[data-p="tasks"]'); host.innerHTML = "";
  const sc = document.createElement("div"); sc.style.cssText = "flex:1;overflow:auto";
  const tasks = (S.runtime && S.runtime.tasks) || [];
  if (!tasks.length) {
    sc.innerHTML = `<div class="empty">暂无后台任务<br><span style="font-size:10.5px">Agent 用 Bash 后台运行或 Task 工具创建后会出现在这里</span></div>`;
  }
  for (const t of tasks) {
    const r = document.createElement("div"); r.className = "task-row"; r.style.cursor = "pointer";
    const reason = t.status === "failed" ? "exit " + (t.exit_code ?? "?") : "";
    r.innerHTML = `<span class="dot ${t.status === "running" ? "run" : t.status === "failed" ? "err" : "ok"}" style="margin-top:5px"></span><span class="t-main"><span class="t-cmd">${esc(t.command)}</span><div class="t-meta"><span>${TASK_STATE_LABEL[t.status] || t.status}</span><span>${fmtClock(t.started_at)}</span>${t.team_id ? `<span>team: ${esc(t.team_id)}</span>` : ""}${reason ? `<span style="color:var(--err)">${esc(reason)}</span>` : ""}</div></span><span class="acts"></span>`;
    const acts = r.querySelector(".acts");
    const ob = document.createElement("button"); ob.className = "mini-btn"; ob.textContent = "输出";
    ob.onclick = e => { e.stopPropagation(); r.classList.toggle("open"); };
    acts.appendChild(ob);
    if (t.status === "running") {
      const kb2 = document.createElement("button"); kb2.className = "mini-btn danger"; kb2.textContent = "终止";
      kb2.onclick = async e => {
        e.stopPropagation();
        try {
          await api(`/api/tasks/${encodeURIComponent(t.id)}/stop`, { method: "POST" });
          await loadRuntime();
          toast("任务已终止", "ok");
        } catch (err) {
          toast("终止失败：" + err.message, "err");
        }
      };
      acts.appendChild(kb2);
    }
    r.onclick = () => r.classList.toggle("open");
    sc.appendChild(r);
    const o = document.createElement("div"); o.className = "task-out"; o.textContent = t.output || "（暂无输出）"; sc.appendChild(o);
  }
  host.appendChild(sc);
};

loadRuntime().catch(() => {});
setInterval(() => {
  if (!document.hidden) loadRuntime().catch(() => {});
}, 4000);

/* ---- 模型配置真实接通 ---- */
cancelFlow = async function () {
  if (!S.running) { toast("当前没有运行中的任务", "info"); return; }
  try {
    await api("/api/stop", { method: "POST" });
    toast("已请求停止", "info");
  } catch (e) { toast("停止失败：" + e.message, "err"); }
};
setPerm = async function (mode) {
  if (!PERMS[mode] || mode === S.perm) return;
  const previous = S.perm;
  S.perm = mode;
  renderAiHead(); syncStatus();
  try {
    await api("/api/permission-mode", { method: "POST", body: JSON.stringify({ decision: mode }) });
    toast("权限模式：" + PERMS[mode], "ok");
  } catch (e) {
    S.perm = previous;
    renderAiHead(); syncStatus();
    toast("权限切换失败：" + e.message, "err");
  }
};

/* ---- 命令面板 / @ 文件：使用工作区真实文件清单 ---- */
let workspaceFiles = [];
async function refreshWorkspaceFiles() {
  try {
    workspaceFiles = (await api("/api/files/list")).files || [];
  } catch { /* 保留上一次可用清单，实际打开时仍会校验文件 */ }
}
drawPal = function () {
  const q = $("#pal-input").value.trim().toLowerCase();
  // 模型项在打开面板时按当前真实 MODELS 动态生成，避免持有已清空的旧快照。
  const modelCmds = MODELS.map(m => ({ label: "模型：" + m, sub: "model", run: () => switchModel(m) }));
  const cmds = [...PAL_CMDS, ...modelCmds].filter(c => !q || c.label.toLowerCase().includes(q) || c.sub.toLowerCase().includes(q));
  const files = workspaceFiles.filter(f => !q || f.toLowerCase().includes(q)).slice(0, 40)
    .map(f => ({ label: f, sub: "文件", run: () => openFile(f) }));
  palItems = (palMode === "file" ? [...files, ...cmds] : [...cmds, ...files]).slice(0, 40);
  const list = $("#pal-list"); list.innerHTML = "";
  if (!palItems.length) list.innerHTML = `<div class="empty">无匹配项</div>`;
  palItems.forEach((it, i) => {
    const el = document.createElement("div"); el.className = "pal-item" + (i === palSel ? " sel" : "");
    el.innerHTML = `<span style="color:var(--muted);display:flex">${ic(it.key ? "spark" : "read",13)}</span><span>${esc(it.label)}</span><span class="pi-sub">${esc(it.sub)}</span>${it.key ? `<span class="pi-key">${it.key}</span>` : ""}`;
    el.onclick = () => { closePalette(); it.run(); };
    el.onmousemove = () => { palSel = i; syncPalSel(); };
    list.appendChild(el);
  });
};
openAtMenu = function (query = "") {
  closeAt();
  const q = query.toLowerCase();
  const files = workspaceFiles.filter(f => f.toLowerCase().includes(q)).slice(0, 30);
  if (!files.length) return;
  atOpen = true;
  const m = document.createElement("div"); m.id = "at-menu";
  for (const path of files) {
    const r = document.createElement("div"); r.className = "at-item";
    r.innerHTML = `<span style="color:var(--accent);display:flex">${ic("read",12)}</span><span>${esc(path)}</span><span class="sub">${esc(FILE_LANG(path))}</span>`;
    r.onclick = () => {
      const input = $("#input");
      const before = input.value.slice(0, input.selectionStart).replace(/@[\w./-]*$/, "@" + path + " ");
      input.value = before + input.value.slice(input.selectionStart);
      input.focus(); autoGrow(); closeAt();
    };
    m.appendChild(r);
  }
  $("#composer").appendChild(m);
};
insertAt = function (token) {
  const input = $("#input");
  input.value = input.value + "@" + token + " ";
  input.focus(); autoGrow();
};
openPalette = function (mode = "cmd", preset = "") {
  refreshWorkspaceFiles().then(() => { if ($("#palette-overlay").classList.contains("show")) drawPal(); });
  palMode = mode; palSel = 0;
  $("#palette-overlay").classList.add("show");
  const inp = $("#pal-input"); inp.value = preset;
  inp.placeholder = mode === "file" ? "输入文件名…" : "输入命令或文件名…";
  drawPal(); setTimeout(() => inp.focus(), 20);
};

PAL_CMDS.splice(0, PAL_CMDS.length,
  { label: "新建会话", sub: "会话", key: "⌘N", run: () => newSession() },
  { label: "视图：Explorer", sub: "活动栏", key: "⌘1", run: () => gotoView("explorer") },
  { label: "视图：AI Assistant", sub: "活动栏", key: "⌘2", run: () => gotoView("assistant") },
  { label: "视图：Runtime", sub: "活动栏", key: "⌘3", run: () => gotoView("runtime") },
  { label: "打开设置", sub: "设置", key: "⌘,", run: () => openTab({ id: "settings", kind: "settings", title: "设置", icon: "gear" }) },
  { label: "查看 Git 历史", sub: "Git", run: () => { setPanel(true); setPanelTab("output"); } },
  { label: "切换分屏编辑", sub: "编辑器", run: () => { S.split = !S.split; renderActiveFile(); syncTabs(); } },
  { label: "切换侧边栏", sub: "布局", key: "⌘B", run: () => { S.sidebar = !S.sidebar; $("#sidebar").style.display = S.sidebar ? "" : "none"; $("#sb-handle").style.display = S.sidebar ? "" : "none"; } },
  { label: "切换底部面板", sub: "布局", key: "⌘J", run: () => setPanel(!S.panel) },
  { label: "收起 / 展开 AI 面板", sub: "布局", run: () => { S.aiCollapsed = !S.aiCollapsed; $("#ai").classList.toggle("collapsed", S.aiCollapsed); } },
  { label: "切换深色 / 浅色主题", sub: "外观", key: "⌘⇧T", run: () => setThemeMode(S.theme === "dark" ? "light" : "dark") },
  { label: "主题：跟随系统", sub: "外观", run: () => setThemeMode("system") },
  ...Object.entries(PERMS).map(([mode, label]) => ({ label: "权限：" + label, sub: "安全", run: () => setPerm(mode) })),
  { label: "停止当前运行", sub: "运行", key: "⌘.", run: () => cancelFlow() },
);
SLASH.splice(0, SLASH.length,
  { cmd: "/model", desc: "切换模型", run: () => openPalette("cmd", "模型：") },
  { cmd: "/permissions", desc: "切换权限模式", run: () => openPalette("cmd", "权限：") },
  { cmd: "/commit", desc: "打开 Git 提交", run: () => { gotoView("explorer"); toast("在左侧 Git 面板暂存并提交", "info"); } },
  { cmd: "/branch", desc: "分支管理", run: () => { gotoView("explorer"); branchMenu($("#sb-title")); } },
);
refreshWorkspaceFiles();

/* ---- 模型配置真实接通 ---- */
// Live 启动已清空原型 MODELS，这里只放后端当前真实模型；下拉按 MODELS 重建，杜绝残留假选项。
function ensureModelOption(model) {
  if (!model || MODELS.includes(model)) return;
  MODELS.unshift(model);
}

function syncModelSelects(model) {
  ensureModelOption(model);
  for (const sel of [$("#tb-model"), $("#ai-model")]) {
    if (!sel) continue;
    sel.innerHTML = MODELS.map(m => `<option value="${esc(m)}">${esc(m)}</option>`).join("");
    sel.value = model;
  }
}

async function switchModel(model, effort) {
  if (model !== undefined && !String(model).trim()) {
    toast("拒绝空模型名，未改动配置", "warn");
    return;
  }
  try {
    const r = await api("/api/model", {
      method: "PUT",
      body: JSON.stringify({ model, effort }),
    });
    S.model = r.resolved_model;
    syncModelSelects(r.resolved_model);
    syncStatus();
    renderAiHead();
    toast("模型已切换：" + r.resolved_model, "ok");
  } catch (e) {
    toast("模型切换失败：" + e.message, "err");
  }
}

// 标题栏 / AI 面板两个模型下拉：原型只改变量，这里改为真实切换。
for (const sel of ["#tb-model", "#ai-model"]) {
  const el = $(sel);
  el?.addEventListener("change", () => switchModel(el.value), true);
}

// 设置页只保留真实生效的模型、权限、主题、沙箱和审批令牌。
renderSettingsTab = function (t) {
  const v = t.el;
  v.innerHTML = "";
  const sc = document.createElement("div"); sc.className = "doc-scroll"; v.appendChild(sc);
  const col = document.createElement("div"); col.className = "doc-col"; sc.appendChild(col);
  col.innerHTML = `<h2>设置</h2><div class="doc-sub">配置保存在本机，模型修改后立即生效。</div>
    <h3>${ic("cpu",14)} 模型与权限</h3>
    <div class="set-grid">
      <div class="set-field"><label>默认模型</label><input id="set-model" autocomplete="off"></div>
      <div class="set-field"><label>推理强度</label><select id="set-effort"><option value="low">low</option><option value="medium">medium</option><option value="high">high</option></select></div>
      <div class="set-field"><label>权限模式</label><select id="set-perm">${Object.entries(PERMS).map(([k,l]) => `<option value="${k}">${l}</option>`).join("")}</select></div>
      <div class="set-field"><label>主题</label><select id="set-theme"><option value="dark">深色</option><option value="light">浅色</option><option value="system">跟随系统</option></select></div>
    </div>
    <h3>${ic("shield",14)} 安全</h3><div id="set-switches"></div>
    <h3>${ic("key",14)} 审批令牌</h3><div id="set-tokens"></div>`;
  col.querySelector("#set-perm").value = S.perm;
  col.querySelector("#set-theme").value = S.themeMode;
  col.querySelector("#set-perm").onchange = e => setPerm(e.target.value);
  col.querySelector("#set-theme").onchange = e => setThemeMode(e.target.value);
  col.querySelector("#set-switches").innerHTML = `<div class="switch-row"><span class="switch" id="set-sandbox" role="switch" aria-checked="false" tabindex="0"></span><span><b style="font-size:12px">macOS 沙箱</b><div class="fr-help" style="margin:0">限制 Bash、后台任务和插件工具向工作区外写入</div></span></div>`;

  const modelSel = col.querySelector("#set-model");
  const effortSel = col.querySelector("#set-effort");
  modelSel.onchange = () => switchModel(modelSel.value.trim());
  effortSel.onchange = () => switchModel(S.model, effortSel.value);

  const card = document.createElement("div");
  card.className = "set-grid";
  card.style.marginBottom = "14px";
  card.innerHTML = `
    <div class="set-field full"><label>API Key${""} <span id="key-state" class="chip"></span></label>
      <input id="set-key" type="password" placeholder="sk-…（留空保存不修改已有 Key）" autocomplete="off"></div>
    <div class="set-field"><label>Base URL（网关 / 自建必填）</label>
      <input id="set-baseurl" placeholder="https://…（留空用官方地址）" autocomplete="off"></div>
    <div class="set-field" style="display:flex;align-items:end;gap:8px">
      <button class="mini-btn primary" id="key-save" style="flex:1">保存全部设置</button>
      <button class="mini-btn" id="key-test" style="flex:1">测试连接</button>
    </div>
    <div class="set-field full"><span class="fr-help" id="key-result"></span></div>`;
  col.querySelector("h3")?.after(card);

  api("/api/model").then(m => {
    ensureModelOption(m.resolved_model);
    modelSel.value = m.resolved_model;
    effortSel.value = m.effort;
    $("#set-baseurl").value = m.base_url || "";
    const state = $("#key-state");
    state.textContent = m.key_configured ? "已配置" : "缺失";
    state.className = "chip " + (m.key_configured ? "ok" : "err");
  });

  $("#key-save").onclick = async () => {
    const btn = $("#key-save");
    btn.disabled = true;
    btn.textContent = "保存中…";
    const payload = { base_url: $("#set-baseurl").value.trim() };
    const k = $("#set-key").value.trim();
    if (k) payload.api_key = k;
    // 一并保存默认模型，避免用户填了模型却只点保存导致丢失。
    const m = modelSel.value.trim();
    if (m) payload.model = m;
    if (effortSel.value) payload.effort = effortSel.value;
    try {
      const r = await api("/api/model/key", {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      const state = $("#key-state");
      state.textContent = r.key_configured ? "已配置" : "缺失";
      state.className = "chip " + (r.key_configured ? "ok" : "err");
      liveModel.keyConfigured = !!r.key_configured;
      $("#set-key").value = "";
      if (r.resolved_model) {
        S.model = r.resolved_model;
        syncModelSelects(r.resolved_model);
        syncStatus();
        renderAiHead();
      }
      $("#key-result").textContent = "已保存模型、Base URL 和 Key，并热重建引擎";
      $("#key-result").style.color = "var(--ok)";
      if (S.aiTab === "chat") renderMsgs();
      toast("设置已保存", "ok");
    } catch (e) {
      $("#key-result").textContent = "保存失败：" + e.message;
      $("#key-result").style.color = "var(--err)";
      toast("保存失败：" + e.message, "err");
    } finally {
      btn.disabled = false;
      btn.textContent = "保存全部设置";
    }
  };

  $("#key-test").onclick = async () => {
    const btn = $("#key-test");
    btn.disabled = true;
    btn.textContent = "测试中…";
    const res = $("#key-result");
    res.textContent = "正在发最小请求…";
    res.style.color = "var(--muted)";
    try {
      const payload = {};
      const k = $("#set-key").value.trim();
      if (k) payload.api_key = k;
      const b = $("#set-baseurl").value.trim();
      if (b) payload.base_url = b;
      // 测试当前输入框里的模型，而不是已保存的旧模型。
      const m = modelSel.value.trim();
      if (m) payload.model = m;
      const r = await api("/api/model/test", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (r.ok) {
        res.textContent = `✓ 连通 · ${r.latency_ms}ms · 回复：${r.reply || "(空)"}`;
        res.style.color = "var(--ok)";
      } else {
        const h = humanModelError(r.error);
        res.textContent = `✕ ${h.head}` + (h.detail ? `（详情：${h.detail}）` : "");
        res.style.color = "var(--err)";
      }
    } catch (e) {
      res.textContent = "✕ " + e.message;
      res.style.color = "var(--err)";
    } finally {
      btn.disabled = false;
      btn.textContent = "测试连接";
    }
  };
  attachSandbox(col);
  attachTokens(col);
};

function attachSandbox(col) {
  const sw = col.querySelector("#set-sandbox");
  if (!sw || sw.dataset.live) return;
  sw.dataset.live = "1";
  // 原型默认把开关显示成开；以 /api/state 的真实后端状态为准。
  api("/api/sandbox")
    .then(r => {
      sw.classList.toggle("on", r.enabled);
      sw.setAttribute("aria-checked", String(r.enabled));
      S.sandbox = r.enabled;
      if (!r.available) {
        sw.style.opacity = ".4";
        sw.title = "当前平台不支持（仅 macOS sandbox-exec）";
      }
    })
    .catch(() => {});
  sw.onclick = async e => {
    e.stopPropagation(); // 拦掉原型的 demoToast 翻转
    const enabled = !sw.classList.contains("on");
    sw.style.pointerEvents = "none";
    try {
      const r = await api("/api/sandbox", {
        method: "POST",
        body: JSON.stringify({ enabled }),
      });
      sw.classList.toggle("on", r.enabled);
      sw.setAttribute("aria-checked", String(r.enabled));
      S.sandbox = r.enabled;
      toast("macOS 沙箱已" + (r.enabled ? "开启 · 工作区外写入将被拦截" : "关闭"), r.enabled ? "ok" : "info");
    } catch (err) {
      toast("沙箱切换失败：" + err.message, "err");
    } finally {
      sw.style.pointerEvents = "";
    }
  };
  // 原型给同一元素绑了 onkeydown → tg，键盘操作改走真实处理器。
  sw.onkeydown = e => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      sw.click();
    }
  };
};

function attachTokens(col) {
  const host = col.querySelector("#set-tokens");
  if (!host) return;
  host.innerHTML = `<div id="tok-list"><div class="fr-help">加载中…</div></div>
    <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">
      <input id="tok-tool" class="sb-input" style="flex:1;min-width:120px;margin:0" placeholder="工具名，如 Bash / Write" autocomplete="off">
      <select id="tok-ttl" class="mini-btn" aria-label="有效期"><option value="168">7 天</option><option value="24">24 小时</option><option value="1">1 小时</option><option value="0">永久</option></select>
      <select id="tok-uses" class="mini-btn" aria-label="次数限制"><option value="">不限次数</option><option value="10">10 次</option><option value="1">1 次</option></select>
      <button class="mini-btn primary" id="tok-add">创建令牌</button>
    </div>`;
  const list = host.querySelector("#tok-list");
  const heading = host.previousElementSibling?.tagName === "H3" ? host.previousElementSibling : null;
  const draw = tokens => {
    S.tokens = tokens;
    list.innerHTML = "";
    if (heading) heading.innerHTML = `${ic("key", 14)} 审批令牌 · ${tokens.length}`;
    if (!tokens.length) {
      list.innerHTML = `<div class="fr-help">暂无令牌 · 审批时选「永久」自动创建，或在下方手动创建</div>`;
      return;
    }
    for (const g of tokens) {
      const row = document.createElement("div"); row.className = "token-row";
      const exp = g.expires_at ? new Date(g.expires_at * 1000).toLocaleString() + " 过期" : "永久有效";
      const uses = g.max_uses != null ? `${g.uses}/${g.max_uses} 次` : `${g.uses} 次`;
      row.innerHTML = `${ic("key", 12)}<span class="mono">${esc(g.token.slice(0, 8))}</span><span class="t-scope" title="${esc(g.reason || "")}">${esc(g.policy)} · ${esc(g.action)}</span><span class="t-exp">${esc(exp)} · ${esc(uses)}</span>`;
      const rv = document.createElement("button"); rv.className = "mini-btn danger"; rv.textContent = "撤销";
      rv.onclick = async () => {
        rv.disabled = true;
        try {
          await api("/api/approvals/tokens/revoke", {
            method: "POST", body: JSON.stringify({ token: g.token }),
          });
          row.remove();
          toast("令牌已撤销", "ok");
          refresh();
        } catch (e) {
          toast("撤销失败：" + e.message, "err");
          rv.disabled = false;
        }
      };
      row.appendChild(rv);
      list.appendChild(row);
    }
  };
  const refresh = async () => {
    try {
      const r = await api("/api/approvals/tokens");
      draw(r.tokens || []);
    } catch (e) {
      list.innerHTML = `<div class="fr-help">令牌加载失败：${esc(e.message)}</div>`;
    }
  };
  host.querySelector("#tok-add").onclick = async () => {
    const tool = host.querySelector("#tok-tool").value.trim();
    if (!tool) { toast("请输入工具名", "warn"); return; }
    const ttlH = Number(host.querySelector("#tok-ttl").value);
    const usesRaw = host.querySelector("#tok-uses").value;
    try {
      await api("/api/approvals/tokens", {
        method: "POST",
        body: JSON.stringify({
          tool,
          ttl_hours: ttlH > 0 ? ttlH : null,
          max_uses: usesRaw ? Number(usesRaw) : null,
        }),
      });
      host.querySelector("#tok-tool").value = "";
      toast("已创建审批令牌 · " + tool, "ok");
      refresh();
    } catch (e) {
      toast("创建失败：" + e.message, "err");
    }
  };
  refresh();
};

/* ---- 侧栏：会话列表与非仓库空态 ---- */
renderSidebar = function () {
  baseRenderSidebar();
  if (S.view === "explorer" && S.git.isRepo === false) {
    for (const h of document.querySelectorAll("#sb-body .sec-title")) {
      if (!h.textContent.includes("Git ·")) continue;
      const empty = h.parentElement.querySelector(".sb-empty");
      if (empty) empty.textContent = "当前工作区不是 git 仓库 · 打开仓库目录后可用";
    }
    return;
  }
  if (S.view !== "assistant") return;
  const body = $("#sb-body");
  const search = body?.querySelector(".sb-input");
  if (!search) return;
  let list = body.querySelector(".live-session-list");
  if (!list) {
    list = document.createElement("div");
    list.className = "live-session-list";
    search.after(list);
  }
  for (const node of [...body.children]) {
    if (node !== search && node !== list) node.remove();
  }
  drawSessionList();
};

/* ---- Git · Source Control ---- */
// 只有已接通接口的操作可调用；未实现的能力明确失败，不回退模拟结果。
Backend.call = async function (name, payload = {}) {
  if (!name.startsWith("git.")) throw new Error("该功能尚未接入本地后端：" + name);
  const ep = API_ENDPOINTS[name];
  if (!ep) throw new Error("未知端点 " + name);
  const data = await api(ep.p, { method: ep.m, body: JSON.stringify(payload) });
  if (name === "git.commit") loadGitStatus().catch(() => {});
  return { demo: false, data };
};

let gitStatusSeq = 0;

async function loadGitStatus() {
  const seq = ++gitStatusSeq;
  const d = await api("/api/git/status");
  if (seq !== gitStatusSeq) return; // 只让最后一次响应落地
  S.git.isRepo = !!d.is_repo;
  S.git.branch = d.is_repo ? d.branch : "非 git 仓库";
  S.git.ahead = d.ahead || 0;
  S.git.behind = d.behind || 0;
  S.git.changes = d.changes || [];
  S.git.staged = d.staged || [];
  S.git.history = d.history || [];
  if (S.outputLogs) {
    S.outputLogs.git = S.git.history.map(g => `${g.h} ${g.msg} · ${g.t}`);
  }
  syncStatus();
  if (S.view === "explorer") renderSidebar();
}

toggleStage = async function (p) {
  const staged = !S.git.staged.includes(p);
  try {
    await api("/api/git/stage", { method: "POST", body: JSON.stringify({ path: p, staged }) });
    await loadGitStatus();
    toast(staged ? "已暂存 " + p : "已取消暂存 " + p, "ok");
  } catch (e) {
    toast((staged ? "暂存" : "取消暂存") + "失败：" + e.message, "err");
  }
};

openDiffFor = async function (path) {
  try {
    await ensureContent(path);
  } catch {
    FILE_CONTENT[path] = ""; // 已删除的文件：工作区没有内容，只留 HEAD 一侧
  }
  try {
    const d = await api("/api/git/head?path=" + encodeURIComponent(path));
    ORIG_CONTENT[path] = d.content ?? ""; // HEAD 版本作为 diff 基线
  } catch (e) {
    toast("读取基线失败：" + e.message, "err");
  }
  return openTab({
    id: "diff:" + path,
    kind: "diff",
    title: "Δ " + path.split("/").pop(),
    icon: "diff",
    path,
    review: S.review.base[path] != null,
  });
};

async function liveCreateBranch() {
  const name = prompt("新分支名（从 " + S.git.branch + " 切出）");
  if (!name || !name.trim()) return;
  try {
    await api("/api/git/branches", {
      method: "POST",
      body: JSON.stringify({ name: name.trim(), checkout: true }),
    });
    await loadGitStatus();
    toast("已切到新分支 " + name.trim(), "ok");
  } catch (e) {
    toast("新建分支失败：" + e.message, "err");
  }
}

async function liveSwitchBranch(name) {
  try {
    await api("/api/git/switch", { method: "POST", body: JSON.stringify({ name }) });
    await loadGitStatus();
    toast("已切换到 " + name, "ok");
  } catch (e) {
    toast("切换分支失败：" + e.message, "err");
  }
}

branchMenu = async function (anchor) {
  const r = anchor.getBoundingClientRect();
  const items = [];
  let branches = [];
  if (S.git.isRepo) {
    try {
      branches = (await api("/api/git/branches")).branches || [];
    } catch (e) {
      toast("读取分支列表失败：" + e.message, "err");
    }
  }
  for (const name of branches) {
    if (name !== S.git.branch) items.push({ label: "切换 · " + name, icon: "branch", fn: () => liveSwitchBranch(name) });
  }
  if (S.git.isRepo) items.push({ label: "新建分支…", icon: "plus", fn: liveCreateBranch });
  items.push({ label: "查看历史", icon: "clock", fn: () => { setPanel(true); setPanelTab("output"); S.outputChannel = "git"; renderOutputPanel(); } });
  items.push({ sep: true }, { label: "刷新 Git 状态", icon: "refresh", fn: () => loadGitStatus().catch(() => {}) });
  openMenu(r.left, r.bottom + 4, items);
};

// Git 历史直接来自本地仓库。
renderOutputPanel = function () {
  const host = $('.pbody[data-p="output"]');
  host.innerHTML = `<div class="log-toolbar"><b style="font-size:11.5px">Git 历史</b></div>`;
  const pre = document.createElement("div");
  pre.className = "log-host";
  pre.innerHTML = (S.outputLogs.git || []).map(l => `<div class="log-line info"><span>${esc(l)}</span></div>`).join("") || `<div class="empty">暂无提交历史</div>`;
  host.appendChild(pre);
};

/* ---- 启动：拉真实工作区 ---- */
// 清空原型文件缓存；所有可见状态必须由本机接口重新加载。
for (const k of Object.keys(FILE_CONTENT)) delete FILE_CONTENT[k];
S.sessions = {};
S.problems = [];
S.terminals = [];
S.tasks = [];
S.logs = [];
S.context = [];
S.checkpoints = [];
S.docker = { containers: [], images: [] };
S.connections = [];
S.mcp = [];
S.providers = [];
S.plugins = [];
S.skills = [];
S.hooks = [];
S.tokens = [];
S.outputLogs = {};
S.activeTerm = null;
S.tokensUsed = { up: 0, down: 0 };
syncActivity();
setPanel(false);
setPanelTab("tasks");
syncStatus();
syncAiTabs();
loadTree().catch(e => toast("文件树加载失败：" + e.message, "err"));
loadGitStatus().catch(e => toast("Git 状态加载失败：" + e.message, "err"));
api("/api/state")
  .then(async s => {
    S.ws = { name: s.workspace.split("/").pop() || "workspace", path: s.workspace };
    S.perm = s.permission_mode;
    syncStatus();
    renderAiHead();
    liveSessions.currentId = s.session_id;
    await loadSessionList();
    await openLoadedSession(s.session_id);
  })
  .catch(() => {});
api("/api/model")
  .then(m => {
    liveModel.keyConfigured = !!m.key_configured;
    S.model = m.resolved_model;
    S.effort = m.effort;
    syncModelSelects(m.resolved_model);
    renderAiHead();
    syncStatus();
    if (S.aiTab === "chat") renderMsgs();
  })
  .catch(() => {});
})();
