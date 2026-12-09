"""ORACLE ONE — Notification Policy. Mevcut notifications.py outbox'ını KULLANIR (yeni servis yok).

Kullanıcıyı rahatsız etmez: öncelik kapısı (CRITICAL/HIGH/NORMAL/LOW), sessiz saatler, günlük üst sınır,
varsayılan GECE BİLDİRİM YOK. CRITICAL/HIGH → bildirim; NORMAL → günlük özet; LOW → yalnız sistemde saklanır.
Ayarlar kullanıcı tarafından değiştirilebilir. iOS push için harici/ücretli servis EKLENMEZ; yerel bildirim
mevcut cihaz bağlantısı üzerinden (Flutter) desteklenir.
"""
from __future__ import annotations

import datetime as _dt

from .. import db
from . import notifications, audit

_RANK = {"CRITICAL": 3, "HIGH": 2, "NORMAL": 1, "LOW": 0}
_PRIO_TO_NOTIFY = {"CRITICAL": "critical", "HIGH": "high", "NORMAL": "normal", "LOW": "low"}


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def get_settings() -> dict:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM notification_settings WHERE id='default'").fetchone()
        if not r:
            conn.execute("INSERT INTO notification_settings(id,updated_at) VALUES ('default',?)", (_now(),))
            conn.commit()
            r = conn.execute("SELECT * FROM notification_settings WHERE id='default'").fetchone()
        return dict(r)
    finally:
        conn.close()


def update_settings(**fields) -> dict:
    allowed = {"min_priority", "quiet_hours_start", "quiet_hours_end", "daily_cap", "night_notifications"}
    sets, params = [], []
    for k, v in fields.items():
        if k in allowed and v is not None:
            sets.append(f"{k}=?")
            params.append(v)
    if not sets:
        return get_settings()
    get_settings()  # satırın var olduğundan emin ol
    params.append(_now())
    conn = db.connect()
    try:
        conn.execute(f"UPDATE notification_settings SET {','.join(sets)}, updated_at=? WHERE id='default'", params)
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "notification_settings", "settings", "default", "user", str(fields))
    return get_settings()


def _in_quiet_hours(now: _dt.datetime, s: dict) -> bool:
    start, end = int(s.get("quiet_hours_start", 22)), int(s.get("quiet_hours_end", 8))
    h = now.hour
    if start == end:
        return False
    if start < end:
        return start <= h < end
    return h >= start or h < end  # gece yarısını kapsar


def _sent_today(conn) -> int:
    day = _dt.datetime.now(_dt.timezone.utc).date().isoformat()
    return conn.execute("SELECT COUNT(*) FROM notifications WHERE category='proactive' AND created_at LIKE ?",
                        (day + "%",)).fetchone()[0]


def decide_delivery(priority: str, *, settings_override: dict | None = None,
                    now: _dt.datetime | None = None) -> dict:
    """Bir önceliğin nasıl iletileceğine karar verir (notify etmeden). Saf/test edilebilir."""
    s = settings_override or get_settings()
    now = now or _dt.datetime.now(_dt.timezone.utc)
    min_rank = _RANK.get((s.get("min_priority") or "HIGH").upper(), 2)
    rank = _RANK.get((priority or "LOW").upper(), 0)
    if rank < min_rank:
        return {"action": "store", "reason": "min_priority altında (yalnız sistemde saklanır)"}
    # NORMAL özet, CRITICAL/HIGH bildirim adayı
    if rank == _RANK["NORMAL"]:
        return {"action": "digest", "reason": "NORMAL → günlük özet"}
    # gece kuralı
    if not s.get("night_notifications") and _in_quiet_hours(now, s):
        return {"action": "digest", "reason": "sessiz saatler (gece bildirim yok)"}
    return {"action": "notify", "reason": "öncelikli bildirim"}


def deliver_pending(limit: int = 50) -> dict:
    """Bildirilmemiş açık gündemleri politikaya göre iletir. Aynı gündem tekrar bildirilmez (notified_at)."""
    s = get_settings()
    now = _dt.datetime.now(_dt.timezone.utc)
    sent = digest = stored = capped = 0
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id,title,finding,priority,importance FROM proactive_insights "
            "WHERE status='open' AND (notify_state IS NULL) ORDER BY importance DESC LIMIT ?",
            (limit,)).fetchall()
        cap = int(s.get("daily_cap", 10))
        for r in rows:
            prio = (r["priority"] or "LOW").upper()
            d = decide_delivery(prio, settings_override=s, now=now)
            action = d["action"]
            if action == "notify" and _sent_today(conn) >= cap:
                action, capped = "digest", capped + 1  # günlük sınır → özete
            if action == "notify":
                notifications.notify(_PRIO_TO_NOTIFY.get(prio, "normal"), r["title"], r["finding"] or "",
                                     priority=_PRIO_TO_NOTIFY.get(prio, "normal"), category="proactive",
                                     ref_type="proactive_insight", ref_id=r["id"])
                conn.execute("UPDATE proactive_insights SET notify_state='sent', notified_at=? WHERE id=?",
                             (_now(), r["id"]))
                sent += 1
            elif action == "digest":
                conn.execute("UPDATE proactive_insights SET notify_state='digest', notified_at=? WHERE id=?",
                             (_now(), r["id"]))
                digest += 1
            else:
                conn.execute("UPDATE proactive_insights SET notify_state='quiet', notified_at=? WHERE id=?",
                             (_now(), r["id"]))
                stored += 1
        conn.commit()
    finally:
        conn.close()
    return {"sent": sent, "digest": digest, "stored_only": stored, "capped_to_digest": capped,
            "settings": {"min_priority": s.get("min_priority"), "daily_cap": s.get("daily_cap"),
                         "night_notifications": bool(s.get("night_notifications"))}}


def daily_digest() -> dict:
    """Günlük özet: bildirilmeyen NORMAL/digest gündemleri tek özet olarak derler."""
    conn = db.connect()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT id,title,priority,importance FROM proactive_insights "
            "WHERE status='open' AND notify_state IN ('digest','quiet') ORDER BY importance DESC LIMIT 20").fetchall()]
    finally:
        conn.close()
    return {"count": len(rows), "items": rows}
