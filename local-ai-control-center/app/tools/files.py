"""Dosya araclari - SADECE izin verilen workspace klasoru icinde (guvenlik siniri).

Keyfi yol, workspace disina cikma (..), mutlak kacis engellenir.
Dosya olusturma mevcut dosyanin uzerine yazmaz.
"""

from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path

from ..config import settings
from .base import Tool

MAX_READ = 20_000  # karakter
MAX_FILE_BYTES = 5_000_000
MAX_WRITE_CHARS = 1_000_000


def _resolve(rel: str) -> Path:
    """Verilen yolu workspace icine cozer; disari cikarsa reddeder."""
    rel = (rel or "").strip().strip('"').strip("'")
    if not rel:
        raise ValueError("Yol bos.")
    root = settings.WORKSPACE.resolve()
    target = (root / rel).resolve()
    if root != target and root not in target.parents:
        raise ValueError("Yol workspace disinda; erisim reddedildi.")
    return target


def _parse_input(raw: str) -> dict:
    """JSON girdi ya da duz yol kabul eder."""
    raw = raw.strip()
    if raw.startswith("{"):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass
    return {"path": raw}


def _existing_text_file(raw: str) -> Path:
    """Workspace icindeki, boyutu sinirli, ikili olmayan dosya."""
    path = _resolve(_parse_input(raw)["path"])
    if not path.is_file():
        raise ValueError(f"Dosya yok: {path.name}")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"Dosya cok buyuk (> {MAX_FILE_BYTES} bayt): {path.name}")
    with path.open("rb") as fh:
        if b"\x00" in fh.read(8192):
            raise ValueError(f"Ikili dosya okunmaz: {path.name}")
    return path


def _read_file(raw: str) -> str:
    path = _existing_text_file(raw)
    text = path.read_text(encoding="utf-8", errors="replace")
    return text[:MAX_READ] + ("\n... (kisaltildi)" if len(text) > MAX_READ else "")


def _create_file(raw: str) -> str:
    data = _parse_input(raw)
    if "path" not in data or "content" not in data:
        raise ValueError('Girdi JSON olmali: {"path": "...", "content": "..."}')
    path = _resolve(data["path"])
    content = str(data["content"])
    if len(content) > MAX_WRITE_CHARS:
        raise ValueError(f"Icerik cok buyuk (> {MAX_WRITE_CHARS} karakter).")
    if path.exists():
        raise ValueError(f"Dosya zaten var, uzerine yazilmaz: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    # O_EXCL: kontrol ile yazma arasinda olusan dosya/symlink uzerine yazilmaz.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(content)
    return f"Olusturuldu: {path.relative_to(settings.WORKSPACE.resolve())}"


def _read_json(raw: str) -> str:
    path = _existing_text_file(raw)
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except RecursionError:
        raise ValueError("JSON cok derin ic ice.") from None
    out = json.dumps(obj, ensure_ascii=False, indent=2)
    return out[:MAX_READ] + ("\n... (kisaltildi)" if len(out) > MAX_READ else "")


def _read_csv(raw: str) -> str:
    path = _existing_text_file(raw)
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        rows = []
        for i, row in enumerate(reader):
            if i >= 10:
                break
            rows.append(row)
    if not rows:
        return "CSV bos."
    buf = io.StringIO()
    buf.write(f"basliklar: {rows[0]}\n")
    buf.write(f"ilk {len(rows) - 1} satir:\n")
    for r in rows[1:]:
        buf.write(f"  {r}\n")
    out = buf.getvalue()
    return out[:MAX_READ] + ("\n... (kisaltildi)" if len(out) > MAX_READ else "")


TOOLS = [
    Tool("read_file", "İzinli workspace icinde bir metin dosyasini okur.", "dosya",
         _read_file, "dosya yolu (workspace'e gore)"),
    Tool("create_file", "Workspace icinde yeni dosya olusturur (uzerine yazmaz).", "dosya",
         _create_file, '{"path":"not.txt","content":"..."}'),
    Tool("read_json", "Workspace icinde bir JSON dosyasini okuyup bicimlendirir.", "dosya",
         _read_json, "dosya yolu"),
    Tool("read_csv", "Workspace icinde bir CSV dosyasinin basliklarini ve ilk satirlarini okur.", "dosya",
         _read_csv, "dosya yolu"),
]
