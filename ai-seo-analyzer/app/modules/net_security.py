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

_SHARED = config.PROJECT_DIR.parent / "shared"
_DEVICES = _SHARED / ".devices.json"
_PAIRING = _SHARED / ".pairing.json"
_NET_AUDIT = _SHARED / ".net_audit.log"

PAIRING_TTL_SEC = 300          # kod 5 dk geçerli
_PAIR_MAX_PER_MIN = 8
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
    detail = _clean(detail)
    try:
        with _NET_AUDIT.open("a", encoding="utf-8") as fh:
            fh.write(f"{_now()}\t{event}\t{detail}\n")
        try:
            os.chmod(_NET_AUDIT, 0o600)
        except OSError:
            pass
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

# CORS: yalniz loopback ve RFC1918 adresleri.
CORS_ORIGIN_REGEX = (
    r"https?://(127\.0\.0\.1|localhost|10(\.\d{1,3}){3}|192\.168(\.\d{1,3}){2}"
    r"|172\.(1[6-9]|2\d|3[01])(\.\d{1,3}){2})(:\d+)?"
)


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


def browser_guard(method: str, host: str | None, origin: str | None) -> str | None:
    """Reddedilecekse neden doner. Origin gondermeyen istemciler (mobil, curl) etkilenmez."""
    if not host_allowed(host):
        return "bad_host"
    if method.upper() in _SAFE_METHODS or origin is None:
        return None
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
