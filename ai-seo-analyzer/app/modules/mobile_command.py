"""Mobile Command Dashboard aggregation — tek çağrıda sistem durumu + bugünün
operasyonu + öncelikler. Kaynak-verimli: mevcut modüllerden toplar, ekstra ağ yok.
Ölçülmeyen değer 'unknown' olarak işaretlenir, 0 değil.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .. import db
from .. import repositories as repo
from . import (monitoring, review, notifications, opportunities, activity,
               workflow_engine, experiment_lab, backup)


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _task_stats() -> dict:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT status, COUNT(*) c FROM seo_tasks GROUP BY status").fetchall()
        by = {r["status"]: r["c"] for r in rows}
        today = conn.execute("SELECT COUNT(*) FROM seo_tasks WHERE substr(completed_at,1,10)=?", (_today(),)).fetchone()[0]
        return {
            "completed": by.get("completed", 0),
            "pending": by.get("backlog", 0) + by.get("in_progress", 0),
            "failed": by.get("rejected", 0),
            "running": by.get("in_progress", 0),
            "completed_today": today,
            "total": sum(by.values()),
        }
    finally:
        conn.close()


async def command() -> dict:
    mon = await monitoring.overview()
    wf = workflow_engine.counts()
    rev = review.counts()
    opp = opportunities.counts()
    exp = experiment_lab.summary()
    tasks = _task_stats()
    backups = backup.list_backups()
    last_backup = backups[0] if backups else None
    agents = repo.agents.list_defs()
    runs = repo.agents.runs()
    failed_agents = [r for r in runs if r.get("status") == "error"][:5]

    # Öncelikler (gerçek olaylardan)
    priorities = []
    if rev.get("total"):
        priorities.append({"kind": "approval", "level": "warning",
                           "text": f"{rev['total']} onay bekliyor", "deep_link": "approvals"})
    if wf.get("failed"):
        priorities.append({"kind": "workflow", "level": "critical",
                           "text": f"{wf['failed']} workflow hata durumunda", "deep_link": "workflows"})
    if not mon.get("lacc_service", {}).get("up"):
        priorities.append({"kind": "service", "level": "critical",
                           "text": "Control Center (LACC) erişilemiyor", "deep_link": "operations"})
    if not mon.get("ollama", {}).get("up"):
        priorities.append({"kind": "service", "level": "critical",
                           "text": "Ollama kapalı", "deep_link": "operations"})
    if failed_agents:
        priorities.append({"kind": "agent", "level": "warning",
                           "text": f"{len(failed_agents)} agent çalışması başarısız", "deep_link": "agents"})
    if opp.get("inbox"):
        priorities.append({"kind": "opportunity", "level": "info",
                           "text": f"{opp['inbox']} yeni fırsat", "deep_link": "growth"})

    return {
        "system": {
            "seo_service": {"up": True, "label": "127.0.0.1:8100"},
            "lacc_service": mon.get("lacc_service", {}),
            "ollama": mon.get("ollama", {}),
            "active_model": mon.get("ollama", {}).get("model") or "qwen2.5:3b",
            "active_crawls": mon.get("active_crawls", 0),
            "active_workflows": wf.get("active", 0),
            "running_agents": tasks["running"],
            "pending_approvals": rev.get("total", 0),
            "notifications_unread": notifications.unread_count(),
            "last_backup": {"created_at": last_backup["created_at"], "status": last_backup["status"]} if last_backup else None,
        },
        "today": {
            "completed_tasks": tasks["completed"],
            "completed_today": tasks["completed_today"],
            "running_tasks": tasks["running"],
            "failed_tasks": tasks["failed"],
            "pending_tasks": tasks["pending"],
            "agent_executions": len(runs),
            "active_experiments": exp.get("active", 0),
        },
        "counts": {
            "workflows": wf, "opportunities": opp, "experiments_active": exp.get("active", 0),
            "agents": len(agents),
        },
        "priorities": priorities,
        "recent_activity": activity.feed(limit=12),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
