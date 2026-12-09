#!/usr/bin/env bash
# Oracle ONE — launchd kurulumu (Dalga 1). Servisleri boot/login'de otomatik baslatir,
# cokmede yeniden baslatir, 5-dk watchdog ile saglik kontrolu yapar.
# Calistir: bash ops/launchd/install-launchd.sh
# Geri al:  bash ops/launchd/uninstall-launchd.sh
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/Library/LaunchAgents"
UID_NUM="$(id -u)"
PLISTS=(com.oracle.seo com.oracle.lacc com.oracle.watchdog)

mkdir -p "$DEST" "$HOME/Library/Logs/OracleOne"
chmod +x "$SRC/watchdog.sh"

echo "⚠ Bu, servisleri launchd'ye devreder. Mevcut nohup/el ile baslatilmis servisler once durdurulmali."
echo "   Oneri: once ./stop-oracle.sh calistir, sonra bu script."
echo ""

for p in "${PLISTS[@]}"; do
  cp "$SRC/$p.plist" "$DEST/$p.plist"
  # Varsa eski kaydi kaldir (idempotent), sonra yukle.
  launchctl bootout "gui/$UID_NUM/$p" 2>/dev/null || true
  launchctl bootstrap "gui/$UID_NUM" "$DEST/$p.plist"
  launchctl enable "gui/$UID_NUM/$p" 2>/dev/null || true
  echo "✓ yuklendi: $p"
done

echo ""
echo "Durum:"
for p in "${PLISTS[@]}"; do
  state="$(launchctl print "gui/$UID_NUM/$p" 2>/dev/null | awk -F'= ' '/state =/{print $2; exit}')"
  echo "  $p: ${state:-bilinmiyor}"
done
echo ""
echo "Saglik (birkac saniye sonra):"
echo "  curl -s http://127.0.0.1:8100/health ; curl -s http://127.0.0.1:8000/health"
