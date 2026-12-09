"""L6 Mission Control — hedef-odaklı, bağımlılıklı, ölçülebilir görev zinciri.

Mission ≠ tek action. Görevler gerektiğinde mevcut Action/Workflow'a bağlanır — İKİNCİ bir
execution sistemi kurulmaz. Progress gerçek görev durumundan hesaplanır. Tamamlanma yalnız
'tüm görevler bitti' değil, success_criteria ölçülerek işaretlenir. Öneri ≠ aktivasyon ≠ yürütme.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from .. import db
from . import audit, action_engine

STATES = ["DRAFT", "READY", "ACTIVE", "BLOCKED", "PAUSED", "COMPLETED", "FAILED", "CANCELLED", "NEEDS_REVIEW"]
TRANSITIONS = {
    "DRAFT": ["READY", "CANCELLED"], "READY": ["ACTIVE", "CANCELLED"],
    "ACTIVE": ["BLOCKED", "PAUSED", "COMPLETED", "FAILED", "NEEDS_REVIEW", "CANCELLED"],
    "BLOCKED": ["ACTIVE", "CANCELLED", "FAILED"], "PAUSED": ["ACTIVE", "CANCELLED"],
    "NEEDS_REVIEW": ["ACTIVE", "CANCELLED"],
}
_TERMINAL = {"COMPLETED", "FAILED", "CANCELLED"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create(title: str, goal: str, description: str = "", tasks: list[dict] | None = None,
           success_criteria: list | None = None, source: str = "user", linked: dict | None = None,
           priority: str = "medium") -> dict:
    mid = uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        conn.execute("INSERT INTO oracle_missions(id,title,goal,description,source,success_criteria,linked,"
                     "priority,confidence,progress,status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,0,'DRAFT',?,?)",
                     (mid, title[:160], goal[:200], description[:400], source,
                      json.dumps(success_criteria or [], ensure_ascii=False),
                      json.dumps(linked or {}, ensure_ascii=False), priority, 0.5, _now(), _now()))
        for i, t in enumerate(tasks or []):
            conn.execute("INSERT INTO oracle_mission_tasks(id,mission_id,seq,title,kind,ref_id,status,depends_on,created_at,updated_at) "
                         "VALUES (?,?,?,?,?,?, 'pending', ?, ?, ?)",
                         (uuid.uuid4().hex[:10], mid, i + 1, t.get("title", f"Görev {i+1}")[:160],
                          t.get("kind", "manual"), t.get("ref_id"),
                          json.dumps(t.get("depends_on", []), ensure_ascii=False), _now(), _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("user_decision", "mission_created", "mission", mid, source, title[:80])
    return get(mid)


def propose_seo_mission(goal: str = "Organik görünürlüğü iyileştir") -> dict:
    """Standart SEO mission görev zinciri önerir (DRAFT; aktive edilmez)."""
    tasks = [
        {"title": "Baseline ölçümü", "kind": "manual"},
        {"title": "Keyword/fırsatları doğrula", "kind": "manual", "depends_on": [1]},
        {"title": "En değerli 5 fırsatı seç", "kind": "manual", "depends_on": [2]},
        {"title": "İçerik brief'lerini oluştur (Action)", "kind": "action", "depends_on": [3]},
        {"title": "Kullanıcı review + onay", "kind": "manual", "depends_on": [4]},
        {"title": "Uygulama (Action/Workflow)", "kind": "manual", "depends_on": [5]},
        {"title": "Measurement window", "kind": "manual", "depends_on": [6]},
        {"title": "Sonuç analizi + success criteria", "kind": "manual", "depends_on": [7]},
    ]
    return create("SEO görünürlük misyonu", goal, "Oracle önerisi (otomatik aktive edilmez)",
                  tasks, [{"metric": "sc_clicks", "op": ">", "note": "baseline üzeri"}], source="oracle")


def _tasks(mid: str) -> list[dict]:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT * FROM oracle_mission_tasks WHERE mission_id=? ORDER BY seq", (mid,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["depends_on"] = json.loads(d["depends_on"] or "[]")
            except (json.JSONDecodeError, TypeError):
                d["depends_on"] = []
            out.append(d)
        return out
    finally:
        conn.close()


def _sync_linked_tasks(mid: str) -> None:
    """Action'a bağlı görevlerin durumunu gerçek action durumundan güncelle (ikinci executor yok)."""
    for t in _tasks(mid):
        if t["kind"] == "action" and t["ref_id"] and t["status"] not in ("done", "skipped"):
            a = action_engine.get(t["ref_id"])
            if a and a["status"] == "COMPLETED":
                _set_task(t["id"], "done")
            elif a and a["status"] in ("FAILED", "VERIFICATION_FAILED"):
                _set_task(t["id"], "blocked")


def _set_task(tid: str, status: str) -> None:
    conn = db.connect()
    try:
        conn.execute("UPDATE oracle_mission_tasks SET status=?, updated_at=? WHERE id=?", (status, _now(), tid))
        conn.commit()
    finally:
        conn.close()


def complete_task(mid: str, task_id: str) -> dict:
    tasks = {t["seq"]: t for t in _tasks(mid)}
    target = next((t for t in tasks.values() if t["id"] == task_id), None)
    if not target:
        raise ValueError("Görev bulunamadı.")
    # bağımlılık kontrolü: önce depends_on tamamlanmalı
    for dep in target["depends_on"]:
        if tasks.get(dep, {}).get("status") != "done":
            raise ValueError(f"Önce bağımlı görev #{dep} tamamlanmalı.")
    _set_task(task_id, "done")
    _recompute(mid)
    return get(mid)


def _recompute(mid: str) -> None:
    _sync_linked_tasks(mid)
    tasks = _tasks(mid)
    if not tasks:
        return
    done = sum(1 for t in tasks if t["status"] == "done")
    progress = round(done / len(tasks) * 100, 1)
    # blocked: bir görevin bağımlılığı tamamlanmamışsa ve kendisi bekliyorsa
    seqmap = {t["seq"]: t for t in tasks}
    blocked = any(t["status"] == "blocked" or
                  (t["status"] == "pending" and any(seqmap.get(d, {}).get("status") != "done" for d in t["depends_on"]))
                  for t in tasks)
    m = get(mid)
    status = m["status"]
    if status in ("ACTIVE", "BLOCKED"):
        if done == len(tasks):
            status = "NEEDS_REVIEW"  # success criteria ölçülmeli; otomatik COMPLETED değil
        elif blocked:
            status = "BLOCKED"
        else:
            status = "ACTIVE"
    conn = db.connect()
    try:
        conn.execute("UPDATE oracle_missions SET progress=?, status=?, updated_at=? WHERE id=?",
                     (progress, status, _now(), mid))
        conn.commit()
    finally:
        conn.close()


def evaluate_success(mid: str, met: bool, note: str = "") -> dict:
    """Success criteria ölçümü sonrası tamamlanma (otomatik değil — kullanıcı/ölçüm teyidi)."""
    m = get(mid)
    if m["status"] not in ("NEEDS_REVIEW", "ACTIVE"):
        raise ValueError("Bu durumda değerlendirilemez.")
    status = "COMPLETED" if met else "FAILED"
    conn = db.connect()
    try:
        conn.execute("UPDATE oracle_missions SET status=?, completed_at=?, updated_at=? WHERE id=?",
                     (status, _now() if met else None, _now(), mid))
        conn.commit()
    finally:
        conn.close()
    audit.log("result", "mission_evaluated", "mission", mid, "user", f"{status} · {note[:60]}")
    return get(mid)


def transition(mid: str, to: str) -> dict:
    m = get(mid)
    if not m:
        raise ValueError("Mission bulunamadı.")
    if to not in TRANSITIONS.get(m["status"], []):
        raise ValueError(f"Geçersiz geçiş: {m['status']} → {to}")
    conn = db.connect()
    try:
        conn.execute("UPDATE oracle_missions SET status=?, updated_at=? WHERE id=?", (to, _now(), mid))
        conn.commit()
    finally:
        conn.close()
    audit.log("user_decision", "mission_" + to.lower(), "mission", mid, "user", "")
    if to == "ACTIVE":
        _recompute(mid)
    return get(mid)


def get(mid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM oracle_missions WHERE id=?", (mid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        for k in ("success_criteria", "baseline", "target", "linked"):
            try:
                d[k] = json.loads(d[k]) if d.get(k) else ({} if k != "success_criteria" else [])
            except (json.JSONDecodeError, TypeError):
                d[k] = {}
        d["tasks"] = _tasks(mid)
        d["is_terminal"] = d["status"] in _TERMINAL
        return d
    finally:
        conn.close()


def list_missions(status: str | None = None) -> list[dict]:
    conn = db.connect()
    try:
        if status == "active":
            rows = conn.execute("SELECT id FROM oracle_missions WHERE status NOT IN ('COMPLETED','FAILED','CANCELLED') ORDER BY updated_at DESC").fetchall()
        elif status:
            rows = conn.execute("SELECT id FROM oracle_missions WHERE status=? ORDER BY updated_at DESC", (status,)).fetchall()
        else:
            rows = conn.execute("SELECT id FROM oracle_missions ORDER BY updated_at DESC LIMIT 100").fetchall()
        return [get(r[0]) for r in rows]
    finally:
        conn.close()


def summary() -> dict:
    conn = db.connect()
    try:
        total = conn.execute("SELECT COUNT(*) FROM oracle_missions").fetchone()[0]
        active = conn.execute("SELECT COUNT(*) FROM oracle_missions WHERE status IN ('ACTIVE','BLOCKED','PAUSED','READY','NEEDS_REVIEW')").fetchone()[0]
        blocked = conn.execute("SELECT COUNT(*) FROM oracle_missions WHERE status='BLOCKED'").fetchone()[0]
        completed = conn.execute("SELECT COUNT(*) FROM oracle_missions WHERE status='COMPLETED'").fetchone()[0]
        return {"total": total, "active": active, "blocked": blocked, "completed": completed}
    finally:
        conn.close()
