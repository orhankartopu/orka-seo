"""ORACLE ONE — Mission 37: GSC provenance + real CSV import path (izole SEO_DB).

Provenance sınıflandırması (SEEDED vs GSC_CSV), gerçek-format CSV importu, idempotency (tekrar import dup
üretmez), seeded/real ayrımının korunması, KPI'nın REAL_GSC yansıtması. Fixture SENTETİKTİR — gerçek veri değil.
"""
import csv
import os
import uuid
from pathlib import Path

os.environ.setdefault("SEO_DB", f"/tmp/claude-501/gsc_{uuid.uuid4().hex[:8]}.db")

from app import db, importer
from app.modules import kpi

db.init_db()

_TMP = Path(f"/tmp/claude-501/gsc_fixture_{uuid.uuid4().hex[:6]}.csv")


def _write_fixture(rows):
    with _TMP.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Date", "Query", "Page", "Clicks", "Impressions", "CTR", "Position"])
        for r in rows:
            w.writerow(r)


def test_1_migration_037_provenance_column():
    conn = db.connect()
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(search_console)").fetchall()}
        assert "provenance" in cols
    finally:
        conn.close()


def test_2_seeded_row_classified():
    conn = db.connect()
    try:
        # seeded satır (gerçek import yolundan GELMEZ) — provenance SEEDED
        conn.execute("INSERT INTO search_console(date,query,page,clicks,impressions,ctr,position,imported_at,"
                     "dedup_key,source,provenance) VALUES (NULL,'seed sorgu',NULL,5,100,0.05,10.0,datetime('now'),"
                     "?,NULL,'SEEDED')", ("seedkey_" + uuid.uuid4().hex[:8],))
        conn.commit()
        n = conn.execute("SELECT COUNT(*) FROM search_console WHERE provenance='SEEDED'").fetchone()[0]
        assert n >= 1
    finally:
        conn.close()


def test_3_real_csv_import_tags_gsc_csv():
    _write_fixture([
        ["2026-11-01", "orhan kartopu", "https://orhankartopu.com/", 12, 300, "4,0%", "3,2"],
        ["2026-11-01", "wordpress uzmani", "https://orhankartopu.com/wordpress/", 5, 220, "2,3%", "8,1"],
        ["2026-11-02", "adana seo", "https://orhankartopu.com/adana-web-sitesi-seo-reklam/", 3, 90, "3,3%", "6,0"],
    ])
    n = importer.import_search_console(_TMP, provenance="GSC_CSV")
    assert n == 3
    conn = db.connect()
    try:
        gsc = conn.execute("SELECT COUNT(*) FROM search_console WHERE provenance='GSC_CSV'").fetchone()[0]
        assert gsc == 3
        # gerçek dimension'lar korunuyor (date/query/page dolu)
        row = conn.execute("SELECT date,query,page,clicks FROM search_console WHERE query='orhan kartopu'").fetchone()
        assert row["date"] == "2026-11-01" and row["page"].startswith("https://orhankartopu.com") and row["clicks"] == 12
    finally:
        conn.close()


def test_4_reimport_idempotent_no_duplicates():
    conn = db.connect()
    before = conn.execute("SELECT COUNT(*) FROM search_console WHERE provenance='GSC_CSV'").fetchone()[0]
    conn.close()
    # aynı dosyayı tekrar import → upsert (dup YOK)
    importer.import_search_console(_TMP, provenance="GSC_CSV")
    conn = db.connect()
    after = conn.execute("SELECT COUNT(*) FROM search_console WHERE provenance='GSC_CSV'").fetchone()[0]
    conn.close()
    assert after == before  # idempotent


def test_5_seeded_and_real_coexist_distinguishable():
    conn = db.connect()
    try:
        seeded = conn.execute("SELECT COUNT(*) FROM search_console WHERE provenance='SEEDED'").fetchone()[0]
        real = conn.execute("SELECT COUNT(*) FROM search_console WHERE provenance='GSC_CSV'").fetchone()[0]
        assert seeded >= 1 and real >= 3  # ikisi de var ve ayrıştırılabilir
    finally:
        conn.close()


def test_6_kpi_reflects_real_gsc_after_import():
    b = kpi.baseline()
    seo = b["groups"]["seo"]
    assert seo["organic_clicks"]["status"] == "REAL_GSC"  # gerçek GSC importu var
    assert b["data_honesty"]["sc_real_rows"] >= 3


def test_7_import_rejects_bad_provenance():
    # geçersiz provenance → güvenli varsayılana (GSC_CSV) düşer; seeded gibi etiketlenmez
    _write_fixture([["2026-11-03", "test q", "https://orhankartopu.com/x/", 1, 10, "10%", "5"]])
    importer.import_search_console(_TMP, provenance="HACK")
    conn = db.connect()
    try:
        bad = conn.execute("SELECT COUNT(*) FROM search_console WHERE provenance='HACK'").fetchone()[0]
        assert bad == 0  # geçersiz etiket yazılmaz
    finally:
        conn.close()
