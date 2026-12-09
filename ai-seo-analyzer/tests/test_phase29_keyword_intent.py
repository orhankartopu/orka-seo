"""Phase 29 Stage 3 — Keyword & Intent Intelligence 2.0 unit testleri.

Clustering testleri use_semantic=False ile çalışır (Ollama bağımlılığı/flaky olmasın); semantic yol
ayrıca fallback testinde doğrulanır.
"""
import os, uuid
os.environ.setdefault("SEO_DB", f"/tmp/claude-501/p29_ki_{uuid.uuid4().hex[:8]}.db")
from app import db
from app.modules import keyword_intent as ki, keywords2

db.init_db()


def test_1_same_intent_clustering():
    # lexical olarak örtüşen aynı-niyet sorgular (semantic kapalı fallback'te bile birleşmeli)
    items = [{"query": "seo danismanligi"}, {"query": "seo danismanligi hizmeti"}]
    cl = ki.cluster_queries(items, use_semantic=False, sim_threshold=0.45)
    assert cl[0] == cl[1]  # yüksek lexical örtüşme + uyumlu niyet → aynı küme


def test_2_different_intent_not_clustered():
    # benzer kelime ama farklı niyet → aynı kümeye konmamalı
    items = [{"query": "ahrefs fiyatlari"}, {"query": "ahrefs satin al"}]
    cl = ki.cluster_queries(items, use_semantic=False, sim_threshold=0.45)
    assert cl[0] != cl[1]


def test_3_turkish_classification():
    assert ki.classify_intent("istanbul seo ajansi")["dominant_intent"] == "local"
    assert ki.classify_intent("ahrefs satin al")["dominant_intent"] == "transactional"
    assert ki.classify_intent("seo nedir")["dominant_intent"] == "informational"


def test_4_english_classification():
    assert ki.classify_intent("what is seo")["dominant_intent"] == "informational"
    assert ki.classify_intent("buy ahrefs subscription")["dominant_intent"] == "transactional"
    assert ki.classify_intent("seo agency new york")["dominant_intent"] == "local"


def test_5_mixed_intent():
    r = ki.classify_intent("wordpress seo")   # sinyal yok → mixed
    assert r["dominant_intent"] == "mixed"
    assert r["uncertainty"]


def test_6_insufficient_data_cannibal():
    r = ki.cannibalization_risk("nadir", [
        {"url": "/a/", "intent": "informational", "clicks": 0, "impressions": 3, "position": 55},
        {"url": "/b/", "intent": "informational", "clicks": 0, "impressions": 2, "position": 60}])
    assert r["risk_level"] == "INSUFFICIENT_DATA"


def test_7_cannibal_false_positive_control():
    # farklı niyet → HIGH DEĞİL (MEDIUM); kör HIGH vermemeli
    r = ki.cannibalization_risk("seo danismanligi", [
        {"url": "/seo-danismanligi/", "intent": "commercial_investigation", "clicks": 16, "impressions": 3800, "position": 19},
        {"url": "/paketler/", "intent": "transactional", "clicks": 5, "impressions": 400, "position": 30}])
    assert r["risk_level"] == "MEDIUM"


def test_8_multiple_urls_same_query_high():
    r = ki.cannibalization_risk("wordpress seo", [
        {"url": "/a/", "intent": "informational", "clicks": 40, "impressions": 3000, "position": 8},
        {"url": "/b/", "intent": "informational", "clicks": 35, "impressions": 2800, "position": 9}])
    assert r["risk_level"] == "HIGH" and r["dominant_url"] == "/a/"


def test_9_missing_sc_data_single_url():
    r = ki.cannibalization_risk("x", [{"url": "/only/", "intent": "informational", "clicks": 0, "impressions": 0, "position": None}])
    assert r["risk_level"] == "LOW"  # tek URL → rekabet yok


def test_10_semantic_off_fallback_works():
    items = [{"query": "seo nedir"}, {"query": "seo nasil yapilir"}, {"query": "istanbul seo ajansi"}]
    cl = ki.cluster_queries(items, use_semantic=False, sim_threshold=0.45)
    assert len(cl) == 3 and isinstance(cl[0], int)  # çöküş yok, geçerli id


def test_11_embedding_error_fallback(monkeypatch):
    monkeypatch.setattr(ki, "_embed_batch", lambda qs: None)  # embedding yok
    cl = ki.cluster_queries([{"query": "seo danismanligi"}, {"query": "seo danismanligi hizmeti"}],
                            use_semantic=True, sim_threshold=0.45)
    assert cl[0] == cl[1]  # embedding None → lexical fallback ile yine çalışır


def test_12_large_keyword_list():
    items = [{"query": f"keyword ornegi {i}"} for i in range(120)]
    cl = ki.cluster_queries(items, use_semantic=False)
    assert len(cl) == 120  # çöküş yok


def test_13_deterministic_same_input():
    a = ki.classify_intent("ahrefs fiyatlari")
    b = ki.classify_intent("ahrefs fiyatlari")
    assert a == b
    q = [{"query": "seo nedir"}, {"query": "seo ne demek"}]
    assert ki.cluster_queries(q, use_semantic=False) == ki.cluster_queries(q, use_semantic=False)


def test_14_source_and_evidence():
    r = ki.classify_intent("ahrefs fiyatlari")
    assert r["source"] == "deterministic_rules"
    assert r["dominant_intent"] == "commercial_investigation"
    assert any("fiyat" in e for e in r["evidence"])


def test_15_stage1_backward_compat():
    # eski keywords2 API bozulmadı
    assert keywords2.classify_intent("seo nedir") in ("bilgilendirici", "ticari", "karma")
    from app.modules import intelligence_core as icore
    assert hasattr(icore, "create_decision")  # Stage 1 intact
