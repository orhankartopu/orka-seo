"""Growth Experiment Lab — mevcut experiments tablosu + performance_snapshots uzerine
acik yasam dongulu deney yonetimi. Deney, taslak uretildi diye 'uygulandi' sayilmaz;
uygulama tarihi kullanici tarafindan onaylanir. Olcum yetersizse sonuc BELIRSIZ.

Yasam dongusu: planned -> approved -> implemented -> measuring -> completed
(ya da inconclusive / reverted / cancelled).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from .. import db
from . import experiments as exp_mod
from . import audit

STATUSES = ["planned", "approved", "implemented", "measuring", "completed",
            "inconclusive", "reverted", "cancelled"]
CHANGE_TYPES = ["title", "meta_description", "content_expansion", "content_refresh",
                "heading", "internal_linking", "search_intent", "keyword_targeting",
                "technical_fix", "content_consolidation"]
_TERMINAL = {"completed", "inconclusive", "reverted", "cancelled"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def plan(name: str, url: str, hypothesis: str, change_type: str, change_description: str,
         keyword: str | None = None, opportunity_id: str | None = None,
         task_id: str | None = None) -> dict:
    if change_type not in CHANGE_TYPES:
        raise ValueError(f"Geçersiz değişiklik türü. Seçenekler: {CHANGE_TYPES}")
    eid = uuid.uuid4().hex[:12]
    baseline = exp_mod._baseline(url, _today())  # mevcut taban (snapshot ya da search_console)
    dq = _data_quality(url, baseline)
    ts = _now()
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO experiments(id,url,area,hypothesis,change_date,baseline,name,keyword,change_type,"
            "status,data_quality,decision,opportunity_id,task_id,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (eid, url, change_type, hypothesis, _today(),
             json.dumps({**baseline, "change_description": change_description}, ensure_ascii=False),
             name, keyword, change_type, "planned", dq, None, opportunity_id, task_id, ts, ts))
        conn.commit()
    finally:
        conn.close()
    audit.log("user_decision", "experiment_planned", "experiment", eid, "user", f"{name} · {change_type}")
    return get(eid)


def _data_quality(url: str, metrics: dict) -> str:
    """URL-seviye veri + orneklem buyuklugune gore veri kalitesi etiketi."""
    if metrics.get("source") == "snapshot" and metrics.get("impressions", 0) >= 100:
        return "high"
    if metrics.get("impressions", 0) > 0:
        return "medium"
    # search_console'da page verisi yoksa URL atfi zayif
    conn = db.connect()
    try:
        has_page = conn.execute("SELECT COUNT(*) FROM search_console WHERE page=? AND page!=''", (url,)).fetchone()[0]
    finally:
        conn.close()
    return "low" if has_page else "none"


def _set(eid: str, **fields) -> dict:
    if not fields:
        return get(eid)
    cols = ", ".join(f"{k}=?" for k in fields)
    conn = db.connect()
    try:
        conn.execute(f"UPDATE experiments SET {cols}, updated_at=? WHERE id=?",
                     (*fields.values(), _now(), eid))
        conn.commit()
    finally:
        conn.close()
    return get(eid)


def approve(eid: str) -> dict:
    _require(eid, "planned")
    audit.log("user_decision", "experiment_approved", "experiment", eid, "user", "")
    return _set(eid, status="approved")


def implement(eid: str, implemented_date: str | None = None) -> dict:
    """Uygulamayi kullanici onaylar — taslak uretimi tek basina yeterli degildir."""
    e = get(eid)
    if not e:
        raise ValueError("Deney bulunamadı.")
    if e["status"] not in ("approved", "planned"):
        raise ValueError(f"Bu durumda uygulanamaz: {e['status']}")
    d = implemented_date or _today()
    audit.log("execution", "experiment_implemented", "experiment", eid, "user", f"tarih {d}")
    return _set(eid, status="implemented", implemented_date=d, measure_start=d)


def start_measuring(eid: str) -> dict:
    _require(eid, "implemented")
    return _set(eid, status="measuring")


def measure(eid: str) -> dict:
    """Uygulama tarihinden sonraki metrikleri olcer; yetersizse BELIRSIZ. Nedensellik iddia etmez."""
    e = get(eid)
    if not e:
        raise ValueError("Deney bulunamadı.")
    if not e.get("implemented_date"):
        raise ValueError("Önce uygulama tarihi onaylanmalı.")
    base = e["baseline"] or {}
    after = exp_mod._snapshot_metrics(e["url"], e["implemented_date"], before=False)
    if not after["rows"]:
        after = {**exp_mod.page_metrics(e["url"]), "source": "search_console"}

    enough = base.get("impressions", 0) > 0 and after.get("impressions", 0) > 0
    d_clicks = after["clicks"] - base.get("clicks", 0)
    d_impr = after["impressions"] - base.get("impressions", 0)
    d_pos = (base.get("position", 0) or 0) - (after["position"] or 0)  # + = iyilesme
    d_ctr = round((after.get("ctr", 0) or 0) - (base.get("ctr", 0) or 0), 4)

    # cok sayida eszamanli degisiklik ayni URL'de -> atif zayiflar
    concurrent = _concurrent_changes(e["url"], e["implemented_date"], eid)
    notes = []
    if base.get("source") != "snapshot" or after.get("source") != "snapshot":
        notes.append("Tarih bazlı snapshot eksik; mevcut toplu veriyle kıyaslandı (atıf zayıf).")
    if concurrent:
        notes.append(f"Aynı URL'de {concurrent} eşzamanlı değişiklik var; atıf belirsizleşir.")
    notes.append("Bu bir korelasyondur; mevsimsellik ve örneklem hacmi dikkate alınmalı.")

    if not enough:
        verdict, confidence = "inconclusive", "none"
    elif after.get("impressions", 0) < 50:
        verdict, confidence = ("success" if (d_clicks > 0 or d_pos > 0.5) else "inconclusive"), "low"
    elif d_clicks > 0 or d_pos > 0.5:
        verdict, confidence = "success", ("medium" if concurrent == 0 else "low")
    elif d_clicks < 0 or d_pos < -0.5:
        verdict, confidence = "fail", ("medium" if concurrent == 0 else "low")
    else:
        verdict, confidence = "inconclusive", "low"

    result = {**after, "delta_clicks": d_clicks, "delta_impressions": d_impr,
              "delta_position": round(d_pos, 2), "delta_ctr": d_ctr, "notes": notes,
              "concurrent_changes": concurrent}
    status = "completed" if verdict in ("success", "fail") else "inconclusive"
    conn = db.connect()
    try:
        conn.execute("UPDATE experiments SET result=?, verdict=?, status=?, confidence=?, "
                     "measure_end=?, updated_at=? WHERE id=?",
                     (json.dumps(result, ensure_ascii=False), verdict, status, confidence,
                      _today(), _now(), eid))
        conn.commit()
    finally:
        conn.close()
    audit.log("result", "experiment_measured", "experiment", eid, "system",
              f"{verdict} · güven {confidence} · Δtık {d_clicks}")
    return get(eid)


def record_lessons(eid: str, lessons: str, decision: str | None = None) -> dict:
    audit.log("learning", "experiment_lessons", "experiment", eid, "user", lessons[:60])
    return _set(eid, lessons=lessons, **({"decision": decision} if decision else {}))


def revert(eid: str) -> dict:
    audit.log("user_decision", "experiment_reverted", "experiment", eid, "user", "")
    return _set(eid, status="reverted")


def cancel(eid: str) -> dict:
    audit.log("user_decision", "experiment_cancelled", "experiment", eid, "user", "")
    return _set(eid, status="cancelled")


def _require(eid: str, *allowed: str) -> dict:
    e = get(eid)
    if not e:
        raise ValueError("Deney bulunamadı.")
    if e["status"] not in allowed:
        raise ValueError(f"Bu işlem için durum {allowed} olmalı; şu an {e['status']}.")
    return e


def _concurrent_changes(url: str, impl_date: str, exclude_eid: str) -> int:
    conn = db.connect()
    try:
        return conn.execute(
            "SELECT COUNT(*) FROM experiments WHERE url=? AND id!=? AND implemented_date IS NOT NULL "
            "AND ABS(julianday(implemented_date)-julianday(?))<=14",
            (url, exclude_eid, impl_date)).fetchone()[0]
    finally:
        conn.close()


def get(eid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM experiments WHERE id=?", (eid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        for k in ("baseline", "result"):
            try:
                d[k] = json.loads(d[k]) if d.get(k) else {}
            except (json.JSONDecodeError, TypeError):
                d[k] = {}
        return d
    finally:
        conn.close()


def list_experiments(status: str | None = None) -> list[dict]:
    conn = db.connect()
    try:
        if status:
            rows = conn.execute("SELECT * FROM experiments WHERE status=? ORDER BY updated_at DESC", (status,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM experiments ORDER BY updated_at DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            for k in ("baseline", "result"):
                try:
                    d[k] = json.loads(d[k]) if d.get(k) else {}
                except (json.JSONDecodeError, TypeError):
                    d[k] = {}
            out.append(d)
        return out
    finally:
        conn.close()


def summary() -> dict:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT status, verdict FROM experiments").fetchall()
    finally:
        conn.close()
    by_status = {s: 0 for s in STATUSES}
    by_verdict = {"success": 0, "fail": 0, "inconclusive": 0}
    for r in rows:
        st = r["status"] or "planned"
        by_status[st] = by_status.get(st, 0) + 1
        if r["verdict"] in by_verdict:
            by_verdict[r["verdict"]] += 1
    active = sum(by_status.get(s, 0) for s in ("planned", "approved", "implemented", "measuring"))
    return {"total": len(rows), "active": active, "by_status": by_status, "by_verdict": by_verdict,
            "positive_signals": by_verdict["success"], "negative_signals": by_verdict["fail"],
            "inconclusive": by_verdict["inconclusive"]}
