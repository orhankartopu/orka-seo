"""Projeler arasi kopru icin paylasimli gizli anahtar (shared-secret).

Her iki servis de (SEO + LACC) ayni token dosyasini okur: ecosystem_root/shared/.bridge_token.
Token yoksa guvenli bir rastgele deger uretilip 0600 izinle yazilir. Ortam degiskeni
BRIDGE_TOKEN varsa o onceliklidir. Boylece loopback uzerinde calisan diger yerel
surecler / tarayici sayfalari (CSRF) mutasyon yapan kopru uclarini tetikleyemez.
/bridge/ping acik kalir (zararsiz canlilik kontrolu).
"""

from __future__ import annotations

import hashlib
import os
import secrets
from pathlib import Path

from fastapi import Header, HTTPException

from .. import config

_TOKEN_FILE = config.PROJECT_DIR.parent / "shared" / ".bridge_token"
_cached: str | None = None
# Herkese acik depoda yayimlanmis eski anahtarin ozeti: bir daha kabul edilmez.
_LEAKED_SHA256 = "70043b2a0950f42154857bcd79f274b60e2331cfb61ae1aa0dd703b0197b197a"


def _usable(value: str) -> bool:
    return bool(value) and hashlib.sha256(value.encode()).hexdigest() != _LEAKED_SHA256


def get_token() -> str:
    global _cached
    if _cached:
        return _cached
    env = os.getenv("BRIDGE_TOKEN", "").strip()
    if _usable(env):
        _cached = env
        return _cached
    try:
        if _TOKEN_FILE.exists():
            val = _TOKEN_FILE.read_text(encoding="utf-8").strip()
            if _usable(val):
                _cached = val
                return _cached
        _TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        val = secrets.token_hex(32)
        _TOKEN_FILE.write_text(val, encoding="utf-8")
        try:
            os.chmod(_TOKEN_FILE, 0o600)
        except OSError:
            pass
        _cached = val
        return _cached
    except OSError:
        # Dosya yazilamazsa sureç-ici rastgele token: ayni surecin cagrilari calisir,
        # dis cagrilar reddedilir (guvenli taraf).
        _cached = secrets.token_hex(32)
        return _cached


def outgoing_headers() -> dict:
    return {"X-Bridge-Token": get_token()}


async def require_bridge_token(x_bridge_token: str | None = Header(default=None)) -> None:
    """FastAPI bagimliligi: mutasyon yapan kopru uclarinda token dogrular."""
    expected = get_token()
    if not x_bridge_token or not secrets.compare_digest(x_bridge_token, expected):
        raise HTTPException(401, "Geçersiz veya eksik köprü anahtarı (X-Bridge-Token).")


def is_valid(value: str | None) -> bool:
    return bool(value) and secrets.compare_digest(value.encode(), get_token().encode())
