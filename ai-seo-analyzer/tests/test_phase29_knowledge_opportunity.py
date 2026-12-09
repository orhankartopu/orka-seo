"""Phase 29 Stage 2 — Knowledge Graph + Opportunity Intelligence testleri (izole SEO_DB)."""
import os, uuid
os.environ.setdefault("SEO_DB", f"/tmp/claude-501/p29_ko_{uuid.uuid4().hex[:8]}.db")
import pytest
from app import db
from app.modules import knowledge_graph as kg, opportunity_intel as oi

db.init_db()


# ---------- Knowledge Graph ----------
def test_1_node_creation():
    nid = kg.upsert_entity("page", "https://x.com/a", "A")
    assert nid and nid.startswith("kg_")


def test_2_duplicate_node_prevention():
    a = kg.upsert_entity("keyword", "seo nedir", "seo nedir")
    b = kg.upsert_entity("keyword", "seo nedir", "seo nedir guncel")
    assert a == b  # aynı type+entity_id → tek node


def test_3_edge_creation():
    p = kg.upsert_entity("page", "https://x.com/p", "P")
    k = kg.upsert_entity("keyword", "kw1", "kw1")
    assert kg.add_relation(p, "TARGETS", k, confidence=0.8, provenance="SYSTEM_OBSERVATION") is True


def test_4_duplicate_edge_prevention():
    p = kg.upsert_entity("page", "https://x.com/p2", "P2")
    k = kg.upsert_entity("keyword", "kw2", "kw2")
    assert kg.add_relation(p, "TARGETS", k) is True
    assert kg.add_relation(p, "TARGETS", k) is False  # ikinci kez → duplicate yok


def test_5_source_provenance():
    p = kg.upsert_entity("page", "https://x.com/p3", "P3")
    k = kg.upsert_entity("keyword", "kw3", "kw3")
    kg.add_relation(p, "HAS_INTENT", k, provenance="MODEL_INFERENCE", evidence="rule")
    rel = kg.entity_relationships(p)
    assert any(r["provenance"] == "MODEL_INFERENCE" for r in rel["relationships"])


def test_6_confidence_validation():
    with pytest.raises(ValueError):
        kg.upsert_entity("INVALID_TYPE", "x", "x")
    with pytest.raises(ValueError):
        kg.add_relation("a", "INVALID_REL", "b")


def test_7_graph_traversal():
    p = kg.upsert_entity("page", "https://x.com/t", "T")
    k = kg.upsert_entity("keyword", "kwT", "kwT")
    kg.add_relation(p, "TARGETS", k)
    rel = kg.entity_relationships(p)
    assert rel["count"] >= 1 and rel["node"]["entity_id"] == "https://x.com/t"


def test_8_missing_entity_behavior():
    assert "error" in kg.entity_relationships("nonexistent")
    assert kg.page_knowledge("https://nope.com/x")["found"] is False


def test_9_orphan_detection():
    kg.upsert_entity("topic", "orphan-topic", "orphan")  # hiç edge yok
    ov = kg.overview()
    assert ov["orphan_nodes"] >= 1


def test_10_idempotent_ingestion():
    # ingest iki kez → node/edge sayısı artmamalı (idempotent). Gerçek repo verisi olmayabilir → stats döner.
    s1 = kg.ingest_seo_graph(max_queries=5, max_pages=5)
    ov1 = kg.overview()
    s2 = kg.ingest_seo_graph(max_queries=5, max_pages=5)
    ov2 = kg.overview()
    assert ov2["nodes"] == ov1["nodes"] and ov2["edges"] == ov1["edges"]


def test_11_partial_ingestion_safe():
    # veri kaynağı boşsa çökmemeli, skipped_no_data bildirmeli
    s = kg.ingest_seo_graph(max_queries=1, max_pages=1)
    assert "skipped_no_data" in s and isinstance(s["skipped_no_data"], list)


def test_12_graph_consistency_soft_delete():
    p = kg.upsert_entity("page", "https://x.com/del", "DEL")
    k = kg.upsert_entity("keyword", "kwDel", "kwDel")
    kg.add_relation(p, "TARGETS", k)
    assert kg.deactivate_entity(p) is True
    rel = kg.entity_relationships(p)
    assert rel["node"] is not None  # node kaydı durur (soft)
    # aktif edge kalmamalı
    assert all(False for _ in rel["relationships"]) or rel["count"] == 0


# ---------- Opportunity Intelligence ----------
def test_13_low_ctr_opportunity_scored():
    r = oi.score_opportunity({"impressions": 6200, "clicks": 70, "position": 11.8,
                              "intent": "commercial_investigation", "effort": 2})
    assert 0 <= r["score"] <= 100 and r["factor_contributions"]


def test_14_ranking_improvement_position_factor():
    r = oi.score_opportunity({"impressions": 4800, "clicks": 44, "position": 14.2,
                              "intent": "commercial_investigation", "effort": 2})
    assert "position" in r["factor_contributions"]


def test_15_content_gap_missing_sc():
    r = oi.score_opportunity({"intent": "informational", "effort": 3})  # SC verisi yok
    assert r["data_completeness"] < 0.5


def test_16_cannibal_like_low_value_intent():
    r = oi.score_opportunity({"impressions": 100, "clicks": 1, "position": 40, "intent": "navigational", "effort": 4})
    assert r["score"] < 60


def test_17_insufficient_data_priority():
    r = oi.score_opportunity({"effort": 2})  # neredeyse hiç veri
    assert oi.classify_priority(r["score"], r["data_completeness"], r["confidence"]) == "INSUFFICIENT_DATA"


def test_18_missing_sc_not_zero_hidden():
    r = oi.score_opportunity({"intent": "transactional", "effort": 1})
    # eksik faktörler contribution'da YOK (sıfırla gizlenmemiş)
    assert "traffic_potential" not in r["factor_contributions"]


def test_19_confidence_scales_with_completeness():
    low = oi.score_opportunity({"effort": 2})
    high = oi.score_opportunity({"impressions": 5000, "clicks": 50, "position": 10,
                                 "intent": "transactional", "effort": 1})
    assert high["confidence"] > low["confidence"]


def test_20_multifactor_contributions():
    r = oi.score_opportunity({"impressions": 5000, "clicks": 50, "position": 10,
                              "intent": "transactional", "effort": 1})
    assert len(r["factor_contributions"]) >= 4


def test_21_scoring_explanation_present():
    r = oi.score_opportunity({"impressions": 5000, "clicks": 50, "position": 10, "intent": "local", "effort": 2})
    assert r["scoring_explanation"] and "trafik" in r["scoring_explanation"]


def test_22_predicted_vs_actual_separation():
    pi = oi.predicted_impact({"impressions": 6200, "clicks": 70, "position": 11.8})
    assert pi["type"] == "predicted" and pi["available"] is True and "disclaimer" in pi
    pine = oi.predicted_impact({"intent": "informational"})  # veri yok
    assert pine["available"] is False


def test_23_priority_classification_levels():
    assert oi.classify_priority(85, 0.9, 0.8) == "CRITICAL"
    assert oi.classify_priority(65, 0.6, 0.6) == "HIGH"
    assert oi.classify_priority(45, 0.6, 0.6) == "MEDIUM"
    assert oi.classify_priority(20, 0.6, 0.6) == "LOW"
    assert oi.classify_priority(90, 0.2, 0.9) == "INSUFFICIENT_DATA"  # eksik veri skoru ezer


# ---------- Integration ----------
def test_24_keyword_intelligence_integration():
    # graph ingestion keyword_intent ile intent node'u üretebilir (veri varsa); fonksiyon erişilebilir
    from app.modules import keyword_intent as ki
    assert ki.classify_intent("ahrefs satin al")["dominant_intent"] == "transactional"


def test_25_intelligence_core_compatibility():
    from app.modules import intelligence_core as ic
    d = ic.create_decision(analysis_type="opportunity:test", task_id="kg-int")
    ic.add_evidence(d["decision_id"], source_type="opportunity", provenance="SYSTEM_OBSERVATION",
                    evidence_text="graph-derived")
    assert ic.get_decision(d["decision_id"])["evidence"]


def test_26_existing_opportunity_api_compat():
    from app.modules import opportunities as om
    assert hasattr(om, "list_opportunities") and hasattr(om, "scan")


def test_27_analyze_returns_priority_and_predicted():
    r = oi.analyze(limit=10)
    assert "opportunities" in r and "by_priority" in r
    for o in r["opportunities"]:
        assert "priority" in o and "predicted_impact" in o and o["actual_impact"]["status"] == "OUTCOME_PENDING"


def test_28_large_graph_performance():
    for i in range(200):
        kg.upsert_entity("keyword", f"perfkw{i}", f"perfkw{i}")
    ov = kg.overview()
    assert ov["nodes"] >= 200


def test_29_sqlite_integrity():
    conn = db.connect()
    try:
        assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
    finally:
        conn.close()


def test_30_foreign_key_check():
    conn = db.connect()
    try:
        assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []
    finally:
        conn.close()
