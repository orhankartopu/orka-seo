"""Incident / arıza geçmişi — gözlenen gerçek olaylardan beslenir.

Diagnostics çalışması, başarısız kontrolleri açık olaya çevirir; düzelince çözülmüş
işaretler ve süreyi ölçer. Sır veya hassas SEO verisi tutulmaz.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from .. import db
from . import audit

_SEVERITY = {"ollama": "warning", "lacc_health": "warning", "database": "critical",
             "disk": "warning", "auth": "warning", "network": "warning"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def record(severity: str, source: str, event: str, detail: str = "") -> str | None:
    """Açık bir olay yoksa yeni olay açar (kaynak+olay bazında dedup)."""
    conn = db.connect()
    try:
        existing = conn.execute(
            "SELECT id FROM incidents WHERE source=? AND event=? AND status='open' LIMIT 1",
            (source, event)).fetchone()
        if existing:
            return existing[0]
        iid = uuid.uuid4().hex[:12]
        conn.execute("INSERT INTO incidents(id,severity,source,event,detail,status,opened_at) "
                     "VALUES (?,?,?,?,?, 'open', ?)", (iid, severity, source, event, detail[:300], _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "incident_opened", "incident", iid, "system", f"{source}:{event}")
    return iid


def resolve(source: str, event: str) -> None:
    """Açık olayı çözülmüş işaretler, süreyi hesaplar."""
    conn = db.connect()
    try:
        rows = conn.execute("SELECT id,opened_at FROM incidents WHERE source=? AND event=? AND status='open'",
                            (source, event)).fetchall()
        now = datetime.now(timezone.utc)
        for r in rows:
            try:
                dur = int((now - datetime.fromisoformat(r[1])).total_seconds())
            except (ValueError, TypeError):
                dur = None
            conn.execute("UPDATE incidents SET status='resolved', resolved_at=?, duration_sec=? WHERE id=?",
                         (_now(), dur, r[0]))
        conn.commit()
    finally:
        conn.close()


def sync_from_diagnosis(checks: list[dict]) -> dict:
    """Diagnostics kontrollerinden olay geçmişini günceller (gerçek gözleme dayalı)."""
    opened = resolved = 0
    mapping = {"lacc_health": ("lacc", "service_unavailable"), "ollama": ("ollama", "service_unavailable"),
               "database": ("database", "integrity_error"), "disk": ("disk", "low_disk")}
    for c in checks:
        m = mapping.get(c["id"])
        if not m:
            continue
        source, event = m
        if c["status"] == "fail":
            if record(_SEVERITY.get(c["id"], "warning"), source, event, c.get("result", "")):
                opened += 1
        elif c["status"] == "pass":
            # çözülmüş: önce açık mı bak
            conn = db.connect()
            try:
                had = conn.execute("SELECT 1 FROM incidents WHERE source=? AND event=? AND status='open' LIMIT 1",
                                   (source, event)).fetchone()
            finally:
                conn.close()
            if had:
                resolve(source, event)
                resolved += 1
    return {"opened": opened, "resolved": resolved}


def list_incidents(status: str | None = None, limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        if status:
            rows = conn.execute("SELECT * FROM incidents WHERE status=? ORDER BY opened_at DESC LIMIT ?", (status, limit)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM incidents ORDER BY opened_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def summary() -> dict:
    conn = db.connect()
    try:
        total = conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]
        open_n = conn.execute("SELECT COUNT(*) FROM incidents WHERE status='open'").fetchone()[0]
        crit = conn.execute("SELECT COUNT(*) FROM incidents WHERE status='open' AND severity='critical'").fetchone()[0]
    finally:
        conn.close()
    return {"total": total, "open": open_n, "open_critical": crit}
