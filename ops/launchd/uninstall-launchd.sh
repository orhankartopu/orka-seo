#!/usr/bin/env bash
# Oracle ONE — launchd kaldirma (Dalga 1 geri alma). Servisleri launchd'den cikarir.
# Sonrasinda servisleri yine ./start-oracle.sh ile elle baslatabilirsin.
set -euo pipefail
DEST="$HOME/Library/LaunchAgents"
UID_NUM="$(id -u)"
PLISTS=(com.oracle.seo com.oracle.lacc com.oracle.watchdog)

for p in "${PLISTS[@]}"; do
  launchctl bootout "gui/$UID_NUM/$p" 2>/dev/null || true
  rm -f "$DEST/$p.plist"
  echo "✓ kaldirildi: $p"
done
echo "Bitti. Servisler artik launchd tarafindan yonetilmiyor."
