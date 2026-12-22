"""Activity feed: iki projede gerceklesen onemli islemler zaman sirali."""

from __future__ import annotations

from datetime import datetime, timezone

from .. import db
from .redact import clean


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def log(system: str, event_type: str, title: str, status: str = "", ref_id: str | None = None) -> None:
    conn = db.connect()
    try:
        conn.execute("INSERT INTO activity_feed(system,event_type,title,status,ref_id,created_at) VALUES (?,?,?,?,?,?)",
                     (system, event_type, clean(title, 300), status, ref_id, _now()))
        conn.commit()
    finally:
        conn.close()


def feed(event_type: str | None = None, system: str | None = None, limit: int = 60) -> list[dict]:
    conn = db.connect()
    try:
        clauses, params = [], []
        if event_type:
            clauses.append("event_type=?"); params.append(event_type)
        if system:
            clauses.append("system=?"); params.append(system)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(limit)
        return [dict(r) for r in conn.execute(
            "SELECT * FROM activity_feed" + where + " ORDER BY id DESC LIMIT ?", params).fetchall()]
    finally:
        conn.close()
