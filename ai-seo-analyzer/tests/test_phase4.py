"""Phase 4: orchestration, automation, monitoring (ag/model gerektirmeyen kisimlar)."""

import pytest


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    ts = "2026-11-18T00:00:00Z"
    conn = db.connect()
    conn.execute("INSERT INTO pages(site,domain,url,status,title,meta_description,h1,h1_count,canonical,"
                 "word_count,images_total,images_missing_alt,internal_links,issues,crawled_at) "
                 "VALUES ('self','x.test','https://x.test/a',404,'','',' ',0,'',0,0,0,0,'[\"HTTP 404\"]',?)", (ts,))
    conn.commit(); conn.close()
    return tmp_path


def test_migration_007(seeded):
    from app import db
    conn = db.connect()
    v = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    conn.close()
    assert "007_orchestration_automation" in v


def test_orchestration_decompose_fallback(monkeypatch):
    # Model yoksa decompose guvenli fallback (tek uzman) uretmeli
    import asyncio
    from app.modules import orchestration
    from app.ollama_client import OllamaError

    async def boom(*a, **k):
        raise OllamaError("yok")
    monkeypatch.setattr(orchestration, "chat_meta", boom)
    plan = asyncio.run(orchestration.decompose("teknik title sorunlarini duzelt"))
    assert len(plan) == 1 and plan[0]["agent"] == "technical_seo"


def test_automation_seed_and_run(seeded):
    from app.modules import automation
    from app import repositories as repo
    automation.seed()
    rules = automation.list_rules()
    assert len(rules) == 3
    # teknik sorun kurali: 404 sayfasi -> gorev
    tech_rule = next(r for r in rules if r["trigger"] == "technical_issue")
    res = automation.run_rule(tech_rule)
    assert res["created"] >= 1
    assert len(repo.seo_tasks.list()) >= 1
    # calisma kaydi
    assert len(automation.runs()) >= 1


def test_automation_toggle(seeded):
    from app.modules import automation
    automation.seed()
    rid = automation.list_rules()[0]["id"]
    automation.toggle(rid, False)
    assert automation.list_rules()[0]["enabled"] == 0


@pytest.mark.anyio
async def test_monitoring_overview(seeded):
    from app.modules import monitoring
    m = await monitoring.overview()
    assert m["seo_service"]["up"] is True
    assert "counts" in m["database"]
    assert "ölçülmüyor" in m["memory"]  # durust: olculmeyen metrik
