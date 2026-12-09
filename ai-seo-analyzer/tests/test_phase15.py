"""Phase 15 E2E: Experience Engine — episode kaydı (dedup), gerçek kaynaklardan sync,
experience extraction (min-sample, insufficient, contradictory, validated), lesson doğrulama +
Memory Graph entegrasyonu, dürüst analytics. Deterministik (Ollama gerektirmez)."""

import pytest


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    return tmp_path


def _episodes(strategy, outcome, n, source="manual"):
    from app.modules import experience as ex
    for i in range(n):
        ex.record_episode(source, f"{strategy}-{outcome}-{i}", task=f"görev {i}", strategy=strategy, outcome=outcome)


def test_migration_019(seeded):
    from app import db
    conn = db.connect()
    v = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    tbls = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    conn.close()
    assert "019_experience_engine" in v
    assert {"oracle_episodes", "oracle_lessons"} <= tbls


def test_episode_dedup(seeded):
    from app.modules import experience as ex
    a = ex.record_episode("action", "same-ref", task="x", outcome="success")
    b = ex.record_episode("action", "same-ref", task="x", outcome="failure")  # aynı ref → birleşir
    assert a == b
    assert len(ex.episodes()) == 1
    # outcome güncellendi (çift kayıt yok)
    assert ex.get_episode(a)["outcome"] == "failure"


def test_sync_from_real_sources(seeded):
    from app import db
    from app.modules import experience as ex
    conn = db.connect()
    conn.execute("INSERT INTO cognitive_sessions(id,problem,category,tier,risk,result,decision,confidence,"
                 "inference_count,duration_ms,fallback,status,created_at) VALUES "
                 "('c1','Trafik neden düştü?','causal','deep','high','{}','NEED_MORE_DATA',0.3,0,10,1,'completed','2026-11-18T00:00:00Z')")
    conn.execute("INSERT INTO experiments(id,url,area,hypothesis,verdict,created_at,updated_at) VALUES "
                 "('e1','https://x.test/a','title','Başlık testi','success','2026-11-18T00:00:00Z','2026-11-18T00:00:00Z')")
    conn.execute("INSERT INTO oracle_predictions(id,type,target,statement,horizon,method,confidence,status,"
                 "created_at,validation_result,accuracy_score) VALUES "
                 "('p1','TRAFFIC_TREND','site','Trafik artacak','short','det',0.6,'VALIDATED','2026-11-18T00:00:00Z','confirmed',0.8)")
    conn.commit(); conn.close()
    r = ex.sync_episodes()
    assert r["synced"] >= 3
    srcs = {e["source"] for e in ex.episodes()}
    assert {"cognitive", "experiment", "prediction"} <= srcs


def test_extract_min_sample_skipped(seeded):
    from app.modules import experience as ex
    _episodes("az_ornek", "success", 2)  # < _MIN_SAMPLE (3)
    r = ex.extract()
    assert r["patterns_skipped_insufficient"] >= 1
    assert not any(l["pattern_key"] == "az_ornek" for l in ex.lessons())


def test_extract_validated_pattern(seeded):
    from app.modules import experience as ex
    _episodes("basarili_strateji", "success", 6)  # >= _VALIDATE_SAMPLE, yüksek başarı
    ex.extract()
    les = [l for l in ex.lessons() if l["pattern_key"] == "basarili_strateji"]
    assert les and les[0]["validation_status"] == "validated"
    assert les[0]["evidence"]["success_rate"] == 1.0


def test_extract_contradictory_preserved(seeded):
    from app.modules import experience as ex
    _episodes("karisik", "success", 4)
    _episodes("karisik", "failure", 4)
    ex.extract()
    les = [l for l in ex.lessons() if l["pattern_key"] == "karisik"][0]
    assert les["validation_status"] == "contradictory"
    assert les["contradicting_evidence"]  # çelişki korunur


def test_extract_insufficient_outcome(seeded):
    from app.modules import experience as ex
    _episodes("belirsiz", "unknown", 4)  # karar verilmiş sonuç yok
    ex.extract()
    les = [l for l in ex.lessons() if l["pattern_key"] == "belirsiz"][0]
    assert les["validation_status"] == "insufficient_data"


def test_validate_lesson_links_memory(seeded):
    from app import db
    from app.modules import experience as ex
    _episodes("iyi_ders", "success", 6)
    ex.extract()
    lid = [l for l in ex.lessons() if l["pattern_key"] == "iyi_ders"][0]["id"]
    out = ex.validate_lesson(lid)
    assert out["validation_status"] == "validated" and out["memory_node_id"]
    # Memory Graph'a gerçekten düğüm eklendi (reuse)
    conn = db.connect()
    n = conn.execute("SELECT COUNT(*) FROM memory_nodes WHERE id=?", (out["memory_node_id"],)).fetchone()[0]
    conn.close()
    assert n == 1


def test_insufficient_lesson_cannot_validate(seeded):
    from app.modules import experience as ex
    _episodes("zayif", "success", 3)  # >=MIN ama <VALIDATE_SAMPLE(5)
    ex.extract()
    les = [l for l in ex.lessons() if l["pattern_key"] == "zayif"]
    if les:  # reviewing durumunda
        with pytest.raises(ValueError):
            ex.validate_lesson(les[0]["id"])


def test_contradictory_cannot_validate(seeded):
    from app.modules import experience as ex
    _episodes("celiskili", "success", 5)
    _episodes("celiskili", "failure", 5)
    ex.extract()
    lid = [l for l in ex.lessons() if l["pattern_key"] == "celiskili"][0]["id"]
    with pytest.raises(ValueError):
        ex.validate_lesson(lid)


def test_overview_honesty_pending_not_success(seeded):
    from app.modules import experience as ex
    _episodes("pend", "pending", 3)
    _episodes("ok", "success", 2)
    ov = ex.overview()
    assert ov["successful"] == 2  # pending başarı sayılmaz
    an = ex.analytics()
    assert an["decided_sample"] == 2  # pending hariç


def test_endpoints(seeded):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as client:
        assert client.get("/oracle/experience/overview").status_code == 200
        assert client.post("/oracle/experience/sync").status_code == 200
        assert client.post("/oracle/experience/extract").status_code == 200
        assert client.get("/oracle/experience/episodes").status_code == 200
        assert client.get("/oracle/experience/lessons").status_code == 200
        assert client.get("/oracle/experience/analytics").status_code == 200
        assert client.get("/oracle/experience/episodes/yok").status_code == 404
        assert client.post("/oracle/experience/lessons/yok/validate").status_code == 404
