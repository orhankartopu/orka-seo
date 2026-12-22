"""Ajan/arac denetim izi ve ajan acil durdurma (kill-switch).

Denetim: veritabani klasorunde agent_audit.log (satir basina bir JSON), izin 0600,
boyuta gore dondurulur. Arac girdisi/ciktisi YAZILMAZ; yalniz uzunlugu yazilir.

Kill-switch: LACC_AGENT_STOP=1 ya da veritabani klasorunde AGENT_STOP dosyasi.
Ikisi de ajanin dosya araclarinin erisemedigi yerdedir.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

from .config import settings
from .redact import clean

MAX_BYTES = 2 * 1024 * 1024
BACKUPS = 3
_lock = threading.Lock()


def log_path() -> Path:
    return settings.DB_PATH.parent / "agent_audit.log"


def kill_switch_engaged() -> bool:
    if os.getenv("LACC_AGENT_STOP", "0").strip().lower() in ("1", "true"):
        return True
    return (settings.DB_PATH.parent / "AGENT_STOP").exists()


def _rotate(path: Path) -> None:
    if not path.exists() or path.stat().st_size < MAX_BYTES:
        return
    for i in range(BACKUPS - 1, 0, -1):
        old = path.with_name(f"{path.name}.{i}")
        if old.exists():
            os.replace(old, path.with_name(f"{path.name}.{i + 1}"))
    os.replace(path, path.with_name(f"{path.name}.1"))


def record(event: str, **fields) -> None:
    entry = {"at": datetime.now(timezone.utc).isoformat(), "event": clean(event, 60)}
    for key, value in fields.items():
        entry[key] = value if isinstance(value, (int, float, bool)) or value is None else clean(value, 300)
    try:
        with _lock:
            path = log_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            _rotate(path)
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                os.fchmod(fh.fileno(), 0o600)
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass  # denetim yazimi akisi bozmamali
