"""Phase 7 E2E senaryolari: workflow state machine, backup/recovery, bridge auth,
audit trail, workflow recovery. Dis AI (Ollama) gerektirmez — agent cagrilari ya
tetiklenmez ya da stub'lanir."""

import json

import pytest


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    return tmp_path


# --- Senaryo 1: Workflow yasam dongusu (deterministik gecisler + onay kapisi) ---
def test_e2e_workflow_lifecycle(seeded):
    from app.modules import workflow_engine as we
    wf = we.create("content_growth", {"topic": "test"})
    assert wf["state"] == "opportunity_detected"
    # onay durumuna kadar otomatik ilerle
    for _ in range(20):
        cur = we.get(wf["id"])
        if cur["state"] in cur["approval_states"] or cur["is_terminal"]:
            break
        we.advance(wf["id"])
    cur = we.get(wf["id"])
    assert cur["state"] == "approval_required"
    # gecersiz gecis reddedilir
    with pytest.raises(ValueError):
        we.transition(wf["id"], "completed")
    # onay ilerletir
    cur = we.approve(wf["id"])
    assert cur["state"] == "approved"
    # iptal terminal yapar
    cur = we.cancel(wf["id"])
    assert cur["state"] == "cancelled" and cur["is_terminal"]


# --- Senaryo 2: Dort workflow turu de tanimli ve gecerli ilk durum ---
def test_e2e_all_four_workflows(seeded):
    from app.modules import workflow_engine as we
    for t in ("content_growth", "technical_seo", "autonomous_opportunity", "cross_project"):
        wf = we.create(t)
        assert wf["type"] == t
        assert wf["state"] == we.WORKFLOWS[t]["states"][0]
        assert wf["allowed_next"]  # en az bir gecerli gecis


# --- Senaryo 3: Kalicilik — baska baglantida ayni durum okunur (restart benzeri) ---
def test_e2e_workflow_persists(seeded):
    from app.modules import workflow_engine as we
    wf = we.create("technical_seo")
    we.advance(wf["id"]); we.advance(wf["id"])
    state = we.get(wf["id"])["state"]
    # yeni baglanti (restart sonrasini taklit eder)
    again = we.get(wf["id"])
    assert again["state"] == state
    assert len(we.timeline(wf["id"])) >= 3


# --- Senaryo 4: Workflow kurtarma (yarim kalan adim isaretlenir) ---
def test_e2e_workflow_recovery(seeded):
    from app import db
    from app.modules import workflow_engine as we
    wf = we.create("autonomous_opportunity")
    # yapay olarak 'execution' durumunda yarim birak
    conn = db.connect()
    conn.execute("UPDATE workflows SET state='execution' WHERE id=?", (wf["id"],))
    conn.commit(); conn.close()
    res = we.recover_on_startup()
    assert res["recovered"] >= 1
    rec = we.get(wf["id"])
    assert rec["paused"] == 1 and rec["failure"]


# --- Senaryo 5: Backup olustur + butunluk + dogrulama (asla otomatik restore) ---
def test_e2e_backup_integrity(seeded):
    from app.modules import backup
    r = backup.create("e2e test")
    assert r["status"] == "ok"
    assert any(f["label"] == "seo" and f["integrity"] == "ok" for f in r["files"])
    v = backup.verify(r["id"])
    assert v["ok"]
    # yanlis etiketle restore reddedilir (guvenli)
    bad = backup.restore(r["id"], "nonexistent")
    assert not bad["ok"]


# --- Senaryo 6: Birlesik audit trail — katman ayrimi korunur ---
def test_e2e_audit_layers(seeded):
    from app.modules import workflow_engine as we
    from app.modules import audit
    wf = we.create("content_growth")
    we.advance(wf["id"])            # execution
    we.pause(wf["id"])              # user_decision
    s = audit.summary()
    assert s["total"] >= 3
    assert s["by_category"]["execution"] >= 1
    assert s["by_category"]["user_decision"] >= 1
    assert "Observed" in s["layer_separation"]


# --- Senaryo 7: Bridge kimlik dogrulama (shared-secret) ---
def test_e2e_bridge_auth(seeded, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.modules import bridge as bridge_mod, bridge_auth

    async def _stub_accept(summary, source_project="local-ai-control-center", task_type="seo_analysis"):
        return {"accepted": True, "task_id": "stub", "result": "ok"}
    monkeypatch.setattr(bridge_mod, "accept", _stub_accept)

    with TestClient(app) as client:
        body = {"summary": "test gorevi", "source_project": "local-ai-control-center", "task_type": "seo_analysis"}
        # token yok -> 401
        r1 = client.post("/bridge/accept", json=body)
        assert r1.status_code == 401
        # yanlis token -> 401
        r2 = client.post("/bridge/accept", json=body, headers={"X-Bridge-Token": "wrong"})
        assert r2.status_code == 401
        # dogru token -> gecer (stub)
        r3 = client.post("/bridge/accept", json=body, headers={"X-Bridge-Token": bridge_auth.get_token()})
        assert r3.status_code == 200 and r3.json()["accepted"]
