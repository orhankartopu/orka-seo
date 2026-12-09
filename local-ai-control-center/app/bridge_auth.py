"""Projeler arasi kopru icin paylasimli gizli anahtar (shared-secret).

SEO servisiyle ayni token dosyasini okur: ecosystem_root/shared/.bridge_token.
Ortam degiskeni BRIDGE_TOKEN onceliklidir. Her iki servis loopback'e bagli; token,
diger yerel surecler ve tarayici sayfalarinin (CSRF) kopru uclarini tetiklemesini onler.
"""

from __future__ import annotations

import os
import secrets

from fastapi import Header, HTTPException

from .config import PROJECT_DIR

_TOKEN_FILE = PROJECT_DIR.parent / "shared" / ".bridge_token"
_cached: str | None = None


def get_token() -> str:
    global _cached
    if _cached:
        return _cached
    env = os.getenv("BRIDGE_TOKEN")
    if env:
        _cached = env.strip()
        return _cached
    try:
        if _TOKEN_FILE.exists():
            val = _TOKEN_FILE.read_text(encoding="utf-8").strip()
            if val:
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
        _cached = secrets.token_hex(32)
        return _cached


def outgoing_headers() -> dict:
    return {"X-Bridge-Token": get_token()}


async def require_bridge_token(x_bridge_token: str | None = Header(default=None)) -> None:
    expected = get_token()
    if not x_bridge_token or not secrets.compare_digest(x_bridge_token, expected):
        raise HTTPException(401, "Geçersiz veya eksik köprü anahtarı (X-Bridge-Token).")
