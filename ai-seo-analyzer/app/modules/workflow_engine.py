"""Workflow State Machine Engine — acik, kalici, dogrulanmis is akislari.

Dort workflow (A content_growth, B technical_seo, C autonomous_opportunity, D cross_project)
acik durum makineleri olarak modellenir. Her gecis DOGRULANIR ve KAYDEDILIR; uygulama
yeniden baslatilsa da durum kaybolmaz (SQLite kaliciligi). Gecersiz gecis reddedilir.
AI skorlari/onceligi/onay gereksinimini sessizce degistirmez.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from .. import db
from . import audit

# type -> (ordered states, approval states, branches, terminal states)
WORKFLOWS = {
    "content_growth": {
        "states": ["opportunity_detected", "scored", "selected", "research", "brief_generated",
                   "draft_created", "seo_analysis", "review", "approval_required", "approved",
                   "publishing_pending", "performance_tracking", "evaluation", "learning_recorded", "completed"],
        "approvals": ["approval_required"],
        "branches": {},
        "terminal": ["completed", "cancelled"],
    },
    "technical_seo": {
        "states": ["issue_detected", "evidence_collected", "classified", "prioritized", "fix_proposed",
                   "task_created", "review", "approved", "implementation_pending", "verification_crawl",
                   "comparison", "resolved", "learning_recorded", "completed"],
        "approvals": ["review"],
        "branches": {"comparison": ["resolved", "unresolved", "regressed"],
                     "unresolved": ["learning_recorded"], "regressed": ["learning_recorded"]},
        "terminal": ["completed", "cancelled"],
    },
    "autonomous_opportunity": {
        "states": ["trigger_received", "trigger_validated", "data_quality_checked", "conditions_evaluated",
                   "duplicate_checked", "opportunity_evaluated", "scored", "ai_interpretation",
                   "action_proposed", "approval_check", "waiting_approval", "execution",
                   "result_evaluation", "learning", "completed"],
        "approvals": ["approval_check", "waiting_approval"],
        "branches": {"approval_check": ["waiting_approval", "execution"],
                     "waiting_approval": ["execution"]},
        "terminal": ["completed", "cancelled"],
    },
    "cross_project": {
        "states": ["request_initiated", "source_validated", "task_transferred", "target_acknowledged",
                   "agent_execution", "result_returned", "result_validated", "source_updated",
                   "review_if_needed", "action_performed", "completed"],
        "approvals": ["review_if_needed"],
        "branches": {},
        "terminal": ["completed", "cancelled"],
    },
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _def(wtype: str) -> dict:
    d = WORKFLOWS.get(wtype)
    if not d:
        raise ValueError(f"Bilinmeyen workflow türü: {wtype}")
    return d


def allowed_next(wtype: str, state: str) -> list[str]:
    d = _def(wtype)
    if state in d["terminal"]:
        return []
    if state in d["branches"]:
        nxt = list(d["branches"][state])
    else:
        states = d["states"]
        i = states.index(state) if state in states else -1
        nxt = [states[i + 1]] if 0 <= i < len(states) - 1 else []
    if "cancelled" not in nxt:
        nxt = nxt + ["cancelled"]
    return nxt


def create(wtype: str, input_data: dict | None = None, approval_required: bool = True) -> dict:
    d = _def(wtype)
    wid = uuid.uuid4().hex[:12]
    ts = _now()
    initial = d["states"][0]
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO workflows(id,type,state,input,approval_required,correlation_id,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (wid, wtype, initial, json.dumps(input_data or {}, ensure_ascii=False),
             1 if approval_required else 0, uuid.uuid4().hex[:12], ts, ts))
        conn.execute("INSERT INTO workflow_transitions(workflow_id,from_state,to_state,note,actor,created_at) "
                     "VALUES (?,?,?,?,?,?)", (wid, None, initial, "oluşturuldu", "system", ts))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "workflow_created", "workflow", wid, "system", f"{wtype} @ {initial}")
    return get(wid)


def get(wid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM workflows WHERE id=?", (wid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        for k in ("input", "output", "task_ids", "content_ids", "opportunity_ids", "agent_run_ids", "cross_task_ids"):
            try:
                d[k] = json.loads(d.get(k) or ("[]" if k.endswith("_ids") else "{}"))
            except (json.JSONDecodeError, TypeError):
                d[k] = [] if k.endswith("_ids") else {}
        d["allowed_next"] = allowed_next(d["type"], d["state"])
        d["approval_states"] = _def(d["type"])["approvals"]
        d["is_terminal"] = d["state"] in _def(d["type"])["terminal"]
        return d
    finally:
        conn.close()


def timeline(wid: str) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT from_state,to_state,note,actor,created_at FROM workflow_transitions "
            "WHERE workflow_id=? ORDER BY id", (wid,)).fetchall()]
    finally:
        conn.close()


def transition(wid: str, to_state: str, note: str = "", actor: str = "system") -> dict:
    wf = get(wid)
    if not wf:
        raise ValueError("Workflow bulunamadı.")
    if wf["paused"]:
        raise ValueError("Workflow duraklatılmış; önce devam ettirin.")
    nxt = allowed_next(wf["type"], wf["state"])
    if to_state not in nxt:
        raise ValueError(f"Geçersiz geçiş: {wf['state']} → {to_state}. İzinli: {nxt}")
    ts = _now()
    terminal = _def(wf["type"])["terminal"]
    conn = db.connect()
    try:
        conn.execute("UPDATE workflows SET state=?, updated_at=?, completed_at=CASE WHEN ? IN ({}) THEN ? ELSE completed_at END WHERE id=?".format(
            ",".join("?" * len(terminal))),
            tuple([to_state, ts, to_state] + terminal + [ts, wid]))
        conn.execute("INSERT INTO workflow_transitions(workflow_id,from_state,to_state,note,actor,created_at) "
                     "VALUES (?,?,?,?,?,?)", (wid, wf["state"], to_state, note, actor, ts))
        conn.commit()
    finally:
        conn.close()
    audit.log("execution", "workflow_transition", "workflow", wid, actor, f"{wf['state']} → {to_state}")
    return get(wid)


def advance(wid: str, actor: str = "system") -> dict:
    """Onay gerektirmeyen bir sonraki duruma otomatik ilerler; onay/terminal'de durur."""
    wf = get(wid)
    if not wf or wf["is_terminal"] or wf["paused"]:
        return wf
    nxt = [s for s in wf["allowed_next"] if s != "cancelled"]
    if not nxt:
        return wf
    target = nxt[0]
    # onay durumunda otomatik ilerleme; bir SONRAKI adim onay ise orada bekle
    if wf["state"] in wf["approval_states"]:
        return wf  # kullanici onayi bekleniyor
    return transition(wid, target, note="otomatik ilerleme", actor=actor)


def approve(wid: str, actor: str = "user") -> dict:
    wf = get(wid)
    if not wf:
        raise ValueError("Workflow bulunamadı.")
    if wf["state"] not in wf["approval_states"]:
        raise ValueError("Bu durum onay beklemiyor.")
    nxt = [s for s in wf["allowed_next"] if s != "cancelled"]
    audit.log("user_decision", "workflow_approved", "workflow", wid, actor, wf["state"])
    return transition(wid, nxt[0], note="onaylandı", actor=actor)


def reject(wid: str, actor: str = "user") -> dict:
    audit.log("user_decision", "workflow_rejected", "workflow", wid, actor, "")
    return transition(wid, "cancelled", note="reddedildi", actor=actor)


def pause(wid: str) -> dict:
    _flag(wid, 1)
    audit.log("user_decision", "workflow_paused", "workflow", wid, "user", "")
    return get(wid)


def resume(wid: str) -> dict:
    _flag(wid, 0)
    audit.log("user_decision", "workflow_resumed", "workflow", wid, "user", "")
    return get(wid)


def cancel(wid: str, actor: str = "user") -> dict:
    wf = get(wid)
    if not wf:
        raise ValueError("Workflow bulunamadı.")
    if wf["is_terminal"]:
        raise ValueError("Workflow zaten tamamlanmış.")
    if wf["paused"]:
        _flag(wid, 0)
    audit.log("user_decision", "workflow_cancelled", "workflow", wid, actor, wf["state"])
    return transition(wid, "cancelled", note="iptal", actor=actor)


def _flag(wid: str, v: int) -> None:
    conn = db.connect()
    try:
        conn.execute("UPDATE workflows SET paused=?, updated_at=? WHERE id=?", (v, _now(), wid))
        conn.commit()
    finally:
        conn.close()


def link(wid: str, field: str, value: str) -> None:
    """Workflow'a iliskili kayit id'si ekler (task_ids, content_ids, opportunity_ids...)."""
    if field not in ("task_ids", "content_ids", "opportunity_ids", "agent_run_ids", "cross_task_ids"):
        return
    wf = get(wid)
    if not wf:
        return
    ids = wf[field]
    if value not in ids:
        ids.append(value)
    conn = db.connect()
    try:
        conn.execute(f"UPDATE workflows SET {field}=?, updated_at=? WHERE id=?",
                     (json.dumps(ids, ensure_ascii=False), _now(), wid))
        conn.commit()
    finally:
        conn.close()


def list_workflows(wtype: str | None = None, state: str | None = None, q: str | None = None) -> list[dict]:
    conn = db.connect()
    try:
        clauses, params = [], []
        if wtype:
            clauses.append("type=?"); params.append(wtype)
        if state == "active":
            clauses.append("state NOT IN ('completed','cancelled') AND paused=0")
        elif state == "paused":
            clauses.append("paused=1")
        elif state == "waiting_approval":
            clauses.append("state IN ('approval_required','approval_check','waiting_approval','review','review_if_needed')")
        elif state == "completed":
            clauses.append("state IN ('completed')")
        elif state == "failed":
            clauses.append("failure IS NOT NULL")
        elif state:
            clauses.append("state=?"); params.append(state)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"SELECT id,type,state,paused,approval_required,failure,created_at,updated_at FROM workflows{where} "
            f"ORDER BY updated_at DESC LIMIT 200", params).fetchall()
        out = [dict(r) for r in rows]
        if q:
            ql = q.lower()
            out = [w for w in out if ql in (w["type"] + w["state"] + w["id"]).lower()]
        return out
    finally:
        conn.close()


def counts() -> dict:
    conn = db.connect()
    try:
        total = conn.execute("SELECT COUNT(*) FROM workflows").fetchone()[0]
        active = conn.execute("SELECT COUNT(*) FROM workflows WHERE state NOT IN ('completed','cancelled') AND paused=0").fetchone()[0]
        paused = conn.execute("SELECT COUNT(*) FROM workflows WHERE paused=1").fetchone()[0]
        waiting = conn.execute("SELECT COUNT(*) FROM workflows WHERE state IN ('approval_required','approval_check','waiting_approval','review','review_if_needed') AND paused=0").fetchone()[0]
        completed = conn.execute("SELECT COUNT(*) FROM workflows WHERE state='completed'").fetchone()[0]
        failed = conn.execute("SELECT COUNT(*) FROM workflows WHERE failure IS NOT NULL").fetchone()[0]
        return {"total": total, "active": active, "paused": paused, "waiting_approval": waiting,
                "completed": completed, "failed": failed}
    finally:
        conn.close()


def recover_on_startup() -> dict:
    """Workflow durumlari kalici oldugundan yeniden baslatmada kaybolmaz.
    Burada yalnizca mid-transition kalmis (ornegin agent_execution) olanlari isaretleriz."""
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id,type,state FROM workflows WHERE state IN ('agent_execution','verification_crawl','execution') AND paused=0 AND failure IS NULL").fetchall()
        recovered = 0
        for r in rows:
            conn.execute("UPDATE workflows SET paused=1, failure=? WHERE id=?",
                         ("Servis yeniden başlatıldı; adım yarıda kalmış olabilir, incelenmeli.", r["id"]))
            recovered += 1
        conn.commit()
    finally:
        conn.close()
    if recovered:
        audit.log("system", "workflow_recovery", "workflow", None, "system", f"{recovered} workflow işaretlendi")
    return {"recovered": recovered}
