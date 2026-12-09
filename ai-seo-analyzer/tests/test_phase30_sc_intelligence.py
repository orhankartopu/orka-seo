"""Phase 30 Stage 1 — Search Console data integrity & evidence intelligence (izole SEO_DB).

Önce başarısız olacak şekilde yazıldı. Canlı veriye dokunulmaz. Sentetik veri; gerçek SEO sonucu DEĞİL.
"""
import os
import uuid

os.environ.setdefault("SEO_DB", f"/tmp/claude-501/p30_{uuid.uuid4().hex[:8]}.db")

from app import db
from app import repositories as repo
from app.modules import opportunities as opp
from app.modules import opportunity_intel as oi

db.init_db()
_TS = "2026-11-21T00:00:00+00:00"


def _sc(query, page, date, clicks, impressions, position):
    import hashlib
    dk = hashlib.sha256(f"{date or ''}|{query or ''}|{page or ''}".encode()).hexdigest()
    conn = db.connect()
    try:
        conn.execute("INSERT INTO search_console(date,query,page,clicks,impressions,ctr,position,imported_at,dedup_key) "
                     "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(dedup_key) DO UPDATE SET clicks=excluded.clicks,"
                     "impressions=excluded.impressions,position=excluded.position",
                     (date, query, page, clicks, impressions, clicks / impressions if impressions else 0,
                      position, _TS, dk))
        conn.commit()
    finally:
        conn.close()


# ---------------- Clicks propagation + CTR gap (D2) ----------------
def test_1_clicks_in_opportunity_evidence():
    _sc("wordpress seo", None, None, 5, 1000, 12.0)   # yüksek impr, düşük CTR, 2. sayfa
    opp.scan()
    o = [x for x in repo.search_console.opportunities() if x["query"] == "wordpress seo"][0]
    assert o["clicks"] == 5
    inbox = [x for x in opp.list_opportunities() if x["keywords"] == "wordpress seo"]
    assert inbox, "quick_win fırsatı üretilmeli"
    obs = inbox[0]["evidence"]["observed"]
    assert obs["clicks"] == 5 and obs["impressions"] == 1000   # D2: clicks artık evidence'ta
    assert "ctr" in obs


def test_2_analyze_computes_ctr_gap():
    res = oi.analyze()
    item = [x for x in res["opportunities"] if x["target_keyword"] == "wordpress seo"][0]
    # clicks mevcut → ctr_gap faktörü hesaplanır (0 değil)
    assert "ctr_gap" in item["factor_contributions"]
    assert item["factor_contributions"]["ctr_gap"] > 0


def test_3_predicted_clicks_uses_existing_baseline():
    # gözlenen CTR = 5/1000 = 0.005; beklenen (pos 12) ~0.015 → gain ≈ 1000*(0.015-0.005)=10
    res = oi.analyze()
    item = [x for x in res["opportunities"] if x["target_keyword"] == "wordpress seo"][0]
    pi = item["predicted_impact"]
    assert pi["available"] and pi["type"] == "predicted"
    assert 5 <= pi["estimated_value"] <= 20   # baseline clicks dikkate alınıyor (0'dan değil)
    assert "disclaimer" in pi   # tahmin ≠ gerçek


# ---------------- Evidence traceability ----------------
def test_4_opportunity_evidence_traceable_to_sc_rows():
    inbox = [x for x in opp.list_opportunities() if x["keywords"] == "wordpress seo"][0]
    sr = inbox["evidence"]["source_records"]
    assert sr["source_table"] == "search_console" and sr["sc_row_count"] >= 1
    assert sr["sc_dedup_keys"]   # kaynak kayıtlar izlenebilir


def test_5_analyze_passes_through_traceability():
    res = oi.analyze()
    item = [x for x in res["opportunities"] if x["target_keyword"] == "wordpress seo"][0]
    assert item["evidence_traceable"] is True
    assert item["evidence"]["source_records"]["sc_dedup_keys"]


# ---------------- Dimension preservation / NULL vs 0 ----------------
def test_6_different_date_page_separate_rows():
    _sc("seo", "https://x.com/a", "2026-11-01", 2, 50, 10.0)
    _sc("seo", "https://x.com/a", "2026-11-02", 3, 60, 9.0)   # farklı tarih
    _sc("seo", "https://x.com/b", "2026-11-01", 1, 40, 11.0)  # farklı sayfa
    conn = db.connect()
    try:
        n = conn.execute("SELECT COUNT(*) FROM search_console WHERE query='seo'").fetchone()[0]
    finally:
        conn.close()
    assert n == 3


def test_7_reimport_same_row_idempotent():
    before = repo.search_console.dimension_coverage()["rows"]
    _sc("seo", "https://x.com/a", "2026-11-01", 9, 90, 7.0)   # aynı (date,query,page) güncellenir
    after = repo.search_console.dimension_coverage()["rows"]
    assert after == before   # satır çoğalmaz (upsert)
    conn = db.connect()
    try:
        c = conn.execute("SELECT clicks FROM search_console WHERE query='seo' AND page='https://x.com/a' "
                         "AND date='2026-11-01'").fetchone()[0]
    finally:
        conn.close()
    assert c == 9   # güncellendi


def test_8_dimension_coverage_honest():
    cov = repo.search_console.dimension_coverage()
    assert cov["has_page_dimension"] is True   # bazı satırlarda page var
    # query-only satır (page None) da var → with_page < rows
    assert cov["with_page"] < cov["rows"]


# ---------------- Page-level mapping (D3) ----------------
def test_9_page_performance_excludes_missing_page():
    pages = repo.search_console.page_performance()
    assert all(p["page"] for p in pages)   # page None olanlar HARİÇ
    assert any(p["page"] == "https://x.com/a" for p in pages)


def test_10_query_only_data_no_page_opportunity():
    # yalnız query-only (page None) veri → page-level fırsat üretilmez (uydurulmaz)
    os.environ["SEO_DB"] = f"/tmp/claude-501/p30qo_{uuid.uuid4().hex[:8]}.db"
    # not: aynı process; mevcut DB'de page-only kontrolü query_evidence ile
    ev = repo.search_console.query_evidence("wordpress seo")
    assert ev["has_page_dimension"] is False   # bu sorguda page yok
    assert ev["pages"] == []


# ---------------- Missing clicks handling ----------------
def test_11_missing_clicks_lowers_completeness_not_fabricated():
    # clicks olmayan bir fırsat faktörü → ctr_gap hesaplanmaz, data_completeness düşer (sıfırla gizlenmez)
    sc0 = oi.score_opportunity({"impressions": 500, "position": 9.0, "intent": "informational", "effort": 2})
    assert "ctr_gap" not in sc0["factor_contributions"]   # clicks yok → ctr_gap yok
    sc1 = oi.score_opportunity({"impressions": 500, "clicks": 2, "position": 9.0,
                                "intent": "informational", "effort": 2})
    assert "ctr_gap" in sc1["factor_contributions"]
    assert sc1["data_completeness"] > sc0["data_completeness"]


# ---------------- Historical preservation ----------------
def test_12_scan_does_not_delete_sc_rows():
    before = repo.search_console.dimension_coverage()["rows"]
    opp.scan()
    after = repo.search_console.dimension_coverage()["rows"]
    assert after == before   # scan SC kayıtlarını silmez/değiştirmez
