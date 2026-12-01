/* Live 模式：把原型的 Demo 数据流换成本地 Python 后端（SSE + REST）。
   原型函数通过全局重写接管；后端未覆盖的功能仍走 Demo 并带提示。 */
(() => {
"use strict";

const TOKEN = new URLSearchParams(location.search).get("token") || "";
const LIVE = !!TOKEN;
if (!LIVE) return;
window.LS_TOKEN = TOKEN;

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

/* ---- 状态徽标 ---- */
$("#tb-demo").textContent = "Live";
const beLabel = $("#st-backend-label");
beLabel.textContent = "连接中…";
$("#firstrun").classList.remove("show");

/* ---- 事件流 ---- */
let streamEl = null;
let thinkEl = null;
let thinkBuf = "";
let rafPending = false;
const toolCards = new Map();
// tool_result 事件只带 id，名称/参数在这里按 id 关联（见 onmessage）。
const toolCalls = new Map();
const HTML_PATH_RE = /\.html?$/i;

// AI 新建/覆盖 HTML 文件后，自动在内置浏览器开真实渲染预览；已存在的标签只刷新。
function autoOpenHtmlFromTool(name, args, isError) {
  if (isError || !/write|edit/i.test(name)) return;
  const rel = String(args?.path || "").replace(/^\.\//, "");
  if (!HTML_PATH_RE.test(rel)) return;
  delete FILE_CONTENT[rel]; // 强制下次 ensureContent 重新拉取磁盘新内容
  const existed = S.tabs.some(x => x.id === "br:file:" + rel);
  const t = openBrowserTab("file:" + rel);
  gotoView("browser");
  if (existed) renderBrowserTab(t); // 新标签 openTab 已渲染过；旧标签手动刷新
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
es.onopen = () => { beLabel.textContent = "本地后端已连接"; };
es.onerror = () => { beLabel.textContent = "后端断开 · 重连中"; };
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

/* ---- 发送 / 停止（接管模拟流） ---- */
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
    { label: "Add to AI Context", icon: "layers", fn: () => { addContext({ src: "ref", icon: "at", path, sum: "用户引用 · " + FILE_LANG(path), tokens: Math.ceil((FILE_CONTENT[path] || "").length / 4), on: true, upd: clock() }); setAiTab("context"); toast("已加入 AI 上下文：" + path, "ok"); } },
    { label: "Ask AI About This File", icon: "spark", fn: () => { gotoView("assistant"); setAiTab("chat"); const inp = $("#input"); inp.value = "解释 @" + path + " 的职责与潜在风险"; inp.focus(); autoGrow(); } },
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

const _setPerm = setPerm;
setPerm = function (mode) {
  _setPerm(mode);
  api("/api/permission-mode", {
    method: "POST",
    body: JSON.stringify({ decision: mode }),
  }).catch(e => toast("权限切换失败：" + e.message, "err"));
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

// 原型 renderSidebar 保存在此；浏览器/会话两个视图的接管在下方合并实现。
const _renderSidebar = renderSidebar;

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
  body.appendChild(collapsible("终端会话", S.terminals.length, c => {
    for (const t of S.terminals) {
      const r = document.createElement("div"); r.className = "sb-row";
      r.innerHTML = `<span class="dot ${t.agent ? "agent" : "run"}"></span><span class="grow mono" style="font-size:11px">${esc(t.label)}</span>` + (t.agent ? `<span class="sub">Agent</span>` : "");
      const x = document.createElement("button"); x.className = "icon-btn"; x.style.width = "20px"; x.style.height = "20px"; x.title = "关闭终端"; x.innerHTML = ic("x", 10);
      x.onclick = e => { e.stopPropagation(); closeTerminal(t.id); };
      r.appendChild(x);
      r.onclick = () => { setPanel(true); setPanelTab("terminal"); S.activeTerm = t.id; renderTerminalPanel(); };
      c.appendChild(r);
    }
  }));
  body.appendChild(collapsible("后台任务", S.tasks.length, c => {
    if (!S.tasks.length) { c.innerHTML = `<div class="sb-empty">暂无后台任务</div>`; return; }
    for (const t of S.tasks) {
      const r = document.createElement("div"); r.className = "sb-row";
      r.innerHTML = `<span class="dot ${t.state === "running" ? "run" : t.state === "failed" ? "err" : "ok"}"></span><span class="grow mono" style="font-size:10.5px">${esc(t.cmd)}</span><span class="sub">${TASK_STATE_LABEL[t.state] || t.state}</span>`;
      r.onclick = () => { setPanel(true); setPanelTab("tasks"); };
      c.appendChild(r);
    }
  }));
  body.appendChild(collapsible("Worker", rt.workers.length, c => {
    if (!rt.workers.length) { c.innerHTML = `<div class="sb-empty">暂无 Worker</div>`; return; }
    for (const w of rt.workers) {
      const r = document.createElement("div"); r.className = "sb-row";
      const dot = w.state === "failed" ? "err" : w.state === "prompt_running" || w.state === "ready" ? "run" : "idle";
      r.innerHTML = `<span class="dot ${dot}"></span><span class="grow mono" style="font-size:10.5px">${esc(w.worker_id)}</span><span class="sub">${esc(w.state)}</span>`;
      r.onclick = () => openWorkerDrawer(w);
      c.appendChild(r);
    }
  }));
  body.appendChild(collapsible("定时任务", rt.cron.length, c => {
    if (!rt.cron.length) { c.innerHTML = `<div class="sb-empty">暂无定时任务</div>`; return; }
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
  body.appendChild(collapsible("Team", rt.teams.length, c => {
    if (!rt.teams.length) { c.innerHTML = `<div class="sb-empty">暂无 Team</div>`; return; }
    for (const team of rt.teams) {
      const r = document.createElement("div"); r.className = "sb-row";
      r.innerHTML = `<span class="dot idle"></span><span class="grow" style="font-size:11px">${esc(team.name)}</span><span class="sub">${team.task_count} 任务</span>`;
      r.title = team.task_ids.join(" · ");
      c.appendChild(r);
    }
  }));
  body.appendChild(collapsible("Docker 容器", S.docker.containers.length, c => {
    for (const d of S.docker.containers) {
      const r = document.createElement("div"); r.className = "sb-row";
      r.innerHTML = `<span class="dot ${d.state === "running" ? "ok" : "idle"}"></span><span class="grow mono" style="font-size:11px">${esc(d.name)}</span><span class="sub">${d.state}</span>`;
      r.onclick = () => openDockerTab();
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
// 原型内置 MODELS 列表会过时；把后端真实模型注入，所有下拉渲染自然带上。
function ensureModelOption(model) {
  if (!model || MODELS.includes(model)) return;
  MODELS.unshift(model);
}

function syncModelSelects(model) {
  ensureModelOption(model);
  for (const sel of [$("#tb-model"), $("#ai-model")]) {
    if (!sel) continue;
    if (![...sel.options].some(o => o.value === model)) {
      sel.add(new Option(model, model));
    }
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

// 设置 Tab：原渲染跑完后接管模型区，并注入 Key 配置卡。
const _renderSettingsTab = renderSettingsTab;
renderSettingsTab = function (t) {
  _renderSettingsTab(t);
  const col = t.el.querySelector(".doc-col");
  if (!col || col.dataset.liveModel) return;
  col.dataset.liveModel = "1";

  // Live 模式下「后端 API 地址」无意义，隐藏整块。
  col.querySelector("#set-backend")?.closest(".set-field")?.remove();
  col.querySelector("#set-backend-save")?.remove();

  // 模型字段：写死的下拉换成可自由输入（datalist 仅给建议），支持网关自定义模型名。
  const oldSel = col.querySelector("#set-model");
  if (oldSel && oldSel.tagName === "SELECT") {
    const input = document.createElement("input");
    input.id = "set-model";
    input.setAttribute("list", "model-suggestions");
    input.placeholder = "输入模型名，如 ark-code-latest";
    input.autocomplete = "off";
    const dl = document.createElement("datalist");
    dl.id = "model-suggestions";
    dl.innerHTML = MODELS.map(m => `<option value="${m}">`).join("");
    oldSel.replaceWith(input);
    input.after(dl);
  }
  const modelSel = col.querySelector("#set-model");
  const effortSel = col.querySelector("#set-effort");
  modelSel.onchange = () => switchModel(modelSel.value.trim());
  effortSel.onchange = () =>
    switchModel(S.model, effortSel.value);

  const card = document.createElement("div");
  card.className = "set-grid";
  card.style.marginBottom = "14px";
  card.innerHTML = `
    <div class="set-field full"><label>API Key${""} <span id="key-state" class="chip"></span></label>
      <input id="set-key" type="password" placeholder="sk-…（留空保存不修改已有 Key）" autocomplete="off"></div>
    <div class="set-field"><label>Base URL（网关 / 自建必填）</label>
      <input id="set-baseurl" placeholder="https://…（留空用官方地址）" autocomplete="off"></div>
    <div class="set-field" style="display:flex;align-items:end;gap:8px">
      <button class="mini-btn primary" id="key-save" style="flex:1">保存 Key</button>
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
    const payload = {};
    const k = $("#set-key").value.trim();
    if (k) payload.api_key = k;
    payload.base_url = $("#set-baseurl").value.trim();
    try {
      const r = await api("/api/model/key", {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      const state = $("#key-state");
      state.textContent = r.key_configured ? "已配置" : "缺失";
      state.className = "chip " + (r.key_configured ? "ok" : "err");
      $("#set-key").value = "";
      $("#key-result").textContent = "已保存并热重建引擎";
      $("#key-result").style.color = "var(--ok)";
    } catch (e) {
      toast("Key 保存失败：" + e.message, "err");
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
      const r = await api("/api/model/test", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (r.ok) {
        res.textContent = `✓ 连通 · ${r.latency_ms}ms · 回复：${r.reply || "(空)"}`;
        res.style.color = "var(--ok)";
      } else {
        res.textContent = "✕ " + r.error;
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
};

/* ---- 设置页：macOS 沙箱开关接真实后端（其余开关仍是原型演示态） ---- */
const _renderSettingsTabLive = renderSettingsTab;
renderSettingsTab = function (t) {
  _renderSettingsTabLive(t);
  const sw = t.el.querySelector("#set-sandbox");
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

/* ---- 设置页：审批令牌列表 / 撤销 / 新建接真实令牌库 ---- */
const _renderSettingsTabTokens = renderSettingsTab;
renderSettingsTab = function (t) {
  _renderSettingsTabTokens(t);
  const host = t.el.querySelector("#set-tokens");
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

/* ---- 集成页：模型分类只展示唯一的 OpenAI 兼容连接 ---- */
const _renderIntegrationsTab = renderIntegrationsTab;
renderIntegrationsTab = function (t) {
  if (S.intCat !== "models") return _renderIntegrationsTab(t);
  _renderIntegrationsTab(t);
  const body = t.el.querySelector(".int-body");
  if (!body || body.dataset.liveModel) return;
  body.dataset.liveModel = "1";
  const grid = body.querySelector(".int-grid");
  if (grid) grid.remove();
  api("/api/model").then(m => {
    const card = document.createElement("div");
    card.className = "conn-card";
    card.style.gridColumn = "1 / -1";
    card.innerHTML = `
      <div class="r1"><span class="c-ic">${ic("cpu", 15)}</span>
        <span style="min-width:0">
          <div class="c-name">OpenAI 兼容网关 <span class="chip ok">唯一连接</span></div>
          <div class="c-type">${esc(m.resolved_model || "")} · ${esc(m.base_url || "默认网关")}</div>
        </span></div>
      <div class="r2"><span class="chip ${m.key_configured ? "ok" : "err"}">
        API Key · ${m.key_configured ? "已配置" : "缺失"}</span></div>
      <div class="r3"><span class="grow"></span>
        <button class="mini-btn" id="int-test">测试连接</button></div>`;
    body.appendChild(card);
    $("#int-test").onclick = async () => {
      const btn = $("#int-test");
      btn.disabled = true;
      btn.textContent = "测试中…";
      try {
        const r = await api("/api/model/test", { method: "POST", body: "{}" });
        toast(r.ok ? `连通 · ${r.latency_ms}ms` : "失败：" + r.error, r.ok ? "ok" : "err");
      } finally {
        btn.disabled = false;
        btn.textContent = "测试连接";
      }
    };
  });
};

/* ---- 内置浏览器：本地 iframe 实时预览 + 外部站点原生窗口（回退：后端抓取正文） ---- */
// 本地服务走真实 iframe；桌面外壳下外部站点开 pywebview 原生子窗口（真渲染/可登录）；
// 纯浏览器模式或开窗失败时回退 /api/browser/fetch 提取正文。
const BROWSER_LOCAL = /^https?:\/\/(localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])([:/]|$)/i;

// 桌面外壳（pywebview）内：外部站点走真实原生子窗口；纯浏览器模式回退到正文抓取。
const nativeSupport = api("/api/browser/native").then(d => !!d.supported).catch(() => false);

// 收藏种子是 Demo 数据；Live 启动清空，收藏只保留本次会话用户自己加的。
S.bookmarks.length = 0;

const browserStyle = document.createElement("style");
browserStyle.textContent = `
.bm-doc{flex:1;overflow:auto;padding:24px 30px;background:var(--bg)}
.bm-doc h2{font-size:16px;margin:0 0 4px}
.bm-doc .u{color:var(--muted);font-size:11px;word-break:break-all;margin-bottom:16px}
.bm-doc-text{white-space:pre-wrap;font-size:12.5px;line-height:1.75;color:var(--text)}
.bm-status{flex:1;display:flex;flex-direction:column;gap:12px;align-items:center;justify-content:center;color:var(--muted);font-size:12.5px}
`;
document.head.appendChild(browserStyle);

function browserExtractPanel(t) {
  const text = t.pageText || "";
  if (!text) return null;
  const ex = document.createElement("div");
  ex.className = "bm-extract";
  ex.innerHTML = `<b style="display:flex;align-items:center;gap:6px">${ic("read", 12)} 页面内容提取</b>
    <div class="sum">${esc(text.slice(0, 140))}…</div>`;
  const mkBtn = (primary, icon, label) => {
    const b = document.createElement("button");
    b.className = "mini-btn" + (primary ? " primary" : "");
    b.innerHTML = ic(icon, 11) + " " + label;
    return b;
  };
  const item = () => ({
    src: "browser", icon: "globe", path: t.url, sum: text.slice(0, 80),
    tokens: Math.ceil(text.length / 4), on: true, upd: clock(),
  });
  const b1 = mkBtn(false, "layers", "加入 AI 上下文");
  b1.onclick = () => { addContext(item(), true); setAiTab("context"); toast("页面已加入上下文", "ok"); };
  const b2 = mkBtn(true, "spark", "发送给 AI");
  b2.onclick = () => {
    addContext(item(), true);
    gotoView("assistant"); setAiTab("chat");
    const i = $("#input");
    i.value = "总结这个页面并指出异常：@" + t.url;
    i.focus(); autoGrow();
  };
  ex.appendChild(b1); ex.appendChild(b2);
  return ex;
}

function liveBrowserHome(v, t) {
  const home = document.createElement("div");
  home.className = "bm-home";
  home.innerHTML = `<h2>CodeMate 内置浏览器</h2>
    <div class="sub">多标签 · 收藏 · 本地服务实时预览 · 外部页面真实原生窗口（可登录交互）· 发送给 AI。</div>
    <div class="bm-grid"></div>`;
  const grid = home.querySelector(".bm-grid");
  for (const b of [...S.bookmarks, { title: "新标签页", url: "about:home" }]) {
    const c = document.createElement("button");
    c.className = "bm-card";
    c.innerHTML = `<span style="color:var(--accent);display:flex">${ic("globe", 15)}</span>
      <span class="t">${esc(b.title)}</span><span class="u">${esc(b.url)}</span>`;
    c.onclick = () => {
      t.url = b.url; t.history.push(b.url); t.hi++;
      t.title = browserTitle(b.url);
      renderBrowserTab(t); syncTabs();
    };
    grid.appendChild(c);
  }
  v.appendChild(home);
}

async function liveBrowserFile(v, t, seq) {
  const rel = t.url.slice(5);
  const frame = document.createElement("iframe");
  frame.className = "bm-frame";
  frame.title = "内置浏览器页面";
  v.appendChild(frame);
  let content;
  try {
    content = await ensureContent(rel);
  } catch (e) {
    if (seq !== t._liveSeq) return;
    if (v.isConnected) v.querySelector(".bm-frame")?.remove();
    const s = document.createElement("div");
    s.className = "bm-status";
    s.textContent = "文件加载失败：" + e.message;
    v.appendChild(s);
    return;
  }
  if (seq !== t._liveSeq || !v.isConnected) return; // 已被刷新/导航取代
  if (HTML_PATH_RE.test(rel)) {
    // 真实 HTML：原样渲染（与预览标签同一套沙箱与相对资源基址），不再当文本转义。
    frame.setAttribute("sandbox", "allow-scripts allow-forms allow-modals allow-popups");
    frame._bmRel = rel;
    frame.srcdoc = injectBase(content, baseTag(rel));
    t.pageText = content.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim().slice(0, 400);
  } else {
    frame.setAttribute("sandbox", "allow-scripts");
    const body = md(content);
    frame.srcdoc = `<!doctype html><html><head><style>body{font-family:system-ui;padding:22px 26px;max-width:760px;margin:0 auto;color:#1a1a1a;line-height:1.7;font-size:14px}pre{background:#f4f4f4;padding:10px;border-radius:8px;overflow:auto}code{font-family:ui-monospace,monospace;font-size:12px}h1{font-size:22px}}</style></head><body>${body}</body></html>`;
    t.pageText = content.slice(0, 400);
  }
  const panel = browserExtractPanel(t);
  if (panel) v.appendChild(panel);
}

async function liveBrowserHttp(v, t, seq) {
  // 桌面外壳：外部站点用真实原生窗口；开窗失败或纯浏览器模式回退到正文抓取。
  if (!BROWSER_LOCAL.test(t.url) && await nativeSupport) {
    return liveBrowserNative(v, t, seq);
  }
  return liveBrowserFetch(v, t, seq);
}

// 真实原生子窗口（WKWebView/WebView2）：可登录、可交互、Cookie 跨启动保留。
async function liveBrowserNative(v, t, seq) {
  const status = document.createElement("div");
  status.className = "bm-status";
  status.id = "bm-status";
  status.innerHTML = `<div style="font-size:13px">正在打开原生浏览器窗口…</div>`;
  v.appendChild(status);

  try {
    await api("/api/browser/open", {
      method: "POST",
      body: JSON.stringify({ url: t.url }),
    });
  } catch (e) {
    if (seq !== t._liveSeq || !v.isConnected) return;
    status.remove();
    return liveBrowserFetch(v, t, seq);
  }
  if (seq !== t._liveSeq || !v.isConnected) return;

  const reopen = document.createElement("button");
  reopen.className = "mini-btn primary";
  reopen.textContent = "重新打开 / 置前窗口";
  reopen.onclick = () => api("/api/browser/open", {
    method: "POST", body: JSON.stringify({ url: t.url }),
  }).then(() => toast("原生窗口已置前", "ok")).catch(err => toast(err.message, "err"));
  const sysOpen = document.createElement("button");
  sysOpen.className = "mini-btn";
  sysOpen.textContent = "在系统浏览器打开";
  sysOpen.onclick = () => { window.open(t.url, "_blank"); };
  status.innerHTML = `<div style="font-size:13px;font-weight:600;color:var(--text)">真实页面已在独立原生窗口打开</div>
    <div style="font-size:11px;word-break:break-all;max-width:480px">${esc(t.url)}</div>
    <div style="font-size:11px;max-width:420px">独立窗口由系统 WebView 渲染，支持登录、交互与下载，登录态会保留。关闭窗口后可在此重新打开。</div>`;
  status.append(reopen, sysOpen);

  // 后台仍抓一份正文，保住「加入 AI 上下文 / 发送给 AI」；失败静默，真实窗口才是主界面。
  try {
    const fetched = await api("/api/browser/fetch", {
      method: "POST",
      body: JSON.stringify({ url: t.url }),
    });
    if (seq !== t._liveSeq || !v.isConnected) return;
    if (fetched.title) { t.title = fetched.title; syncTabs(); }
    t.pageText = fetched.text || "";
    const panel = browserExtractPanel(t);
    if (panel) v.appendChild(panel);
  } catch { /* 正文提取是附加能力，开窗已成功 */ }
}

async function liveBrowserFetch(v, t, seq) {
  const local = BROWSER_LOCAL.test(t.url);
  if (local) {
    // 本地开发服务器：直接嵌真实页面（跨端口天然跨源，触达不到主应用）。
    const frame = document.createElement("iframe");
    frame.className = "bm-frame";
    frame.setAttribute("sandbox", "allow-scripts allow-forms allow-popups allow-same-origin");
    frame.title = "内置浏览器页面";
    frame.src = t.url;
    v.appendChild(frame);
  } else {
    const status = document.createElement("div");
    status.className = "bm-status";
    status.id = "bm-status";
    status.textContent = "正在通过本地后端抓取页面…";
    v.appendChild(status);
  }

  // 无论 iframe 与否都抓一份正文：跨源 iframe 自身的 DOM 读不到。
  let data;
  try {
    data = await api("/api/browser/fetch", {
      method: "POST",
      body: JSON.stringify({ url: t.url }),
    });
  } catch (e) {
    if (seq !== t._liveSeq) return;
    let s = v.querySelector("#bm-status");
    if (!s) { // 本地 iframe 分支没有预置状态节点，抓正文失败时补一个
      s = document.createElement("div");
      s.className = "bm-status";
      s.id = "bm-status";
      v.appendChild(s);
    }
    s.innerHTML = "";
    const detail = e.message.replace(/^抓取失败：/, ""); // 后端 detail 自带前缀，本地提示只留异常名
    const msg = document.createElement("div");
    msg.textContent = local
      ? "正文抓取失败：" + detail + "（本地页面本身仍在上方 iframe 中）"
      : e.message; // 后端 detail 已带「抓取失败：」前缀
    const retry = document.createElement("button");
    retry.className = "mini-btn primary";
    retry.textContent = "重试";
    retry.onclick = () => renderBrowserTab(t);
    s.append(msg, retry);
    return;
  }
  if (seq !== t._liveSeq) return; // 新一次渲染已开始，丢弃过期响应

  if (data.title) {
    t.title = data.title;
    syncTabs();
  }
  t.pageText = data.text || "";

  if (!local) {
    const status = v.querySelector("#bm-status");
    status?.remove();
    const doc = document.createElement("div");
    doc.className = "bm-doc";
    if (data.text) {
      doc.innerHTML = `<h2></h2><div class="u"></div><div class="bm-doc-text"></div>`;
      doc.querySelector("h2").textContent = data.title || browserTitle(t.url);
      doc.querySelector(".u").textContent = data.final_url || t.url;
      doc.querySelector(".bm-doc-text").textContent = data.text; // 抓取内容只作数据
    } else {
      doc.innerHTML = `<h2></h2><div class="u"></div>`;
      doc.querySelector("h2").textContent = data.title || browserTitle(t.url);
      doc.querySelector(".u").textContent = data.final_url || t.url;
      const note = document.createElement("div");
      note.className = "fr-help";
      note.textContent = `非 HTML 资源（${data.content_type || "未知类型"}），无可提取正文，可在系统浏览器中打开。`;
      doc.appendChild(note);
    }
    v.appendChild(doc);
  }
  const panel = browserExtractPanel(t);
  if (panel) v.appendChild(panel);
}

// 工具栏与原型同构（同名 class 复用样式），只替换内容区的假实现。
renderBrowserTab = function (t) {
  const v = t.el;
  v.innerHTML = "";
  const bar = document.createElement("div");
  bar.className = "bm-bar";
  const mk = (icon, label, fn, dis) => {
    const b = document.createElement("button");
    b.className = "icon-btn";
    b.title = label;
    b.setAttribute("aria-label", label);
    b.innerHTML = ic(icon, 13);
    b.onclick = fn;
    if (dis) b.style.opacity = ".35";
    bar.appendChild(b);
    return b;
  };
  mk("chevR", "后退", () => { if (t.hi > 0) { t.hi--; t.url = t.history[t.hi]; renderBrowserTab(t); } }, t.hi <= 0).style.transform = "rotate(180deg)";
  mk("chevR", "前进", () => { if (t.hi < t.history.length - 1) { t.hi++; t.url = t.history[t.hi]; renderBrowserTab(t); } }, t.hi >= t.history.length - 1);
  mk("refresh", "刷新", () => { renderBrowserTab(t); });
  const addr = document.createElement("div");
  addr.className = "bm-addr";
  addr.innerHTML = `<span class="lock">${ic(t.url.startsWith("https") ? "lock" : "globe", 11)}</span><input value="${esc(t.url)}" aria-label="地址栏" spellcheck="false">`;
  addr.querySelector("input").addEventListener("keydown", e => {
    if (e.key !== "Enter") return;
    let u = e.currentTarget.value.trim();
    if (u && !/^(https?:|file:|about:)/.test(u)) {
      // 裸地址的本地服务器几乎都是 http；公网默认 https。
      u = (BROWSER_LOCAL.test("http://" + u) ? "http://" : "https://") + u;
    }
    t.history = t.history.slice(0, t.hi + 1);
    t.history.push(u); t.hi++; t.url = u;
    t.title = browserTitle(u);
    renderBrowserTab(t); syncTabs();
  });
  bar.appendChild(addr);
  mk("star", "收藏当前页", bookmarkCurrent);
  mk("external", "在系统浏览器打开", () => {
    if (t.url.startsWith("http")) { window.open(t.url, "_blank"); toast("已请求系统浏览器打开", "ok"); }
    else toast("本地页面无需外部打开", "info");
  });
  v.appendChild(bar);

  // 单调序号：刷新/导航会触发新渲染，过期的异步响应不得再写入这个标签。
  const seq = (t._liveSeq || 0) + 1;
  t._liveSeq = seq;
  t.pageText = "";
  if (t.url === "about:home") return liveBrowserHome(v, t);
  if (t.url.startsWith("file:")) return liveBrowserFile(v, t, seq);
  return liveBrowserHttp(v, t, seq);
};

// 侧栏「本地预览」是硬编码的 fastapi-shop 假数据，Live 下整段移除；
// 打开的页面/收藏两节由真实 S.tabs / S.bookmarks 驱动，保留。
const _renderSidebarBrowser = _renderSidebar;
renderSidebar = function () {
  _renderSidebarBrowser();
  if (S.view === "browser") {
    for (const h of document.querySelectorAll("#sb-body .sec-title")) {
      if (h.textContent.includes("本地预览")) h.parentElement.remove();
    }
    return;
  }
  if (S.view === "explorer" && S.git.isRepo === false) {
    // 原型此处固定写「工作区干净」，非仓库工作区会误导。
    for (const h of document.querySelectorAll("#sb-body .sec-title")) {
      if (!h.textContent.includes("Git ·")) continue;
      const empty = h.parentElement.querySelector(".sb-empty");
      if (empty) empty.textContent = "当前工作区不是 git 仓库 · 打开仓库目录后可用";
    }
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
    if (node !== search && node !== list) node.remove(); // 去掉原型 mock 列表与「历史任务」
  }
  drawSessionList();
};

/* ---- Git · Source Control ---- */
// 原型把分支/改动/历史写死在 S.git 里，提交走 demoResult 假 hash。
// Live 下 git.* 换成带 token 的真实请求；其余 Backend 调用仍按原样回退 Demo，
// 因为 redis/docker/mcp 这些面板后端还没有对应端点。
const _backendCall = Backend.call.bind(Backend);

Backend.call = async function (name, payload = {}) {
  if (!name.startsWith("git.")) return _backendCall(name, payload);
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

// 输出面板固定挂「Demo」徽标；git 频道现在是真实 git log。
const _renderOutputPanel = renderOutputPanel;
renderOutputPanel = function () {
  _renderOutputPanel();
  if (S.outputChannel !== "git" || !S.git.isRepo) return;
  const tag = document.querySelector('.pbody[data-p="output"] .demo-tag');
  if (tag) { tag.textContent = "本地仓库"; tag.style.color = "var(--ok)"; }
};

/* ---- 启动：拉真实工作区 ---- */
// 原型给 FILE_CONTENT 灌了 fastapi-shop 种子；不清掉的话，同名真实文件
// （README.md、app/main.py…）会永远命中种子，/api/files/content 拉不到。
for (const k of Object.keys(FILE_CONTENT)) delete FILE_CONTENT[k];
// 上下文与用量同理：种子是 fastapi-shop 演示数据，Live 从零开始计。
S.context.length = 0;
S.tokensUsed = { up: 0, down: 0 };
S.tokens = [];
syncStatus();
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
    S.model = m.resolved_model;
    S.effort = m.effort;
    syncModelSelects(m.resolved_model);
    renderAiHead();
    syncStatus();
  })
  .catch(() => {});
})();
