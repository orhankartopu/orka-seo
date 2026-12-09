"""Veri araclari: CSV analizi (satir/sutun sayisi, sayisal ozetler)."""

from __future__ import annotations

import csv
import statistics

from .base import Tool
from .files import _parse_input, _resolve


def _csv_analyze(raw: str) -> str:
    path = _resolve(_parse_input(raw)["path"])
    if not path.is_file():
        raise ValueError(f"Dosya yok: {path.name}")
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        headers = reader.fieldnames or []
        rows = list(reader)

    lines = [f"satir sayisi: {len(rows)}", f"sutunlar ({len(headers)}): {headers}"]
    for col in headers:
        nums = []
        for r in rows:
            val = (r.get(col) or "").replace(",", "").strip()
            try:
                nums.append(float(val))
            except ValueError:
                continue
        if nums and len(nums) >= max(1, len(rows) // 2):
            lines.append(
                f"  {col}: sayisal | min={min(nums):.2f} max={max(nums):.2f} "
                f"ort={statistics.mean(nums):.2f} toplam={sum(nums):.2f}"
            )
    return "\n".join(lines)


TOOLS = [
    Tool("csv_analyze", "Bir CSV dosyasini analiz eder: satir/sutun sayisi ve sayisal sutun ozetleri.",
         "veri", _csv_analyze, "dosya yolu (workspace'e gore)"),
]
