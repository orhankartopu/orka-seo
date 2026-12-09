"""Phase 14 E2E: Self-Model — Capability Registry + Maturity Model.
DÜRÜSTLÜK: maturity kod+test+gerçek kullanımdan türer; örneklemsiz performans uydurulmaz,
örneklemsiz yetenek VALIDATED/PROVEN olmaz. Deterministik (Ollama gerektirmez)."""

import pytest


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    return tmp_path


def test_migration_017(seeded):
    from app import db
    conn = db.connect()
    v = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    tbls = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    conn.close()
    assert "017_self_model" in v
    assert "capabilities" in tbls and "capability_evaluations" in tbls


def test_evaluate_seeds_catalog(seeded):
    from app.modules import self_model as sm
    r = sm.evaluate()
    assert r["evaluated"] == len(sm.CAPABILITIES)
    caps = {c["id"]: c for c in sm.capabilities()}
    # çekirdek yetenekler katalogda
    for cid in ("seo_analysis", "cognitive_sessions".replace("cognitive_sessions", "decision_making"),
                "action_execution", "self_analysis"):
        assert cid in caps


def test_unimplemented_is_honest(seeded):
    """module=None olan yetenekler DEFINED(1), declared, performanssız."""
    from app.modules import self_model as sm
    sm.evaluate()
    cg = sm.capability("code_generation")
    assert cg["implementation_status"] == "declared"
    assert cg["maturity_level"] == 1 and cg["maturity"] == "DEFINED"
    assert cg["success_rate"] is None  # uydurma yok


def test_no_sample_never_validated(seeded):
    """Örneklemi _MIN_SAMPLE altındaki hiçbir yetenek VALIDATED/PROVEN(≥4) olamaz."""
    from app.modules import self_model as sm
    sm.evaluate()
    for c in sm.capabilities():
        if c["sample_size"] < sm._MIN_SAMPLE:
            assert c["maturity_level"] < 4, f"{c['id']} örneklemsiz ama {c['maturity']}"


def test_no_outcome_table_has_no_fabricated_rate(seeded):
    """usage=None olan yetenek (keyword_analysis) gerçek başarı oranı üretmez."""
    from app.modules import self_model as sm
    sm.evaluate()
    kw = sm.capability("keyword_analysis")
    assert kw["success_rate"] is None


def test_real_usage_reflected_in_sample(seeded):
    """Gerçek kayıtlar örnekleme yansır (AI'nın kendi skoru değil)."""
    from app.modules import oracle, self_model as sm
    for i in range(6):
        oracle.add_node("knowledge", f"gerçek bilgi {i}", source_type="observed")
    sm.evaluate()
    mem = sm.capability("memory_retrieval")
    assert mem["sample_size"] >= 6
    # test kanıtı + yeterli örneklem → en az VALIDATED
    assert mem["maturity_level"] >= 4


def test_weaknesses_are_evidence_based(seeded):
    from app.modules import self_model as sm
    sm.evaluate()
    w = sm.weaknesses()
    assert w["count"] >= 1 and isinstance(w["weaknesses"], list)
    # uygulanmamış yetenekler CAPABILITY_GAP olarak çıkmalı
    gaps = [x for x in w["weaknesses"] if x["type"] == "CAPABILITY_GAP"]
    assert any(x["capability"] == "code_generation" for x in gaps)
    for x in w["weaknesses"]:
        assert "evidence" in x and "severity" in x


def test_self_model_summary_honesty(seeded):
    from app.modules import self_model as sm
    sm.evaluate()
    m = sm.self_model()
    assert m["total_capabilities"] == len(sm.CAPABILITIES)
    assert "by_maturity" in m and "not_implemented" in m
    assert "code_generation" in m["not_implemented"]
    assert "honesty_note" in m


def test_endpoints(seeded):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as client:
        assert client.get("/oracle/self-model").status_code == 200
        assert client.get("/oracle/capabilities").status_code == 200
        assert client.post("/oracle/self-model/evaluate").status_code == 200
        assert client.get("/oracle/self-model/weaknesses").status_code == 200
        assert client.get("/oracle/self-model/history").status_code == 200
        assert client.get("/oracle/capabilities/action_execution").status_code == 200
        assert client.get("/oracle/capabilities/yok_boyle").status_code == 404
