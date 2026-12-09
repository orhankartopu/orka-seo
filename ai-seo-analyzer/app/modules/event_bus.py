"""ORACLE ONE — Event Bus. Sistemdeki önemli değişiklikleri kalıcı OLAY olarak işler.

Her olay dedup_key taşır → tekrar işlenmesi duplicate üretmez. Kaynak veri yoksa YAPAY olay üretilmez.
Olaylar proactive_insights (tek gündem sistemi) için besleyici katmandır; ikinci insight sistemi değildir.
"""
from __future__ import annotations

import json
import uuid

from .. import db

SEVERITIES = ["CRITICAL", "HIGH", "NORMAL", "LOW"]


def _now() -> str:
    import datetime as dt
    return dt.datetime.now(dt.timezone.utc).isoformat()


def severity_from_importance(importance: float) -> str:
    if importance >= 0.75:
        return "CRITICAL"
    if importance >= 0.6:
        return "HIGH"
    if importance >= 0.5:
        return "NORMAL"
    return "LOW"


def record_event(*, event_type: str, dedup_key: str, entity: str | None = None,
                 source: str | None = None, evidence_refs=None, severity: str = "NORMAL",
                 confidence: float | None = None) -> dict:
    """Olayı kalıcı kaydeder (dedup_key UNIQUE → tekrar işlenmez). Yeni mi yoksa mevcut mu döner."""
    conn = db.connect()
    try:
        existing = conn.execute("SELECT id,processing_state FROM oracle_events WHERE dedup_key=?",
                                (dedup_key,)).fetchone()
        if existing:
            return {"event_id": existing["id"], "new": False, "processing_state": existing["processing_state"]}
        eid = "ev_" + uuid.uuid4().hex[:12]
        conn.execute(
            "INSERT INTO oracle_events(id,event_type,entity,source,evidence_refs,observed_at,severity,"
            "confidence,dedup_key,processing_state,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (eid, event_type, entity, source,
             json.dumps(evidence_refs, ensure_ascii=False) if evidence_refs is not None else None,
             _now(), severity if severity in SEVERITIES else "NORMAL", confidence, dedup_key, "new", _now()))
        conn.commit()
        return {"event_id": eid, "new": True, "processing_state": "new"}
    finally:
        conn.close()


def mark_processed(dedup_key: str, *, state: str, insight_id: str | None = None) -> None:
    conn = db.connect()
    try:
        conn.execute("UPDATE oracle_events SET processing_state=?, insight_id=?, processed_at=? WHERE dedup_key=?",
                     (state, insight_id, _now(), dedup_key))
        conn.commit()
    finally:
        conn.close()


def list_events(state: str | None = None, limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        q = "SELECT * FROM oracle_events"
        params: list = []
        if state and state != "all":
            q += " WHERE processing_state=?"
            params.append(state)
        q += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        out = []
        for r in conn.execute(q, params).fetchall():
            d = dict(r)
            d["evidence_refs"] = json.loads(d["evidence_refs"]) if d.get("evidence_refs") else None
            out.append(d)
        return out
    finally:
        conn.close()


def new_unprocessed(limit: int = 200) -> list[dict]:
    return list_events(state="new", limit=limit)
