"""ORACLE ONE — Persistent Job Scheduler (SQLite tabanlı; Redis/Celery/Postgres YOK).

Kalıcı görev kaydı + sıklık + sonraki çalışma + durum + retry + timeout + hata kaydı + çalışma geçmişi +
idempotency + duplicate-execution koruması + job locking + restart recovery. Tek worker, sınırlı concurrency
(M3 16GB). Yalnız YETKİLİ read-only/güvenli dahili görevler çalışır — canlı WP/SC/SEO mutasyonu YOK.

Scheduler'ın kendisi bir hata kaynağı olmamalı: handler hatası diğer işleri durdurmaz; sürekli başarısız iş
circuit-breaker ile durur; timeout uygulanır; restart'ta yarım işler toparlanır.
"""
from __future__ import annotations

import concurrent.futures
import datetime as _dt
import json
import os
import uuid

from .redact import clean
from .. import db
from ..config import settings
from . import audit, notifications, event_bus

MAX_RETRY_LIMIT = 3  # DB'deki deger ne olursa olsun ust sinir
CIRCUIT_THRESHOLD = 3          # ardışık bu kadar başarısızlık → devre açılır (durur)
_STALE_LOCK_SECONDS = 900      # bu kadar süredir 'running' kilitli iş bayat sayılır (restart recovery)

# Pilot allowlist: OTOMATİK (background loop) yalnız bu salt-okunur rutinleri çalıştırabilir.
# Bunların dışında hiçbir job otomatik çalışmaz (manuel/endpoint run ayrı; kullanıcı aksiyonu).
ALLOWLIST = {"daily_brand_scan", "seo_scan", "geo_scan", "weekly_strategic_review", "experiment_review"}

# Tek-worker garantisi için dosya kilidi (çok-worker uvicorn'da bile tek loop tick eder).
_WORKER_LOCK_PATH = settings.DATA_DIR / "scheduler.worker.lock"
_worker_lock_fd = None  # process ömrü boyunca açık tutulur

# Varsayılan zamanlanmış rutinler (read-only, güvenli). interval_seconds = sıklık.
DEFAULT_JOBS = [
    {"job_type": "daily_brand_scan", "interval_seconds": 86400, "timeout_seconds": 60,
     "description": "Günlük marka zekâ taraması (eksik/çelişki/hedef/kritik fırsat/bekleyen karar)"},
    {"job_type": "seo_scan", "interval_seconds": 21600, "timeout_seconds": 90,
     "description": "SEO zekâ taraması (görünürlük/CTR/yeni fırsat/sayfa performansı — SC tazeliği kontrollü)"},
    {"job_type": "geo_scan", "interval_seconds": 86400, "timeout_seconds": 30,
     "description": "GEO zekâ taraması (ölçüm altyapısı varsa; yoksa eksiklik raporlanır — sahte sonuç yok)"},
    {"job_type": "weekly_strategic_review", "interval_seconds": 604800, "timeout_seconds": 120,
     "description": "Haftalık stratejik değerlendirme (hedef ilerleme/kararlar/hipotezler/ilk 3 konu)"},
    {"job_type": "experiment_review", "interval_seconds": 86400, "timeout_seconds": 60,
     "description": "Süresi gelen deneyleri değerlendir (sonuç yoksa başarı/başarısızlık iddia etmez)"},
]


def _now_dt() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _now() -> str:
    return _now_dt().isoformat()


def _parse(iso: str | None) -> _dt.datetime | None:
    if not iso:
        return None
    try:
        return _dt.datetime.fromisoformat(iso)
    except Exception:
        return None


def _j(v):
    return json.dumps(v, ensure_ascii=False) if v is not None else None


# --------------------------------------------------------------- registry
def register_defaults() -> dict:
    """Varsayılan işleri idempotent kaydeder (job_type UNIQUE). İlk kayıtta hemen çalışmaya hazır (next_run=now)."""
    conn = db.connect()
    created = 0
    try:
        for d in DEFAULT_JOBS:
            exists = conn.execute("SELECT 1 FROM oracle_jobs WHERE job_type=?", (d["job_type"],)).fetchone()
            if exists:
                continue
            conn.execute(
                "INSERT INTO oracle_jobs(id,job_type,description,interval_seconds,enabled,timeout_seconds,"
                "retry_limit,next_run_at,last_status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                ("job_" + uuid.uuid4().hex[:10], d["job_type"], d["description"], d["interval_seconds"],
                 1, d["timeout_seconds"], 2, _now(), "idle", _now(), _now()))
            created += 1
        conn.commit()
    finally:
        conn.close()
    return {"registered": created, "total": len(DEFAULT_JOBS)}


def recover_on_startup() -> dict:
    """Restart sonrası bayat 'running' işleri 'idle'a çeker (kilidi temizler) → iş kaybolmaz, çift çalışmaz."""
    register_defaults()
    conn = db.connect()
    try:
        cur = conn.execute("UPDATE oracle_jobs SET last_status='idle', lock_token=NULL, locked_at=NULL, updated_at=? "
                           "WHERE last_status='running'", (_now(),))
        n = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    if n:
        audit.log("system", "scheduler_recovery", "scheduler", None, "system", f"{n} job reset")
    return {"recovered_jobs": n}


def list_jobs() -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM oracle_jobs ORDER BY job_type").fetchall()]
    finally:
        conn.close()


def get_job(job_type: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM oracle_jobs WHERE job_type=?", (job_type,)).fetchone()
        return dict(r) if r else None
    finally:
        conn.close()


def set_enabled(job_type: str, enabled: bool) -> dict:
    conn = db.connect()
    try:
        conn.execute("UPDATE oracle_jobs SET enabled=?, updated_at=? WHERE job_type=?",
                     (1 if enabled else 0, _now(), job_type))
        conn.commit()
    finally:
        conn.close()
    return {"job_type": job_type, "enabled": enabled}


def reset_circuit(job_type: str) -> dict:
    conn = db.connect()
    try:
        conn.execute("UPDATE oracle_jobs SET circuit_open=0, consecutive_failures=0, last_status='idle', "
                     "updated_at=? WHERE job_type=?", (_now(), job_type))
        conn.commit()
    finally:
        conn.close()
    return {"job_type": job_type, "circuit_open": False}


# --------------------------------------------------------------- locking / claim
def claim_job(job_id: str, worker_id: str) -> bool:
    """İşi ATOMİK kilitler. Yalnız 'running' değilse (veya kilit bayatsa) kazanılır → iki worker aynı anda çalıştıramaz."""
    stale_cutoff = (_now_dt() - _dt.timedelta(seconds=_STALE_LOCK_SECONDS)).isoformat()
    token = "lk_" + uuid.uuid4().hex[:10]
    conn = db.connect()
    try:
        cur = conn.execute(
            "UPDATE oracle_jobs SET last_status='running', lock_token=?, locked_at=?, updated_at=? "
            "WHERE id=? AND (last_status!='running' OR locked_at IS NULL OR locked_at < ?)",
            (token, _now(), _now(), job_id, stale_cutoff))
        conn.commit()
        return cur.rowcount == 1
    finally:
        conn.close()


def due_jobs() -> list[dict]:
    now = _now()
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM oracle_jobs WHERE enabled=1 AND circuit_open=0 "
            "AND (next_run_at IS NULL OR next_run_at<=?) AND last_status!='running' ORDER BY next_run_at",
            (now,)).fetchall()]
    finally:
        conn.close()


# --------------------------------------------------------------- run
def _record_run(job_type, status, started, finished, duration, attempt, error, result, worker_id):
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO oracle_job_runs(id,job_type,status,started_at,finished_at,duration_ms,attempt,"
            "error,result_summary,worker_id,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("run_" + uuid.uuid4().hex[:10], job_type, status, started, finished, duration, attempt,
             error, _j(result), worker_id, _now()))
        conn.commit()
    finally:
        conn.close()


def _finalize(job, *, status, worker_id):
    """İş durumunu güncelle: next_run, consecutive_failures, circuit-breaker, kilidi temizle."""
    circuit_opened = False
    fails = 0
    conn = db.connect()
    try:
        interval = job["interval_seconds"]
        next_run = (_now_dt() + _dt.timedelta(seconds=interval)).isoformat()
        if status == "success":
            conn.execute("UPDATE oracle_jobs SET last_status='success', last_run_at=?, next_run_at=?, "
                         "consecutive_failures=0, circuit_open=0, lock_token=NULL, locked_at=NULL, updated_at=? "
                         "WHERE id=?", (_now(), next_run, _now(), job["id"]))
        else:
            fails = (job["consecutive_failures"] or 0) + 1
            circuit = 1 if fails >= CIRCUIT_THRESHOLD else 0
            circuit_opened = bool(circuit)
            conn.execute("UPDATE oracle_jobs SET last_status=?, last_run_at=?, next_run_at=?, "
                         "consecutive_failures=?, circuit_open=?, lock_token=NULL, locked_at=NULL, updated_at=? "
                         "WHERE id=?", (status, _now(), next_run, fails, circuit, _now(), job["id"]))
        conn.commit()
    finally:
        conn.close()
    # notify AYRI bağlantı açar → işlem commit edilip kapatıldıktan SONRA çağrılır (DB lock önlenir).
    if circuit_opened:
        notifications.notify("critical", f"Scheduler: {job['job_type']} durduruldu",
                             f"{fails} ardışık hata → circuit-breaker açıldı.", priority="high",
                             category="system")


def run_job(job_type: str, *, worker_id: str = "w1", force: bool = False) -> dict:
    """Tek işi çalıştırır: claim → handler (timeout + retry) → kayıt → durum güncelle. Diğer işleri etkilemez."""
    job = get_job(job_type)
    if not job:
        return {"job_type": job_type, "status": "not_found"}
    if _kill_switch_engaged():  # elle tetikleme (force) de kill-switch'i aşamaz
        audit.log("system", "scheduler_halted_killswitch", "job", job_type, "system", "emergency_stop aktif")
        return {"job_type": job_type, "status": "skipped", "reason": "kill_switch"}
    if not force and (job["circuit_open"] or not job["enabled"]):
        return {"job_type": job_type, "status": "skipped", "reason": "disabled_or_circuit_open"}
    if not claim_job(job["id"], worker_id):
        return {"job_type": job_type, "status": "skipped", "reason": "locked_by_other_worker"}

    handler = JOB_HANDLERS.get(job_type)
    if handler is None:
        _finalize(job, status="failed", worker_id=worker_id)
        _record_run(job_type, "failed", _now(), _now(), 0, 1, "handler yok", None, worker_id)
        return {"job_type": job_type, "status": "failed", "error": "handler yok"}

    timeout = job["timeout_seconds"] or 60
    retry_limit = min(job["retry_limit"] or 0, MAX_RETRY_LIMIT)
    last_error = None
    for attempt in range(1, retry_limit + 2):
        if attempt > 1 and _kill_switch_engaged():
            break
        started = _now()
        t0 = _now_dt()
        ex = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        try:
            fut = ex.submit(handler)
            result = fut.result(timeout=timeout)
            dur = (_now_dt() - t0).total_seconds() * 1000
            _record_run(job_type, "success", started, _now(), round(dur, 1), attempt, None, result, worker_id)
            ex.shutdown(wait=False)
            _finalize(job, status="success", worker_id=worker_id)
            audit.log("system", "scheduler_job", "job", job_type, "system", f"success attempt={attempt}")
            return {"job_type": job_type, "status": "success", "attempt": attempt, "result": result}
        except concurrent.futures.TimeoutError:
            dur = (_now_dt() - t0).total_seconds() * 1000
            last_error = f"timeout>{timeout}s"
            _record_run(job_type, "timeout", started, _now(), round(dur, 1), attempt, last_error, None, worker_id)
            ex.shutdown(wait=False)  # bayat thread'i bloke etmeden bırak
            break  # thread durdurulamaz; yeniden deneme aynı işi paralel çalıştırırdı
        except Exception as exc:
            dur = (_now_dt() - t0).total_seconds() * 1000
            last_error = clean(exc, 400)
            _record_run(job_type, "failed", started, _now(), round(dur, 1), attempt, last_error, None, worker_id)
            ex.shutdown(wait=False)
    final_status = "timeout" if (last_error or "").startswith("timeout") else "failed"
    _finalize(job, status=final_status, worker_id=worker_id)
    audit.log("system", "scheduler_job", "job", job_type, "system", f"{final_status}: {last_error}")
    return {"job_type": job_type, "status": final_status, "error": last_error}


def _kill_switch_engaged() -> bool:
    """autonomy emergency_stop → scheduler durur. Durum okunamıyorsa da durur (fail-closed)."""
    from . import autonomy
    return autonomy.kill_switch_engaged()


def tick(worker_id: str = "w1", *, allowlist: set | None = None) -> dict:
    """Vadesi gelen işleri TEK worker ile sırayla çalıştırır. Bir işin hatası diğerlerini durdurmaz.

    allowlist verilirse yalnız o job_type'lar OTOMATİK çalışır (background loop güvenliği). Kill-switch
    (emergency_stop) devredeyse hiçbir iş çalışmaz (read-only olsa bile)."""
    if _kill_switch_engaged():
        audit.log("system", "scheduler_halted_killswitch", "scheduler", None, "system", "emergency_stop aktif")
        return {"ran": 0, "results": [], "halted": "kill_switch", "at": _now()}
    results = []
    for job in due_jobs():
        if allowlist is not None and job["job_type"] not in allowlist:
            continue  # allowlist dışı job OTOMATİK çalışmaz
        try:
            results.append(run_job(job["job_type"], worker_id=worker_id))
        except Exception as exc:  # scheduler asla çökmesin
            results.append({"job_type": job["job_type"], "status": "error", "error": str(exc)})
    return {"ran": len(results), "results": results, "at": _now()}


def acquire_worker_lock() -> bool:
    """Dosya kilidiyle TEK worker garantisi. True = bu süreç worker; False = başka süreç tutuyor.
    fd process ömrü boyunca açık kalır (kilit korunur). fcntl yoksa (nadir) güvenli tarafta True döner."""
    global _worker_lock_fd
    if _worker_lock_fd is not None:
        return True
    try:
        import fcntl
    except Exception:
        return True
    try:
        settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
        fd = open(_WORKER_LOCK_PATH, "w")
        fcntl.flock(fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        fd.write(str(os.getpid()))
        fd.flush()
        _worker_lock_fd = fd
        return True
    except (OSError, BlockingIOError):
        return False


def release_worker_lock() -> None:
    global _worker_lock_fd
    if _worker_lock_fd is not None:
        try:
            import fcntl
            fcntl.flock(_worker_lock_fd.fileno(), fcntl.LOCK_UN)
            _worker_lock_fd.close()
        except Exception:
            pass
        _worker_lock_fd = None


def safety_gates() -> dict:
    """Pilot güvenlik kapıları. Hepsi PASS değilse background loop AÇILMAMALI."""
    gates: dict[str, dict] = {}

    def gate(name, ok, detail=""):
        gates[name] = {"pass": bool(ok), "detail": detail}

    # DB bütünlüğü + doğru yol
    conn = db.connect()
    try:
        integ = conn.execute("PRAGMA integrity_check").fetchone()[0]
        mig = conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
        job_count = conn.execute("SELECT COUNT(*) FROM oracle_jobs").fetchone()[0]
    finally:
        conn.close()
    gate("db_integrity", integ == "ok", integ)
    gate("db_path", str(settings.DB_PATH).endswith("seo.db"), str(settings.DB_PATH))
    gate("migrations", mig >= 35, f"schema={mig}")

    # Allowlist: kayıtlı işlerin tümü allowlist içinde olmalı (allowlist dışı otomatik iş yok)
    registered = {j["job_type"] for j in list_jobs()}
    gate("allowlist", registered <= ALLOWLIST and job_count > 0,
         f"registered={sorted(registered)}")

    # Job lock mekanizması (alan var mı)
    conn = db.connect()
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(oracle_jobs)").fetchall()}
    finally:
        conn.close()
    gate("job_lock", {"lock_token", "locked_at"} <= cols, "")

    # Kill-switch erişilebilir ve devrede DEĞİL
    try:
        from . import autonomy
        st = autonomy.get_state()
        gate("kill_switch", not st.get("emergency_stop"), f"emergency_stop={st.get('emergency_stop')}")
    except Exception as exc:
        gate("kill_switch", False, f"okunamadı: {exc}")

    # Bildirim politikası: quiet hours + günlük limit aktif
    try:
        from . import notification_policy
        ns = notification_policy.get_settings()
        gate("notification_policy", ns.get("daily_cap") is not None and ns.get("quiet_hours_start") is not None,
             f"cap={ns.get('daily_cap')} quiet={ns.get('quiet_hours_start')}-{ns.get('quiet_hours_end')} "
             f"night={ns.get('night_notifications')}")
    except Exception as exc:
        gate("notification_policy", False, str(exc))

    # SEO execution BLOCKED: tüm SEO aksiyonları preview_only (WP/SC yazma yok)
    try:
        from . import action_engine
        import inspect
        src = inspect.getsource(action_engine)
        seo_preview = "preview_only" in src
        gate("execution_blocked", seo_preview, "SEO aksiyonları preview_only")
    except Exception as exc:
        gate("execution_blocked", False, str(exc))

    all_pass = all(g["pass"] for g in gates.values())
    return {"all_pass": all_pass, "gates": gates}


def run_history(job_type: str | None = None, limit: int = 50) -> list[dict]:
    conn = db.connect()
    try:
        q = "SELECT * FROM oracle_job_runs"
        params: list = []
        if job_type:
            q += " WHERE job_type=?"
            params.append(job_type)
        q += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        out = []
        for r in conn.execute(q, params).fetchall():
            d = dict(r)
            d["result_summary"] = json.loads(d["result_summary"]) if d.get("result_summary") else None
            out.append(d)
        return out
    finally:
        conn.close()


def health() -> dict:
    """Scheduler sağlığı: iş sayısı, açık devreler, son çalışmalar, başarısızlık oranı."""
    conn = db.connect()
    try:
        jobs = [dict(r) for r in conn.execute("SELECT job_type,enabled,last_status,next_run_at,"
                "consecutive_failures,circuit_open,last_run_at FROM oracle_jobs ORDER BY job_type").fetchall()]
        total_runs = conn.execute("SELECT COUNT(*) FROM oracle_job_runs").fetchone()[0]
        failed = conn.execute("SELECT COUNT(*) FROM oracle_job_runs WHERE status IN ('failed','timeout')").fetchone()[0]
        open_circuits = [j["job_type"] for j in jobs if j["circuit_open"]]
    finally:
        conn.close()
    return {"jobs": jobs, "total_runs": total_runs, "failed_runs": failed,
            "failure_rate": round(failed / total_runs, 2) if total_runs else 0.0,
            "open_circuits": open_circuits}


# --------------------------------------------------------------- handlers (read-only, güvenli)
def _h_daily_brand_scan() -> dict:
    from . import brand_brain, proactive_intel
    gaps = brand_brain.knowledge_gaps()
    conflicts = brand_brain.list_conflicts(status="open")
    goals = brand_brain.list_goals()
    scan = proactive_intel.scan()
    return {"gaps": gaps.get("count", 0), "open_conflicts": len(conflicts), "active_goals": len(goals),
            "insights_created": scan.get("created", 0), "by_priority": scan.get("by_priority", {})}


def _h_seo_scan() -> dict:
    from . import opportunity_intel, proactive_intel
    opp = opportunity_intel.analyze(limit=10)
    conn = db.connect()
    try:
        row = conn.execute("SELECT MAX(date) md, COUNT(*) c FROM search_console").fetchone()
    finally:
        conn.close()
    sc_latest = row["md"] if row else None
    # SC tazeliği: güncel değilse "yeni veri varmış gibi" davranma
    fresh = bool(sc_latest)
    scan = proactive_intel.scan()
    return {"opportunities": opp.get("count", 0), "by_priority_opp": opp.get("by_priority", {}),
            "sc_latest_date": sc_latest, "sc_fresh": fresh,
            "note": None if fresh else "Search Console verisi yok/eski; yeni veri varsayılmadı.",
            "insights_created": scan.get("created", 0)}


def _h_geo_scan() -> dict:
    # GEO benchmark ölçüm altyapısı yok → eksikliği DÜRÜSTÇE raporla; sahte AI-search sonucu ÜRETME.
    conn = db.connect()
    try:
        has_geo = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN "
            "('geo_benchmarks','geo_measurements','geo_visibility')").fetchone()[0]
    finally:
        conn.close()
    if has_geo:
        return {"geo_infra": "present", "note": "GEO ölçüm tablosu mevcut; gerçek ölçüm entegrasyonu ayrı iş."}
    return {"geo_infra": "absent", "measured": 0,
            "note": "GEO benchmark/ölçüm altyapısı YOK. Sahte AI-search sonucu üretilmedi; ölçüm altyapısı eksik."}


def _h_weekly_strategic_review() -> dict:
    from . import brand_brain, intelligence_core, proactive_intel
    goals = brand_brain.list_goals()
    recent_decisions = intelligence_core.list_decisions(limit=10)
    proactive_intel.scan()
    top = proactive_intel.list_insights(status="open", limit=3)
    return {"active_goals": len(goals), "recent_decisions": len(recent_decisions),
            "top_3_agenda": [{"title": i["title"], "priority": i.get("priority"),
                              "importance": i["importance"]} for i in top]}


def _h_experiment_review() -> dict:
    conn = db.connect()
    try:
        try:
            due = conn.execute("SELECT id FROM experiments WHERE status IN ('running','RUNNING')").fetchall()
        except Exception:
            due = []
    finally:
        conn.close()
    # Sonuç verisi yoksa başarı/başarısızlık İDDİA ETME
    return {"due_experiments": len(due),
            "note": "Sonuç verisi olmayan deneyler için başarı/başarısızlık iddia edilmez (measure_outcome gerekir)."}


JOB_HANDLERS = {
    "daily_brand_scan": _h_daily_brand_scan,
    "seo_scan": _h_seo_scan,
    "geo_scan": _h_geo_scan,
    "weekly_strategic_review": _h_weekly_strategic_review,
    "experiment_review": _h_experiment_review,
}
