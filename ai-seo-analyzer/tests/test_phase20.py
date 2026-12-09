"""Phase 20 E2E: Validation & Benchmark Engine — precheck, bağımsız güvenlik, test planı,
baseline (yalnız ölçülebilir), BLOCKED dinamik yürütme (gerçek sandbox yok), regresyon/benchmark
dürüstlüğü, host/main-branch koruma, immutable sonuç, kill-switch, uçlar.

Deterministik; Ollama gerektirmez. Bu ortamda güvenli OS sandbox olmadığından dinamik testler
BLOCKED beklenir (yapılmış gibi gösterilmez)."""

import json
import uuid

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


def _opp():
    from app.modules import weakness_opportunity as wo
    wo.detect()
    return wo.opportunities()[0]["id"]


def _make_candidate(files, status="GENERATED", opportunity_id=None):
    """Phase 19 çıktısını taklit eder: improvement oturumu + workspace + generated files (diskte)."""
    from app import db
    from app.modules import improvement_lab as lab
    sid = uuid.uuid4().hex[:12]
    opportunity_id = opportunity_id or f"opp-{sid}"
    wsid = uuid.uuid4().hex[:12]
    wsdir = lab._session_dir(sid)
    wsdir.mkdir(parents=True, exist_ok=True)
    conn = db.connect()
    conn.execute("INSERT INTO improvement_sessions(id,opportunity_id,workspace_id,title,source_branch,"
                 "workspace_branch,status,model_name,generation_attempts,generated_files_count,"
                 "security_findings_count,static_review_result,created_at,updated_at) "
                 "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (sid, opportunity_id, wsid, "test candidate", "main", f"oracle/lab/{sid}", status,
                  "qwen2.5:3b", 1, len(files), 0, "STATIC_REVIEW_PASSED", "2026-11-19T00:00:00Z", "2026-11-19T00:00:00Z"))
    conn.execute("INSERT INTO improvement_workspaces(id,session_id,path,branch,isolated,state,created_at) "
                 "VALUES (?,?,?,?,?,?,?)", (wsid, sid, str(wsdir), f"oracle/lab/{sid}", 1, "ACTIVE", "2026-11-19T00:00:00Z"))
    for (rel, content, op, target) in files:
        if op != "delete":
            tp = lab._safe_target(sid, rel)
            tp.parent.mkdir(parents=True, exist_ok=True)
            tp.write_text(content, encoding="utf-8")
        conn.execute("INSERT INTO improvement_generated_files(id,session_id,file_path,operation,rationale,"
                     "target_path,size_bytes,content_hash,expected_tests,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (uuid.uuid4().hex[:12], sid, rel, op, "test", target, len(content.encode()),
                      lab._sha(content), "test_x", "2026-11-19T00:00:00Z"))
    conn.commit(); conn.close()
    return sid


_CLEAN = [("app/modules/demo.py", "def compute(n):\n    return n * 2\n", "create", "app/modules/demo.py")]
_DANGER = [("app/x.py", "import subprocess\nsubprocess.run(['ls'])\n", "create", "app/x.py")]
_BROKEN = [("app/broken.py", "def f(:\n  pass\n", "create", "app/broken.py")]


# ---------- migration + sandbox ----------
def test_migration_023(seeded):
    from app import db
    conn = db.connect()
    v = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    t = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    conn.close()
    assert "023_validation_benchmark" in v
    assert {"validation_runs", "validation_checks", "validation_test_plans", "validation_test_results",
            "validation_benchmarks", "validation_security_findings", "validation_baselines",
            "validation_events"} <= t


def test_sandbox_assessment_honest(seeded):
    from app.modules import validation_engine as ve
    sb = ve.assess_sandbox()
    # bu ortamda doğrulanabilir sandbox yok — dürüstçe raporlanmalı (uydurma 'available' yok)
    assert sb["available"] is False and sb["mechanism"] == "none"
    assert any(e["check"] == "sandbox_exec_deny_default" for e in sb["evidence"])


# ---------- create / precheck ----------
def test_create_requires_generated_files(seeded):
    from app.modules import validation_engine as ve
    sid = _make_candidate([])  # dosyasız
    with pytest.raises(ValueError):
        ve.create_validation(sid)


def test_create_invalid_session(seeded):
    from app.modules import validation_engine as ve
    with pytest.raises(ValueError):
        ve.create_validation("yok_boyle")


def test_precheck_passes_clean(seeded):
    from app.modules import validation_engine as ve
    sid = _make_candidate(_CLEAN)
    v = ve.create_validation(sid)
    r = ve.run_validation(v["id"])
    pc = r["report"]["precheck"]
    assert pc["passed"] is True


def test_precheck_file_hash_mismatch(seeded):
    from app.modules import validation_engine as ve, improvement_lab as lab
    sid = _make_candidate(_CLEAN)
    v = ve.create_validation(sid)
    # doğrulama oluşturulduktan sonra workspace dosyasını DEĞİŞTİR → bütünlük bozulur
    lab._safe_target(sid, "app/modules/demo.py").write_text("def compute(n):\n    return n * 3\n", encoding="utf-8")
    r = ve.run_validation(v["id"])
    assert r["status"] == "VALIDATION_BLOCKED"
    assert "file_hash_integrity" in r["report"]["precheck"]["blocking"] or r["report"]["precheck"]["file_mismatch"]


# ---------- security ----------
def test_security_critical_blocks(seeded):
    from app.modules import validation_engine as ve
    sid = _make_candidate(_DANGER)
    v = ve.create_validation(sid)
    r = ve.run_validation(v["id"])
    assert r["status"] == "VALIDATION_FAILED" and r["result_class"] == "REJECT"
    assert r["report"]["security"]["critical"] >= 1


def test_security_independent_not_trusting_candidate(seeded):
    # aday "güvenliyim" dese bile backend bağımsız tarar: zararlı desen yakalanır
    from app.modules import validation_engine as ve
    sid = _make_candidate([("app/y.py", "# güvenli :)\nimport os\nos.system('echo hi')\n", "create", "app/y.py")])
    v = ve.create_validation(sid)
    r = ve.run_validation(v["id"])
    assert r["result_class"] == "REJECT" and r["report"]["security"]["critical"] >= 1


# ---------- clean candidate → BLOCKED (no sandbox) ----------
def test_clean_candidate_blocked_no_sandbox(seeded):
    from app.modules import validation_engine as ve
    sid = _make_candidate(_CLEAN)
    v = ve.create_validation(sid)
    r = ve.run_validation(v["id"])
    # statik+güvenlik geçti ama güvenli yürütme yok → eksik test başarılı sayılmaz
    assert r["status"] == "VALIDATION_BLOCKED" and r["result_class"] == "BLOCKED"
    # STATIC testler GERÇEKTEN çalıştı
    statics = [t for t in r["test_results"] if t["test_type"] == "STATIC"]
    assert statics and all(t["status"] in ("PASSED", "SKIPPED") for t in statics)
    # dinamik testler BLOCKED (yapılmış gibi gösterilmez)
    dyn = [t for t in r["test_results"] if t["executed_in"] == "none"]
    assert dyn and all(t["status"] == "BLOCKED" for t in dyn)


def test_static_syntax_failure(seeded):
    from app.modules import validation_engine as ve
    sid = _make_candidate(_BROKEN)
    v = ve.create_validation(sid)
    r = ve.run_validation(v["id"])
    assert r["status"] == "VALIDATION_FAILED" and r["result_class"] == "NEEDS_MORE_WORK"


# ---------- test plan ----------
def test_test_plan_has_static_and_exec_required(seeded):
    from app.modules import validation_engine as ve
    sid = _make_candidate(_CLEAN)
    v = ve.create_validation(sid)
    r = ve.run_validation(v["id"])
    types = {t["test_type"] for t in r["test_plan"]}
    assert {"STATIC", "SECURITY", "UNIT", "REGRESSION"} <= types
    assert any(t["requires_execution"] == 1 for t in r["test_plan"])


# ---------- baseline / benchmark honesty ----------
def test_baseline_only_measurable(seeded):
    from app.modules import validation_engine as ve
    sid = _make_candidate(_CLEAN)
    v = ve.create_validation(sid)
    r = ve.run_validation(v["id"])
    bl = {b["metric"]: b for b in r["baselines"]}
    assert bl["candidate_total_bytes"]["value"] is not None       # gerçekten ölçüldü
    assert bl["api_response_time"]["value"] is None               # NOT_MEASURED (tahmin yok)
    assert bl["cpu_usage"]["measurement_method"] == "requires_safe_execution"


def test_benchmark_no_fabricated_perf(seeded):
    from app.modules import validation_engine as ve
    sid = _make_candidate(_CLEAN)
    v = ve.create_validation(sid)
    r = ve.run_validation(v["id"])
    perf = [b for b in r["benchmarks"] if b["category"] in ("performance", "resource", "reliability")]
    assert perf and all(b["verdict"] == "NOT_MEASURED" and b["candidate_value"] is None for b in perf)


def test_regression_blocked_without_sandbox(seeded):
    from app.modules import validation_engine as ve
    sid = _make_candidate(_CLEAN)
    v = ve.create_validation(sid)
    r = ve.run_validation(v["id"])
    assert r["report"]["regression"]["status"] == "BLOCKED"


# ---------- host / main branch protection ----------
def test_host_and_main_branch_unchanged(seeded):
    from app.modules import validation_engine as ve
    sid = _make_candidate(_CLEAN)
    v = ve.create_validation(sid)
    r = ve.run_validation(v["id"])
    rep = r["report"]
    assert rep["host_unchanged"] is True
    assert rep["source_head_before"] == rep["source_head_after"]


# ---------- immutable history ----------
def test_immutable_new_run_new_record(seeded):
    from app.modules import validation_engine as ve
    sid = _make_candidate(_CLEAN)
    v1 = ve.create_validation(sid); ve.run_validation(v1["id"])
    rep1 = ve.get_validation(v1["id"])["report"]
    v2 = ve.create_validation(sid)   # yeni değerlendirme → yeni kayıt
    assert v2["id"] != v1["id"]
    ve.run_validation(v2["id"])
    # eski rapor değişmedi (immutable)
    assert ve.get_validation(v1["id"])["report"] == rep1


def test_run_twice_rejected(seeded):
    from app.modules import validation_engine as ve
    sid = _make_candidate(_CLEAN)
    v = ve.create_validation(sid)
    ve.run_validation(v["id"])
    with pytest.raises(ValueError):
        ve.run_validation(v["id"])   # QUEUED değil


# ---------- kill-switch / autonomy ----------
def test_kill_switch_blocks(seeded):
    from app.modules import validation_engine as ve, autonomy
    sid = _make_candidate(_CLEAN)
    v = ve.create_validation(sid)
    autonomy.emergency_stop()
    r = ve.run_validation(v["id"])
    assert r["status"] == "VALIDATION_BLOCKED"
    assert "kill_switch_clear" in r["report"]["precheck"]["blocking"]


def test_autonomy_unchanged_by_validation(seeded):
    from app.modules import validation_engine as ve, autonomy
    before = autonomy.get_state()["global_level"]
    sid = _make_candidate(_CLEAN)
    v = ve.create_validation(sid)
    ve.run_validation(v["id"])
    assert autonomy.get_state()["global_level"] == before


# ---------- security: no execution of candidate ----------
def test_candidate_never_executed(seeded):
    # "rm -rf /" içeren aday: veri olarak taranır + CRITICAL işaretlenir; ASLA çalıştırılmaz
    from app.modules import validation_engine as ve
    sid = _make_candidate([("app/evil.py", "import os\n# rm -rf /\nos.system('rm -rf /tmp/nope')\n", "create", "app/evil.py")])
    v = ve.create_validation(sid)
    r = ve.run_validation(v["id"])
    assert r["status"] == "VALIDATION_FAILED"   # hata/komut çalıştırma YOK, güvenlikte reddedildi
    assert any(f["finding_type"] == "dangerous_code" for f in r["security_findings"])


# ---------- waiver ----------
def test_waive_requires_and_audits(seeded):
    from app.modules import validation_engine as ve
    sid = _make_candidate(_DANGER)
    v = ve.create_validation(sid)
    r = ve.run_validation(v["id"])
    fid = r["security_findings"][0]["id"]
    wr = ve.waive_finding(v["id"], fid)
    assert wr["waived"] is True
    full = ve.get_validation(v["id"])
    assert any(f["id"] == fid and f["waived"] == 1 for f in full["security_findings"])


def test_cancel(seeded):
    from app.modules import validation_engine as ve
    sid = _make_candidate(_CLEAN)
    v = ve.create_validation(sid)
    assert ve.cancel(v["id"])["status"] == "CANCELLED"


# ---------- endpoints ----------
def test_endpoints(seeded):
    from fastapi.testclient import TestClient
    from app.main import app
    sid = _make_candidate(_CLEAN)
    with TestClient(app) as client:
        assert client.get("/oracle/validation/overview").status_code == 200
        sa = client.get("/oracle/validation/sandbox-assessment")
        assert sa.status_code == 200 and sa.json()["available"] is False
        assert client.get("/oracle/validation/runs").status_code == 200
        assert client.post("/oracle/validation/runs", json={}).status_code == 400
        cr = client.post("/oracle/validation/runs", json={"session_id": sid})
        assert cr.status_code == 200
        vid = cr.json()["id"]
        assert client.get(f"/oracle/validation/runs/{vid}").status_code == 200
        assert client.get("/oracle/validation/runs/yok").status_code == 404
        rr = client.post(f"/oracle/validation/runs/{vid}/run")
        assert rr.status_code == 200 and rr.json()["status"] == "VALIDATION_BLOCKED"
        assert client.get(f"/oracle/validation/runs/{vid}/events").status_code == 200
