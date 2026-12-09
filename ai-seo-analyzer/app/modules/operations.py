"""SEO Operations Center: tum sistemleri tek operasyon ekraninda birlestirir."""

from __future__ import annotations

from .. import db
from .. import repositories as repo
from . import technical as technical_mod


def _recent_analyses(limit: int = 8) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT source, model, created_at FROM analysis_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()


def overview() -> dict:
    tasks = repo.seo_tasks.list()
    open_tasks = [t for t in tasks if t["status"] not in ("completed", "rejected")]
    completed = [t for t in tasks if t["status"] == "completed"]
    issues = technical_mod.build_issues()
    priority_issues = [i for i in issues if i["severity"] == "error"][:8]
    jobs = repo.crawl_jobs.list(limit=5)
    active_jobs = [j for j in jobs if j["status"] in ("running", "paused")]
    exps = repo.experiments.list()
    active_exps = [e for e in exps if not e["result"]]
    content = repo.content_docs.list()
    pending_content = [c for c in content if c["status"] in ("draft", "in_review", "brief")]
    agent_runs = repo.agents.runs(limit=6)

    return {
        "open_tasks": len(open_tasks),
        "open_tasks_list": open_tasks[:6],
        "priority_issues": priority_issues,
        "priority_issue_count": sum(1 for i in issues if i["severity"] == "error"),
        "active_crawls": active_jobs,
        "active_experiments": len(active_exps),
        "active_experiments_list": active_exps[:5],
        "pending_content": pending_content[:6],
        "pending_content_count": len(pending_content),
        "agent_runs": agent_runs,
        "recent_analyses": _recent_analyses(),
        "completed_tasks": len(completed),
    }
