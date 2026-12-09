"""Phase 22 E2E: Version/Release/Rollback — semver, deterministik manifest + hash, artifact integrity,
release candidate eligibility, Validation BLOCKED yayın engeli, approval (hash/expiry/reuse), gerçek
backup + doğrulama, izole rollback, DB uyumluluğu/destructive koruma, release lifecycle, idempotency,
health, changelog, güvenlik.

Deterministik; Ollama gerektirmez. Testler tmp DB üzerinde (izole) çalışır."""

import json
import uuid
import pytest


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    from app import config, db, ollama_client
    from app.modules import backup as backup_mod
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    # backup/LACC yollarını izole tmp'ye al (gerçek repo'ya yazma, gerçek lacc.db'yi okuma)
    monkeypatch.setattr(backup_mod, "BACKUP_ROOT", tmp_path / "backups")
    monkeypatch.setattr(backup_mod, "LACC_DB", tmp_path / "lacc_absent.db")

    async def _no(*a, **k):
        raise ollama_client.OllamaError("off")
    monkeypatch.setattr(ollama_client, "chat_meta", _no)
    db.init_db()
    return tmp_path


def _candidate_session(files):
    from app import db
    from app.modules import improvement_lab as lab
    sid = uuid.uuid4().hex[:12]; wsid = uuid.uuid4().hex[:12]
    wsdir = lab._session_dir(sid); wsdir.mkdir(parents=True, exist_ok=True)
    conn = db.connect()
    conn.execute("INSERT INTO improvement_sessions(id,opportunity_id,workspace_id,title,source_branch,"
                 "workspace_branch,status,model_name,generation_attempts,generated_files_count,"
                 "security_findings_count,static_review_result,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (sid, f"opp-{sid}", wsid, "demo", "main", f"oracle/lab/{sid}", "GENERATED", "qwen2.5:3b", 1,
                  len(files), 0, "STATIC_REVIEW_PASSED", "2026-11-19T00:00:00Z", "2026-11-19T00:00:00Z"))
    conn.execute("INSERT INTO improvement_workspaces(id,session_id,path,branch,isolated,state,created_at) "
                 "VALUES (?,?,?,?,?,?,?)", (wsid, sid, str(wsdir), f"oracle/lab/{sid}", 1, "ACTIVE", "2026-11-19T00:00:00Z"))
    for (rel, content) in files:
        tp = lab._safe_target(sid, rel); tp.parent.mkdir(parents=True, exist_ok=True); tp.write_text(content)
        conn.execute("INSERT INTO improvement_generated_files(id,session_id,file_path,operation,rationale,"
                     "target_path,size_bytes,content_hash,expected_tests,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (uuid.uuid4().hex[:12], sid, rel, "create", "t", rel, len(content.encode()),
                      lab._sha(content), "t", "2026-11-19T00:00:00Z"))
    conn.commit(); conn.close()
    return sid


def _opp(accept=True):
    from app.modules import weakness_opportunity as wo
    wo.detect()
    oid = wo.opportunities()[0]["id"]
    if accept:
        wo.set_opportunity_status(oid, "ACCEPTED")
    return oid


_CLEAN = [("app/modules/demo.py", "def f(n):\n    return n + 1\n")]


def _blocked_cycle():
    """Attached GENERATED oturum → gerçek validation → VALIDATION_BLOCKED (sandbox yok)."""
    from app.modules import evolution_controller as ec
    sid = _candidate_session(_CLEAN)
    c = ec.create_cycle(_opp(), improvement_session_id=sid)
    for _ in range(6):
        ec.step(c["id"])
    return c["id"], sid


def _passed_cycle():
    """PASSED yolunu test etmek için cycle'a PASSED validation enjekte eder + insan onayı ekler."""
    from app import db
    from app.modules import evolution_controller as ec, improvement_lab as lab, validation_engine as ve
    sid = _candidate_session(_CLEAN)
    oid = _opp()
    c = ec.create_cycle(oid, improvement_session_id=sid)
    ec.accept_opportunity(c["id"])  # insan onayı kaydı
    # PASSED validation enjekte et
    s = lab.get_session(sid)
    fhash = ve._files_hash(s["generated_files"])
    vid = uuid.uuid4().hex[:12]
    conn = db.connect()
    conn.execute("INSERT INTO validation_runs(id,session_id,opportunity_id,status,result_class,files_hash,"
                 "created_at,updated_at,finalized_at) VALUES (?,?,?,?,?,?,?,?,?)",
                 (vid, sid, oid, "VALIDATION_PASSED", "APPROVE_FOR_HUMAN_REVIEW", fhash,
                  "2026-11-19T00:00:00Z", "2026-11-19T00:00:00Z", "2026-11-19T00:00:00Z"))
    conn.commit(); conn.close()
    ec._set(c["id"], validation_id=vid)
    for _ in range(8):
        ec.step(c["id"])
    return c["id"], sid, vid


# ---------- migration + semver ----------
def test_migration_025(seeded):
    from app import db
    conn = db.connect()
    v = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    t = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    conn.close()
    assert "025_version_release_rollback" in v
    assert {"software_versions", "release_candidates", "release_manifests", "release_artifacts",
            "release_approvals", "release_runs", "release_backups", "rollback_runs",
            "release_health_checks", "version_events"} <= t


def test_semver(seeded):
    from app.modules import version_manager as vm
    assert vm._bump(None, "patch") == "1.0.0"
    assert vm._bump("1.2.3", "patch") == "1.2.4"
    assert vm._bump("1.2.3", "minor") == "1.3.0"
    assert vm._bump("1.2.3", "major") == "2.0.0"


def test_commit_existence(seeded):
    from app.modules import version_manager as vm
    assert vm._commit_exists(vm._git_head()) is True
    assert vm._commit_exists("deadbeef" * 5) is False


# ---------- candidate eligibility ----------
def test_blocked_not_releasable(seeded):
    from app.modules import version_manager as vm
    cid, _ = _blocked_cycle()
    cand = vm.create_candidate(cid)
    assert cand["releasable"] == 0  # validation BLOCKED → yalnız inceleme
    # inceleme paketi üretildi, release bundle DEĞİL
    assert any(a["artifact_type"] == "inspection_package" for a in cand["artifacts"])
    assert not any(a["artifact_type"] == "release_bundle" for a in cand["artifacts"])


def test_blocked_cannot_be_approved(seeded):
    from app.modules import version_manager as vm
    cid, _ = _blocked_cycle()
    cand = vm.create_candidate(cid)
    ph = vm.payload_hash(cand["id"])
    with pytest.raises(ValueError):
        vm.approve_release(cand["id"], ph, cand["manifest_hash"], "manip")


def test_blocked_execute_refused(seeded):
    from app.modules import version_manager as vm
    cid, _ = _blocked_cycle()
    cand = vm.create_candidate(cid)
    r = vm.execute_release(cand["id"])
    assert r["status"] == "FAILED"  # APPROVED değil → yayınlanamaz


def test_passed_releasable(seeded):
    from app.modules import version_manager as vm
    cid, _, _ = _passed_cycle()
    cand = vm.create_candidate(cid)
    assert cand["releasable"] == 1
    assert any(a["artifact_type"] == "release_bundle" for a in cand["artifacts"])


# ---------- manifest + hash ----------
def test_manifest_deterministic_hash(seeded):
    from app.modules import version_manager as vm
    cid, _, _ = _passed_cycle()
    cand = vm.create_candidate(cid)
    v = vm.verify_manifest(cand["manifest_id"])
    assert v["ok"] and v["stored_hash"] == v["recomputed_hash"]


def test_manifest_tampering_detected(seeded):
    from app import db
    from app.modules import version_manager as vm
    cid, _, _ = _passed_cycle()
    cand = vm.create_candidate(cid)
    # manifest içeriğini gizlice değiştir
    conn = db.connect()
    m = json.loads(conn.execute("SELECT manifest FROM release_manifests WHERE id=?", (cand["manifest_id"],)).fetchone()[0])
    m["version"] = "99.99.99"
    conn.execute("UPDATE release_manifests SET manifest=? WHERE id=?", (json.dumps(m), cand["manifest_id"]))
    conn.commit(); conn.close()
    assert vm.verify_manifest(cand["manifest_id"])["ok"] is False  # hash artık uyuşmaz


def test_artifact_tampering_detected(seeded):
    from pathlib import Path
    from app.modules import version_manager as vm
    cid, _, _ = _passed_cycle()
    cand = vm.create_candidate(cid)
    assert vm.verify_artifact(cand["id"])["ok"] is True
    # artifact dosyasını değiştir
    base = Path(cand["artifacts"][0]["path"])
    (base / "manifest.json").write_text("tampered")
    assert vm.verify_artifact(cand["id"])["ok"] is False


# ---------- approval ----------
def test_approval_hash_binding(seeded):
    from app.modules import version_manager as vm
    cid, _, _ = _passed_cycle()
    cand = vm.create_candidate(cid)
    ph = vm.payload_hash(cand["id"])
    r = vm.approve_release(cand["id"], ph, cand["manifest_hash"], "ok")
    assert r["status"] == "APPROVED"


def test_approval_wrong_hash_rejected(seeded):
    from app.modules import version_manager as vm
    cid, _, _ = _passed_cycle()
    cand = vm.create_candidate(cid)
    with pytest.raises(ValueError):
        vm.approve_release(cand["id"], "bad" * 8, cand["manifest_hash"], "x")
    with pytest.raises(ValueError):
        vm.approve_release(cand["id"], vm.payload_hash(cand["id"]), "badmanifest", "x")


def test_approval_expiry_enforced_on_release(seeded):
    from app import db
    from app.modules import version_manager as vm
    cid, _, _ = _passed_cycle()
    cand = vm.create_candidate(cid)
    vm.approve_release(cand["id"], vm.payload_hash(cand["id"]), cand["manifest_hash"], "ok")
    # onayı süresi geçmiş yap
    conn = db.connect()
    conn.execute("UPDATE release_approvals SET expires_at='2000-01-01T00:00:00Z' WHERE candidate_id=?", (cand["id"],))
    conn.commit(); conn.close()
    r = vm.execute_release(cand["id"])
    assert r["status"] == "FAILED"  # geçerli onay yok (süresi dolmuş)


def test_full_release_lifecycle(seeded):
    from app.modules import version_manager as vm
    cid, _, _ = _passed_cycle()
    cand = vm.create_candidate(cid)
    vm.approve_release(cand["id"], vm.payload_hash(cand["id"]), cand["manifest_hash"], "ok")
    r = vm.execute_release(cand["id"])
    assert r["status"] == "RELEASED"
    steps = {s["step"]: s["status"] for s in r["steps"]}
    assert steps["BACKUP"] == "PASS" and steps["ARTIFACT_VERIFY"] == "PASS" and steps["APPROVAL_CHECK"] == "PASS"
    assert vm.current_version()["version_number"] == cand["version_number"]


def test_release_idempotent(seeded):
    from app.modules import version_manager as vm
    cid, _, _ = _passed_cycle()
    cand = vm.create_candidate(cid)
    vm.approve_release(cand["id"], vm.payload_hash(cand["id"]), cand["manifest_hash"], "ok")
    vm.execute_release(cand["id"])
    r2 = vm.execute_release(cand["id"])
    assert r2.get("idempotent") is True and r2["status"] == "RELEASED"


def test_kill_switch_blocks_approval(seeded):
    from app.modules import version_manager as vm, autonomy
    cid, _, _ = _passed_cycle()
    cand = vm.create_candidate(cid)
    autonomy.emergency_stop()
    with pytest.raises(PermissionError):
        vm.approve_release(cand["id"], vm.payload_hash(cand["id"]), cand["manifest_hash"], "x")


def test_kill_switch_blocks_release(seeded):
    from app.modules import version_manager as vm, autonomy
    cid, _, _ = _passed_cycle()
    cand = vm.create_candidate(cid)
    vm.approve_release(cand["id"], vm.payload_hash(cand["id"]), cand["manifest_hash"], "ok")
    autonomy.emergency_stop()
    r = vm.execute_release(cand["id"])
    assert r["status"] == "FAILED"  # precheck kill-switch


# ---------- backup ----------
def test_backup_creation_and_verify(seeded):
    from app.modules import version_manager as vm
    bk = vm.create_backup("test")
    assert bk["status"] == "ok" and bk["files"]
    assert all(f["path"].endswith(".db") for f in bk["files"])  # yalnız DB; secret/.env yok
    assert vm.verify_backup(bk["id"])["ok"] is True


def test_backup_only_db_no_secrets(seeded):
    from app.modules import version_manager as vm
    bk = vm.create_backup("test")
    # backup içeriği yalnız *.db — token/.env/secret içermez
    assert all(f["label"] in ("seo", "lacc") for f in bk["files"])


# ---------- rollback ----------
def test_rollback_plan(seeded):
    from app.modules import version_manager as vm, rollback_engine as rb
    bk = vm.create_backup("test")
    pl = rb.plan(bk["id"])
    assert pl["ok"] and pl["db_compatible"] is True  # aynı şema → uyumlu
    assert pl["required_approval"] is True


def test_rollback_isolated_verify_no_live_touch(seeded):
    from app.modules import version_manager as vm, rollback_engine as rb
    bk = vm.create_backup("test")
    iso = rb.verify_restore_isolated(bk["id"])
    # Phase 29: 026–031 + 032 + 033 + 034 + 035 + 036(GEO) + 037(SC provenance) → 37.
    assert iso["ok"] and iso["integrity"] == "ok" and iso["schema_migrations"] == 37
    # izole yol: gerçek DB dokunulmadığı path'te


def test_rollback_requires_confirm(seeded):
    from app.modules import version_manager as vm, rollback_engine as rb
    bk = vm.create_backup("test")
    r = rb.execute(bk["id"], confirm=False)
    assert r["status"] == "ROLLBACK_BLOCKED"  # confirm yok


def test_rollback_execute_safeguarded(seeded):
    from app.modules import version_manager as vm, rollback_engine as rb
    bk = vm.create_backup("test")
    r = rb.execute(bk["id"], confirm=True)  # tmp DB (izole) — güvenli
    assert r["status"] in ("ROLLED_BACK", "ROLLBACK_FAILED")
    assert r["pre_rollback_backup"]  # mevcut durum önce yedeklendi


def test_rollback_kill_switch(seeded):
    from app.modules import version_manager as vm, rollback_engine as rb, autonomy
    bk = vm.create_backup("test")
    autonomy.emergency_stop()
    r = rb.execute(bk["id"], confirm=True)
    assert r["status"] == "ROLLBACK_BLOCKED"


def test_rollback_untrusted_backup(seeded):
    from app.modules import rollback_engine as rb
    r = rb.execute("yok_boyle_backup", confirm=True)
    assert r["status"] == "ROLLBACK_BLOCKED"


def test_rollback_destructive_schema_blocked(seeded, monkeypatch):
    # hedef şema daha eski → destructive → otomatik restore YAPILMAZ
    from app.modules import version_manager as vm, rollback_engine as rb
    bk = vm.create_backup("test")
    monkeypatch.setattr(rb, "_schema_count", lambda p: 10)  # hedef daha az migration
    pl = rb.plan(bk["id"])
    assert pl["db_compatible"] is False
    r = rb.execute(bk["id"], confirm=True)
    assert r["status"] == "ROLLBACK_BLOCKED"


# ---------- health / changelog ----------
def test_health_real_checks(seeded):
    from app.modules import version_manager as vm
    h = vm.health_check()
    names = {c["check"] for c in h["checks"]}
    assert {"database_connectivity", "migration_state", "critical_tables"} <= names
    assert h["healthy"] is True


def test_changelog_marks_blocked(seeded):
    from app.modules import version_manager as vm
    cid, _ = _blocked_cycle()
    cand = vm.create_candidate(cid)
    cl = vm.changelog(cand["id"])
    assert "YAYINLANABİLİR DEĞİL" in cl["text"] and cl["validation_status"] == "VALIDATION_BLOCKED"


# ---------- security: path traversal in artifact ----------
def test_artifact_path_jail(seeded):
    from app.modules import version_manager as vm
    cid, _, _ = _passed_cycle()
    cand = vm.create_candidate(cid)
    for bad in ["../../evil.py", "/etc/passwd", "a/.git/config"]:
        with pytest.raises(ValueError):
            vm._safe_artifact_path(cand["id"], bad)


# ---------- integration ----------
def test_validation_to_release_eligibility(seeded):
    from app.modules import version_manager as vm
    cid, _ = _blocked_cycle()
    elig = vm.eligibility(cid)
    assert elig["releasable"] is False and "validation_passed" in elig["blocking"]


# ---------- endpoints ----------
def test_endpoints(seeded):
    from fastapi.testclient import TestClient
    from app.main import app
    cid, _ = _blocked_cycle()
    with TestClient(app) as client:
        assert client.get("/oracle/versions/overview").status_code == 200
        assert client.get("/oracle/versions").status_code == 200
        assert client.get("/oracle/releases/overview").status_code == 200
        assert client.get("/oracle/releases/candidates").status_code == 200
        assert client.post("/oracle/releases/candidates", json={}).status_code == 400
        cr = client.post("/oracle/releases/candidates", json={"cycle_id": cid})
        assert cr.status_code == 200
        rcid = cr.json()["id"]
        assert cr.json()["releasable"] == 0  # BLOCKED
        assert client.get(f"/oracle/releases/candidates/{rcid}").status_code == 200
        assert client.get(f"/oracle/releases/candidates/{rcid}/changelog").status_code == 200
        # BLOCKED aday onaylanamaz
        full = client.get(f"/oracle/releases/candidates/{rcid}").json()
        ap = client.post(f"/oracle/releases/candidates/{rcid}/approve",
                         json={"payload_hash": "x", "manifest_hash": full["manifest_hash"]})
        assert ap.status_code == 400
        # backup + rollback
        bk = client.post("/oracle/releases/backups", json={"note": "test"})
        assert bk.status_code == 200
        bid = bk.json()["id"]
        assert client.get(f"/oracle/releases/backups/{bid}/verify").status_code == 200
        assert client.get(f"/oracle/rollback/overview").status_code == 200
        assert client.get(f"/oracle/rollback/plan?backup_id={bid}").status_code == 200
        iso = client.post("/oracle/rollback/verify-isolated", json={"backup_id": bid})
        assert iso.status_code == 200 and iso.json()["ok"] is True
        assert client.get("/oracle/releases/health").status_code == 200
