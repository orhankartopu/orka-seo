"""ORACLE ONE — Mission 36: GEO benchmark + KPI tests (izole SEO_DB).

Sabit soru seti, idempotent seed, ölçüm sınıfı dürüstlüğü (local_simulation ≠ dış görünürlük),
KPI baseline dürüst statüleri (SEEDED_DATA / BASELINE_UNAVAILABLE / INSUFFICIENT_DATA),
ve GEO simülasyonunun KISA ömürlü (lock üretmeyen) yazımı.
"""
import asyncio
import os
import uuid

os.environ.setdefault("SEO_DB", f"/tmp/claude-501/geokpi_{uuid.uuid4().hex[:8]}.db")

from app import db
from app.modules import geo_benchmark as geo, kpi, model_router as mr

db.init_db()


def _run(coro):
    return asyncio.run(coro)


def test_1_migration_036_tables():
    conn = db.connect()
    try:
        tabs = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert {"geo_questions", "geo_measurements"} <= tabs
    finally:
        conn.close()


def test_2_seed_idempotent():
    r1 = geo.seed_questions()
    assert r1["seeded"] == 25 and r1["total_defined"] == 25
    r2 = geo.seed_questions()
    assert r2["seeded"] == 0  # idempotent
    assert len(geo.list_questions(limit=100)) == 25


def test_3_classes_defined():
    assert geo.MEASUREMENT_CLASSES == ["local_simulation", "external_observation", "verified_citation"]


def test_4_summary_external_not_measured_by_default():
    geo.seed_questions()
    s = geo.summary()
    assert s["geo_visibility_status"] == "NOT_MEASURED_EXTERNALLY"
    assert s["external_observation_available"] is False


def test_5_local_simulation_is_not_external_visibility(monkeypatch):
    geo.seed_questions()
    async def fake_reason(prompt, *, system=None, task="x", installed=None):
        # marka içeren örnek cevap
        return {"ok": True, "text": "Orhan Kartopu bu konuda hizmet verebilir.", "model": "qwen2.5:3b",
                "duration_ms": 1, "routing": {}}
    monkeypatch.setattr(mr, "available_models", lambda: {"ok": True, "models": ["qwen2.5:3b"]})
    monkeypatch.setattr(mr, "reason", fake_reason)
    res = _run(geo.run_local_simulation(limit=3))
    assert res["measured"] == 3
    assert res["class"] == "local_simulation"
    # caveat yerel modelin dış görünürlük OLMADIĞINI belirtir (Türkçe lower() tuzaklarından kaçın: "model" ara)
    assert "model" in res["caveat"].lower()
    # ölçümler local_simulation sınıfında; dış görünürlük DEĞİL
    conn = db.connect()
    try:
        n_local = conn.execute("SELECT COUNT(*) FROM geo_measurements WHERE measurement_class='local_simulation'").fetchone()[0]
        n_ext = conn.execute("SELECT COUNT(*) FROM geo_measurements WHERE measurement_class='external_observation'").fetchone()[0]
    finally:
        conn.close()
    assert n_local >= 3 and n_ext == 0


def test_6_local_simulation_honest_error_when_ollama_off(monkeypatch):
    geo.seed_questions()
    monkeypatch.setattr(mr, "available_models", lambda: {"ok": False, "models": [], "error": "down"})
    res = _run(geo.run_local_simulation(limit=3))
    assert res["measured"] == 0 and "error" in res  # sahte sonuç YOK


def test_7_external_observation_flips_status():
    geo.seed_questions()
    q = geo.list_questions(limit=1)[0]
    geo.record_external_observation(question_id=q["id"], source_model="perplexity",
                                    answer="...", brand_mention=True, citation=True)
    s = geo.summary()
    assert s["external_observation_available"] is True
    assert s["geo_visibility_status"] == "MEASURED (external)"


def test_8_concurrency_safe_short_writes(monkeypatch):
    """GEO simülasyonu açık transaction tutmamalı: her ölçüm sırasında başka bağlantı yazabilmeli."""
    geo.seed_questions()
    wrote_during = {"ok": False}
    async def fake_reason(prompt, *, system=None, task="x", installed=None):
        # model çağrısı sırasında (geo loop ortasında) başka bir bağlantı yazabiliyor mu?
        c = db.connect()
        try:
            c.execute("INSERT INTO audit_log(category,action,ref_type,ref_id,actor,detail,created_at) "
                      "VALUES ('system','concurrent_probe',NULL,NULL,'test','x',datetime('now'))")
            c.commit()
            wrote_during["ok"] = True
        finally:
            c.close()
        return {"ok": True, "text": "cevap", "model": "qwen2.5:3b", "duration_ms": 1, "routing": {}}
    monkeypatch.setattr(mr, "available_models", lambda: {"ok": True, "models": ["qwen2.5:3b"]})
    monkeypatch.setattr(mr, "reason", fake_reason)
    _run(geo.run_local_simulation(limit=2))
    assert wrote_during["ok"] is True  # GEO loop açık yazma transaction'ı TUTMUYOR


def test_10_geo_metrics_model_separates_classes(monkeypatch):
    """Mission 40: GEO ölçüm modeli sınıf-bazlı; local-sim dış görünürlük olarak sunulmaz."""
    geo.seed_questions()
    m = geo.metrics()
    # yapısal: sınıflar ayrı, tanımlar ve local-sim disclaimer mevcut (sınıflar KARIŞTIRILMAZ)
    assert set(m["per_class"].keys()) == set(geo.MEASUREMENT_CLASSES)
    assert "brand_mention_rate" in m["definitions"] and "verified_citation_rate" in m["definitions"]
    assert "local_simulation_disclaimer" in m
    assert m["external_brand_visibility"] in ("NOT_MEASURED_EXTERNAL",
                                              "see per_class external_observation/verified_citation")
    # dış gözlem ekleyince external ölçülür hale gelir (record→measured geçişi)
    q = geo.list_questions(limit=1)[0]
    geo.record_external_observation(question_id=q["id"], source_model="perplexity",
                                    answer="orhankartopu.com önerilir", brand_mention=True, citation=True)
    m2 = geo.metrics()
    assert m2["external_sample_total"] >= 1
    assert m2["per_class"]["external_observation"]["brand_mention_rate"] is not None


def test_9_kpi_baseline_honest_statuses():
    geo.seed_questions()
    b = kpi.baseline()
    g = b["groups"]
    # SC seeded (source/date NULL) → SEEDED_DATA; trend BASELINE_UNAVAILABLE
    assert g["seo"]["trend_vs_prev_period"]["status"] == "BASELINE_UNAVAILABLE"
    # GEO dış ölçüm yoksa external NOT_MEASURED
    assert g["geo"]["brand_mention_rate_external"]["status"] in ("NOT_MEASURED_EXTERNALLY", "measured")
    # gerçek deneyim 0 → öğrenme kanıtlanmamış
    assert g["oracle_intelligence"]["real_experience_count"]["value"] == 0
    assert "data_honesty" in b
