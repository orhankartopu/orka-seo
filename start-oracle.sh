#!/usr/bin/env bash
# =============================================================================
# Oracle ONE — tek komutluk güvenli başlatma  (Mission 44)
#   ./start-oracle.sh
# Davranış:
#   * Ollama'yı kontrol eder (gerekirse brew services ile başlatır; MODEL İNDİRMEZ).
#   * Gerekli yerel modellerin (qwen2.5:3b, bge-m3) varlığını doğrular.
#   * LACC (:8000) ve SEO (:8100) servislerini DOĞRU SIRAYLA başlatır.
#   * Zaten sağlıklı çalışan servisi TEKRAR BAŞLATMAZ (idempotent — duplicate yok).
#   * Her servis için health-check bekler; başarısızsa AÇIK hata verir ve durur.
# Ortam değişkenleri (opsiyonel):
#   ORACLE_MODE=local|lan|tls  (vars: local = yalniz 127.0.0.1; lan = sifresiz LAN, acik tercih;
#                               tls = 127.0.0.1 + onunde Caddy, bkz. docs/TLS.md)
#   ORACLE_SCHEDULER_LOOP=0|1    (vars: 0 — otomatik scheduler döngüsü KAPALI; kontrollü)
#   ORACLE_SCHEDULER_INTERVAL=sn (vars: 900)
#   LACC_PORT / SEO_PORT
# NOT: Bu script hiçbir veriyi silmez/sıfırlamaz, model indirmez, push/commit yapmaz.
# =============================================================================
set -uo pipefail
umask 077  # loglar, pid dosyalari ve servislerin urettigi dosyalar 0600
ROOT="$(cd "$(dirname "$0")" && pwd)"
export PATH="/opt/homebrew/bin:$PATH"
LOGDIR="$HOME/Library/Logs/OracleOne"; mkdir -p "$LOGDIR"; chmod 700 "$LOGDIR"
# Boyuta gore dondurme (5 MB, 3 yedek). Acik yazan surec bozulmasin diye kopyala+bosalt.
for f in "$LOGDIR"/*.log; do
  [ -f "$f" ] || continue
  chmod 600 "$f"
  [ "$(wc -c <"$f")" -gt 5242880 ] || continue
  [ -f "$f.2" ] && mv -f "$f.2" "$f.3"
  [ -f "$f.1" ] && mv -f "$f.1" "$f.2"
  cp -p "$f" "$f.1" && : >"$f"
done

OLLAMA_URL="http://127.0.0.1:11434"
LACC_PORT="${LACC_PORT:-8000}"
SEO_PORT="${SEO_PORT:-8100}"
MODE="${ORACLE_MODE:-local}"
case "$MODE" in local|lan|tls) ;; *) printf 'ORACLE_MODE local, lan ya da tls olmali\n' >&2; exit 1 ;; esac
SCHED="${ORACLE_SCHEDULER_LOOP:-0}"

log(){ printf '\033[36m%s\033[0m %s\n' "$(date +%H:%M:%S)" "$*"; }
fail(){ printf '\033[31mHATA:\033[0m %s\n' "$*" >&2; exit 1; }

# --- 1) Ollama ---------------------------------------------------------------
if ! curl -s -m 5 "$OLLAMA_URL/api/version" >/dev/null 2>&1; then
  log "Ollama yanıt vermiyor; brew services ile başlatılıyor…"
  brew services start ollama >/dev/null 2>&1 || true
  for _ in $(seq 1 20); do curl -s -m 3 "$OLLAMA_URL/api/version" >/dev/null 2>&1 && break; sleep 1; done
  curl -s -m 5 "$OLLAMA_URL/api/version" >/dev/null 2>&1 || fail "Ollama başlatılamadı. Elle deneyin: brew services start ollama"
fi
log "Ollama OK — $(curl -s -m 5 "$OLLAMA_URL/api/version" 2>/dev/null)"

# --- gerekli modeller (İNDİRME YOK, yalnız doğrulama) ------------------------
_models="$(ollama list 2>/dev/null || true)"
for m in "qwen3:4b-instruct-2507-q4_K_M" "bge-m3"; do
  printf '%s\n' "$_models" | grep -q "$m" || fail "Gerekli yerel model yok: $m (bu script model indirmez)."
done
log "Gerekli modeller mevcut: qwen3:4b-instruct-2507-q4_K_M, bge-m3"

# --- servis başlatıcı --------------------------------------------------------
start_service(){
  local name="$1" dir="$2" port="$3" extra_env="$4"
  if [ "$MODE" != "lan" ] && lsof -nP -iTCP:"$port" -sTCP:LISTEN 2>/dev/null | grep -qE "(\*|0\.0\.0\.0):$port "; then
    fail "$name :$port su an tum aga acik calisiyor. Once ./stop-oracle.sh, sonra tekrar baslatin."
  fi
  if curl -s -m 4 "http://127.0.0.1:$port/health" >/dev/null 2>&1; then
    log "$name zaten sağlıklı (:$port) — tekrar başlatılmıyor."; return 0
  fi
  local busy; busy="$(lsof -nP -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null | head -1 || true)"
  [ -n "$busy" ] && fail "$name portu :$port PID $busy tarafından tutuluyor ama health vermiyor. Elle inceleyin (stop-oracle.sh?)."
  local script="run.sh"; [ "$MODE" = "lan" ] && script="run-lan.sh"
  local lanflag=0; [ "$MODE" = "tls" ] && lanflag=1
  extra_env="LAN_MODE=$lanflag $extra_env"
  [ -f "$ROOT/$dir/$script" ] || fail "$name başlatma scripti yok: $dir/$script"
  log "$name başlatılıyor ($script, :$port, mod=$MODE)…"
  ( cd "$ROOT/$dir" && env $extra_env nohup bash "$script" >>"$LOGDIR/$name.log" 2>&1 & echo $! >"$LOGDIR/$name.pid" )
  for _ in $(seq 1 60); do
    curl -s -m 4 "http://127.0.0.1:$port/health" >/dev/null 2>&1 && { log "$name health OK (:$port)"; return 0; }
    sleep 1
  done
  fail "$name :$port 60s içinde health vermedi. Log: $LOGDIR/$name.log"
}

# --- 2) LACC önce (SEO, bridge üzerinden LACC'ye bağlı) ----------------------
start_service lacc local-ai-control-center "$LACC_PORT" "LACC_PORT=$LACC_PORT"

# --- 3) SEO ------------------------------------------------------------------
SEO_ENV="SEO_PORT=$SEO_PORT"
if [ "$SCHED" = "1" ]; then
  SEO_ENV="$SEO_ENV ORACLE_SCHEDULER_LOOP=1 ORACLE_SCHEDULER_INTERVAL=${ORACLE_SCHEDULER_INTERVAL:-900}"
  log "Scheduler döngüsü AÇIK (interval=${ORACLE_SCHEDULER_INTERVAL:-900}s)."
else
  log "Scheduler döngüsü KAPALI (kontrollü). Açmak için: ORACLE_SCHEDULER_LOOP=1 ./start-oracle.sh"
fi
start_service seo ai-seo-analyzer "$SEO_PORT" "$SEO_ENV"

LANIP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo '?')"
echo
log "✅ Oracle ONE hazır."
log "   LACC : http://127.0.0.1:$LACC_PORT   SEO : http://127.0.0.1:$SEO_PORT"
[ "$MODE" = "lan" ] && log "   📱 iPhone için Mac LAN IP: $LANIP  (uygulamada bu IP; SEO :$SEO_PORT, LACC :$LACC_PORT türetilir)"
log "   Loglar: $LOGDIR/{lacc,seo}.log   ·  Durdurmak için: ./stop-oracle.sh"
