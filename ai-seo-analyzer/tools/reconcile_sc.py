#!/usr/bin/env python3
"""WS1 — Historical Search Console reconciliation (PREPARED; approval-gated).

GÜVENLİK: Varsayılan mod DRY-RUN'dur ve canlı DB'ye HİÇBİR yazma yapmaz (yalnız SELECT + izole kopya
üzerinde simülasyon). Canlı değişiklik yalnızca `--apply` bayrağı AÇIKÇA verildiğinde yapılır ve bu, ancak
KULLANICI ONAYI sonrası çalıştırılmalıdır. Script yedek alır; --apply öncesi servis durdurulmuş olmalıdır.

Kanıt: Stage 1.5 preflight — canlı SC'de 5 sorgu × 2 birebir kopya (dedup_key NULL), 420/20000 = 2× şişkin;
orijinal kaynak data/raw/queries.csv (210/10000). Yöntem A′: NULL-key satırları SİL + queries.csv re-import.

Kullanım:
  uv run python tools/reconcile_sc.py                 # DRY-RUN (canlı değişmez), simülasyonu kopyada gösterir
  uv run python tools/reconcile_sc.py --db <path>     # başka bir DB (ör. kopya) üzerinde dry-run
  uv run python tools/reconcile_sc.py --apply         # CANLI değişiklik — YALNIZCA ONAY SONRASI
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "seo.db"
SOURCE_CSV = ROOT / "data" / "raw" / "queries.csv"


def _totals(conn) -> dict:
    r = conn.execute("SELECT COUNT(*) n, COALESCE(SUM(clicks),0) c, COALESCE(SUM(impressions),0) i "
                     "FROM search_console").fetchone()
    return {"rows": r[0], "clicks": r[1], "impressions": r[2]}


def _duplicate_groups(conn) -> list[tuple]:
    """Satır-bazında çift kanıtı: aynı (query,page,date) için >1 satır."""
    return conn.execute(
        "SELECT query, page, date, COUNT(*) c, COALESCE(SUM(clicks),0), COALESCE(SUM(impressions),0) "
        "FROM search_console GROUP BY query,page,date HAVING c>1 ORDER BY c DESC").fetchall()


def _null_key_count(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM search_console WHERE dedup_key IS NULL").fetchone()[0]


def analyze(conn) -> dict:
    return {"totals": _totals(conn), "null_key_rows": _null_key_count(conn),
            "duplicate_groups": [tuple(r) for r in _duplicate_groups(conn)]}


def simulate_on_copy(db_path: Path) -> dict:
    """Canlıya DOKUNMADAN: DB'yi geçici kopyala, Yöntem A′'yı kopyada uygula, beklenen sonucu döndür."""
    tmp = Path("/tmp/claude-501") / f"sc_recon_sim_{datetime.now().timestamp():.0f}.db"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(db_path, tmp)
    sys.path.insert(0, str(ROOT))
    import os
    os.environ["SEO_DB"] = str(tmp)
    from app import importer  # noqa: E402  (app ithali SEO_DB'yi kopyaya yönlendirir)
    conn = sqlite3.connect(tmp)
    before = _totals(conn)
    # Yöntem A′: NULL-key tarihsel çiftleri sil, orijinal CSV'yi idempotent importer ile re-import
    deleted = conn.execute("DELETE FROM search_console WHERE dedup_key IS NULL").rowcount
    conn.commit()
    conn.close()
    imported = importer.import_search_console(SOURCE_CSV, db_path=tmp)
    conn = sqlite3.connect(tmp)
    after = _totals(conn)
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    fk = conn.execute("PRAGMA foreign_key_check").fetchall()
    conn.close()
    try:
        tmp.unlink()
    except OSError:
        pass
    return {"before": before, "deleted_null_key_rows": deleted, "imported_rows": imported,
            "after": after, "integrity": integrity, "foreign_key_violations": len(fk)}


def apply_live(db_path: Path) -> dict:
    """CANLI değişiklik — yalnızca ONAY sonrası. Yedek alır, Yöntem A′'yı uygular, doğrular."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = db_path.parent / "backups" / f"seo.db.pre_sc_reconcile.{ts}"
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(db_path, backup)
    sys.path.insert(0, str(ROOT))
    import os
    os.environ["SEO_DB"] = str(db_path)
    from app import importer
    conn = sqlite3.connect(db_path)
    before = _totals(conn)
    deleted = conn.execute("DELETE FROM search_console WHERE dedup_key IS NULL").rowcount
    conn.commit()
    conn.close()
    imported = importer.import_search_console(SOURCE_CSV, db_path=db_path)
    conn = sqlite3.connect(db_path)
    after = _totals(conn)
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    conn.close()
    return {"backup": str(backup), "before": before, "deleted": deleted,
            "imported": imported, "after": after, "integrity": integrity}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--apply", action="store_true", help="CANLI değişiklik (yalnızca ONAY sonrası).")
    args = ap.parse_args()
    db_path = Path(args.db)
    if not db_path.exists():
        print(f"DB yok: {db_path}"); return 2
    if not SOURCE_CSV.exists():
        print(f"Kaynak CSV yok: {SOURCE_CSV} — otomatik uzlaştırma YAPILMAZ."); return 2

    conn = sqlite3.connect(db_path)
    a = analyze(conn)
    conn.close()
    print("=== MEVCUT DURUM (salt okuma) ===")
    print("totals:", a["totals"], "| null_key_rows:", a["null_key_rows"])
    print("duplicate_groups (query,page,date,count,clicks,impr):")
    for g in a["duplicate_groups"]:
        print("  ", g)

    if not args.apply:
        print("\n=== DRY-RUN SİMÜLASYONU (izole kopya; canlı DEĞİŞMEDİ) ===")
        sim = simulate_on_copy(db_path)
        print(sim)
        print("\nCanlıya uygulamak için KULLANICI ONAYI gerekir: `--apply` (servis durdurulmuş olmalı).")
        return 0

    print("\n=== CANLI UYGULAMA (--apply) ===")
    res = apply_live(db_path)
    print(res)
    ok = res["integrity"] == "ok"
    print("SONUÇ:", "OK" if ok else "BAŞARISIZ — yedekten restore edin:", res["backup"])
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
