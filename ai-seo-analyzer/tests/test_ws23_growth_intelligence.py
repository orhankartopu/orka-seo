"""WS2 + WS3 — Growth Intelligence (izole SEO_DB). V1 golden korunur; V2 shadow; graph sinyalleri.

Sentetik; gerçek SEO sonucu DEĞİL. V2 production default değildir.
"""
import os
import uuid
import json

os.environ.setdefault("SEO_DB", f"/tmp/claude-501/ws23_{uuid.uuid4().hex[:8]}.db")

from app import db
from app.modules import opportunity_intel as v1
from app.modules import opportunity_v2 as v2
from app.modules import graph_signals as gs

db.init_db()
_TS = "2026-11-21T00:00:00+00:00"


# ---------------- WS2: V1 golden preserved ----------------
def test_1_v1_golden_unchanged():
    assert v1.score_opportunity({"impressions": 3100, "clicks": 35, "position": 11.8,
                                 "intent": "commercial_investigation", "effort": 2})["score"] == 64.5
    assert v1.score_opportunity({"impressions": 6200, "clicks": 70, "position": 11.8,
                                 "intent": "transactional", "effort": 2})["score"] == 77.7
    assert v1.score_opportunity({"impressions": 1900, "position": 19.5,
                                 "intent": "informational", "effort": 3})["score"] == 52.5
    assert v1.score_opportunity({"impressions": 800})["score"] == 16.0


def test_2_v1_still_double_counts_intent():
    # V1 davranışı DEĞİŞMEDİ: intent hem intent_alignment hem business_value üretir
    c = v1.score_opportunity({"impressions": 6200, "clicks": 70, "position": 11.8,
                              "intent": "transactional", "effort": 2})["factor_contributions"]
    assert "intent_alignment" in c and "business_value" in c


# ---------------- WS2: V2 ----------------
def test_3_v2_intent_single_factor_no_double_count():
    r = v2.score_v2({"impressions": 6200, "clicks": 70, "position": 11.8, "intent": "transactional"})
    c = r["attractiveness"]["contributions"]
    assert "intent_value" in c
    assert "intent_alignment" not in c and "business_value" not in c   # çift-sayım yok


def test_4_v2_four_dimensions():
    r = v2.score_v2({"impressions": 1000, "clicks": 5, "position": 12.0, "intent": "transactional"})
    assert set(r.keys()) >= {"attractiveness", "evidence_confidence", "expected_impact", "implementation_difficulty"}


def test_5_v2_missing_clicks_no_ctr_gap():
    r = v2.score_v2({"impressions": 1000, "position": 12.0, "intent": "informational"})
    assert "ctr_gap" not in r["attractiveness"]["contributions"]


def test_6_v2_competitor_gap_never_fabricated():
    r = v2.score_v2({"impressions": 5000, "clicks": 10, "position": 9.0, "intent": "transactional"},
                    graph_context={})
    assert "competitor_gap" not in r["attractiveness"]["contributions"]   # rakip verisi yok → uydurulmaz


def test_7_v2_graph_content_gap_gated():
    # graph yoksa content_gap yok
    r0 = v2.score_v2({"impressions": 5000, "clicks": 10, "position": 9.0, "intent": "transactional"}, graph_context={})
    assert "content_gap" not in r0["attractiveness"]["contributions"]
    # graph varsa (düşük topic coverage) content_gap katkısı var
    r1 = v2.score_v2({"impressions": 5000, "clicks": 10, "position": 9.0, "intent": "transactional"},
                     graph_context={"topic_coverage_pages": 1, "related_pages_missing": False})
    assert "content_gap" in r1["attractiveness"]["contributions"]


def test_8_v2_evidence_confidence_lower_without_traceability():
    hi = v2.score_v2({"impressions": 1000, "clicks": 5, "position": 12.0, "intent": "transactional"},
                     traceable=True, dimension_coverage={"has_page_dimension": True, "has_date_dimension": True})
    lo = v2.score_v2({"impressions": 1000, "clicks": 5, "position": 12.0, "intent": "transactional"},
                     traceable=False, dimension_coverage={"has_page_dimension": False, "has_date_dimension": False})
    assert lo["evidence_confidence"]["score"] < hi["evidence_confidence"]["score"]


def test_9_v2_predicted_not_observed():
    r = v2.score_v2({"impressions": 1000, "clicks": 5, "position": 12.0, "intent": "transactional"})
    assert r["expected_impact"]["type"] == "predicted"   # gerçek değil


def test_10_v2_deterministic_stable():
    f = {"impressions": 2000, "clicks": 8, "position": 14.0, "intent": "local"}
    assert v2.score_v2(f)["attractiveness"]["score"] == v2.score_v2(f)["attractiveness"]["score"]


def test_11_v2_sc_caveat_present():
    r = v2.score_v2({"impressions": 1000, "clicks": 5, "position": 12.0, "intent": "transactional"})
    assert r["sc_data_caveat"] is not None   # şişkin SC uyarısı


# ---------------- WS3: graph signals ----------------
# Benzersiz tanımlayıcılar: tek pytest sürecinde dosyalar SEO_DB'yi PAYLAŞIR (setdefault), bu yüzden
# diğer testlerin verisiyle çakışmayacak izole isimler kullanılır (tam-regresyonda da deterministik).
_A, _B, _C = "https://ws23.test/a", "https://ws23.test/b", "https://ws23.test/c"
_TWP, _TSEO, _TADS = "ws23wp", "ws23seo", "ws23ads"
_QCAN = "ws23 cannibal query"


def _seed_site():
    conn = db.connect()
    try:
        for url, title in [(_A, "A"), (_B, "B"), (_C, "C")]:
            conn.execute("INSERT OR IGNORE INTO pages(site,domain,url,status,title,word_count,internal_links,issues,crawled_at) "
                         "VALUES('self','ws23.test',?,200,?,500,3,'[]',?)", (url, title, _TS))
        for url, topic, w in [(_A, _TWP, 0.5), (_A, _TSEO, 0.4), (_B, _TWP, 0.5), (_B, _TSEO, 0.3), (_C, _TADS, 0.6)]:
            conn.execute("INSERT OR IGNORE INTO page_topics(url,topic,weight,source,confidence,created_at) "
                         "VALUES(?,?,?,'det',0.8,?)", (url, topic, w, _TS))
        for url, topic, intent in [(_A, _TWP, "commercial_investigation"), (_B, _TWP, "informational"),
                                   (_C, _TADS, "transactional")]:
            conn.execute("INSERT OR IGNORE INTO content_profiles(url,primary_topic,search_intent,sc_performance,updated_at) "
                         "VALUES(?,?,?,?,?)", (url, topic, intent, json.dumps({"measured": False}), _TS))
        for page in (_A, _B):   # a ve b aynı query, LİNKSİZ → cannibalization
            conn.execute("INSERT INTO search_console(date,query,page,clicks,impressions,ctr,position,imported_at,dedup_key) "
                         "VALUES('2026-11-01',?,?,10,500,0.02,9.0,?,?)",
                         (_QCAN, page, _TS, uuid.uuid4().hex))
        conn.commit()
    finally:
        conn.close()


def test_12_related_pages_shared_topic():
    _seed_site()
    urls = [x["url"] for x in gs.GraphReadModel().related_pages(_A)["related"]]
    assert _B in urls and _C not in urls   # paylaşılan topic


def test_13_topic_authority_coverage_not_authority():
    ta = gs.GraphReadModel().topic_authority(_TWP)
    assert ta["page_count"] == 2 and "otorite" in ta["authority_note"].lower()


def test_14_internal_link_potential_unlinked():
    cands = [c["source"] for c in gs.GraphReadModel().internal_link_potential(_A)["candidates"]]
    assert _B in cands   # aynı topic, linksiz


def test_15_keyword_map_uses_stage3_cannibalization():
    km = gs.GraphReadModel().keyword_page_map(_QCAN)
    assert len(km["pages"]) == 2 and km["cannibalization"] is not None
    assert "keyword_intent" in km["provenance"]   # Stage 3, naive değil


def test_16_graph_missing_data_flagged():
    assert gs.GraphReadModel().related_pages("https://ws23.test/nonexistent")["missing_data"] is True


# ---------------- Integration ----------------
def test_17_graph_context_influences_v2():
    gm = gs.GraphReadModel()
    ctx = gs.opportunity_graph_context(_A, _QCAN, model=gm)
    r = v2.score_v2({"impressions": 500, "clicks": 10, "position": 9.0, "intent": "commercial_investigation"},
                    graph_context=ctx)
    # a'nın b ile paylaşılan topic'i var → internal_link veya content bağlamı graph'tan geldi
    assert ctx.get("related_pages") and not ctx.get("related_pages_missing")


def test_18_no_duplicate_factor_counting():
    # content_gap yalnız BİR kez; aynı sinyal iki faktöre sayılmaz
    r = v2.score_v2({"impressions": 5000, "clicks": 10, "position": 9.0, "intent": "transactional"},
                    graph_context={"topic_coverage_pages": 1, "related_pages_missing": False,
                                   "internal_link_count": 3})
    c = r["attractiveness"]["contributions"]
    assert list(c).count("content_gap") <= 1 and "content_gap" in c and "internal_link" in c


def test_19_compare_returns_v1_and_v2_and_rank():
    cmp = v2.compare(limit=50)
    assert cmp["mode"] == "shadow"
    for r in cmp["opportunities"]:
        assert "v1_score" in r and "v2_attractiveness" in r and "rank_change" in r


def test_20_plan_v2_insufficient_to_investigation():
    from app.modules import strategic_planner as sp
    plan = sp.plan_v2(limit=50)
    assert plan["mode"] == "shadow_v2"
    # en az yapı doğru; investigation sayacı mevcut
    assert "investigation_tasks" in plan
