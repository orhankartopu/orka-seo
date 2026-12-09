"""Phase 5: bridge (offline), notifications, review, strategy learning, recovery."""

import pytest


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    ts = "2026-11-18T00:00:00Z"
    conn = db.connect()
    # tamamlanmis deney (learning icin)
    conn.execute("INSERT INTO experiments(id,url,area,change_type,hypothesis,change_date,baseline,result,verdict,created_at,updated_at) "
                 "VALUES ('e1','https://x.test/a','title','title','h','2026-10-01','{}','{\"delta_clicks\":5}','success',?,?)", (ts, ts))
    conn.execute("INSERT INTO content_documents(id,title,status,seo_score,version,created_at,updated_at) "
                 "VALUES ('d1','Taslak','draft',40,1,?,?)", (ts, ts))
    conn.commit(); conn.close()
    return tmp_path


def test_migration_008(seeded):
    from app import db
    conn = db.connect()
    v = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    conn.close()
    assert "008_bridge_review_notifications" in v


def test_notifications(seeded):
    from app.modules import notifications
    notifications.notify("agent_done", "Test", "detay", priority="high")
    assert notifications.unread_count() == 1
    items = notifications.list()
    notifications.mark_read(items[0]["id"])
    assert notifications.unread_count() == 0


def test_review_queue_content(seeded):
    from app.modules import review
    q = review.queue()
    # draft icerik kuyrukta olmali
    assert any(i["type"] == "content" and i["ref_id"] == "d1" for i in q)
    c = review.counts()
    assert c["content"] == 1


@pytest.mark.anyio
async def test_review_approve_content(seeded):
    from app.modules import review
    from app import repositories as repo
    await review.act("content", "d1", "approve")
    assert repo.content_docs.get("d1")["status"] == "approved"


def test_strategy_learning(seeded):
    from app.modules import strategy_learning
    res = strategy_learning.analyze()
    assert res["learnings"] >= 1
    assert "nedensellik iddia edilmez" in res["note"]
    ls = strategy_learning.list_learnings()
    # title deneyi 1 success -> olumlu iliski bulgusu, dusuk guven
    assert any("title" in l["finding"] for l in ls)


def test_recovery(seeded):
    from app import db
    from app.modules import recovery
    ts = "2026-11-18T00:00:00Z"
    conn = db.connect()
    conn.execute("INSERT INTO agent_workflows(id,goal,status,created_at) VALUES ('w1','g','running',?)", (ts,))
    conn.execute("INSERT INTO crawl_jobs(id,domain,status,created_at) VALUES ('j1','x.test','running',?)", (ts,))
    conn.commit(); conn.close()
    rec = recovery.recover_on_startup()
    assert rec["workflows"] == 1 and rec["crawls"] == 1
    conn = db.connect()
    assert conn.execute("SELECT status FROM agent_workflows WHERE id='w1'").fetchone()[0] == "error"
    assert conn.execute("SELECT status FROM crawl_jobs WHERE id='j1'").fetchone()[0] == "paused"
    conn.close()


def test_bridge_dedup_offline(seeded, monkeypatch):
    # LACC kapali: offline statusu, cokme yok
    import asyncio
    from app.modules import bridge
    # LACC acik ya da kapali olsun: cokmeden gecerli bir status donmeli (dayaniklilik)
    res = asyncio.run(bridge.send("test gorevi", task_type="test"))
    assert res.get("status") in ("offline", "error", "done", "running")
    # ayni gorev tekrar -> cokme yok (duplicate ya da yeni kayit)
    res2 = asyncio.run(bridge.send("test gorevi", task_type="test"))
    assert ("status" in res2) or res2.get("duplicate")
