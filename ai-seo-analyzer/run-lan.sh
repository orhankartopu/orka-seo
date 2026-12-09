#!/usr/bin/env bash
# AI SEO Analyzer — LAN MODE (explicit opt-in). Yalnız özel ağ + cihaz token zorunlu.
# Varsayilan ./run.sh yalnız 127.0.0.1'dir; bu script LAN'a kontrollu acar.
set -euo pipefail
cd "$(dirname "$0")"
echo "⚠ LAN mode: servis özel ağda dinleyecek; yalnız eşleştirilmiş cihazlar token ile erişebilir."
exec env LAN_MODE=1 SEO_HOST=0.0.0.0 uv run uvicorn app.main:app --host 0.0.0.0 --port "${SEO_PORT:-8100}"
