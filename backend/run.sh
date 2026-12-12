#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
# 预构建的 .venv 可能只装好了运行依赖而没有 pip；依赖可导入时直接启动，
# 否则才走 pip 安装，避免因 .venv/bin/pip 缺失导致启动脚本退出。
if .venv/bin/python -m pip --version >/dev/null 2>&1; then
  .venv/bin/python -m pip install -q -r requirements.txt
elif ! .venv/bin/python -c "import fastapi, uvicorn" >/dev/null 2>&1; then
  .venv/bin/python -m ensurepip --upgrade >/dev/null 2>&1 || true
  .venv/bin/python -m pip install -r requirements.txt
fi
exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
