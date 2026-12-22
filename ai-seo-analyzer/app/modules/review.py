"""Review & Approval Center: iki sistemden gelen, kullanici onayi gereken islemleri tek kuyrukta.

Onay otomatik YAYIN demek degildir; onay tipine gore tanimli aksiyon yapilir.
"""

from __future__ import annotations

from .. import repositories as repo
from . import activity, bridge, notifications


def queue() -> list[dict]:
    items = []
    # Bekleyen icerikler (taslak/incelemede)
    for d in repo.content_docs.list():
        if d["status"] in ("draft", "in_review"):
            items.append({"type": "content", "ref_id": d["id"], "title": d["title"],
                          "source": "Content Studio", "agent": None, "url": d.get("url"),
                          "detail": f"Durum: {d['status']} · SEO {round(d['seo_score'])}",
                          "proposed": "İçeriği onayla (approved) ya da reddet."})
    # Onerilen SEO gorevleri (backlog = henuz onaylanmamis oneri)
    for t in repo.seo_tasks.list(status="backlog"):
        items.append({"type": "task", "ref_id": t["id"], "title": t["title"],
                      "source": t.get("source") or "Strategy", "agent": t.get("agent"), "url": t.get("url"),
                      "detail": f"Etki {t['impact']} / Efor {t['effort']} · {t.get('category','')}",
                      "proposed": "Görevi planla (approve) ya da reddet."})
    # Cross-project gorevleri (onay bekleyen)
    for c in bridge.list_tasks():
        if c["approval_status"] == "pending":
            items.append({"type": "cross_task", "ref_id": c["id"], "title": c["summary"],
                          "source": c["source_project"], "agent": c["target_agent"], "url": None,
                          "detail": f"Tür: {c['task_type']} · durum {c['status']}",
                          "proposed": "Control Center'a devri onayla."})
    return items


def counts() -> dict:
    q = queue()
    return {"total": len(q), "content": sum(1 for i in q if i["type"] == "content"),
            "task": sum(1 for i in q if i["type"] == "task"),
            "cross_task": sum(1 for i in q if i["type"] == "cross_task")}


async def act(item_type: str, ref_id: str, action: str) -> dict:
    """action: approve | reject | defer. approve => tipe gore tanimli aksiyon."""
    if action not in ("approve", "reject", "defer"):
        raise ValueError("Geçersiz aksiyon.")
    if action == "defer":
        return {"ok": True, "action": "defer"}

    if item_type == "content":
        status = "approved" if action == "approve" else "archived"
        repo.content_docs.update(ref_id, {"status": status}, snapshot_note=f"review:{action}")
        activity.log("seo", "content_review", f"İçerik {status}", status, ref_id)
    elif item_type == "task":
        status = "planned" if action == "approve" else "rejected"
        repo.seo_tasks.set_status(ref_id, status)
        activity.log("seo", "task_review", f"Görev {status}", status, ref_id)
    elif item_type == "cross_task":
        ct = bridge.get(ref_id)
        if not ct:
            raise ValueError("Cross-task bulunamadı.")
        if action == "approve":
            # onaylaninca gercek devir
            res = await bridge.send(ct["summary"], task_type=ct["task_type"], priority=ct["priority"])
            _set_approval(ref_id, "approved")
            return {"ok": True, "delegated": res}
        else:
            _set_approval(ref_id, "rejected")
    else:
        raise ValueError("Bilinmeyen tür.")
    return {"ok": True, "action": action}


def _set_approval(tid: str, status: str) -> None:
    from .. import db
    conn = db.connect()
    try:
        conn.execute("UPDATE cross_tasks SET approval_status=? WHERE id=?", (status, tid))
        conn.commit()
    finally:
        conn.close()


def propose_cross_task(summary: str, task_type: str = "analysis") -> dict:
    """Review kuyruguna onay bekleyen bir cross-task ekler (henuz devredilmez)."""
    import hashlib
    import uuid
    from datetime import datetime, timezone
    from .. import db
    tid = uuid.uuid4().hex[:12]
    ts = datetime.now(timezone.utc).isoformat()
    dk = hashlib.sha1(summary.lower().encode(), usedforsecurity=False).hexdigest()[:16]
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO cross_tasks(id,source_project,task_type,priority,summary,status,approval_status,dedup_key,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (tid, "ai-seo-analyzer", task_type, 3, summary, "pending", "pending", dk, ts, ts))
        conn.commit()
    finally:
        conn.close()
    notifications.notify("approval", "Onay bekleyen görev devri", summary[:80],
                         category="review", ref_type="cross_task", ref_id=tid)
    return {"id": tid, "approval_status": "pending"}
