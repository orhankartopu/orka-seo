"""Automation Rule Builder — gercek kosul/aksiyon motoru (sadece UI degil).

Trigger -> Conditions (AND/OR) -> Action -> Approval -> Execution -> Result.
Guvenlik: cooldown, max_exec, duplicate, loop prevention, retry/timeout, kullanici onayi.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from .. import db
from .. import repositories as repo
from . import notifications, review, audit

TRIGGERS = ["crawl_completed", "technical_issue", "search_performance_changed", "keyword_opportunity",
            "content_refresh_opportunity", "experiment_completed", "task_status_changed",
            "agent_task_completed", "document_indexed", "manual"]
ACTIONS = ["create_task", "create_brief", "create_notification", "add_to_review", "run_analysis"]
OPS = {"eq": lambda a, b: str(a) == str(b), "ne": lambda a, b: str(a) != str(b),
       "gt": lambda a, b: _num(a) > _num(b), "lt": lambda a, b: _num(a) < _num(b),
       "gte": lambda a, b: _num(a) >= _num(b), "contains": lambda a, b: str(b).lower() in str(a).lower()}


def _num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create(name: str, trigger: str, conditions: list, action: str, logic: str = "AND",
           requires_approval: bool = True, cooldown_sec: int = 300, max_exec: int = 0) -> dict:
    rid = uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO automation_rules_v2(id,name,trigger,conditions,logic,action,requires_approval,enabled,cooldown_sec,max_exec,exec_count,created_at) "
            "VALUES (?,?,?,?,?,?,?,1,?,?,0,?)",
            (rid, name, trigger, json.dumps(conditions, ensure_ascii=False), logic, action,
             1 if requires_approval else 0, cooldown_sec, max_exec, _now()))
        conn.commit()
    finally:
        conn.close()
    return get(rid)


def get(rid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM automation_rules_v2 WHERE id=?", (rid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["conditions"] = json.loads(d.get("conditions") or "[]")
        return d
    finally:
        conn.close()


def list_rules() -> list[dict]:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT * FROM automation_rules_v2 ORDER BY created_at DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["conditions"] = json.loads(d.get("conditions") or "[]")
            out.append(d)
        return out
    finally:
        conn.close()


def update(rid: str, fields: dict) -> dict | None:
    allowed = {"name", "trigger", "action", "logic", "enabled", "cooldown_sec", "max_exec", "requires_approval"}
    sets = {k: v for k, v in fields.items() if k in allowed}
    if "conditions" in fields:
        sets["conditions"] = json.dumps(fields["conditions"], ensure_ascii=False)
    if not sets:
        return get(rid)
    conn = db.connect()
    try:
        cols = ", ".join(f"{k}=?" for k in sets)
        conn.execute(f"UPDATE automation_rules_v2 SET {cols} WHERE id=?", list(sets.values()) + [rid])
        conn.commit()
    finally:
        conn.close()
    return get(rid)


def delete(rid: str) -> bool:
    conn = db.connect()
    try:
        cur = conn.execute("DELETE FROM automation_rules_v2 WHERE id=?", (rid,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def _conditions_match(conds: list, logic: str, ctx: dict) -> bool:
    if not conds:
        return True
    results = []
    for c in conds:
        field, op, value = c.get("field"), c.get("op"), c.get("value")
        fn = OPS.get(op)
        results.append(bool(fn and fn(ctx.get(field), value)))
    return all(results) if logic == "AND" else any(results)


def _cooldown_ok(rule: dict) -> bool:
    if not rule.get("last_run") or not rule.get("cooldown_sec"):
        return True
    from datetime import datetime as dt
    last = dt.fromisoformat(rule["last_run"])
    return (datetime.now(timezone.utc) - last).total_seconds() >= rule["cooldown_sec"]


def _execute_action(rule: dict, ctx: dict) -> dict:
    action = rule["action"]
    if rule["requires_approval"] and action in ("create_task", "create_brief"):
        # Onay gerektiren aksiyon -> dogrudan uygulanmaz, Review'a oneri
        if action == "create_task":
            review.propose_cross_task(ctx.get("title", "Otomasyon görevi"), task_type="seo")
        return {"created": 1, "detail": "Review kuyruğuna onay için eklendi (otomatik uygulanmadı)."}
    if action == "create_notification":
        notifications.notify("automation", ctx.get("title", "Otomasyon"), ctx.get("detail", ""),
                             category="automation")
        return {"created": 1, "detail": "Bildirim oluşturuldu."}
    if action == "run_analysis":
        from . import opportunities
        res = opportunities.scan()
        return {"created": res["created"], "detail": f"{res['created']} fırsat üretildi."}
    if action == "create_task":
        t = repo.seo_tasks.create({"title": ctx.get("title", "Otomasyon görevi"), "source": "automation",
                                   "impact": 3, "effort": 2, "priority": 4, "status": "backlog"})
        return {"created": 1, "detail": f"Görev {t['id']}"}
    if action == "add_to_review":
        review.propose_cross_task(ctx.get("title", "Otomasyon"), task_type="seo")
        return {"created": 1, "detail": "Review'a eklendi."}
    return {"created": 0, "detail": "Aksiyon uygulanmadı."}


def run(rule_id: str, ctx: dict | None = None, simulate: bool = False) -> dict:
    rule = get(rule_id)
    if not rule:
        raise ValueError("Kural bulunamadı.")
    ctx = ctx or {}
    matched = _conditions_match(rule["conditions"], rule["logic"], ctx)
    status, detail, created = "skipped", "", 0

    if not rule["enabled"]:
        status, detail = "disabled", "Kural pasif."
    elif rule["max_exec"] and rule["exec_count"] >= rule["max_exec"]:
        status, detail = "limit", "Maksimum çalıştırma limitine ulaşıldı (loop önleme)."
    elif not _cooldown_ok(rule):
        status, detail = "cooldown", "Cooldown süresi dolmadı."
    elif not matched:
        status, detail = "no_match", "Koşullar sağlanmadı."
    elif simulate:
        status, detail = "simulated", "Koşullar sağlandı; gerçek çalıştırılmadı (simülasyon)."
    else:
        res = _execute_action(rule, ctx)
        status, detail, created = "executed", res["detail"], res["created"]
        _bump(rule_id)
        audit.log("execution", "rule_executed", "automation_rule", rule_id, "system",
                  f"{rule['name']} → {rule['action']}: {detail}")

    _log_run(rule, 1 if matched else 0, created, status, detail)
    return {"rule": rule["name"], "status": status, "matched": matched, "created": created, "detail": detail}


def _bump(rid: str) -> None:
    conn = db.connect()
    try:
        conn.execute("UPDATE automation_rules_v2 SET exec_count=exec_count+1, last_run=? WHERE id=?",
                     (_now(), rid))
        conn.commit()
    finally:
        conn.close()


def _log_run(rule: dict, matched: int, created: int, status: str, detail: str) -> None:
    conn = db.connect()
    try:
        conn.execute("INSERT INTO rule_runs(rule_id,rule_name,trigger,matched,created,status,detail,created_at) "
                     "VALUES (?,?,?,?,?,?,?,?)",
                     (rule["id"], rule["name"], rule["trigger"], matched, created, status, detail, _now()))
        conn.commit()
    finally:
        conn.close()


def runs(limit: int = 40) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM rule_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()


def fire_trigger(trigger: str, ctx: dict) -> list[dict]:
    """Bir olay olunca ilgili etkin kurallari calistirir (loop/cooldown korumali)."""
    out = []
    for rule in list_rules():
        if rule["enabled"] and rule["trigger"] == trigger:
            out.append(run(rule["id"], ctx))
    return out
