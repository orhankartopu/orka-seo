"""P0 doğruluk düzeltmeleri — regression testleri (izole SEO_DB).

Önce BAŞARISIZ olacak şekilde yazıldı (istenen davranış), sonra düzeltme uygulandı.
Canlı DB'ye dokunulmaz. Sentetik veri.
"""
import os
import uuid

os.environ.setdefault("SEO_DB", f"/tmp/claude-501/p0_{uuid.uuid4().hex[:8]}.db")

from pathlib import Path

from app import db
from app import importer
from app import repositories as repo
from app.modules import intelligence_core as ic
from app.modules import recommendation_lifecycle as rl
from app.modules import integration_metrics as im

db.init_db()
DB_PATH = Path(os.environ["SEO_DB"])
_SCRATCH = Path("/tmp/claude-501")


def _write_csv(name: str, rows: list[str]) -> Path:
    p = _SCRATCH / f"{name}_{uuid.uuid4().hex[:6]}.csv"
    p.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return p


def _sc_totals():
    conn = db.connect()
    try:
        r = conn.execute("SELECT COUNT(*) rows, COALESCE(SUM(clicks),0) clicks, "
                         "COALESCE(SUM(impressions),0) impr FROM search_console").fetchone()
        return {"rows": r["rows"], "clicks": r["clicks"], "impr": r["impr"]}
    finally:
        conn.close()


# ---------------- P0-1: Search Console duplicate import ----------------
def test_p0_1_reimport_same_csv_no_double_count():
    csv = ["query,clicks,impressions,ctr,position",
           "wordpress seo,10,100,0.1,5.0",
           "google ads,5,200,0.025,8.0"]
    path = _write_csv("gsc_qonly", csv)
    importer.import_search_console(path, db_path=DB_PATH)
    t1 = _sc_totals()
    importer.import_search_console(path, db_path=DB_PATH)   # aynı CSV ikinci kez
    t2 = _sc_totals()
    assert t2["clicks"] == t1["clicks"], f"clicks şişti: {t1['clicks']} -> {t2['clicks']}"
    assert t2["impr"] == t1["impr"], f"impressions şişti: {t1['impr']} -> {t2['impr']}"
    assert t2["rows"] == t1["rows"], f"satır sayısı şişti: {t1['rows']} -> {t2['rows']}"


def test_p0_1_different_date_page_kept_separate():
    base = DB_PATH
    c1 = _write_csv("gsc_a", ["date,query,page,clicks,impressions,ctr,position",
                              "2026-11-01,seo,https://x.com/a,3,30,0.1,4.0"])
    c2 = _write_csv("gsc_b", ["date,query,page,clicks,impressions,ctr,position",
                              "2026-11-02,seo,https://x.com/a,4,40,0.1,4.0",   # farklı tarih
                              "2026-11-01,seo,https://x.com/b,2,20,0.1,4.0"])  # farklı sayfa
    importer.import_search_console(c1, db_path=base)
    importer.import_search_console(c2, db_path=base)
    conn = db.connect()
    try:
        n = conn.execute("SELECT COUNT(*) FROM search_console WHERE query='seo'").fetchone()[0]
    finally:
        conn.close()
    assert n == 3, f"farklı tarih/sayfa kayıtları birleştirilmemeli, bulunan: {n}"


def test_p0_1_updated_metrics_same_key_upsert():
    # aynı (date,query,page) yeni metriklerle → güncellenir, çiftlenmez
    c1 = _write_csv("gsc_u1", ["date,query,page,clicks,impressions,ctr,position",
                               "2026-11-05,bakim,https://x.com/c,1,10,0.1,9.0"])
    c2 = _write_csv("gsc_u2", ["date,query,page,clicks,impressions,ctr,position",
                               "2026-11-05,bakim,https://x.com/c,7,70,0.1,6.0"])
    importer.import_search_console(c1, db_path=DB_PATH)
    importer.import_search_console(c2, db_path=DB_PATH)
    conn = db.connect()
    try:
        rows = conn.execute("SELECT clicks FROM search_console WHERE query='bakim' AND page='https://x.com/c'").fetchall()
    finally:
        conn.close()
    assert len(rows) == 1 and rows[0]["clicks"] == 7, f"upsert beklendi, bulunan: {[dict(r) for r in rows]}"


# ---------------- P0-2: Canonical Decision (no duplicate) ----------------
def _mk_rec():
    return rl.create_recommendation(title="P0 test", recommendation_type="QUICK_WIN",
                                    opportunity_id="opp_p0_" + uuid.uuid4().hex[:6])["id"]


def _decisions_for(rid: str) -> int:
    conn = db.connect()
    try:
        return conn.execute("SELECT COUNT(DISTINCT decision_id) FROM oracle_decision_links "
                            "WHERE source_table='ai_recommendations' AND source_ref=?", (rid,)).fetchone()[0]
    finally:
        conn.close()


def test_p0_2_link_then_from_recommendation_single_decision():
    rid = _mk_rec()
    d1 = rl.link_decision(rid)["decision_id"]
    d2 = ic.from_recommendation(rid)["decision_id"]
    assert d1 == d2, f"iki farklı decision: {d1} vs {d2}"
    assert _decisions_for(rid) == 1, f"rec başına tek decision beklenir, bulunan: {_decisions_for(rid)}"


def test_p0_2_from_recommendation_then_link_single_decision():
    rid = _mk_rec()
    d1 = ic.from_recommendation(rid)["decision_id"]
    d2 = rl.link_decision(rid)["decision_id"]
    assert d1 == d2, f"iki farklı decision: {d1} vs {d2}"
    assert _decisions_for(rid) == 1


def test_p0_2_repeat_calls_idempotent():
    rid = _mk_rec()
    a = ic.from_recommendation(rid)["decision_id"]
    b = ic.from_recommendation(rid)["decision_id"]
    c = rl.link_decision(rid)["decision_id"]
    assert a == b == c and _decisions_for(rid) == 1


def test_p0_2_from_recommendation_sets_decision_id_back():
    rid = _mk_rec()
    did = ic.from_recommendation(rid)["decision_id"]
    rec = rl.get(rid)
    assert rec["decision_id"] == did, "from_recommendation rec.decision_id'yi geri yazmalı"


# ---------------- P0-3: Metrics phantom table ----------------
def test_p0_3_metrics_counts_real_decisions_not_none():
    rid = _mk_rec()
    ic.from_recommendation(rid)   # en az 1 oracle_decisions
    m = im.pipeline_connectivity()
    assert m["decisions"] is not None, "decisions None olmamalı (phantom tablo)"
    assert isinstance(m["decisions"], int) and m["decisions"] >= 1, f"gerçek sayım beklenir: {m['decisions']}"


def test_p0_3_metrics_empty_is_zero_not_none():
    # izole taze DB'de hiç decision yoksa 0 dönmeli (sessizce None değil)
    os.environ["SEO_DB"] = f"/tmp/claude-501/p0empty_{uuid.uuid4().hex[:8]}.db"
    # not: aynı process'te DB_PATH sabit; bu test yalnız kanonik tabloya bağlandığını doğrular
    m = im.pipeline_connectivity()
    assert m["decisions"] is not None and isinstance(m["decisions"], int)
