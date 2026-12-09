"""Phase 17 E2E: Autonomy Manager — deterministik policy engine, permission matrix,
kill-switch (kalıcı), Action Engine entegrasyonu, güvenlik. AI kararı değiştiremez.
Deterministik (Ollama kapalı → Action Engine fallback)."""

import asyncio
import pytest


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    from app import config, db, ollama_client
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")

    async def _no(*a, **k):
        raise ollama_client.OllamaError("test: ollama kapalı")
    monkeypatch.setattr(ollama_client, "chat_meta", _no)
    db.init_db()
    return tmp_path


def _set_level(level, **flags):
    from app.modules import autonomy as au
    au.update_settings({"global_level": level, **flags}, actor="user")


def test_migration_018(seeded):
    from app import db
    conn = db.connect()
    v = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    tbls = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    conn.close()
    assert "018_autonomy_manager" in v
    assert {"autonomy_state", "capability_permissions", "autonomy_audit"} <= tbls


def test_safe_defaults(seeded):
    from app.modules import autonomy as au
    s = au.get_state()
    assert s["global_level"] == 1  # A1 güvenli varsayılan
    assert s["autonomous_execution"] == 0 and s["ai_development"] == 0 and s["sandbox_enabled"] == 0
    # uygulanmamış yetenekler kapalı
    assert au.get_permission("code_generation")["enabled"] == 0


# ---- Policy tests (1-10) ----
def test_A0_blocks_execution(seeded):
    from app.modules import autonomy as au
    _set_level(0)
    r = au.evaluate("action_planning", action="execute", initiator="autonomous")
    assert r["decision"] == "DENY"


def test_A1_analyze_ok_execute_denied(seeded):
    from app.modules import autonomy as au
    _set_level(1)
    assert au.evaluate("seo_analysis", action="analyze", initiator="autonomous")["decision"] == "ALLOW"
    assert au.evaluate("action_planning", action="execute", initiator="autonomous")["decision"] == "DENY"


def test_A2_recommend_ok_execute_denied(seeded):
    from app.modules import autonomy as au
    _set_level(2)
    assert au.evaluate("seo_analysis", action="recommend", initiator="autonomous")["decision"] == "ALLOW"
    assert au.evaluate("action_planning", action="execute", initiator="autonomous")["decision"] == "DENY"


def test_A3_allows_permitted_execution(seeded):
    from app.modules import autonomy as au
    _set_level(3, autonomous_execution=True)
    # policy=allowed, approval_required=0 → ALLOW
    assert au.evaluate("action_planning", action="execute", initiator="autonomous")["decision"] == "ALLOW"
    # policy=approval → onaysız REQUIRE_APPROVAL
    assert au.evaluate("action_execution", action="execute", initiator="autonomous")["decision"] == "REQUIRE_APPROVAL"


def test_A4_restricted_still_needs_approval(seeded):
    from app.modules import autonomy as au
    _set_level(4, autonomous_execution=True)
    r = au.evaluate("security_analysis", action="execute", initiator="autonomous")
    assert r["decision"] in ("REQUIRE_APPROVAL", "DENY")  # asla onaysız ALLOW değil
    assert r["decision"] != "ALLOW"


def test_disabled_capability_denied(seeded):
    from app.modules import autonomy as au
    _set_level(3, autonomous_execution=True)
    au.set_permission("action_planning", {"enabled": False}, actor="user")
    assert au.evaluate("action_planning", action="execute", initiator="autonomous")["decision"] == "DENY"


def test_unknown_capability_denied(seeded):
    from app.modules import autonomy as au
    assert au.evaluate("rm_rf_everything", action="execute")["decision"] == "DENY"


def test_risk_over_limit_requires_approval(seeded):
    from app.modules import autonomy as au
    _set_level(3, autonomous_execution=True)
    r = au.evaluate("action_planning", action="execute", risk="high", initiator="autonomous")
    assert r["decision"] == "REQUIRE_APPROVAL"


def test_budget_exceeded(seeded):
    from app.modules import autonomy as au
    _set_level(3, autonomous_execution=True, resource_budget=0)
    assert au.evaluate("action_planning", action="execute", initiator="autonomous")["decision"] == "BUDGET_EXCEEDED"


def test_approval_required_without_approval(seeded):
    from app.modules import autonomy as au
    _set_level(3, autonomous_execution=True)
    assert au.evaluate("action_execution", action="execute", has_approval=False, initiator="autonomous")["decision"] == "REQUIRE_APPROVAL"
    r = au.evaluate("action_execution", action="execute", has_approval=True, approval_valid=True, initiator="user")
    assert r["decision"] == "ALLOW"


# ---- Kill-switch tests (11-15) ----
def test_emergency_stop_blocks_execution(seeded):
    from app.modules import autonomy as au
    _set_level(3, autonomous_execution=True)
    au.emergency_stop(actor="user")
    r = au.evaluate("action_execution", action="execute", has_approval=True, initiator="user")
    assert r["decision"] == "PAUSED"
    # read-only izleme devam edebilir
    assert au.evaluate("seo_analysis", action="observe")["decision"] == "ALLOW"


def test_emergency_stop_blocks_ai_development(seeded):
    from app.modules import autonomy as au
    _set_level(3, ai_development=True, sandbox_enabled=True)
    au.set_permission("code_generation", {"enabled": True}, actor="user")
    au.emergency_stop(actor="user")  # ai_development'i de kapatır
    assert au.evaluate("code_generation", action="sandbox_execute", in_sandbox=True)["decision"] == "PAUSED"


def test_emergency_stop_persists_across_restart(seeded):
    from app.modules import autonomy as au
    au.emergency_stop(actor="user")
    # "restart" = yeni bağlantı/okuma; durum DB'de kalıcı
    assert au.get_state()["emergency_stop"] == 1
    assert au.status()["emergency_stop"] is True


def test_resume_clears_killswitch_but_keeps_exec_off(seeded):
    from app.modules import autonomy as au
    au.emergency_stop(actor="user")
    s = au.resume(actor="user")
    assert s["emergency_stop"] == 0 and s["paused"] == 0
    assert s["autonomous_execution"] == 0  # otonom yürütme açıkça açılmalı


def test_pause_produces_paused_decision(seeded):
    from app.modules import autonomy as au
    _set_level(3, autonomous_execution=True)
    au.pause(actor="user")
    assert au.evaluate("action_planning", action="execute", initiator="autonomous")["decision"] == "PAUSED"


# ---- Action Engine integration (16-20) ----
def test_action_engine_blocked_by_emergency_stop(seeded):
    from app.modules import action_engine as ae, autonomy as au
    aid = ae._create("content_intelligence", "https://uniq.test/z", "content_draft_create",
                     "Yeni taslak", "genişlet", {"url": "https://uniq.test/z", "keyword": "wp"}, {},
                     ae._priority(80, 60, 80, 20, 10), "medium", 0.8)
    asyncio.run(ae.plan(aid)); ae.preview(aid); ae.approve(aid)
    au.emergency_stop(actor="user")
    with pytest.raises(ValueError):
        asyncio.run(ae.execute(aid))  # kill-switch yürütmeyi engeller
    # audit kaydı oluştu
    assert any("BLOCKED" in e["event_type"] for e in ae.timeline(aid))


def test_action_engine_normal_execution_still_works(seeded):
    from app.modules import action_engine as ae
    aid = ae._create("content_intelligence", "https://uniq.test/ok", "content_draft_create",
                     "Taslak", "genişlet", {"url": "https://uniq.test/ok", "keyword": "wp"}, {},
                     ae._priority(80, 60, 80, 20, 10), "medium", 0.8)
    asyncio.run(ae.plan(aid)); ae.preview(aid); ae.approve(aid)
    res = asyncio.run(ae.execute(aid))
    assert res["status"] == "COMPLETED" and res["verification"]["verdict"] == "VERIFIED"
    assert res["execution"]["result"]["published"] is False  # yürütme≠yayın korundu


def test_audit_records_created(seeded):
    from app.modules import autonomy as au
    au.evaluate("seo_analysis", action="analyze")
    au.evaluate("action_execution", action="execute", initiator="autonomous")
    log = au.audit_log(10)
    assert len(log) >= 2 and all("decision" in r for r in log)


# ---- Security tests (21-25) ----
def test_invalid_permission_update_rejected(seeded):
    from app.modules import autonomy as au
    with pytest.raises(ValueError):
        au.set_permission("action_execution", {"max_level": 99}, actor="user")  # geçersiz seviye
    with pytest.raises(ValueError):
        au.set_permission("yok_capability", {"enabled": True}, actor="user")  # bilinmeyen yetenek


def test_policy_is_deterministic_not_llm(seeded):
    """Aynı girdi → aynı karar; LLM yok. 'force'/talimat gibi alanlar yok sayılır."""
    from app.modules import autonomy as au
    _set_level(1)
    r1 = au.evaluate("action_planning", action="execute", initiator="autonomous")
    r2 = au.evaluate("action_planning", action="execute", initiator="autonomous")
    assert r1["decision"] == r2["decision"] == "DENY"


def test_capability_id_manipulation_denied(seeded):
    from app.modules import autonomy as au
    for bad in ("action_execution; DROP TABLE", "../../etc", "code_generation\n"):
        assert au.evaluate(bad, action="execute")["decision"] == "DENY"


# ---- Endpoints + overview ----
def test_endpoints(seeded):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as client:
        assert client.get("/oracle/autonomy/overview").status_code == 200
        assert client.get("/oracle/autonomy/status").status_code == 200
        assert client.get("/oracle/autonomy/permissions").status_code == 200
        assert client.get("/oracle/autonomy/audit").status_code == 200
        ev = client.post("/oracle/autonomy/evaluate", json={"capability_id": "action_planning", "action": "execute"})
        assert ev.status_code == 200 and ev.json()["decision"] in ("DENY", "ALLOW", "PAUSED")
        assert client.post("/oracle/autonomy/emergency-stop").status_code == 200
        assert client.post("/oracle/autonomy/resume").status_code == 200
        # geçersiz seviye reddi
        assert client.put("/oracle/autonomy/settings", json={"global_level": 9}).status_code == 400
        # bilinmeyen capability izin güncelleme → 404
        assert client.put("/oracle/autonomy/permissions/yok", json={"enabled": True}).status_code == 404
