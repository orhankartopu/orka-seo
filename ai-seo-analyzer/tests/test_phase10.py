"""Phase 10 E2E: diagnostics engine + incident history + sağlık teşhisi.
Ağ gerektirmez (LACC/Ollama erişilemez kabul edilir; teşhis kuralları buna göre)."""

import asyncio
import pytest


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    return tmp_path


def test_migration_012(seeded):
    from app import db
    conn = db.connect()
    v = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    tbls = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    conn.close()
    assert "012_incident_history" in v and "incidents" in tbls


def test_ip_helpers(seeded):
    from app.modules import diagnostics
    assert diagnostics._primary_ipv4() is None or isinstance(diagnostics._primary_ipv4(), str)


def test_diagnostics_runs_and_classifies(seeded, monkeypatch):
    from app.modules import diagnostics, net_security
    # izole cihaz deposu + LAN kapalı
    monkeypatch.setattr(net_security, "_DEVICES", seeded / "devices.json")
    monkeypatch.setenv("LAN_MODE", "0")
    r = asyncio.run(diagnostics.run())
    ids = {c["id"] for c in r["checks"]}
    assert {"ipv4", "lan_mode", "seo_health", "database", "disk", "ollama", "lacc_health"} <= ids
    # LAN kapalı -> teşhis kritik (loopback), jenerik değil
    assert r["diagnosis"]["severity"] == "critical"
    assert "loopback" in r["diagnosis"]["summary"].lower()
    assert "run-lan" in r["diagnosis"]["suggested_action"]
    # her kontrolün gerekli alanları var
    for c in r["checks"]:
        assert c["status"] in ("pass", "warning", "fail", "unknown")
        assert "explanation" in c and "timestamp" in c


def test_db_integrity_check(seeded):
    from app.modules import diagnostics
    c = diagnostics._db_check()
    assert c["id"] == "database" and c["status"] == "pass"


def test_incident_record_dedup_resolve(seeded):
    from app.modules import incidents
    i1 = incidents.record("warning", "lacc", "service_unavailable", "down")
    i2 = incidents.record("warning", "lacc", "service_unavailable", "still down")
    assert i1 == i2  # dedup: aynı açık olay
    assert incidents.summary()["open"] == 1
    incidents.resolve("lacc", "service_unavailable")
    assert incidents.summary()["open"] == 0
    rows = incidents.list_incidents(status="resolved")
    assert rows and rows[0]["duration_sec"] is not None


def test_incident_sync_from_diagnosis(seeded):
    from app.modules import incidents
    # LACC fail -> olay açılır
    checks = [{"id": "lacc_health", "status": "fail", "result": "erişilemiyor"},
              {"id": "ollama", "status": "pass", "result": "ok"}]
    r = incidents.sync_from_diagnosis(checks)
    assert r["opened"] == 1
    assert incidents.summary()["open"] == 1
    # LACC geri gelince -> çözülür
    checks2 = [{"id": "lacc_health", "status": "pass", "result": "ok"}]
    r2 = incidents.sync_from_diagnosis(checks2)
    assert r2["resolved"] == 1
    assert incidents.summary()["open"] == 0


def test_diagnostics_endpoint(seeded, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", seeded / "seo.db")
    db.init_db()
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as client:
        r = client.get("/diagnostics")
        assert r.status_code == 200
        assert "diagnosis" in r.json() and "checks" in r.json()
        h = client.get("/health/full")
        assert h.status_code == 200 and "incidents" in h.json()
        inc = client.get("/incidents")
        assert inc.status_code == 200 and "summary" in inc.json()
