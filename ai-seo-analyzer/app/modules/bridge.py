"""Cross-Project Bridge: AI SEO Analyzer -> Local AI Control Center canli gorev devri.

- Servis kapaliysa SEO sistemi calismaya devam eder (dayanikli); gorev 'offline' kaydedilir.
- Duplicate gorev engellenir (dedup_key).
- Gorev kimligi + kaynak proje korunur; sonuc kaynak sisteme geri yazilir.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

import httpx

from .. import db
from . import activity, notifications, bridge_auth
from .redact import redact

LACC_URL = "http://127.0.0.1:8000"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _dedup(summary: str) -> str:
    return hashlib.sha1(summary.strip().lower().encode(), usedforsecurity=False).hexdigest()[:16]


async def send(summary: str, task_type: str = "analysis", target_agent: str | None = None,
               priority: int = 3) -> dict:
    dk = _dedup(summary)
    conn = db.connect()
    try:
        dup = conn.execute("SELECT id,status FROM cross_tasks WHERE dedup_key=? AND status IN ('done','running','sent')",
                           (dk,)).fetchone()
        if dup:
            return {"duplicate": True, "task_id": dup[0], "status": dup[1]}
        tid = uuid.uuid4().hex[:12]
        ts = _now()
        conn.execute(
            "INSERT INTO cross_tasks(id,source_project,target_agent,task_type,priority,summary,status,dedup_key,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (tid, "ai-seo-analyzer", target_agent, task_type, priority, summary, "pending", dk, ts, ts))
        conn.commit()
    finally:
        conn.close()

    # LACC ayakta mi?
    try:
        async with httpx.AsyncClient(timeout=5, trust_env=False) as c:
            p = await c.get(f"{LACC_URL}/bridge/ping")
            p.raise_for_status()
    except httpx.HTTPError:
        _update(tid, "offline", error="Control Center erişilemiyor (çevrimdışı).")
        notifications.notify("service_down", "Control Center çevrimdışı",
                             "Görev devredilemedi; servis kapalı.", priority="high",
                             category="bridge", ref_type="cross_task", ref_id=tid)
        return {"task_id": tid, "status": "offline"}

    _update(tid, "running")
    try:
        async with httpx.AsyncClient(timeout=180, trust_env=False) as c:
            r = await c.post(f"{LACC_URL}/bridge/task",
                             json={"summary": summary, "source_project": "ai-seo-analyzer",
                                   "task_type": task_type, "target_agent": target_agent},
                             headers=bridge_auth.outgoing_headers())
            r.raise_for_status()
            data = r.json()
        _update(tid, "done", result=data.get("result", ""))
        activity.log("bridge", "cross_task_done", f"LACC görevi tamamlandı: {summary[:50]}", "done", tid)
        notifications.notify("agent_done", "Control Center görevi tamamlandı",
                             summary[:80], category="bridge", ref_type="cross_task", ref_id=tid)
        return {"task_id": tid, "status": "done", "result": data.get("result", "")}
    except httpx.HTTPError as exc:
        _update(tid, "error", error=str(exc))
        notifications.notify("agent_fail", "Control Center görevi başarısız", str(exc),
                             priority="high", category="bridge", ref_type="cross_task", ref_id=tid)
        return {"task_id": tid, "status": "error", "error": redact(exc)}


def _update(tid: str, status: str, result: str | None = None, error: str | None = None) -> None:
    conn = db.connect()
    try:
        conn.execute("UPDATE cross_tasks SET status=?, result=COALESCE(?,result), error=COALESCE(?,error), updated_at=? WHERE id=?",
                     (status, redact(result) if result is not None else None,
                      redact(error) if error is not None else None, _now(), tid))
        conn.commit()
    finally:
        conn.close()


async def accept(summary: str, source_project: str = "local-ai-control-center",
                 task_type: str = "seo_analysis") -> dict:
    """LACC'tan gelen gorevi kabul eder: SEO Master ajaniyla calistirir, sonucu doner + kaydeder."""
    import uuid as _uuid
    tid = _uuid.uuid4().hex[:12]
    ts = _now()
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO cross_tasks(id,source_project,target_agent,task_type,priority,summary,status,dedup_key,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (tid, source_project, "master", task_type, 3, summary, "running", _dedup(summary), ts, ts))
        conn.commit()
    finally:
        conn.close()
    try:
        from . import agents as agents_mod
        r = await agents_mod.master_run(summary)
        _update(tid, "done", result=r["output"])
        activity.log("bridge", "incoming_task_done", f"{source_project} görevi işlendi: {summary[:40]}", "done", tid)
        notifications.notify("agent_done", "Gelen cross-project görev tamamlandı",
                             f"{source_project}: {summary[:60]}", category="bridge", ref_type="cross_task", ref_id=tid)
        return {"accepted": True, "task_id": tid, "source_project": source_project,
                "routed_to": r.get("routed_to"), "result": r["output"]}
    except Exception as exc:
        _update(tid, "error", error=str(exc))
        return {"accepted": True, "task_id": tid, "status": "error", "error": redact(exc)}


def list_tasks(limit: int = 50) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM cross_tasks ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()


def get(tid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM cross_tasks WHERE id=?", (tid,)).fetchone()
        return dict(r) if r else None
    finally:
        conn.close()
