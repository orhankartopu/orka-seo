"""Phase 12.1 E2E: Future Radar (üret+validate+accuracy), Decision Simulator (deterministik+
what-if), Mission Control (lifecycle+dependency+progress+success-criteria), Prioritizer 2.0
(focus+conflict), Learning calibration. Deterministik; Ollama gerektirmez."""

import pytest


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    return tmp_path


def _opps(n):
    from app import db
    conn = db.connect()
    for i in range(n):
        conn.execute("INSERT INTO opportunities(id,type,title,url,keywords,score,impact,effort,data_confidence,"
                     "evidence,source,status,dedup_key,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (f"op{i}", "keyword", f"F{i}", f"https://x.test/{i}", "k", 70 - i * 3, 4, 2, "high", "{}",
                      "keyword", "inbox", f"d{i}", "2026-11-18T00:00:00Z"))
    conn.commit(); conn.close()


def test_migration_015(seeded):
    from app import db
    conn = db.connect()
    v = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    tbls = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    conn.close()
    assert "015_oracle_radar_missions" in v
    assert {"oracle_predictions", "oracle_missions", "oracle_mission_tasks"} <= tbls


def test_radar_generate_validate_accuracy(seeded):
    from app import db
    from app.modules import oracle as o, oracle_radar as r
    o.capture_snapshot()  # baseline (sc_clicks=0)
    # sc_clicks için trend oluştur (artış)
    conn = db.connect()
    conn.execute("INSERT INTO search_console(date,query,page,clicks,impressions,ctr,position,imported_at) VALUES ('','q','p',50,100,0.5,3,'2026-11-18T00:00:00Z')")
    conn.commit(); conn.close()
    o.capture_snapshot()
    gen = r.generate()
    assert gen["created"] >= 1  # TRAFFIC_TREND üretildi
    # accuracy önce insufficient
    assert r.accuracy()["status"] == "insufficient_sample"
    # tahmini DUE yap + metriği tahmin yönünde değiştir → confirmed
    preds = r.list_predictions("ACTIVE")
    conn = db.connect()
    conn.execute("UPDATE oracle_predictions SET due_at='2020-01-01'")
    conn.execute("INSERT INTO search_console(date,query,page,clicks,impressions,ctr,position,imported_at) VALUES ('','q','p2',500,100,0.5,3,'2026-11-18T00:00:00Z')")
    conn.commit(); conn.close()
    o.capture_snapshot()
    val = r.validate_due()
    assert val["validated"] >= 1


def test_radar_insufficient_data_not_counted(seeded):
    from app import db
    from app.modules import oracle_radar as r
    # tahmin oluştur ama doğrulama verisi yok → INSUFFICIENT_DATA, accuracy'ye girmez
    import json
    conn = db.connect()
    conn.execute("INSERT INTO oracle_predictions(id,type,target,statement,horizon,method,confidence,evidence,"
                 "observed_baseline,assumptions,status,due_at,created_at) VALUES "
                 "('p1','TRAFFIC_TREND','sc_clicks','x','short','m',0.5,?,?,'[]','ACTIVE','2020-01-01','2026-01-01')",
                 (json.dumps({"_predicted_direction": "up"}), json.dumps({"value": 100})))
    conn.commit(); conn.close()
    r.validate_due()
    p = r.list_predictions()[0]
    assert p["status"] == "INSUFFICIENT_DATA"
    assert r.accuracy()["status"] == "insufficient_sample"


def test_simulator_deterministic_and_whatif(seeded):
    from app.modules import oracle_sim as sim
    a = sim.simulate({"hours": 20, "content_count": 10, "horizon_days": 30})
    b = sim.simulate({"hours": 20, "content_count": 10, "horizon_days": 30})
    assert a["scenarios"][0]["score"] == b["scenarios"][0]["score"]  # deterministik
    assert len(a["scenarios"]) == 4 and a["deterministic"] is True
    # what-if: çok daha fazla saat → öneri değişebilir (yeni içerik/hibrit öne çıkar)
    c = sim.simulate({"hours": 80, "content_count": 5, "horizon_days": 90})
    assert c["recommended"] in [s["key"] for s in c["scenarios"]]
    # simülasyon action çalıştırmaz (yan etki yok): sadece hesap


def test_mission_lifecycle_dependency_success_criteria(seeded):
    from app.modules import oracle_missions as mi
    m = mi.propose_seo_mission()
    assert m["status"] == "DRAFT" and len(m["tasks"]) == 8
    m = mi.transition(m["id"], "READY")
    m = mi.transition(m["id"], "ACTIVE")
    # bağımlılık: 3. görev 2. tamamlanmadan kapatılamaz
    with pytest.raises(ValueError):
        mi.complete_task(m["id"], m["tasks"][2]["id"])
    mi.complete_task(m["id"], m["tasks"][0]["id"])
    m = mi.get(m["id"])
    assert m["progress"] == pytest.approx(12.5, abs=0.1)
    # geçersiz geçiş reddi
    with pytest.raises(ValueError):
        mi.transition(m["id"], "COMPLETED")  # ACTIVE → COMPLETED doğrudan geçersiz


def test_mission_completion_gated_by_success_criteria(seeded):
    from app.modules import oracle_missions as mi
    # tek görevli mission: tüm görev bitince otomatik COMPLETED DEĞİL → NEEDS_REVIEW
    m = mi.create("Mini", "hedef", tasks=[{"title": "t1", "kind": "manual"}])
    m = mi.transition(m["id"], "READY"); m = mi.transition(m["id"], "ACTIVE")
    mi.complete_task(m["id"], m["tasks"][0]["id"])
    m = mi.get(m["id"])
    assert m["status"] == "NEEDS_REVIEW"  # success criteria ölçülmeli
    m = mi.evaluate_success(m["id"], met=True)
    assert m["status"] == "COMPLETED"


def test_prioritizer_focus_limits_and_conflicts(seeded):
    from app.modules import oracle as o, action_engine as ae
    _opps(6)
    # aynı URL için ikinci bir aksiyon ekleyerek çakışma oluştur
    ae._create("content_intelligence", "https://x.test/0", "content_draft_create", "Taslak", "x",
               {"url": "https://x.test/0"}, {}, ae._priority(80, 60, 80, 20, 10), "medium", 0.8)
    p = o.prioritize()
    assert len(p["focus"]["DO_NOW"]) <= 1
    assert len(p["focus"]["NEXT"]) <= 3
    assert p["total_candidates"] >= 6


def test_calibration_honest_insufficient(seeded):
    from app.modules import oracle as o
    c = o.calibration()
    assert c["status"] == "insufficient_sample"
    assert c["confidence_buckets"] is None  # örneklem azken bucket gösterilmez


def test_oracle_121_endpoints(seeded):
    from app import config, db
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as client:
        assert client.get("/oracle/radar").status_code == 200
        assert client.post("/oracle/radar/refresh").status_code == 200
        assert client.post("/oracle/simulator", json={"hours": 30}).status_code == 200
        assert client.post("/oracle/missions/propose", json={}).status_code == 200
        assert client.get("/oracle/missions").status_code == 200
        assert client.get("/oracle/priorities").status_code == 200
        assert client.get("/oracle/learning/calibration").status_code == 200
