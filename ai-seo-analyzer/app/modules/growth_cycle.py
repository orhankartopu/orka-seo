"""Controlled Autonomous Growth Cycle.

Mevcut sistemleri kullanan KONTROLLU bir operasyon dongusu: veri kalite kapisi,
firsat uretimi, onceliklendirme, (onay gerektiren) aksiyon ONERISI, sonuc olcumu,
ders kaydi. ASLA sinirsiz otonom dongu; icerik OTOMATIK yayinlanmaz, yikici islem yok.

Varsayilan mod: manuel. Zamanlanmis mod yalnizca sinir/cooldown/dedup/disable ile.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone

from .. import db
from . import audit, opportunities as opp_mod, opportunity_outcomes, data_quality

MAX_RUNS_PER_DAY = 6
COOLDOWN_SEC = 1800  # 30 dk
MAX_OPPORTUNITIES_PER_RUN = 20


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_enabled() -> bool:
    """Kullanici kapatma anahtari (ortam degiskeni). Varsayilan acik ama zamanlanmis
    calismalar yine de sinirli."""
    return os.getenv("GROWTH_CYCLE_DISABLED", "0") not in ("1", "true", "True")


def _guard() -> tuple[bool, str]:
    if not is_enabled():
        return False, "Büyüme döngüsü kullanıcı tarafından kapatılmış (GROWTH_CYCLE_DISABLED)."
    conn = db.connect()
    try:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        n_today = conn.execute("SELECT COUNT(*) FROM cycle_runs WHERE substr(created_at,1,10)=?", (today,)).fetchone()[0]
        if n_today >= MAX_RUNS_PER_DAY:
            return False, f"Günlük çalışma limiti ({MAX_RUNS_PER_DAY}) doldu."
        last = conn.execute("SELECT created_at FROM cycle_runs ORDER BY created_at DESC LIMIT 1").fetchone()
        if last:
            delta = (datetime.now(timezone.utc) - datetime.fromisoformat(last[0])).total_seconds()
            if delta < COOLDOWN_SEC:
                return False, f"Cooldown: {int(COOLDOWN_SEC - delta)} sn sonra tekrar çalıştırılabilir."
    finally:
        conn.close()
    return True, ""


def run(mode: str = "manual") -> dict:
    """Bir kontrollu dongu calistirir. Aksiyonu OTOMATIK uygulamaz; onay gerektiren
    adimlari oneri olarak birakir."""
    ok, reason = _guard()
    cid = uuid.uuid4().hex[:12]
    if not ok:
        _record(cid, mode, [], "blocked", 0, reason)
        return {"id": cid, "status": "blocked", "reason": reason}

    steps = []

    # 1-2: veri + veri kalitesi kapisi
    dq = data_quality.report()
    bad = [c for c in dq.get("checks", []) if c.get("status") in ("error", "missing")]
    steps.append({"step": "data_quality_gate", "ok": not bad,
                  "detail": f"{len(bad)} kritik veri sorunu" if bad else "veri kalitesi yeterli"})
    if bad:
        _record(cid, mode, steps, "blocked", 0, "Veri kalite kapısı: kritik sorun var.")
        return {"id": cid, "status": "blocked", "reason": "Veri kalitesi yetersiz.", "steps": steps}

    # 3-6: analiz + firsat uretimi (dedup + skor zaten opportunities.scan icinde)
    scan = opp_mod.scan()
    steps.append({"step": "generate_opportunities", "created": scan.get("created", 0),
                  "deduped": scan.get("skipped_duplicate", 0)})

    # 7: onceliklendirme + aksiyon ONERISI (otomatik uygulanmaz)
    inbox = [o for o in opp_mod.list_opportunities() if o["status"] in ("inbox", "new")]
    inbox = inbox[:MAX_OPPORTUNITIES_PER_RUN]
    proposals = [{"id": o["id"], "title": o["title"], "score": round(o["score"]),
                  "requires_approval": True} for o in inbox[:5]]
    steps.append({"step": "prioritize_and_propose", "candidates": len(inbox),
                  "proposed": len(proposals), "note": "Aksiyon kullanıcı onayı bekler; otomatik uygulanmadı."})

    # 11: sonuc olcumu (mevcut firsat sonuclarini tazele)
    sync = opportunity_outcomes.sync()
    steps.append({"step": "measure_outcomes", "synced": sync["created"] + sync["updated"]})

    _record(cid, mode, steps, "completed", scan.get("created", 0), None)
    audit.log("execution", "growth_cycle_run", "cycle_run", cid, mode,
              f"{scan.get('created',0)} fırsat, {len(proposals)} öneri")
    return {"id": cid, "status": "completed", "mode": mode, "steps": steps,
            "proposals": proposals,
            "note": "Kontrollü döngü: aksiyonlar onay bekler, içerik otomatik yayınlanmaz."}


def _record(cid: str, mode: str, steps: list, status: str, created: int, blocked_reason: str | None) -> None:
    conn = db.connect()
    try:
        conn.execute("INSERT INTO cycle_runs(id,mode,steps,status,opportunities_created,blocked_reason,created_at,updated_at) "
                     "VALUES (?,?,?,?,?,?,?,?)",
                     (cid, mode, json.dumps(steps, ensure_ascii=False), status, created, blocked_reason, _now(), _now()))
        conn.commit()
    finally:
        conn.close()


def history(limit: int = 30) -> dict:
    conn = db.connect()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT id,mode,status,opportunities_created,blocked_reason,created_at FROM cycle_runs "
            "ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()
    return {"enabled": is_enabled(), "max_runs_per_day": MAX_RUNS_PER_DAY,
            "cooldown_sec": COOLDOWN_SEC, "runs": rows,
            "safety": "Manuel öncelikli; sınır+cooldown+dedup+veri kapısı+kapatma anahtarı. İçerik otomatik yayınlanmaz."}
