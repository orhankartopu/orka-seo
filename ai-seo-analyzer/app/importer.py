"""CSV ice aktarma. Google Search Console ve Analytics ciktilarini tolere eder.

Kolon adlari Turkce/Ingilizce ve farkli formatlarda olabilir; normalize edilip eslenir.
Gercek SEO verisi yalnizca yerel veritabanina yazilir; disari gonderilmez.
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException

from . import db

MAX_CSV_BYTES = 20_000_000
MAX_CSV_ROWS = 200_000
MAX_CSV_COLS = 200
MAX_CSV_CELL = 32_768
_MAX_INT = 2**53


class CsvError(HTTPException, ValueError):
    """Reddedilen CSV. HTTPException oldugu icin uc noktada 500 yerine 400/413 doner."""

    def __init__(self, detail: str, status_code: int = 400) -> None:
        super().__init__(status_code=status_code, detail=detail)

    def __str__(self) -> str:
        return str(self.detail)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


_TR_FOLD = str.maketrans({"ı": "i", "ş": "s", "ğ": "g", "ü": "u", "ö": "o", "ç": "c"})


def _norm(s: str) -> str:
    # Turkce karakterleri ASCII'ye katla ki basliklar dile bagli kalmadan eslessin.
    s = (s or "").strip().lower().replace("̇", "")
    return s.translate(_TR_FOLD)


def _pick(row: dict, *candidates: str) -> str | None:
    """Satirdan, aday adlardan birini (normalize edilmis, kismi eslesme) bulur."""
    norm_row = {_norm(k): v for k, v in row.items()}
    for cand in candidates:
        c = _norm(cand)
        for key, val in norm_row.items():
            if key == c or c in key:
                return val
    return None


def _to_int(v: str | None) -> int:
    if not v:
        return 0
    s = str(v).strip().replace(",", "").replace(" ", "")
    try:
        return max(-_MAX_INT, min(_MAX_INT, int(float(s or 0))))
    except (ValueError, TypeError, OverflowError):
        return 0


def _to_float(v: str | None) -> float:
    if not v:
        return 0.0
    s = str(v).strip().replace("%", "").replace(",", ".")
    try:
        f = float(s)
    except ValueError:
        return 0.0
    return f if math.isfinite(f) else 0.0


def _ctr(v: str | None) -> float:
    """CTR'yi 0-1 kesirine cevirir ('%5,2' -> 0.052, '0.05' -> 0.05)."""
    if not v:
        return 0.0
    raw = str(v).strip()
    f = _to_float(raw)
    if "%" in raw or f > 1:
        return round(f / 100.0, 6)
    return round(f, 6)


def import_search_console(path: Path, db_path: Path | None = None, *, provenance: str = "GSC_CSV") -> int:
    """GSC CSV importu. Mission 37: provenance ile GERÇEK veri (GSC_CSV) seeded'dan AYRILIR.

    provenance: GSC_CSV (varsayılan — gerçek GSC export'u) | GSC_API | MANUAL. Seeded kayıtlar bu yoldan
    ÜRETİLMEZ; dolayısıyla bir CSV importu seeded'ı gerçek gibi etiketlemez.
    """
    if provenance not in ("GSC_CSV", "GSC_API", "MANUAL"):
        provenance = "GSC_CSV"
    rows = _read(path)
    ts = _now()
    conn = db.connect(db_path)
    try:
        n = 0
        for r in rows:
            query = _pick(r, "query", "sorgu", "top queries", "en cok yapilan sorgular", "arama sorgusu")
            page = _pick(r, "page", "sayfa", "landing page", "adres")
            date = _pick(r, "date", "tarih")
            if query is None and page is None and date is None:
                continue
            # P0-1: idempotent import — dedup_key = sha256(date|query|page). Aynı (date,query,page)
            # tekrar import edilirse metrikler GÜNCELLENİR (upsert), ÇİFTLENMEZ. Farklı tarih/sayfa ayrı kalır.
            dedup_key = hashlib.sha256(f"{date or ''}|{query or ''}|{page or ''}".encode("utf-8")).hexdigest()
            conn.execute(
                "INSERT INTO search_console(date, query, page, clicks, impressions, ctr, position, "
                "imported_at, dedup_key, source, provenance) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(dedup_key) DO UPDATE SET clicks=excluded.clicks, impressions=excluded.impressions, "
                "ctr=excluded.ctr, position=excluded.position, imported_at=excluded.imported_at, "
                "source=excluded.source, provenance=excluded.provenance",
                (date, query, page,
                 _to_int(_pick(r, "clicks", "tiklamalar", "tiklama")),
                 _to_int(_pick(r, "impressions", "gosterimler", "gosterim")),
                 _ctr(_pick(r, "ctr", "to", "tiklama orani")),
                 _to_float(_pick(r, "position", "pozisyon", "ortalama konum", "konum")), ts,
                 dedup_key, path.name, provenance),
            )
            n += 1
        conn.execute("INSERT INTO import_log(kind, filename, rows, created_at) VALUES (?,?,?,?)",
                     ("search_console", path.name, n, ts))
        conn.commit()
        return n
    finally:
        conn.close()


def upsert_rows(rows: list[dict], db_path: Path | None = None, *,
                provenance: str = "GSC_API", source: str = "gsc_api") -> dict:
    """Dalga 2: GSC API (veya programatik) satirlarini CSV import ile AYNI idempotent yoldan yazar.
    Her satir: {date, query, page, clicks, impressions, ctr, position}. dedup_key=sha256(date|query|page)
    → ayni anahtar GUNCELLENIR (upsert), ciftlenmez. SEEDED'a dokunmaz (NULL dedup_key'li satirlar ayri).
    provenance yalniz GSC_API|GSC_CSV|MANUAL olabilir."""
    if provenance not in ("GSC_CSV", "GSC_API", "MANUAL"):
        provenance = "GSC_API"
    ts = _now()
    conn = db.connect(db_path)
    try:
        n = 0
        for r in rows:
            query = r.get("query")
            page = r.get("page")
            date = r.get("date")
            if query is None and page is None and date is None:
                continue
            dedup_key = hashlib.sha256(f"{date or ''}|{query or ''}|{page or ''}".encode("utf-8")).hexdigest()
            conn.execute(
                "INSERT INTO search_console(date, query, page, clicks, impressions, ctr, position, "
                "imported_at, dedup_key, source, provenance) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(dedup_key) DO UPDATE SET clicks=excluded.clicks, impressions=excluded.impressions, "
                "ctr=excluded.ctr, position=excluded.position, imported_at=excluded.imported_at, "
                "source=excluded.source, provenance=excluded.provenance",
                (date, query, page, _to_int(r.get("clicks")), _to_int(r.get("impressions")),
                 _ctr(r.get("ctr")), _to_float(r.get("position")), ts, dedup_key, source, provenance),
            )
            n += 1
        conn.execute("INSERT INTO import_log(kind, filename, rows, created_at) VALUES (?,?,?,?)",
                     ("search_console", source, n, ts))
        conn.commit()
        return {"rows": n, "provenance": provenance, "source": source}
    finally:
        conn.close()


def import_analytics(path: Path, db_path: Path | None = None) -> int:
    rows = _read(path)
    ts = _now()
    conn = db.connect(db_path)
    try:
        n = 0
        for r in rows:
            date = _pick(r, "date", "tarih")
            channel = _pick(r, "channel", "kanal", "default channel group", "source", "kaynak")
            if date is None and channel is None:
                continue
            conn.execute(
                "INSERT INTO analytics(date, channel, sessions, users, engagement, avg_duration, imported_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (date, channel,
                 _to_int(_pick(r, "sessions", "oturumlar", "oturum")),
                 _to_int(_pick(r, "users", "kullanicilar", "kullanici", "total users")),
                 _to_float(_pick(r, "engagement rate", "etkilesim orani", "engagement")),
                 _to_float(_pick(r, "average session duration", "ortalama oturum suresi", "avg duration")), ts),
            )
            n += 1
        conn.execute("INSERT INTO import_log(kind, filename, rows, created_at) VALUES (?,?,?,?)",
                     ("analytics", path.name, n, ts))
        conn.commit()
        return n
    finally:
        conn.close()


def _read(path: Path) -> list[dict]:
    """Sinirli ve dogrulanmis CSV okuma: uzanti, symlink, boyut, gercek icerik, satir/sutun/hucre."""
    if path.suffix.lower() != ".csv":
        raise CsvError("Yalnizca .csv dosyalari.")
    if path.is_symlink():
        raise CsvError("Sembolik baglanti kabul edilmez.")
    if not path.is_file():
        raise FileNotFoundError(f"CSV yok: {path.name}")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as fh:
        raw = fh.read(MAX_CSV_BYTES + 1)
    if len(raw) > MAX_CSV_BYTES:
        raise CsvError(f"CSV cok buyuk (> {MAX_CSV_BYTES} bayt).", 413)
    if b"\x00" in raw or raw.startswith((b"PK\x03\x04", b"%PDF-", b"SQLite format 3")):
        raise CsvError("Dosya metin CSV degil (ikili icerik).")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CsvError("CSV UTF-8 olmali.") from None
    rows: list[dict] = []
    try:
        reader = csv.DictReader(io.StringIO(text, newline=""))
        if len(reader.fieldnames or []) > MAX_CSV_COLS:
            raise CsvError("CSV'de cok fazla sutun.", 413)
        for row in reader:
            if len(rows) >= MAX_CSV_ROWS:
                raise CsvError(f"CSV'de cok fazla satir (> {MAX_CSV_ROWS}).", 413)
            extra = row.pop(None, None)  # basliktan fazla hucreler
            if extra and len(extra) > MAX_CSV_COLS:
                raise CsvError("CSV'de cok fazla sutun.", 413)
            if any(v is not None and len(v) > MAX_CSV_CELL for v in row.values()):
                raise CsvError("CSV hucresi cok uzun.", 413)
            rows.append(row)
    except csv.Error:
        raise CsvError("CSV cozumlenemedi.") from None
    return rows
