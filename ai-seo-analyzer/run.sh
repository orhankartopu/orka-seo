#!/usr/bin/env bash
# AI SEO Analyzer servisini baslatir (yalnizca 127.0.0.1).
set -euo pipefail
cd "$(dirname "$0")"
exec uv run uvicorn app.main:app --host 127.0.0.1 --port "${SEO_PORT:-8100}"
