#!/usr/bin/env bash
# AI SEO Analyzer servisini baslatir (yalnizca 127.0.0.1).
set -euo pipefail
umask 077  # loglar ve calisma dosyalari yalniz sahibine (0600)
cd "$(dirname "$0")"
exec uv run uvicorn app.main:app --host 127.0.0.1 --port "${SEO_PORT:-8100}"
