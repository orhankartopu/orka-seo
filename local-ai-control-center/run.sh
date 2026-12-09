#!/usr/bin/env bash
# Local AI Control Center servisini baslatir (yalnizca 127.0.0.1).
set -euo pipefail
cd "$(dirname "$0")"

# Ollama calisiyor mu?
if ! curl -s http://127.0.0.1:11434/api/version >/dev/null 2>&1; then
  echo "Ollama calismiyor. Baslatmak icin: brew services start ollama"
  exit 1
fi

exec uv run uvicorn app.main:app --host 127.0.0.1 --port "${LACC_PORT:-8000}"
