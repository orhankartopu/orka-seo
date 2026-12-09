"""SEO Growth OS modulleri: migration, execution, agents, url intelligence (ag gerektirmez)."""

import pytest


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    ts = "2026-11-18T00:00:00Z"
    conn = db.connect()
    conn.execute(
        "INSERT INTO pages(site,domain,url,status,title,meta_description,h1,h1_count,canonical,"
        "word_count,images_total,images_missing_alt,internal_links,issues,crawled_at) "
        "VALUES ('self','x.test','https://x.test/a',200,'WordPress Kurulumu','','WP',1,'https://x.test/a',"
        "400,2,1,3,'[\"2 görselde alt yok\"]',?)", (ts,))
    conn.execute("INSERT INTO search_console(query,page,clicks,impressions,ctr,position,imported_at) "
                 "VALUES ('wordpress kurulumu','https://x.test/a',20,900,0.02,11.0,?)", (ts,))
    conn.commit(); conn.close()
    return tmp_path


def test_migrations_applied(seeded):
    from app import db
    conn = db.connect()
    versions = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    conn.close()
    assert {"001_execution_center", "002_agent_workforce", "003_analysis_provenance"} <= versions


def test_agents_seed(seeded):
    from app import repositories as repo
    from app.modules import agents
    agents.seed()
    keys = {d["key"] for d in repo.agents.list_defs()}
    assert "master" in keys and "technical_seo" in keys
    assert len([k for k in keys if k != "master"]) == 7


def test_agent_routing():
    from app.modules import agents
    assert agents.route("Teknik title sorunlarini duzelt") == "technical_seo"
    assert agents.route("firsat kelimeleri bul") == "keyword_research"
    assert agents.route("rakip analizi yap") == "competitor_analyst"


def test_execution_from_strategy(seeded):
    from app import repositories as repo
    from app.modules import strategy, execution
    strategy.build()
    res = execution.from_strategy()
    assert res["created"] >= 1
    # tekrar calistirinca cogaltmaz
    res2 = execution.from_strategy()
    assert res2["created"] == 0
    board = repo.seo_tasks.board()
    assert len(board["backlog"]) == res["created"]


def test_task_status_flow(seeded):
    from app import repositories as repo
    t = repo.seo_tasks.create({"title": "Test", "impact": 4, "effort": 2, "priority": 6})
    repo.seo_tasks.set_status(t["id"], "in_progress")
    assert repo.seo_tasks.get(t["id"])["status"] == "in_progress"
    with pytest.raises(ValueError):
        repo.seo_tasks.set_status(t["id"], "gecersiz")


def test_url_profile(seeded):
    from app.modules import content, urlintel
    content.analyze_all()
    p = urlintel.profile("https://x.test/a")
    assert p["technical"]["status"] == 200
    assert p["search_console"]["metrics"]["clicks"] == 20
    assert p["links"]  # link sayaclari mevcut
    rows = urlintel.list_urls()
    assert rows and rows[0]["url"] == "https://x.test/a"
