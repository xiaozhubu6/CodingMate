#!/bin/zsh
# 双击即可启动。第一次运行会自动创建虚拟环境并安装依赖。
cd "$(dirname "$0")" || exit 1

# httpx2（anthropic 依赖）解析 NO_PROXY 里的 IPv6 条目（如 [::1]）会崩溃，
# 启动前剔除含冒号的条目，保留主机名 / IPv4 绕过规则。
sanitize_no_proxy() {
  local entry out=""
  for entry in ${(s:,:)1}; do
    [[ "$entry" == *:* || -z "$entry" ]] && continue
    out="${out:+$out,}$entry"
  done
  print -r -- "$out"
}
export NO_PROXY="$(sanitize_no_proxy "${NO_PROXY:-}")"
export no_proxy="$(sanitize_no_proxy "${no_proxy:-}")"

pause_exit() {
  echo ""
  read -r "?按回车键退出…"
  exit 1
}

if ! command -v python3 >/dev/null 2>&1; then
  echo "错误：未找到 python3。请先安装 Python 3.11+：https://www.python.org/downloads/"
  pause_exit
fi

if [ ! -x .venv/bin/codingagent ]; then
  echo "首次运行：创建虚拟环境并安装依赖…"
  python3 -m venv .venv || { echo "创建虚拟环境失败。"; pause_exit; }
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -e ".[dev]" || { echo "依赖安装失败。"; pause_exit; }
elif ! .venv/bin/python -c "import paramiko, pymysql, psycopg, redis, webview, uvicorn" >/dev/null 2>&1; then
  echo "检测到依赖更新，正在安装…"
  .venv/bin/python -m pip install -e ".[dev]" || { echo "依赖安装失败。"; pause_exit; }
fi

# auto：已缓存 Flet 桌面客户端则用原生窗口，否则用 pywebview 轻量窗口（免下载）。
.venv/bin/codingagent --workspace "${1:-$HOME}"
rc=$?
if [ $rc -ne 0 ]; then
  echo ""
  echo "启动失败（退出码 $rc）。"
  echo "可运行 .venv/bin/codingagent --check 查看环境诊断。"
  pause_exit
fi
exit $status