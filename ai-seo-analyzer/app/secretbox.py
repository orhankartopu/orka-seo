"""Diskteki hassas veriyi sifreler (OAuth token'lari ve yedekler).

Anahtar projenin, veritabaninin ve yedeklerin DISINDA durur:
ORACLE_DATA_KEY (ortam) ya da ORACLE_KEY_FILE (varsayilan ~/.config/orka-seo/data.key).
ANAHTAR KAYBOLURSA SIFRELI YEDEKLER ACILAMAZ. Bkz. docs/ENCRYPTION.md.
"""
from __future__ import annotations

import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

MAGIC = b"ORKAENC1\n"


class KeyError_(RuntimeError):
    pass


def key_file() -> Path:
    return Path(os.getenv("ORACLE_KEY_FILE") or Path.home() / ".config" / "orka-seo" / "data.key")


def _fernet(create: bool) -> Fernet:
    value = os.getenv("ORACLE_DATA_KEY", "").encode()
    if not value:
        path = key_file()
        if create and not path.exists():
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            tmp = path.with_name(f".{path.name}.{os.getpid()}")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(Fernet.generate_key())
            try:
                os.link(tmp, path)  # var olan anahtarin uzerine ASLA yazmaz
            except FileExistsError:
                pass
            finally:
                tmp.unlink()
        try:
            value = path.read_bytes().strip()
        except OSError:
            raise KeyError_("Şifreleme anahtarı bulunamadı.") from None
    try:
        return Fernet(value)
    except ValueError:
        raise KeyError_("Şifreleme anahtarı geçersiz.") from None


def is_encrypted(data: bytes) -> bool:
    return data.startswith(MAGIC)


def encrypt(data: bytes) -> bytes:
    return MAGIC + _fernet(create=True).encrypt(data)


def decrypt(data: bytes) -> bytes:
    if not is_encrypted(data):
        raise KeyError_("Veri şifreli değil.")
    try:
        return _fernet(create=False).decrypt(data[len(MAGIC):])
    except InvalidToken:
        raise KeyError_("Şifre çözülemedi (yanlış anahtar ya da bozuk dosya).") from None
