"""Mobil güvenli bağlantı (LACC) — SEO ile AYNI paylaşımlı cihaz deposunu kullanır.

Tek eşleştirme iki servis için geçerlidir (shared/.devices.json). Tasarım ve kurallar
SEO tarafıyla aynıdır: varsayılan loopback; LAN mode açık opt-in; LAN istemcileri özel
ağdan + geçerli cihaz token'ı ile. Token'ların yalnız sha256 özeti saklanır.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

from .config import PROJECT_DIR

_SHARED = PROJECT_DIR.parent / "shared"
_DEVICES = _SHARED / ".devices.json"
_PAIRING = _SHARED / ".pairing.json"
_NET_AUDIT = _SHARED / ".net_audit.log"

PAIRING_TTL_SEC = 300
_PAIR_ATTEMPTS: dict[str, list[float]] = {}
_PAIR_MAX_PER_MIN = 8


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def lan_mode_active() -> bool:
    return os.getenv("LAN_MODE", "0") in ("1", "true", "True")


def bind_host() -> str:
    return os.getenv("LACC_HOST", "127.0.0.1")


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
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _hash(val: str) -> str:
    return hashlib.sha256(val.encode()).hexdigest()


def net_audit(event: str, detail: str = "") -> None:
    try:
        with _NET_AUDIT.open("a", encoding="utf-8") as fh:
            fh.write(f"{_now()}\t[lacc]\t{event}\t{detail}\n")
        try:
            os.chmod(_NET_AUDIT, 0o600)
        except OSError:
            pass
    except OSError:
        pass


def create_pairing_code() -> dict:
    code = f"{secrets.randbelow(900000) + 100000}"
    _write(_PAIRING, {"code_sha256": _hash(code), "expires_at": time.time() + PAIRING_TTL_SEC, "used": False})
    net_audit("pairing_code_created", f"ttl={PAIRING_TTL_SEC}s")
    return {"code": code, "expires_in_sec": PAIRING_TTL_SEC}


def _rate_ok(ip: str) -> bool:
    now = time.time()
    hist = [t for t in _PAIR_ATTEMPTS.get(ip, []) if now - t < 60]
    hist.append(now)
    _PAIR_ATTEMPTS[ip] = hist
    return len(hist) <= _PAIR_MAX_PER_MIN


def pair(code: str, device_name: str, ip: str) -> dict:
    if not _rate_ok(ip):
        net_audit("pair_rate_limited", ip)
        raise PermissionError("Çok fazla deneme; bir dakika bekleyin.")
    p = _read(_PAIRING, None)
    if not p or p.get("used") or time.time() > p.get("expires_at", 0):
        net_audit("pair_invalid_code", ip)
        raise PermissionError("Eşleştirme kodu geçersiz veya süresi dolmuş.")
    if not secrets.compare_digest(p.get("code_sha256", ""), _hash(code.strip())):
        net_audit("pair_wrong_code", ip)
        raise PermissionError("Eşleştirme kodu hatalı.")
    token = secrets.token_urlsafe(32)
    did = secrets.token_hex(6)
    devices = _read(_DEVICES, [])
    subnet = ""
    try:
        subnet = str(ipaddress.ip_network(f"{ip}/24", strict=False))
    except ValueError:
        pass
    devices.append({"id": did, "name": device_name[:60] or "iPhone", "token_sha256": _hash(token),
                    "created_at": _now(), "last_seen": _now(), "revoked": False, "subnet": subnet, "ip": ip})
    _write(_DEVICES, devices)
    p["used"] = True
    _write(_PAIRING, p)
    net_audit("device_paired", f"{device_name[:40]} {ip}")
    return {"device_id": did, "token": token, "name": device_name}


def verify_token(token: str | None) -> dict | None:
    if not token:
        return None
    h = _hash(token)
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
    devices = _read(_DEVICES, [])
    found = False
    for d in devices:
        if d.get("id") == device_id:
            d["revoked"] = True
            found = True
    if found:
        _write(_DEVICES, devices)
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
