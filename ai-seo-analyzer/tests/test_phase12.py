"""Phase 12 E2E: Project Oracle — change detection (baseline/noise/insufficient),
project memory (dedup/edges/sync), daily brief (honest empty-day), data-quality source types.
Deterministik; Ollama gerektirmez."""

import pytest


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    return tmp_path


def _add_opps(n, start=0):
    from app import db
    conn = db.connect()
    ts = "2026-11-18T00:00:00Z"
    for i in range(start, start + n):
        conn.execute("INSERT INTO opportunities(id,type,title,url,keywords,score,impact,effort,data_confidence,"
                     "evidence,source,status,dedup_key,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (f"op{i}", "keyword", f"Fırsat {i}", f"https://x.test/{i}", "kw", 70, 4, 2, "high", "{}",
                      "keyword", "inbox", f"dk{i}", ts))
    conn.commit(); conn.close()


def test_migration_014(seeded):
    from app import db
    conn = db.connect()
    v = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    tbls = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    conn.close()
    assert "014_project_oracle" in v
    assert {"memory_nodes", "memory_edges", "oracle_metric_snapshots", "oracle_briefs"} <= tbls


def test_change_detection_insufficient_then_detect(seeded):
    from app.modules import oracle as o
    _add_opps(3)
    o.capture_snapshot()  # tek snapshot → insufficient
    d1 = o.detect_changes()
    assert d1["changes"] == [] and "opportunities_inbox" in d1["insufficient_baseline"]
    _add_opps(5, start=3)  # 3 → 8
    o.capture_snapshot()
    d2 = o.detect_changes()
    ch = {c["metric"]: c for c in d2["changes"]}
    assert "opportunities_inbox" in ch
    assert ch["opportunities_inbox"]["direction"] == "INCREASED"
    assert ch["opportunities_inbox"]["source_type"] == "calculated"


def test_noise_reduction(seeded):
    from app.modules import oracle as o
    _add_opps(20)
    o.capture_snapshot()
    _add_opps(1, start=20)  # 20 → 21 = %5 (< %10 eşik, < 5 mutlak) → gürültü
    o.capture_snapshot()
    ch = {c["metric"] for c in o.detect_changes()["changes"]}
    assert "opportunities_inbox" not in ch  # küçük değişim gürültü kabul edildi


def test_memory_dedup_edges_and_sync(seeded):
    from app.modules import oracle as o
    n1 = o.add_node("goal", "Organik trafiği artır", source_type="observed")
    n2 = o.add_node("goal", "Organik trafiği artır", source_type="observed")  # dedup
    assert n1 == n2
    g = o.add_node("milestone", "İlk 10 sayfa optimizasyonu")
    o.add_edge(n1, "HAS_MILESTONE", g)
    rel = o.relationships(n1)
    assert any(r["rel"] == "HAS_MILESTONE" for r in rel["relationships"])
    r = o.sync_memory()
    assert r["project_id"]
    assert o.memory_summary()["nodes"] >= 3


def test_source_types_on_all_insights(seeded):
    from app.modules import oracle as o
    _add_opps(5)
    o.capture_snapshot()
    b = o.daily_brief(store=False)
    allins = b["what_changed"] + b["needs_attention"] + b["new_opportunities"] + b["goal_progress"]
    assert all(i["source_type"] in o.SOURCE_TYPES for i in allins)
    assert b["best_move"]["source_type"] in o.SOURCE_TYPES


def test_daily_brief_honest_empty_day(seeded):
    from app.modules import oracle as o
    b = o.daily_brief(store=False)  # hiç veri yok
    assert "önemli bir değişiklik tespit edilmedi" in b["headline"].lower()
    assert b["best_move"]["kind"] == "none"


def test_overview_and_run(seeded):
    from app.modules import oracle as o
    _add_opps(4)
    ov = o.overview()
    assert ov["status"] == "online" and ov["new_opportunities"] == 4
    assert "source_type" in ov["best_move"]
    run = o.run_intelligence()
    assert run["snapshot"]["captured"] >= 1 and "brief_headline" in run


def test_oracle_endpoints(seeded):
    from app import config, db
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as client:
        assert client.get("/oracle/overview").status_code == 200
        assert client.post("/oracle/intelligence/run").status_code == 200
        assert client.get("/oracle/brief").status_code == 200
        assert client.get("/oracle/changes").status_code == 200
        m = client.get("/oracle/memory")
        assert m.status_code == 200 and "summary" in m.json()
