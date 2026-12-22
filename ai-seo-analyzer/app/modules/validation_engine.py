"""Phase 20 Validation & Benchmark Engine — Phase 19 kod adaylarını GÜVENLİ biçimde doğrular,
mevcut sistemle karşılaştırır, ölçer ve raporlar.

TEMEL İLKE: Oracle ürettiği kodun başarılı olduğunu İDDİA ETMEZ; bağımsız, tekrarlanabilir ve
GÜVENLİ testlerle kanıtlar. Eksik test başarılı sayılmaz.

GÜVENLİ ÇALIŞTIRMA (dürüst): Bu macOS 27.x/Apple Silicon ortamında doğrulanabilir bir OS-seviyesi
yürütme sandbox'ı KURULAMADI — container aracı yok (docker/podman/colima/lima/container); `sandbox-exec`
deny-default profilinde `/bin/echo` dahil her süreci SIGABRT ile öldürüyor; allow-default denylist ise
workspace dışı host dosyalarını (ör. /tmp) sızdırıyor. Bu yüzden ADAY KODUN DİNAMİK ÇALIŞTIRILMASI
kapalıdır (BLOCKED). Güvenli olmayan ortam sandbox olarak adlandırılmaz. Statik + güvenlik doğrulaması
GERÇEKTEN yapılır; dinamik testler dürüstçe BLOCKED raporlanır ve sonuç yapılmış gibi gösterilmez.

Mevcut sistemler yeniden üretilmez: Improvement Lab (Phase 19) oturum/dosya/hash/workspace,
Autonomy (Phase 17) kill-switch/izin, Weakness/Opportunity (Phase 18) kriterleri kullanılır.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import PurePosixPath

from .redact import clean
from .. import db
from ..config import PROJECT_DIR
from . import audit, autonomy, improvement_lab as lab, weakness_opportunity as wo

# ---- lifecycle ----
STATES = ["QUEUED", "PRECHECK", "SECURITY_CHECK", "ENVIRONMENT_CHECK", "TEST_PLAN",
          "BASELINE_CAPTURE", "TEST_EXECUTION", "REGRESSION_CHECK", "BENCHMARK", "RESULT_ANALYSIS",
          "VALIDATION_PASSED", "VALIDATION_FAILED", "VALIDATION_BLOCKED", "VALIDATION_INCONCLUSIVE",
          "CANCELLED"]
_TERMINAL = {"VALIDATION_PASSED", "VALIDATION_FAILED", "VALIDATION_BLOCKED",
             "VALIDATION_INCONCLUSIVE", "CANCELLED"}
RESULT_CLASSES = ["APPROVE_FOR_HUMAN_REVIEW", "REJECT", "NEEDS_MORE_WORK",
                  "INSUFFICIENT_EVIDENCE", "BLOCKED"]

# ---- bağımsız güvenlik tarama desenleri (Phase 19'u genişletir; adayın kendi kontrolüne güvenmez) ----
_SECRET_PATTERNS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "private_key"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "aws_access_key"),
    (re.compile(r"ghp_[A-Za-z0-9]{20,}"), "github_token"),
    (re.compile(r"sk-[A-Za-z0-9]{20,}"), "api_secret"),
    (re.compile(r"(?i)\b(api[_-]?key|secret|passwd|password|token)\s*[=:]\s*['\"][^'\"]{6,}['\"]"), "hardcoded_secret"),
]
_DANGEROUS = [
    (re.compile(r"\bos\.system\s*\("), "os_system", "CRITICAL"),
    (re.compile(r"\bsubprocess\.(run|call|Popen|check_output|check_call)\s*\("), "subprocess_exec", "CRITICAL"),
    (re.compile(r"\bos\.popen\s*\("), "os_popen", "CRITICAL"),
    (re.compile(r"\b(eval|exec)\s*\("), "dynamic_exec", "CRITICAL"),
    (re.compile(r"\b__import__\s*\("), "dynamic_import", "HIGH"),
    (re.compile(r"\bimport\s+(socket|ftplib|telnetlib|paramiko|http\.client|urllib\.request|requests|httpx)\b"), "network_import", "HIGH"),
    (re.compile(r"\bshutil\.rmtree\s*\("), "recursive_delete", "HIGH"),
    (re.compile(r"\bpickle\.loads?\s*\("), "pickle_load", "HIGH"),
    (re.compile(r"\bopen\s*\(\s*['\"]/(?:etc|var|Users|private)"), "absolute_host_path", "HIGH"),
    (re.compile(r"\brm\s+-rf\b"), "shell_rm_rf", "CRITICAL"),
    (re.compile(r"\b(pip|pip3)\s+install\b"), "package_install", "HIGH"),
]
# ana-repo hedefi güvenlik-kritik mi (daha katı kurallar)
_SECURITY_CRITICAL_HINTS = ("autonomy", "approval", "kill", "net_security", "permission",
                            "auth", "security", "/db.py", "config.py", "requirements",
                            "pyproject", "migration", "credential", "token")
_SEV_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _j(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def _loads(v, d=None):
    try:
        return json.loads(v) if v else (d if d is not None else {})
    except (json.JSONDecodeError, TypeError):
        return d if d is not None else {}


# ================= SANDBOX GÜVENLİK DEĞERLENDİRMESİ (empirik, tekrarlanabilir, dürüst) =================
def assess_sandbox() -> dict:
    """Gerçek izolasyon mekanizması var mı? Container araçları + sandbox-exec deny-default davranışı
    canlı olarak ölçülür. Kanıtsız 'sandbox' iddia edilmez."""
    evidence = []
    # 1) container/VM araçları
    tools = {t: shutil.which(t) for t in ("docker", "podman", "container", "colima", "lima", "nerdctl")}
    present = {k: v for k, v in tools.items() if v}
    evidence.append({"check": "container_tooling", "result": present or "none"})
    # 2) sandbox-exec deny-default canlı probe (sabit, güvenli komut — kullanıcı girdisi yok)
    sbx_usable = False
    sbx_detail = "not_tested"
    if shutil.which("sandbox-exec"):
        try:
            r = subprocess.run(
                ["/usr/bin/sandbox-exec", "-p", "(version 1)(deny default)", "/bin/echo", "ok"],
                capture_output=True, text=True, timeout=5)
            # deny-default altında /bin/echo bile çalışabiliyorsa temel bir ortam var demektir
            sbx_usable = (r.returncode == 0 and r.stdout.strip() == "ok")
            sbx_detail = f"returncode={r.returncode}" + (" (SIGABRT)" if r.returncode == 134 else "")
        except Exception as exc:
            sbx_detail = f"error:{type(exc).__name__}"
    evidence.append({"check": "sandbox_exec_deny_default", "usable": sbx_usable, "detail": sbx_detail})
    available = bool(present) or sbx_usable
    mechanism = ("container:" + next(iter(present))) if present else ("sandbox-exec" if sbx_usable else "none")
    reason = ("Doğrulanabilir izolasyon mekanizması bulundu." if available else
              "Doğrulanabilir OS-seviyesi yürütme sandbox'ı YOK: container aracı yok ve sandbox-exec "
              "deny-default süreçleri SIGABRT ile öldürüyor. Dinamik aday çalıştırma BLOCKED.")
    return {"available": available, "mechanism": mechanism, "evidence": evidence, "reason": reason,
            "os": "macOS/arm64", "assessed_at": _now()}


# ================= EVENT =================
def _event(vid: str, event_type: str, actor: str = "system", detail: str = "") -> None:
    detail = clean(detail, 400)
    conn = db.connect()
    try:
        conn.execute("INSERT INTO validation_events(validation_id,event_type,actor,detail,created_at) "
                     "VALUES (?,?,?,?,?)", (vid, event_type, actor, detail[:400], _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("learning", f"validation_{event_type}", "validation_run", vid, actor, detail[:160])


def _transition(vid: str, to: str, actor: str = "system", **fields) -> None:
    sets = ["status=?", "updated_at=?"]
    vals: list = [to, _now()]
    for k, v in fields.items():
        sets.append(f"{k}=?"); vals.append(v)
    vals.append(vid)
    conn = db.connect()
    try:
        conn.execute(f"UPDATE validation_runs SET {', '.join(sets)} WHERE id=?", vals)
        conn.commit()
    finally:
        conn.close()
    _event(vid, to, actor)


def _add_check(vid, phase, check_id, status, evidence="", failure_reason=""):
    conn = db.connect()
    try:
        conn.execute("INSERT INTO validation_checks(id,validation_id,phase,check_id,status,evidence,"
                     "failure_reason,checked_at) VALUES (?,?,?,?,?,?,?,?)",
                     (uuid.uuid4().hex[:12], vid, phase, check_id, status, str(evidence)[:300],
                      str(failure_reason)[:300], _now()))
        conn.commit()
    finally:
        conn.close()


def _add_finding(vid, severity, path, line, ftype, desc, ev=""):
    conn = db.connect()
    try:
        conn.execute("INSERT INTO validation_security_findings(id,validation_id,severity,file_path,line_number,"
                     "finding_type,description,evidence,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (uuid.uuid4().hex[:12], vid, severity, path, line, ftype, desc, str(ev)[:200], _now()))
        conn.commit()
    finally:
        conn.close()


# ================= CREATE =================
def create_validation(session_id: str, actor: str = "user") -> dict:
    s = lab.get_session(session_id)
    if not s:
        raise ValueError("Improvement oturumu bulunamadı.")
    # yalnız üretilmiş/incelenmiş adaylar doğrulanabilir
    if s["status"] not in ("GENERATED", "STATIC_REVIEW", "REVIEW_REQUIRED", "ACCEPTED_FOR_VALIDATION"):
        raise ValueError(f"Oturum doğrulamaya uygun durumda değil (mevcut: {s['status']}).")
    files = s.get("generated_files", [])
    if not files:
        raise ValueError("Doğrulanacak üretilmiş dosya yok.")
    vid = uuid.uuid4().hex[:12]
    fhash = _files_hash(files)
    conn = db.connect()
    try:
        conn.execute("INSERT INTO validation_runs(id,session_id,opportunity_id,status,files_hash,source_branch,"
                     "created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
                     (vid, session_id, s.get("opportunity_id"), "QUEUED", fhash, s.get("source_branch"),
                      _now(), _now()))
        conn.commit()
    finally:
        conn.close()
    _event(vid, "QUEUED", actor, f"session={session_id}")
    return get_validation(vid)


def _files_hash(files: list[dict]) -> str:
    import hashlib
    h = hashlib.sha256()
    for f in sorted(files, key=lambda x: x.get("file_path", "")):
        h.update(f"{f.get('file_path')}:{f.get('content_hash')}:{f.get('operation')}".encode())
    return h.hexdigest()[:32]


def _git_head() -> str:
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(PROJECT_DIR),
                           capture_output=True, text=True, timeout=5)
        return (r.stdout or "").strip() or "unknown"
    except Exception:
        return "unknown"


# ================= ORCHESTRATOR =================
def run_validation(vid: str, actor: str = "user") -> dict:
    """Tüm doğrulama hattını yürütür. Dinamik aday çalıştırma güvenli sandbox yoksa BLOCKED.
    Sonuç IMMUTABLE olarak kaydedilir. Kill-switch etkinse başlamaz."""
    v = get_validation(vid)
    if not v:
        raise ValueError("Doğrulama bulunamadı.")
    if v["status"] != "QUEUED":
        raise ValueError(f"QUEUED durumunda değil (mevcut: {v['status']}).")

    head0 = _git_head()
    sbx = assess_sandbox()
    _set(vid, source_head=head0, sandbox_mechanism=sbx["mechanism"],
         execution_mode="sandboxed" if sbx["available"] else "static_only")

    report: dict = {"validation_id": vid, "session_id": v["session_id"], "opportunity_id": v.get("opportunity_id"),
                    "sandbox_assessment": sbx, "source_head_before": head0}

    # 1) PRECHECK
    _transition(vid, "PRECHECK", actor)
    pc = _precheck(vid, v["session_id"], v["files_hash"])
    report["precheck"] = pc
    if not pc["passed"]:
        return _finalize(vid, "VALIDATION_BLOCKED", "BLOCKED", report,
                         f"Precheck başarısız: {pc['blocking']}", head0)

    # 2) SECURITY_CHECK (bağımsız, genişletilmiş)
    _transition(vid, "SECURITY_CHECK", actor)
    sec = _security_check(vid, v["session_id"])
    report["security"] = sec
    if sec["critical"] or sec["high"]:
        return _finalize(vid, "VALIDATION_FAILED", "REJECT", report,
                         f"Güvenlik: {sec['critical']} CRITICAL / {sec['high']} HIGH bulgu.", head0)

    # 3) ENVIRONMENT_CHECK (güvenli yürütme ortamı var mı)
    _transition(vid, "ENVIRONMENT_CHECK", actor)
    env_ok = sbx["available"]
    _add_check(vid, "ENVIRONMENT", "safe_execution_boundary", "PASS" if env_ok else "BLOCKED",
               sbx["mechanism"], "" if env_ok else sbx["reason"])
    report["environment"] = {"safe_execution": env_ok, "mechanism": sbx["mechanism"], "reason": sbx["reason"]}

    # 4) TEST_PLAN
    _transition(vid, "TEST_PLAN", actor)
    plan = _generate_test_plan(vid, v["session_id"])
    report["test_plan"] = plan

    # 5) BASELINE_CAPTURE (yalnız gerçekten ölçülebilen)
    _transition(vid, "BASELINE_CAPTURE", actor)
    report["baseline"] = _capture_baseline(vid, v["session_id"])

    # 6) TEST_EXECUTION — STATIC gerçekten çalışır; DYNAMIC güvenli sandbox yoksa BLOCKED
    _transition(vid, "TEST_EXECUTION", actor)
    exec_res = _execute_tests(vid, v["session_id"], plan, env_ok)
    report["test_results"] = exec_res

    # 7) REGRESSION_CHECK — adayı güvenle uygulayıp çalıştıramadığımız için aday-regresyonu BLOCKED
    _transition(vid, "REGRESSION_CHECK", actor)
    report["regression"] = _regression_check(vid, env_ok)

    # 8) BENCHMARK — yalnız statik/yapısal ölçüm; çalıştırma gerektirenler NOT_MEASURED
    _transition(vid, "BENCHMARK", actor)
    report["benchmark"] = _benchmark(vid, v["session_id"], env_ok)

    # 9) RESULT_ANALYSIS
    _transition(vid, "RESULT_ANALYSIS", actor)
    static_fail = any(r["status"] == "FAILED" for r in exec_res["results"] if r["test_type"] == "STATIC")
    if static_fail:
        return _finalize(vid, "VALIDATION_FAILED", "NEEDS_MORE_WORK", report,
                         "Statik testlerden en az biri başarısız.", head0)
    if not env_ok:
        # statik + güvenlik geçti ama dinamik doğrulama yapılamadı → eksik test başarılı sayılmaz
        return _finalize(vid, "VALIDATION_BLOCKED", "BLOCKED", report,
                         "Statik+güvenlik geçti; güvenli yürütme ortamı olmadığından dinamik doğrulama BLOCKED. "
                         "İnsan incelemesi mümkün, ancak 'çalışıyor' olarak KANITLANMADI.", head0)
    # (gelecekte gerçek sandbox varsa) dinamik sonuçlara göre PASSED/INCONCLUSIVE
    dyn_fail = any(r["status"] == "FAILED" for r in exec_res["results"] if r["executed_in"] == "sandbox")
    if dyn_fail:
        return _finalize(vid, "VALIDATION_FAILED", "NEEDS_MORE_WORK", report, "Dinamik test başarısız.", head0)
    return _finalize(vid, "VALIDATION_PASSED", "APPROVE_FOR_HUMAN_REVIEW", report,
                     "Statik+güvenlik+dinamik testler geçti (insan incelemesi gerekir; otomatik merge DEĞİL).", head0)


def _finalize(vid, status, result_class, report, note, head0) -> dict:
    head1 = _git_head()
    report["source_head_after"] = head1
    report["host_unchanged"] = (head0 == head1)
    report["final_note"] = note
    report["result_class"] = result_class
    conf = 0.9 if status == "VALIDATION_PASSED" else (0.3 if status == "VALIDATION_BLOCKED" else 0.6)
    _set(vid, report=_j(report), result_class=result_class, confidence=conf,
         source_head=head1, finalized_at=_now())
    _transition(vid, status, "system")
    out = get_validation(vid)
    out["report"] = report
    return out


def _set(vid: str, **fields) -> None:
    if not fields:
        return
    sets = [f"{k}=?" for k in fields] + ["updated_at=?"]
    vals = list(fields.values()) + [_now(), vid]
    conn = db.connect()
    try:
        conn.execute(f"UPDATE validation_runs SET {', '.join(sets)} WHERE id=?", vals)
        conn.commit()
    finally:
        conn.close()


# ================= PRECHECK =================
def _precheck(vid: str, session_id: str, expected_hash: str) -> dict:
    s = lab.get_session(session_id)
    blocking = []

    def chk(cid, ok, ev="", fr=""):
        _add_check(vid, "PRECHECK", cid, "PASS" if ok else "FAIL", ev, fr)
        if not ok:
            blocking.append(cid)

    chk("session_exists", bool(s), ev=session_id)
    if not s:
        return {"passed": False, "blocking": blocking}
    chk("session_status", s["status"] in ("GENERATED", "STATIC_REVIEW", "REVIEW_REQUIRED", "ACCEPTED_FOR_VALIDATION"),
        ev=s["status"])
    files = s.get("generated_files", [])
    chk("candidate_exists", bool(files), ev=f"{len(files)} dosya")
    # dosya hash bütünlüğü: DB kaydı ile DİSK içeriği eşleşiyor mu
    mismatch = []
    for f in files:
        try:
            cur = lab._safe_target(session_id, f["file_path"])
            if f["operation"] == "delete":
                continue
            if not cur.is_file():
                mismatch.append(f["file_path"] + ":missing"); continue
            if lab._sha(cur.read_text(encoding="utf-8", errors="replace")) != f["content_hash"]:
                mismatch.append(f["file_path"] + ":hash")
        except (ValueError, OSError) as exc:
            mismatch.append(f"{f['file_path']}:{type(exc).__name__}")
    chk("file_hash_integrity", not mismatch, ev=mismatch or "ok", fr=str(mismatch))
    chk("files_hash_stable", _files_hash(files) == expected_hash, ev=expected_hash)
    ws = s.get("workspace") or {}
    chk("workspace_present", bool(ws.get("path")) and ws.get("state") == "ACTIVE", ev=ws.get("state"))
    chk("static_review_done", bool(s.get("static_review_result")), ev=s.get("static_review_result"))
    high = [fd for fd in s.get("findings", []) if fd.get("severity") in ("high", "critical")]
    chk("no_high_static_findings", not high, ev=f"{len(high)} high/critical", fr=str(high[:3]))
    # autonomy / kill-switch
    st = autonomy.get_state()
    chk("kill_switch_clear", not st.get("emergency_stop"), ev="emergency_stop", fr="kill-switch aktif")
    chk("not_paused", not st.get("paused"), ev="paused")
    return {"passed": not blocking, "blocking": blocking, "file_mismatch": mismatch}


# ================= SECURITY VALIDATION (bağımsız) =================
def _security_check(vid: str, session_id: str) -> dict:
    s = lab.get_session(session_id)
    counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "INFO": 0}
    for f in s.get("generated_files", []):
        rel = f["file_path"]
        # path güvenliği (bağımsız yeniden doğrulama)
        try:
            lab.validate_rel_path(rel)
        except ValueError as exc:
            counts["CRITICAL"] += 1
            _add_finding(vid, "CRITICAL", rel, None, "path_validation", f"Geçersiz yol: {exc}")
            continue
        if any(h in (f.get("target_path") or "").lower() for h in _SECURITY_CRITICAL_HINTS):
            counts["HIGH"] += 1
            _add_finding(vid, "HIGH", rel, None, "security_critical_target",
                         "Güvenlik-kritik dosya hedefi (autonomy/approval/kill-switch/config/migration/auth).",
                         f.get("target_path"))
        if f["operation"] == "delete":
            continue
        try:
            content = lab._safe_target(session_id, rel).read_text(encoding="utf-8", errors="replace")
        except (ValueError, OSError) as exc:
            counts["HIGH"] += 1
            _add_finding(vid, "HIGH", rel, None, "read_error", str(exc))
            continue
        lines = content.splitlines()
        for pat, name in _SECRET_PATTERNS:
            for i, ln in enumerate(lines, 1):
                if pat.search(ln):
                    counts["CRITICAL"] += 1
                    _add_finding(vid, "CRITICAL", rel, i, "secret", f"Olası gizli bilgi: {name}", ln.strip())
        for pat, name, sev in _DANGEROUS:
            for i, ln in enumerate(lines, 1):
                if pat.search(ln):
                    counts[sev] += 1
                    _add_finding(vid, sev, rel, i, "dangerous_code", f"Şüpheli/yasak: {name}", ln.strip())
    _add_check(vid, "SECURITY", "independent_scan",
               "FAIL" if (counts["CRITICAL"] or counts["HIGH"]) else "PASS",
               _j(counts))
    return {"counts": counts, "critical": counts["CRITICAL"], "high": counts["HIGH"],
            "note": "Bağımsız backend taraması (adayın kendi kontrolüne güvenilmez). "
                    "CRITICAL/HIGH → doğrulama başarısız/bloke. İstisna audit + kullanıcı onayı gerektirir."}


# ================= TEST PLAN GENERATOR (deterministik) =================
def _generate_test_plan(vid: str, session_id: str) -> dict:
    s = lab.get_session(session_id)
    opp = wo.get_opportunity(s.get("opportunity_id") or "") or {}
    crit = opp.get("measurable_success_criteria") or ""
    tests = []

    def add(ttype, name, desc, target, expected, risk, needs_exec):
        tid = f"T{len(tests)+1:02d}"
        tests.append({"test_id": tid, "name": name, "test_type": ttype, "description": desc,
                      "target": target, "expected": expected, "success_criteria": crit,
                      "risk_level": risk, "requires_execution": 1 if needs_exec else 0})

    for f in s.get("generated_files", []):
        rel = f["file_path"]
        ext = PurePosixPath(rel).suffix.lower()
        add("STATIC", f"Syntax: {rel}", "Sözdizim/ayrıştırma kontrolü", rel, "ayrıştırılabilir kod", "low", False)
        add("SECURITY", f"Security scan: {rel}", "Bağımsız güvenlik taraması", rel, "CRITICAL/HIGH yok", "medium", False)
        if ext == ".py":
            add("UNIT", f"Unit: {rel}", "Önerilen birim testleri (güvenli sandbox gerekir)", rel,
                "test başarılı", "medium", True)
    add("INTEGRATION", "API integration", "Uç/sözleşme uyumu (güvenli sandbox gerekir)", "app/main.py",
        "sözleşme korunur", "high", True)
    add("REGRESSION", "Existing suite", "Mevcut test paketini bozmamalı (güvenli sandbox gerekir)", "tests/", "0 regresyon", "high", True)
    add("PERFORMANCE", "Perf benchmark", "p50/p95 işlem süresi (ölçüm gerekir)", "-", "regresyon yok", "low", True)
    add("RESOURCE", "Resource usage", "CPU/RAM tavanı (ölçüm gerekir)", "-", "sınır içinde", "low", True)

    conn = db.connect()
    try:
        for t in tests:
            conn.execute("INSERT INTO validation_test_plans(id,validation_id,test_id,name,test_type,description,"
                         "target,expected,success_criteria,risk_level,requires_execution,created_at) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (uuid.uuid4().hex[:12], vid, t["test_id"], t["name"], t["test_type"], t["description"],
                          t["target"], t["expected"], t["success_criteria"], t["risk_level"],
                          t["requires_execution"], _now()))
        conn.commit()
    finally:
        conn.close()
    return {"tests": tests, "count": len(tests),
            "note": "Komutlar backend allowlist + güvenlik kontrolünden geçmeden çalıştırılmaz. "
                    "requires_execution=1 testler güvenli sandbox olmadan çalıştırılamaz (BLOCKED)."}


# ================= BASELINE (yalnız ölçülebilir) =================
def _capture_baseline(vid: str, session_id: str) -> dict:
    s = lab.get_session(session_id)
    metrics = []

    def rec(metric, value, unit, method, sample, conf):
        metrics.append({"metric": metric, "value": value, "unit": unit, "measurement_method": method,
                        "sample_size": sample, "confidence": conf})

    # gerçekten ölçülebilen yapısal metrikler (çalıştırma gerektirmez)
    total_bytes = sum(int(f.get("size_bytes") or 0) for f in s.get("generated_files", []))
    rec("candidate_total_bytes", float(total_bytes), "bytes", "static_file_stat",
        len(s.get("generated_files", [])), 0.95)
    rec("candidate_file_count", float(len(s.get("generated_files", []))), "files", "static_count",
        len(s.get("generated_files", [])), 0.95)
    # çalıştırma gerektiren metrikler → NOT_MEASURED (tahmin ÜRETME)
    for m, u in [("api_response_time", "ms"), ("cpu_usage", "%"), ("ram_peak", "MB"),
                 ("success_rate", "ratio"), ("error_rate", "ratio")]:
        rec(m, None, u, "requires_safe_execution", 0, None)

    conn = db.connect()
    try:
        for m in metrics:
            conn.execute("INSERT INTO validation_baselines(id,validation_id,metric,value,unit,measurement_method,"
                         "sample_size,environment,confidence,measured_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (uuid.uuid4().hex[:12], vid, m["metric"], m["value"], m["unit"],
                          m["measurement_method"], m["sample_size"], "static", m["confidence"], _now()))
        conn.commit()
    finally:
        conn.close()
    return {"metrics": metrics, "note": "Yalnız gerçekten ölçülen değerler; ölçülemeyen = NOT_MEASURED "
                                        "(tahmini baseline ÜRETİLMEZ)."}


# ================= TEST EXECUTION =================
def _execute_tests(vid: str, session_id: str, plan: dict, env_ok: bool) -> dict:
    s = lab.get_session(session_id)
    results = []

    def rec(test_id, ttype, status, expected, actual, dur, where, ev=""):
        results.append({"test_id": test_id, "test_type": ttype, "status": status, "expected": expected,
                        "actual": actual, "duration_ms": dur, "executed_in": where, "evidence": ev})

    file_by_target = {f["file_path"]: f for f in s.get("generated_files", [])}
    for t in plan["tests"]:
        if t["requires_execution"] and not env_ok:
            # güvenli sandbox yok → dürüstçe BLOCKED (yapılmış gibi gösterilmez)
            rec(t["test_id"], t["test_type"], "BLOCKED", t["expected"],
                "Güvenli yürütme ortamı yok — çalıştırılmadı.", None, "none")
            continue
        if t["test_type"] == "STATIC":
            f = file_by_target.get(t["target"])
            t0 = time.time()
            if not f or f["operation"] == "delete":
                rec(t["test_id"], "STATIC", "SKIPPED", t["expected"], "içerik yok", 0, "static")
                continue
            try:
                content = lab._safe_target(session_id, t["target"]).read_text(encoding="utf-8", errors="replace")
                ext = PurePosixPath(t["target"]).suffix.lower()
                if ext == ".py":
                    ast.parse(content); ok, actual = True, "ast.parse OK"
                elif ext == ".json":
                    json.loads(content); ok, actual = True, "json OK"
                else:
                    ok, actual = True, "syntax kontrolü uygulanmadı (desteklenmeyen tür)"
                rec(t["test_id"], "STATIC", "PASSED" if ok else "FAILED", t["expected"], actual,
                    int((time.time()-t0)*1000), "static")
            except (SyntaxError, json.JSONDecodeError) as exc:
                rec(t["test_id"], "STATIC", "FAILED", t["expected"], f"{type(exc).__name__}: {exc}",
                    int((time.time()-t0)*1000), "static")
            except (ValueError, OSError) as exc:
                rec(t["test_id"], "STATIC", "ERROR", t["expected"], str(exc), 0, "static")
        elif t["test_type"] == "SECURITY":
            # güvenlik zaten SECURITY_CHECK fazında bağımsız yapıldı → burada referans
            rec(t["test_id"], "SECURITY", "PASSED", t["expected"], "SECURITY_CHECK fazında yapıldı", 0, "static")
        else:
            rec(t["test_id"], t["test_type"], "BLOCKED", t["expected"],
                "Güvenli yürütme ortamı yok.", None, "none")

    conn = db.connect()
    try:
        for r in results:
            conn.execute("INSERT INTO validation_test_results(id,validation_id,test_id,test_type,status,expected,"
                         "actual,duration_ms,evidence,executed_in,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (uuid.uuid4().hex[:12], vid, r["test_id"], r["test_type"], r["status"], r["expected"],
                          str(r["actual"])[:400], r["duration_ms"], str(r["evidence"])[:200], r["executed_in"], _now()))
        conn.commit()
    finally:
        conn.close()
    summary = {"total": len(results), "passed": sum(1 for r in results if r["status"] == "PASSED"),
               "failed": sum(1 for r in results if r["status"] == "FAILED"),
               "blocked": sum(1 for r in results if r["status"] == "BLOCKED"),
               "skipped": sum(1 for r in results if r["status"] == "SKIPPED")}
    return {"results": results, "summary": summary,
            "note": "STATIC testler gerçekten çalıştı. requires_execution testler güvenli sandbox olmadan BLOCKED "
                    "(yapılmış gibi gösterilmez)."}


# ================= REGRESSION =================
def _regression_check(vid: str, env_ok: bool) -> dict:
    if not env_ok:
        _add_check(vid, "ENVIRONMENT", "candidate_regression", "BLOCKED", "",
                   "Aday güvenle uygulanıp çalıştırılamadığı için regresyon ölçülemedi.")
        return {"status": "BLOCKED",
                "note": "Aday kodu ana koda uygulamadan ve güvenli ortamda çalıştırmadan regresyon ölçülemez. "
                        "Test sayısı/başarı oranı UYDURULMAZ.", "regressions": []}
    return {"status": "NOT_RUN", "note": "Gerçek sandbox mevcutsa mevcut test paketi baseline alınır.", "regressions": []}


# ================= BENCHMARK =================
def _benchmark(vid: str, session_id: str, env_ok: bool) -> dict:
    s = lab.get_session(session_id)
    rows = []

    def rec(category, metric, base, cand, unit, sample, verdict, env="static"):
        delta = (cand - base) if (base is not None and cand is not None) else None
        rows.append({"category": category, "metric": metric, "baseline_value": base, "candidate_value": cand,
                     "delta": delta, "unit": unit, "sample_size": sample, "verdict": verdict, "measurement_env": env})

    # yapısal (gerçek, çalıştırmasız): aday dosya boyutu vs mevcut hedef dosya
    for f in s.get("generated_files", []):
        tgt = (f.get("target_path") or "").strip()
        base = None
        if f["operation"] in ("modify", "delete") and tgt:
            try:
                p = (PROJECT_DIR / lab.validate_rel_path(tgt)).resolve()
                if PROJECT_DIR.resolve() in p.parents and p.is_file():
                    base = float(len(p.read_bytes()))
            except (ValueError, OSError):
                base = None
        cand = float(f.get("size_bytes") or 0)
        verdict = "INSUFFICIENT_SAMPLE" if base is None else "MEASURED_STRUCTURAL"
        rec("regression", f"bytes:{f['file_path']}", base, cand, "bytes", 1, verdict)
    # çalıştırma gerektiren kategoriler → NOT_MEASURED
    for cat, metric, unit in [("performance", "p50_latency", "ms"), ("performance", "p95_latency", "ms"),
                              ("resource", "peak_ram", "MB"), ("resource", "cpu", "%"),
                              ("reliability", "error_rate", "ratio"), ("functional", "output_accuracy", "ratio")]:
        rec(cat, metric, None, None, unit, 0, "NOT_MEASURED")

    conn = db.connect()
    try:
        for r in rows:
            conn.execute("INSERT INTO validation_benchmarks(id,validation_id,category,metric,baseline_value,"
                         "candidate_value,delta,unit,sample_size,verdict,measurement_env,created_at) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (uuid.uuid4().hex[:12], vid, r["category"], r["metric"], r["baseline_value"],
                          r["candidate_value"], r["delta"], r["unit"], r["sample_size"], r["verdict"],
                          r["measurement_env"], _now()))
        conn.commit()
    finally:
        conn.close()
    return {"benchmarks": rows,
            "note": "Yalnız yapısal (çalıştırmasız) ölçüm gerçek; performans/kaynak/güvenilirlik güvenli "
                    "sandbox olmadan NOT_MEASURED. Yeterli örneklem yoksa INSUFFICIENT_SAMPLE. Uydurma metrik yok."}


# ================= ACTIONS =================
def waive_finding(vid: str, finding_id: str, actor: str = "user") -> dict:
    """Güvenlik bulgusuna istisna tanı — audit + kullanıcı onayı gerektirir (otomatik değil)."""
    conn = db.connect()
    try:
        r = conn.execute("SELECT severity FROM validation_security_findings WHERE id=? AND validation_id=?",
                         (finding_id, vid)).fetchone()
        if not r:
            raise ValueError("Bulgu bulunamadı.")
        conn.execute("UPDATE validation_security_findings SET waived=1, waived_by=? WHERE id=?", (actor, finding_id))
        conn.commit()
    finally:
        conn.close()
    _event(vid, "SECURITY_WAIVER", actor, f"finding={finding_id} severity={r[0]}")
    return {"validation_id": vid, "finding_id": finding_id, "waived": True,
            "note": "İstisna audit'e kaydedildi; doğrulama sonucunu otomatik değiştirmez."}


def cancel(vid: str, actor: str = "user") -> dict:
    v = get_validation(vid)
    if not v:
        raise ValueError("Doğrulama bulunamadı.")
    if v["status"] in _TERMINAL:
        raise ValueError(f"Zaten sonlanmış ({v['status']}).")
    _set(vid, finalized_at=_now())
    _transition(vid, "CANCELLED", actor)
    return {"validation_id": vid, "status": "CANCELLED"}


# ================= READ =================
def get_validation(vid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM validation_runs WHERE id=?", (vid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["report"] = _loads(d.get("report"), {})
        d["checks"] = [dict(x) for x in conn.execute(
            "SELECT * FROM validation_checks WHERE validation_id=? ORDER BY checked_at", (vid,)).fetchall()]
        d["test_plan"] = [dict(x) for x in conn.execute(
            "SELECT * FROM validation_test_plans WHERE validation_id=?", (vid,)).fetchall()]
        d["test_results"] = [dict(x) for x in conn.execute(
            "SELECT * FROM validation_test_results WHERE validation_id=?", (vid,)).fetchall()]
        d["security_findings"] = [dict(x) for x in conn.execute(
            "SELECT * FROM validation_security_findings WHERE validation_id=? ORDER BY "
            "CASE severity WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 "
            "WHEN 'LOW' THEN 3 ELSE 4 END", (vid,)).fetchall()]
        d["baselines"] = [dict(x) for x in conn.execute(
            "SELECT * FROM validation_baselines WHERE validation_id=?", (vid,)).fetchall()]
        d["benchmarks"] = [dict(x) for x in conn.execute(
            "SELECT * FROM validation_benchmarks WHERE validation_id=?", (vid,)).fetchall()]
        return d
    finally:
        conn.close()


def list_validations(status: str | None = None, session_id: str | None = None, limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        q = "SELECT * FROM validation_runs"
        cond, params = [], []
        if status:
            cond.append("status=?"); params.append(status)
        if session_id:
            cond.append("session_id=?"); params.append(session_id)
        if cond:
            q += " WHERE " + " AND ".join(cond)
        q += " ORDER BY created_at DESC LIMIT ?"; params.append(limit)
        rows = [dict(r) for r in conn.execute(q, params).fetchall()]
    finally:
        conn.close()
    for r in rows:
        r["report"] = _loads(r.get("report"), {})
    return rows


def events(vid: str, limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM validation_events WHERE validation_id=? ORDER BY id DESC LIMIT ?", (vid, limit)).fetchall()]
    finally:
        conn.close()


def overview() -> dict:
    conn = db.connect()
    try:
        by_status = {r[0]: r[1] for r in conn.execute(
            "SELECT status, COUNT(*) FROM validation_runs GROUP BY status").fetchall()}
        by_result = {r[0]: r[1] for r in conn.execute(
            "SELECT result_class, COUNT(*) FROM validation_runs WHERE result_class IS NOT NULL "
            "GROUP BY result_class").fetchall()}
    finally:
        conn.close()
    sbx = assess_sandbox()
    total = sum(by_status.values())
    return {
        "total_validations": total, "by_status": by_status, "by_result": by_result,
        "passed": by_status.get("VALIDATION_PASSED", 0), "failed": by_status.get("VALIDATION_FAILED", 0),
        "blocked": by_status.get("VALIDATION_BLOCKED", 0),
        "inconclusive": by_status.get("VALIDATION_INCONCLUSIVE", 0),
        "sandbox_available": sbx["available"], "sandbox_mechanism": sbx["mechanism"],
        "note": ("Doğrulama; adayı bağımsız statik + güvenlik taramasından geçirir. Bu ortamda doğrulanabilir "
                 "yürütme sandbox'ı YOK (container yok; sandbox-exec deny-default süreçleri SIGABRT ile öldürüyor), "
                 "bu yüzden dinamik aday testi BLOCKED ve 'çalışıyor' KANITLANMAZ. VALIDATION_PASSED ≠ otomatik "
                 "merge/yayın. Benchmark yalnız gerçek ölçüme dayanır; aksi NOT_MEASURED/INSUFFICIENT_SAMPLE."),
    }
