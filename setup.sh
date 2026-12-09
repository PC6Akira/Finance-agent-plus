#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
echo '可选模型解读：安装并启动 Ollama，然后运行 ollama pull qwen3:4b'
