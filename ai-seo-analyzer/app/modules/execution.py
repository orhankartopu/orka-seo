"""SEO Execution Center: onerileri uygulanabilir gorevlere donusturur (Kanban)."""

from __future__ import annotations

from .. import repositories as repo


def from_strategy() -> dict:
    """Strateji gorevlerini seo_tasks'e (backlog) aktarir; tekrar uretmez."""
    created = 0
    for t in repo.strategy.list():
        if repo.seo_tasks.exists_from_source(t["title"]):
            continue
        task = repo.seo_tasks.create({
            "title": t["title"], "description": t.get("rationale"), "category": t.get("category"),
            "source": t.get("data_source"), "impact": t["impact"], "effort": t["effort"],
            "priority": t["priority"], "status": "backlog",
        })
        repo.seo_tasks.add_evidence(task["id"], "rationale", t.get("rationale") or "")
        repo.seo_tasks.add_evidence(task["id"], "data_source", t.get("data_source") or "")
        created += 1
    return {"created": created, "total": len(repo.seo_tasks.list())}
