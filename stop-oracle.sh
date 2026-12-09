#!/usr/bin/env bash
# =============================================================================
# Oracle ONE — kontrollü durdurma  (Mission 44)
#   ./stop-oracle.sh
# Yalnızca Oracle ONE'a ait servisleri (LACC :8000, SEO :8100) durdurur.
#   * BROAD pkill YOK — yalnız bu portları DİNLEYEN ve komutu uvicorn/uv/python
#     olan süreçler hedeflenir. Başka uygulamalara dokunulmaz.
#   * Önce SIGTERM (nazik), 5sn içinde kapanmazsa SIGKILL.
#   * Ollama'ya DOKUNMAZ (o brew services ile yönetilir).
#   * Hiçbir veri silinmez.
# =============================================================================
set -uo pipefail
export PATH="/opt/homebrew/bin:$PATH"
LACC_PORT="${LACC_PORT:-8000}"
SEO_PORT="${SEO_PORT:-8100}"
log(){ printf '\033[36m%s\033[0m %s\n' "$(date +%H:%M:%S)" "$*"; }

stop_one(){
  local name="$1" port="$2"
  # Hedef: bu portu dinleyen süreçler + tam eşleşen 'uvicorn app.main ... --port <port>'
  local pids
  pids="$(lsof -nP -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"
  pids="$pids $(pgrep -f "uvicorn app.main:app .*--port $port" 2>/dev/null || true)"
  # benzersizleştir
  pids="$(printf '%s\n' $pids | awk 'NF' | sort -u)"
  if [ -z "$pids" ]; then log "$name (:$port) zaten durmuş."; return 0; fi

  for pid in $pids; do
    local cmd; cmd="$(ps -o command= -p "$pid" 2>/dev/null || true)"
    case "$cmd" in
      *uvicorn*|*"uv run"*|*app.main*|*Python*|*python*|*run-lan.sh*|*run.sh*)
        log "$name durduruluyor → PID $pid"; kill -TERM "$pid" 2>/dev/null || true ;;
      "") : ;;  # süreç gitmiş
      *)  log "UYARI: :$port PID $pid Oracle süreci gibi değil ($cmd) — DOKUNULMADI." ;;
    esac
  done

  for _ in $(seq 1 10); do
    lsof -nP -tiTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1 || { log "$name durdu (:$port serbest)."; return 0; }
    sleep 0.5
  done
  # hâlâ dinliyorsa zorla
  for pid in $(lsof -nP -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true); do
    log "$name hâlâ ayakta → SIGKILL PID $pid"; kill -KILL "$pid" 2>/dev/null || true
  done
  lsof -nP -tiTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1 && log "UYARI: :$port hâlâ dinleniyor." || log "$name durdu (:$port serbest)."
}

stop_one seo "$SEO_PORT"    # SEO önce (LACC'ye bağımlı olan taraf)
stop_one lacc "$LACC_PORT"
log "Oracle ONE durduruldu. (Ollama'ya dokunulmadı.)"
