"""Phase 6: opportunities, rule engine, data quality, content performance (ag gerektirmeyen)."""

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
                 "VALUES ('self','x.test','https://x.test/a',200,'T','','H',1,'',500,1,1,2,'[\"2 görselde alt yok\"]',?)", (ts,))
    for q, cl, im, pos in [("wordpress kurulumu", 20, 2500, 12.0), ("seo danismanligi", 3, 1200, 19.0)]:
        conn.execute("INSERT INTO search_console(query,clicks,impressions,ctr,position,imported_at) VALUES (?,?,?,?,?,?)",
                     (q, cl, im, 0.01, pos, ts))
    conn.commit(); conn.close()
    return tmp_path


def test_migration_009(seeded):
    from app import db
    conn = db.connect()
    v = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    conn.close()
    assert "009_opportunities_rules_engine" in v


def test_opportunity_scan_and_dedup(seeded):
    from app.modules import opportunities
    r1 = opportunities.scan()
    assert r1["created"] >= 1
    r2 = opportunities.scan()  # tekrar -> duplicate
    assert r2["created"] == 0 and r2["skipped_duplicate"] >= 1
    ops = opportunities.list_opportunities()
    # skor deterministik ve bilesenli
    assert all("components" in o["evidence"] for o in ops)
    assert all(0 <= o["score"] <= 100 for o in ops)


def test_opportunity_act_create_task(seeded):
    from app.modules import opportunities
    from app import repositories as repo
    opportunities.scan()
    oid = opportunities.list_opportunities()[0]["id"]
    res = opportunities.act(oid, "create_task")
    assert res["ok"] and repo.seo_tasks.get(res["task_id"])
    # fırsat artık inbox'ta degil
    assert opportunities.get(oid)["status"] == "task_created"


def test_rule_engine_conditions(seeded):
    from app.modules import rule_engine
    r = rule_engine.create("Yüksek gösterim", "keyword_opportunity",
                           [{"field": "impressions", "op": "gt", "value": 1000}], "create_notification",
                           requires_approval=False, cooldown_sec=0)
    ok = rule_engine.run(r["id"], {"impressions": 3000, "title": "x"})
    assert ok["status"] == "executed" and ok["matched"]
    no = rule_engine.run(r["id"], {"impressions": 500})
    assert no["status"] == "no_match"


def test_rule_engine_cooldown(seeded):
    from app.modules import rule_engine
    r = rule_engine.create("CD", "manual", [], "create_notification",
                           requires_approval=False, cooldown_sec=9999)
    rule_engine.run(r["id"], {"title": "a"})
    second = rule_engine.run(r["id"], {"title": "b"})
    assert second["status"] == "cooldown"


def test_rule_engine_max_exec(seeded):
    from app.modules import rule_engine
    r = rule_engine.create("Limit", "manual", [], "create_notification",
                           requires_approval=False, cooldown_sec=0, max_exec=1)
    rule_engine.run(r["id"], {"title": "a"})
    second = rule_engine.run(r["id"], {"title": "b"})
    assert second["status"] == "limit"


def test_data_quality(seeded):
    from app.modules import data_quality
    rep = data_quality.report()
    assert any(c["check"] == "URL eşleşme güveni" for c in rep["checks"])
    assert "observed" in rep["data_layers"]


def test_unified_search(seeded):
    from app.modules import unified_search
    res = unified_search.search("wordpress")
    assert res["count"] >= 1
    assert any(r["type"] == "Keyword" for r in res["results"])
