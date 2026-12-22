#!/usr/bin/env bash
# Local AI Control Center — LAN MODE (explicit opt-in). Yalnız özel ağ + cihaz token zorunlu.
set -euo pipefail
umask 077  # loglar ve calisma dosyalari yalniz sahibine (0600)
cd "$(dirname "$0")"
if ! curl -s http://127.0.0.1:11434/api/version >/dev/null 2>&1; then
  echo "Ollama calismiyor. Baslatmak icin: brew services start ollama"; exit 1
fi
echo "⚠ LAN mode: servis özel ağda dinleyecek; yalnız eşleştirilmiş cihazlar token ile erişebilir."
exec env LAN_MODE=1 LACC_HOST=0.0.0.0 uv run uvicorn app.main:app --host 0.0.0.0 --port "${LACC_PORT:-8000}"
