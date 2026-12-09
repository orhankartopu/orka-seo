"""AI Decision Quality Tracker — ekosistem genelindeki AI onerilerinin kalitesi.

Sahte kalite skoru URETILMEZ. Metrikler yalnizca gercek geri bildirim + sonuclardan
hesaplanir. Onay orani TEK kalite olcusu DEGILDIR: onaylanmis ama olumlu sonuc
uretmemis bir oneri otomatik 'basarili' sayilmaz.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from .. import db
from . import audit

FEEDBACK = ["helpful", "partially_helpful", "incorrect", "unsupported",
            "duplicate", "too_generic", "risky", "missing_evidence"]
USER_ACTIONS = ["accepted", "rejected", "modified", "pending"]
_POSITIVE_FB = {"helpful", "partially_helpful"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def record(agent: str, task_type: str, recommendation: str, model: str = "qwen2.5:3b",
           input_summary: str = "", ref_type: str | None = None, ref_id: str | None = None) -> dict:
    rid = uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO ai_recommendations(id,agent,model,task_type,input_summary,recommendation,"
            "ref_type,ref_id,user_action,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (rid, agent, model, task_type, input_summary[:500], recommendation[:1000],
             ref_type, ref_id, "pending", _now(), _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("ai", "ai_recommendation", ref_type or "ai", ref_id or rid, agent, task_type)
    return get(rid)


def feedback(rid: str, fb: str | None = None, user_action: str | None = None,
             outcome: str | None = None, executed: bool | None = None) -> dict:
    if fb and fb not in FEEDBACK:
        raise ValueError(f"Geçersiz geri bildirim. Seçenekler: {FEEDBACK}")
    if user_action and user_action not in USER_ACTIONS:
        raise ValueError(f"Geçersiz kullanıcı aksiyonu. Seçenekler: {USER_ACTIONS}")
    fields, params = [], []
    for col, val in [("feedback", fb), ("user_action", user_action), ("outcome", outcome)]:
        if val is not None:
            fields.append(f"{col}=?"); params.append(val)
    if executed is not None:
        fields.append("executed=?"); params.append(1 if executed else 0)
    if not fields:
        return get(rid)
    params += [_now(), rid]
    conn = db.connect()
    try:
        cur = conn.execute(f"UPDATE ai_recommendations SET {', '.join(fields)}, updated_at=? WHERE id=?", params)
        conn.commit()
        if cur.rowcount == 0:
            raise ValueError("Öneri bulunamadı.")
    finally:
        conn.close()
    audit.log("user_decision", "ai_feedback", "ai_recommendation", rid, "user", fb or user_action or "")
    return get(rid)


def get(rid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM ai_recommendations WHERE id=?", (rid,)).fetchone()
        return dict(r) if r else None
    finally:
        conn.close()


def list_recommendations(agent: str | None = None) -> list[dict]:
    conn = db.connect()
    try:
        if agent:
            rows = conn.execute("SELECT * FROM ai_recommendations WHERE agent=? ORDER BY created_at DESC LIMIT 200", (agent,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM ai_recommendations ORDER BY created_at DESC LIMIT 200").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def _metrics(rows: list[dict]) -> dict:
    n = len(rows)
    with_fb = [r for r in rows if r["feedback"]]
    fb_counts = {k: 0 for k in FEEDBACK}
    for r in with_fb:
        fb_counts[r["feedback"]] = fb_counts.get(r["feedback"], 0) + 1
    accepted = sum(1 for r in rows if r["user_action"] == "accepted")
    executed = [r for r in rows if r["executed"]]
    positive_outcome = sum(1 for r in executed if r["outcome"] == "positive")
    return {
        "total": n,
        "with_feedback": len(with_fb),
        "feedback_breakdown": fb_counts,
        "acceptance_rate": round(accepted / n, 2) if n else None,
        "helpful_rate": round(sum(fb_counts[k] for k in _POSITIVE_FB) / len(with_fb), 2) if with_fb else None,
        "executed": len(executed),
        # onay != basari: uygulanmis onerilerin olumlu-sonuc orani ayri olcu
        "positive_outcome_rate": round(positive_outcome / len(executed), 2) if executed else None,
        "note": "Onay oranı tek başına kalite değildir; olumlu-sonuç oranı ayrı izlenir.",
    }


def summary() -> dict:
    rows = list_recommendations()
    overall = _metrics(rows)
    agents = {}
    for r in rows:
        agents.setdefault(r["agent"], []).append(r)
    by_agent = {a: _metrics(rs) for a, rs in agents.items()}
    return {"overall": overall, "by_agent": by_agent, "feedback_options": FEEDBACK}
