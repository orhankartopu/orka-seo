#!/usr/bin/env bash
# Oracle ONE — gunluk bildirim dijesti (Dalga 2). launchd com.oracle.digest.plist bunu gunde bir calistirir.
# Bildirim secret'lari ~/.oracle/notify.env dosyasindan okunur (repoya girmez):
#   ORACLE_NTFY_TOPIC=oracle-orhan-7f3a
#   # veya:
#   ORACLE_TELEGRAM_TOKEN=...
#   ORACLE_TELEGRAM_CHAT=...
set -euo pipefail
ENV_FILE="$HOME/.oracle/notify.env"
[ -f "$ENV_FILE" ] && set -a && . "$ENV_FILE" && set +a
cd "$HOME/ai/ai-seo-analyzer"
exec .venv/bin/python -m app.notify_digest
