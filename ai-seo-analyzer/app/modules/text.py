"""Ortak metin yardimcilari (tokenizasyon, Turkce karakter katlama)."""

from __future__ import annotations

import re

_TR_FOLD = str.maketrans({"ı": "i", "ş": "s", "ğ": "g", "ü": "u", "ö": "o", "ç": "c"})
_STOP = {"ve", "ile", "icin", "bir", "bu", "da", "de", "mi", "ne", "en", "the", "a", "an", "of", "to"}


def fold(s: str) -> str:
    return (s or "").lower().replace("̇", "").translate(_TR_FOLD)


def tokens(s: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", fold(s))
    return {w for w in words if len(w) > 2 and w not in _STOP}


def overlap(a: str, b: str) -> float:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)
