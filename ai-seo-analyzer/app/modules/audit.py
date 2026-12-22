"""Birlesik denetim izi (audit trail) — katmanlar ayri tutulur.

Katmanlar (data_quality ile ayni ayrim): observed (ham gozlem), deterministic (kod
tabanli skor/kural), ai (yerel Ollama yorumu), user_decision (kullanici onayi/karari),
execution (uygulama adimi), result (sonuc olcumu), learning (ogrenme kaydi), system.
Bu ayrim korunur; AI yorumu deterministik skoru ya da kullanici kararini ezmez.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone

from .. import db
from .redact import clean

CATEGORIES = ("observed", "deterministic", "ai", "user_decision",
              "execution", "result", "learning", "system")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# IP saklama: ag (net_*) kayitlarindaki IP adresleri bu sureden sonra maskelenir.
# Kayit silinmez; yalniz IP kaldirilir. Mevcut veri degistigi icin VARSAYILAN KAPALI (0);
# acmak icin ornegin ORACLE_IP_RETENTION_DAYS=90.
IP_RETENTION_DAYS = int(os.getenv("ORACLE_IP_RETENTION_DAYS", "0"))
_IP = re.compile(r"(?<![\w.:])(?:(?:\d{1,3}\.){3}\d{1,3}|(?:[0-9a-fA-F]{0,4}:){3,7}[0-9a-fA-F]{0,4})(?![\w.:])")
_last_prune: str | None = None


def prune_ips(days: int = IP_RETENTION_DAYS) -> int:
    """Suresi dolan ag kayitlarindaki IP'leri maskeler; degisen kayit sayisini doner."""
    if days <= 0:
        return 0
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    changed = 0
    conn = db.connect()
    try:
        rows = conn.execute("SELECT id,detail FROM audit_log WHERE substr(action,1,4)='net_' AND created_at<?",
                            (cutoff,)).fetchall()
        for row in rows:
            new = _IP.sub("[ip]", row["detail"] or "")
            if new != (row["detail"] or ""):
                conn.execute("UPDATE audit_log SET detail=? WHERE id=?", (new, row["id"]))
                changed += 1
        conn.commit()
    finally:
        conn.close()
    return changed


def _prune_daily() -> None:
    global _last_prune
    today = _now()[:10]
    if _last_prune != today:
        _last_prune = today
        prune_ips()


def log(category: str, action: str, ref_type: str | None = None, ref_id: str | None = None,
        actor: str = "system", detail: str = "") -> None:
    """Denetim kaydi ekler. Hata halinde sessizce yutar (loglama akisi bozmamali)."""
    if category not in CATEGORIES:
        category = "system"
    try:
        conn = db.connect()
        try:
            conn.execute(
                "INSERT INTO audit_log(category,action,ref_type,ref_id,actor,detail,created_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (category, clean(action, 100), ref_type, clean(ref_id, 100) if ref_id is not None else None,
                 clean(actor, 60), clean(detail), _now()))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass
    try:
        _prune_daily()  # ayri blok: budama hatasi denetim kaydini dusurmesin
    except Exception:
        pass


def recent(category: str | None = None, ref_type: str | None = None,
           ref_id: str | None = None, limit: int = 200) -> list[dict]:
    conn = db.connect()
    try:
        clauses, params = [], []
        if category:
            clauses.append("category=?"); params.append(category)
        if ref_type:
            clauses.append("ref_type=?"); params.append(ref_type)
        if ref_id is not None:
            clauses.append("ref_id=?"); params.append(str(ref_id))
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(limit)
        rows = conn.execute(
            f"SELECT id,category,action,ref_type,ref_id,actor,detail,created_at FROM audit_log{where} "
            f"ORDER BY id DESC LIMIT ?", params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def summary() -> dict:
    """Katman bazinda sayim — auditability panosu icin."""
    conn = db.connect()
    try:
        total = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
        by_cat = {c: 0 for c in CATEGORIES}
        for r in conn.execute("SELECT category, COUNT(*) c FROM audit_log GROUP BY category").fetchall():
            by_cat[r[0] if r[0] in by_cat else "system"] = r[1]
        last = conn.execute("SELECT created_at FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        return {"total": total, "by_category": by_cat, "last_at": last[0] if last else None,
                "layer_separation": "Observed → Deterministic → AI → Decision → Execution → Result → Learning (korunuyor)"}
    finally:
        conn.close()
