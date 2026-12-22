#!/usr/bin/env bash
# Oracle ONE watchdog — Dalga 1. API-SEVIYESI saglik probu (surec-canli degil).
# launchd StartInterval=300 ile her 5 dakikada bir calisir. Dusen servisi launchctl ile yeniden baslatir.
# NOT: Ollama'ya dokunmaz (brew services yonetir); yalniz raporlar.
set -u
umask 077
LOG="$HOME/Library/Logs/OracleOne/watchdog.log"
mkdir -p "$(dirname "$LOG")"

# Log izinleri 0600 + boyuta gore dondurme (5 MB, 3 yedek; kopyala+bosalt).
for f in "$(dirname "$LOG")"/*.log; do
  [ -f "$f" ] || continue
  chmod 600 "$f"
  [ "$(wc -c <"$f")" -gt 5242880 ] || continue
  [ -f "$f.2" ] && mv -f "$f.2" "$f.3"
  [ -f "$f.1" ] && mv -f "$f.1" "$f.2"
  cp -p "$f" "$f.1" && : >"$f"
done
ts() { date -u +%Y-%m-%dT%H:%M:%SZ; }
UID_NUM="$(id -u)"

probe() {  # $1=url  -> 0 if healthy (HTTP 200)
  local code
  code="$(curl -s -o /dev/null -m 5 -w '%{http_code}' "$1" 2>/dev/null)"
  [ "$code" = "200" ]
}

check_service() {  # $1=label  $2=health_url
  if probe "$2"; then
    return 0
  fi
  echo "$(ts) DOWN $1 ($2) — kickstart deneniyor" >> "$LOG"
  launchctl kickstart -k "gui/$UID_NUM/$1" 2>>"$LOG"
  sleep 8
  if probe "$2"; then
    echo "$(ts) RECOVERED $1" >> "$LOG"
  else
    echo "$(ts) STILL-DOWN $1 (restart sonrasi hala erisilemiyor)" >> "$LOG"
  fi
}

check_service "com.oracle.seo"  "http://127.0.0.1:8100/health"
check_service "com.oracle.lacc" "http://127.0.0.1:8000/health"

# Ollama yalniz raporlanir (yeniden baslatilmaz).
if ! probe "http://127.0.0.1:11434/api/tags"; then
  echo "$(ts) WARN ollama erisilemiyor (brew services start ollama)" >> "$LOG"
fi
exit 0
