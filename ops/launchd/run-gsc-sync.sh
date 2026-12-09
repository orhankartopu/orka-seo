#!/usr/bin/env bash
# Oracle ONE — gunluk GSC veri cekme (Dalga 2). launchd com.oracle.gsc.plist bunu gunde bir calistirir.
# Once kullanici kurulumu sart: ~/.oracle/gsc_client_secret.json + `python -m app.gsc_auth` (bir kez).
# Opsiyonel property override: ~/.oracle/gsc.env icinde ORACLE_GSC_PROPERTY=sc-domain:orhankartopu.com
set -euo pipefail
ENV_FILE="$HOME/.oracle/gsc.env"
[ -f "$ENV_FILE" ] && set -a && . "$ENV_FILE" && set +a
cd "$HOME/ai/ai-seo-analyzer"
exec /opt/homebrew/bin/uv run python -m app.gsc_sync 7
