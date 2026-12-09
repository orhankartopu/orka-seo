"""Phase 3: content studio, experiment 2.0, site-wide report (ag gerektirmeyen kisimlar)."""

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
                 "VALUES ('self','x.test','https://x.test/wp',200,'WordPress Kurulumu','desc','WP',1,'https://x.test/wp',"
                 "500,2,0,3,'[]',?)", (ts,))
    conn.execute("INSERT INTO performance_snapshots(date_start,date_end,url,query,clicks,impressions,position,source,imported_at) "
                 "VALUES ('2026-10-01','2026-10-31','https://x.test/wp','wp',10,500,8.0,'sc',?)", (ts,))
    conn.execute("INSERT INTO performance_snapshots(date_start,date_end,url,query,clicks,impressions,position,source,imported_at) "
                 "VALUES ('2026-11-01','2026-11-30','https://x.test/wp','wp',25,600,5.0,'sc',?)", (ts,))
    conn.commit(); conn.close()
    return tmp_path


def test_migration_006(seeded):
    from app import db
    conn = db.connect()
    v = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    cols = {r[1] for r in conn.execute("PRAGMA table_info(experiments)").fetchall()}
    conn.close()
    assert "006_content_crawl_experiment" in v
    assert {"name", "keyword", "change_type"} <= cols


def test_seo_score():
    from app.modules.content_studio import seo_score
    s = seo_score("WordPress Kurulumu", "# Başlık\n\nwordpress kurulumu rehberi. " * 60, "wordpress kurulumu")
    assert s["score"] > 40
    assert s["components"]["kw_in_title"] == 15


def test_content_document_versions(seeded):
    from app import repositories as repo
    d = repo.content_docs.create("Test", keyword="wp", body="ilk")
    repo.content_docs.update(d["id"], {"body": "ikinci"}, snapshot_note="v1")
    repo.content_docs.update(d["id"], {"body": "ucuncu"}, snapshot_note="v2")
    doc = repo.content_docs.get(d["id"])
    assert doc["version"] == 3 and doc["body"] == "ucuncu"
    versions = repo.content_docs.versions(d["id"])
    assert len(versions) == 2
    # geri don
    v1 = repo.content_docs.version_body(d["id"], 1)
    assert v1["body"] == "ilk"


def test_experiment2_snapshot_eval(seeded):
    from app.modules import experiments
    exp = experiments.create("https://x.test/wp", "title", "kisa title", "2026-10-31",
                             name="Title testi", keyword="wp", change_type="title")
    assert exp["baseline"]["source"] == "snapshot"
    assert exp["baseline"]["clicks"] == 10
    done = experiments.evaluate(exp["id"])
    # sonra: 25 tik (artis) -> success
    assert done["verdict"] == "success"
    assert done["result"]["delta_clicks"] == 15


def test_sitewide_report(seeded):
    from app.modules import sitecrawl
    r = sitecrawl.sitewide_report()
    assert r["total_pages"] == 1
    assert r["missing_title"] == 0


def test_operations_overview(seeded):
    from app.modules import operations
    o = operations.overview()
    assert "open_tasks" in o and "agent_runs" in o
