"""Mobil güvenli bağlantı — LAN mode + cihaz eşleştirme (pairing) + cihaz-token auth.

Tasarım:
- Varsayılan: servis yalnız 127.0.0.1 (loopback). LAN mode KAPALI.
- LAN mode açık = backend `SEO_HOST=0.0.0.0 LAN_MODE=1` ile başlatılır (açık opt-in).
- LAN mode açıkken: loopback serbest (Mac'in kendi arayüzü); LAN istemcileri yalnız
  özel ağ (private subnet) içinden ve GEÇERLİ bir cihaz token'ı ile erişebilir.
- Eşleştirme: Mac (loopback) kısa ömürlü bir pairing kodu üretir; telefon kodu + cihaz
  adıyla token alır. Token'ın yalnız sha256 özeti saklanır (düz metin değil).
- Cihazlar paylaşımlı dosyada (shared/.devices.json, 0600, git-ignore) tutulur; her iki
  servis aynı dosyayı okur → tek eşleştirme iki servis için geçerli.
Token'lar loglanmaz, Git'e girmez. İnternete açılma / port forwarding YAPILMAZ.
"""

from __future__ import annotations

import fcntl
import hashlib
import ipaddress
import json
import os
import re
import secrets
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from .. import config
from . import audit
from .redact import clean as _redact

_SHARED = config.PROJECT_DIR.parent / "shared"
_DEVICES = _SHARED / ".devices.json"
_PAIRING = _SHARED / ".pairing.json"
_NET_AUDIT = _SHARED / ".net_audit.log"

# Herkese acik depoda yayimlanmis cihaz kayitlari: bu token'lar bir daha kabul edilmez.
_LEAKED_DEVICE_HASHES = frozenset({
    "12ac0a553bbe94894298a8737da278dfcb230889060a2f91fea18da8602327cf",
    "6cff630d0387eeb39fffb668a09da69d848524bb49f110e064523f6e05f73b33",
})
PAIRING_TTL_SEC = 300          # kod 5 dk geçerli
_PAIR_MAX_PER_MIN = 8
_NET_LOG_MAX_BYTES = 2 * 1024 * 1024
_FAIL_LIMIT = 5
_FAIL_WINDOW_SEC = 600
_BLOCK_SEC = 900


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def lan_mode_active() -> bool:
    return os.getenv("LAN_MODE", "0") in ("1", "true", "True")


def bind_host() -> str:
    return os.getenv("SEO_HOST", "127.0.0.1")


def is_loopback(ip: str | None) -> bool:
    if not ip:
        return False
    if ip == "testclient":  # in-process ASGI (TestClient) — ağ yok, yerel kabul
        return True
    try:
        return ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return False


def is_private(ip: str | None) -> bool:
    if not ip:
        return False
    try:
        a = ipaddress.ip_address(ip)
        return a.is_private or a.is_loopback
    except ValueError:
        return False


def _read(path: Path, default):
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        pass
    return default


def _write(path: Path, data) -> None:
    """Atomik ve 0600: yarim dosya okunmaz, dosya hic herkese acik olusmaz."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    os.replace(tmp, path)


def _clean(text: str) -> str:
    """Satir atlatarak sahte log kaydi olusturmayi engeller."""
    return "".join(c if c.isprintable() else " " for c in str(text))


def _hash(val: str) -> str:
    return hashlib.sha256(val.encode()).hexdigest()


def net_audit(event: str, detail: str = "") -> None:
    """Güvenlik olaylarını paylaşımlı dosyaya + SEO audit'e yaz (token loglanmaz)."""
    detail = _redact(detail)
    try:
        if _NET_AUDIT.exists() and _NET_AUDIT.stat().st_size >= _NET_LOG_MAX_BYTES:
            os.replace(_NET_AUDIT, _NET_AUDIT.with_name(_NET_AUDIT.name + ".1"))  # tek eski kopya
        # 0600 olarak OLUSTUR: sonradan chmod araligi kalmaz
        fd = os.open(_NET_AUDIT, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(f"{_now()}\t{event}\t{detail}\n")
    except OSError:
        pass
    try:
        audit.log("system", "net_" + event, "device", None, "system", detail)
    except Exception:
        pass


# ---- Pairing ----
def create_pairing_code() -> dict:
    """Yalnız Mac (loopback) çağırmalı — uçta zorunlu kılınır. 6 haneli, tek kullanımlık."""
    code = f"{secrets.randbelow(900000) + 100000}"
    _write(_PAIRING, {"code_sha256": _hash(code), "expires_at": time.time() + PAIRING_TTL_SEC, "used": False})
    net_audit("pairing_code_created", f"ttl={PAIRING_TTL_SEC}s")
    return {"code": code, "expires_in_sec": PAIRING_TTL_SEC}


def _attempts_path() -> Path:
    return _PAIRING.with_name(".pair_attempts.json")


@contextmanager
def _locked():
    """Iki servis ve tum istekler icin ortak kilit (ic ice cagrilmaz)."""
    _DEVICES.parent.mkdir(parents=True, exist_ok=True)
    with open(_DEVICES.with_name(".devices.lock"), "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _attempts(ip: str) -> tuple[dict, dict]:
    """(tum kayitlar, bu IP'nin kaydi); suresi gecenler atilir."""
    now = time.time()
    data = {}
    for key, rec in _read(_attempts_path(), {}).items():
        hits = [t for t in rec.get("hits", []) if now - t < 60]
        fails = [t for t in rec.get("fails", []) if now - t < _FAIL_WINDOW_SEC]
        until = rec.get("blocked_until", 0)
        if hits or fails or until > now:
            data[key] = {"hits": hits, "fails": fails, "blocked_until": until}
    return data, data.setdefault(ip, {"hits": [], "fails": [], "blocked_until": 0})


def _rate_ok(ip: str) -> bool:
    data, rec = _attempts(ip)
    rec["hits"].append(time.time())
    _write(_attempts_path(), data)
    return rec["blocked_until"] <= time.time() and len(rec["hits"]) <= _PAIR_MAX_PER_MIN


def _record_failure(ip: str) -> None:
    data, rec = _attempts(ip)
    rec["fails"].append(time.time())
    if len(rec["fails"]) >= _FAIL_LIMIT:
        rec["blocked_until"] = time.time() + _BLOCK_SEC
        net_audit("pair_ip_blocked", ip)
    _write(_attempts_path(), data)


def pair(code: str, device_name: str, ip: str) -> dict:
    """Telefon kodu + cihaz adıyla eşleşir, cihaz token'ı alır. Kontrol + tüketim atomiktir."""
    device_name = _clean(device_name)[:60] or "iPhone"
    with _locked():
        if not _rate_ok(ip):
            net_audit("pair_rate_limited", ip)
            raise PermissionError("Çok fazla deneme; daha sonra tekrar deneyin.")
        p = _read(_PAIRING, None)
        if not p or p.get("used") or time.time() > p.get("expires_at", 0):
            _record_failure(ip)
            net_audit("pair_invalid_code", ip)
            raise PermissionError("Eşleştirme kodu geçersiz veya süresi dolmuş.")
        if not secrets.compare_digest(p.get("code_sha256", ""), _hash(code.strip())):
            p["failed"] = p.get("failed", 0) + 1
            p["used"] = p["failed"] >= _FAIL_LIMIT
            _write(_PAIRING, p)
            _record_failure(ip)
            net_audit("pair_wrong_code", ip)
            raise PermissionError("Eşleştirme kodu hatalı.")
        p["used"] = True
        _write(_PAIRING, p)
        token = secrets.token_urlsafe(32)
        did = secrets.token_hex(6)
        devices = _read(_DEVICES, [])
        subnet = ""
        try:
            subnet = str(ipaddress.ip_network(f"{ip}/24", strict=False))
        except ValueError:
            pass
        devices.append({"id": did, "name": device_name, "token_sha256": _hash(token),
                        "created_at": _now(), "last_seen": _now(), "revoked": False, "subnet": subnet})
        _write(_DEVICES, devices)
    net_audit("device_paired", f"{device_name[:40]} {ip}")
    return {"device_id": did, "token": token, "name": device_name}


def verify_token(token: str | None) -> dict | None:
    if not token:
        return None
    h = _hash(token)
    if h in _LEAKED_DEVICE_HASHES:
        return None
    with _locked():  # kilitsiz yazim, es zamanli iptali ezebiliyordu
        devices = _read(_DEVICES, [])
        for d in devices:
            if not d.get("revoked") and secrets.compare_digest(d.get("token_sha256", ""), h):
                d["last_seen"] = _now()
                _write(_DEVICES, devices)
                return d
    return None


def list_devices() -> list[dict]:
    return [{k: d.get(k) for k in ("id", "name", "created_at", "last_seen", "revoked", "subnet")}
            for d in _read(_DEVICES, [])]


def revoke_device(device_id: str) -> bool:
    found = False
    with _locked():
        devices = _read(_DEVICES, [])
        for d in devices:
            if d.get("id") == device_id:
                d["revoked"] = True
                found = True
        if found:
            _write(_DEVICES, devices)
    if found:
        net_audit("device_revoked", device_id)
    return found


def status() -> dict:
    devices = _read(_DEVICES, [])
    return {
        "lan_mode": lan_mode_active(),
        "bind_host": bind_host(),
        "loopback_only": not lan_mode_active(),
        "paired_devices": sum(1 for d in devices if not d.get("revoked")),
        "security": "LAN kapalıyken yalnız 127.0.0.1; açıkken özel ağ + cihaz token zorunlu. İnternete açılmaz.",
    }


# ---- Tarayici kaynakli saldiri korumasi (DNS rebinding + CSRF) ----
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_LAN_NETS = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]

# CORS: acik liste. Web panelleri ayni origin'den calisir, mobil CORS kullanmaz.
# Ek origin gerekiyorsa ORACLE_CORS_ORIGINS="https://a.ornek,https://b.ornek".
CORS_ORIGINS = [f"http://{h}:{p}" for h in ("127.0.0.1", "localhost") for p in (8000, 8100)] + [
    o.strip() for o in os.getenv("ORACLE_CORS_ORIGINS", "").split(",") if o.strip()
]
CORS_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]
CORS_HEADERS = ["Content-Type", "X-Device-Token", "X-Bridge-Token"]

MAX_BODY_BYTES = int(os.getenv("ORACLE_MAX_BODY_BYTES", str(10 * 1024 * 1024)))
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",  # no-referrer, form gonderiminde Origin: null uretir
    "Content-Security-Policy": "frame-ancestors 'none'; object-src 'none'; base-uri 'self'",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def body_problem(method: str, headers) -> int | None:
    """Fazla buyuk (413) ya da boyutu bildirilmeyen (411) govdeyi okumadan reddet."""
    if method.upper() in _SAFE_METHODS:
        return None
    if "chunked" in headers.get("transfer-encoding", "").lower():
        return 411
    length = headers.get("content-length", "0")
    if not length.isdigit() or int(length) > MAX_BODY_BYTES:
        return 413
    return None


def _hostname(netloc: str) -> str:
    try:
        return (urlsplit("//" + netloc).hostname or "").lower()
    except ValueError:
        return ""


def _is_loopback_name(name: str) -> bool:
    return name == "localhost" or name.endswith(".localhost") or (name != "testclient" and is_loopback(name))


def host_allowed(host: str | None) -> bool:
    """Host basligi yerel bir ad/adres olmali; yabanci alan adi = DNS rebinding."""
    name = _hostname(host or "")
    if not name:
        return False
    extra = {h.strip().lower() for h in os.getenv("ORACLE_ALLOWED_HOSTS", "").split(",") if h.strip()}
    if name in extra or name == "testserver" or name.endswith(".local") or _is_loopback_name(name):
        return True
    try:
        addr = ipaddress.ip_address(name)
    except ValueError:
        return False
    return any(addr in net for net in _LAN_NETS)


def browser_guard(method: str, host: str | None, origin: str | None,
                  referer: str | None = None, fetch_site: str | None = None) -> str | None:
    """Reddedilecekse neden doner. Origin gondermeyen istemciler (mobil, curl) etkilenmez."""
    if not host_allowed(host):
        return "bad_host"
    if method.upper() in _SAFE_METHODS:
        return None
    if origin in CORS_ORIGINS:
        return None
    if origin is None:
        if referer is None:
            return "cross_site" if fetch_site == "cross-site" else None
        origin = referer
    try:
        name = (urlsplit(origin).hostname or "").lower()
    except ValueError:
        return "bad_origin"
    if name and (_is_loopback_name(name) or name == _hostname(host or "")):
        return None
    return "bad_origin"


# ---- Islem bazli yetki: eslesmis cihaz olsa da yalniz Mac'ten yapilabilenler ----
_MAC_ONLY = [
    ("POST", r"/backups/[^/]+/restore"),
    ("POST", r"/oracle/releases/candidates/[^/]+/(approve|execute)"),
    ("POST", r"/oracle/rollback/execute"),
    ("POST", r"/bridge/(send|to-seo)"),  # kopru anahtariyla istek aktarir
    ("PUT", r"/oracle/autonomy/.+"),
    ("POST", r"/oracle/autonomy/resume"),
    ("POST", r"/oracle/validation/runs/[^/]+/findings/[^/]+/waive"),
]


def mac_only(method: str, path: str, device_id: str) -> bool:
    """LAN cihazi bu islemi yapamaz. Cihaz yalniz KENDI eslesmesini iptal edebilir."""
    path = path.rstrip("/")
    revoke = re.fullmatch(r"/net/devices/([^/]+)/revoke", path)
    if revoke:
        return revoke.group(1) != device_id
    return any(method.upper() == m and re.fullmatch(p, path) for m, p in _MAC_ONLY)

# ---- Yerel (Mac) yetkilendirme: IP adresi tek basina yetki vermez ----
_LOCAL_TOKEN = _SHARED / ".local_token"
LOCAL_COOKIE = "orka_local"
_local_cached: str | None = None


def local_token() -> str:
    """ORACLE_LOCAL_TOKEN, yoksa shared/.local_token (0600, ilk kullanimda uretilir)."""
    global _local_cached
    if _local_cached:
        return _local_cached
    env = os.getenv("ORACLE_LOCAL_TOKEN", "").strip()
    if len(env) >= 32:
        _local_cached = env
        return env
    _LOCAL_TOKEN.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(_LOCAL_TOKEN, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    value = _LOCAL_TOKEN.read_text(encoding="utf-8").strip()
    if len(value) < 32:
        raise RuntimeError("shared/.local_token bozuk; silip yeniden baslatin.")
    _local_cached = value
    return value


def _cookie_value() -> str:
    return _hash("cookie:" + local_token())


def _same(a: str | None, b: str) -> bool:
    return bool(a) and secrets.compare_digest(a.encode(), b.encode())


def local_authorized(headers, cookies, method: str) -> bool:
    if _same(headers.get("x-local-token"), local_token()):
        return True
    if not _same(cookies.get(LOCAL_COOKIE), _cookie_value()):
        return False
    origin = headers.get("origin")
    # cerez porta bagli degil: baska porttaki bir sayfa degisiklik yapamasin
    return method.upper() in _SAFE_METHODS or origin is None or urlsplit(origin).netloc == headers.get("host")


def login_page(failed: bool = False) -> str:
    error = "<p style='color:#c00'>Anahtar hatalı.</p>" if failed else ""
    return ("<!doctype html><meta charset=utf-8><title>ORKA giriş</title>"
            "<body style='font-family:system-ui;max-width:32rem;margin:4rem auto;padding:0 1rem'>"
            "<h2>Yerel anahtar gerekli</h2><p>Proje klasöründe <code>./scripts/local-token.sh</code> "
            "çalıştırın, anahtar panoya kopyalanır.</p>" + error +
            "<form method=post action=/local/login><input name=token type=password autocomplete=off "
            "style='width:100%;padding:.5rem'><p><button>Giriş</button></p></form>")


def login_ok(token: str) -> str | None:
    """Dogruysa cereze yazilacak degeri doner."""
    return _cookie_value() if _same(token.strip(), local_token()) else None
