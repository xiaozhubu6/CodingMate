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
const toolCards = new Map();

function closeStream() { streamEl = null; }

function appendText(text) {
  if (!streamEl) {
    streamEl = document.createElement("div");
    streamEl.className = "md";
    streamEl._buf = "";
    addMsgEl("agent", streamEl);
  }
  streamEl._buf += text;
  streamEl.innerHTML = md(streamEl._buf);
  scrollMsgs();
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
      break; // 思考流暂不入聊天流，仅由 Activity/日志承接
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
      break;
    }
    case "tool_result": {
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
async function liveSend() {
  const inp = $("#input");
  const text = inp.value.trim();
  if (!text) return;
  closeAt(); closeSlash();
  userMsg(text);
  inp.value = "";
  autoGrow();
  setAgentState("running");
  try {
    await api("/api/send", { method: "POST", body: JSON.stringify({ text }) });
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

const _newSession = newSession;
newSession = function () {
  api("/api/sessions", { method: "POST" }).catch(() => {});
  _newSession();
};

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

/* ---- 启动：拉真实工作区 ---- */
loadTree().catch(e => toast("文件树加载失败：" + e.message, "err"));
api("/api/state")
  .then(s => {
    S.ws = { name: s.workspace.split("/").pop() || "workspace", path: s.workspace };
    S.perm = s.permission_mode;
    syncStatus();
    renderAiHead();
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
