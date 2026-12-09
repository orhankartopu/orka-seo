"""Dosya araclari - SADECE izin verilen workspace klasoru icinde (guvenlik siniri).

Keyfi yol, workspace disina cikma (..), mutlak kacis engellenir.
Dosya olusturma mevcut dosyanin uzerine yazmaz.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from ..config import settings
from .base import Tool

MAX_READ = 20_000  # karakter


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


def _read_file(raw: str) -> str:
    path = _resolve(_parse_input(raw)["path"])
    if not path.is_file():
        raise ValueError(f"Dosya yok: {path.name}")
    text = path.read_text(encoding="utf-8", errors="replace")
    return text[:MAX_READ] + ("\n... (kisaltildi)" if len(text) > MAX_READ else "")


def _create_file(raw: str) -> str:
    data = _parse_input(raw)
    if "path" not in data or "content" not in data:
        raise ValueError('Girdi JSON olmali: {"path": "...", "content": "..."}')
    path = _resolve(data["path"])
    if path.exists():
        raise ValueError(f"Dosya zaten var, uzerine yazilmaz: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(data["content"]), encoding="utf-8")
    return f"Olusturuldu: {path.relative_to(settings.WORKSPACE.resolve())}"


def _read_json(raw: str) -> str:
    path = _resolve(_parse_input(raw)["path"])
    if not path.is_file():
        raise ValueError(f"Dosya yok: {path.name}")
    obj = json.loads(path.read_text(encoding="utf-8"))
    out = json.dumps(obj, ensure_ascii=False, indent=2)
    return out[:MAX_READ] + ("\n... (kisaltildi)" if len(out) > MAX_READ else "")


def _read_csv(raw: str) -> str:
    path = _resolve(_parse_input(raw)["path"])
    if not path.is_file():
        raise ValueError(f"Dosya yok: {path.name}")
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
    return buf.getvalue()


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
