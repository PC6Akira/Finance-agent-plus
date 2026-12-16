#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -f frontend/dist/index.html ]; then
  (cd frontend && npm ci && npm run build)
fi
exec .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8501
