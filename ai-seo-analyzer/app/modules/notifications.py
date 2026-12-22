"""Ortak bildirim sistemi: iki sistemin onemli olaylari tek merkezde."""

from __future__ import annotations

from datetime import datetime, timezone

from .. import db
from .redact import clean, redact


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def notify(kind: str, title: str, detail: str = "", priority: str = "normal",
           category: str = "", source: str = "ai-seo-analyzer",
           ref_type: str | None = None, ref_id: str | None = None) -> None:
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO notifications(kind,priority,category,source,title,detail,ref_type,ref_id,read,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,0,?)",
            (kind, priority, category, source, clean(title, 300), redact(detail), ref_type, ref_id, _now()))
        conn.commit()
    finally:
        conn.close()


def list(unread_only: bool = False, limit: int = 50) -> list[dict]:
    conn = db.connect()
    try:
        q = "SELECT * FROM notifications"
        if unread_only:
            q += " WHERE read=0"
        q += " ORDER BY id DESC LIMIT ?"
        return [dict(r) for r in conn.execute(q, (limit,)).fetchall()]
    finally:
        conn.close()


def unread_count() -> int:
    conn = db.connect()
    try:
        return conn.execute("SELECT COUNT(*) FROM notifications WHERE read=0").fetchone()[0]
    finally:
        conn.close()


def mark_read(nid: int) -> None:
    conn = db.connect()
    try:
        conn.execute("UPDATE notifications SET read=1 WHERE id=?", (nid,))
        conn.commit()
    finally:
        conn.close()


def mark_all_read() -> int:
    conn = db.connect()
    try:
        cur = conn.execute("UPDATE notifications SET read=1 WHERE read=0")
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()
