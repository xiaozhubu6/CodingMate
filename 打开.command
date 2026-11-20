#!/bin/zsh
# 双击即可启动。第一次运行会自动创建虚拟环境并安装依赖。
cd "$(dirname "$0")" || exit 1

if [ ! -x .venv/bin/codingagent ]; then
  echo "首次运行：创建虚拟环境并安装依赖…"
  python3 -m venv .venv || exit 1
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -e ".[dev]" || exit 1
fi

exec .venv/bin/codingagent --workspace "${1:-$HOME}"
