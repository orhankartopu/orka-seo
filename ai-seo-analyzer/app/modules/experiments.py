"""Experiment Manager 2.0: performance_snapshots ile gercek once/sonra olcumu.

Veri yetersizse sonuc BELIRSIZ. Iki donem farki kesin nedensellik olarak sunulmaz;
mevsimsellik/tarih araligi/orneklem uyarisi eklenir.
"""

from __future__ import annotations

from .. import db
from .. import repositories as repo

CHANGE_TYPES = ["title", "meta_description", "content_update", "internal_linking",
                "heading", "technical_fix", "content_expansion"]


def _snapshot_metrics(url: str, change_date: str, before: bool) -> dict:
    """performance_snapshots'tan URL icin degisiklik tarihine gore once/sonra metrikleri."""
    conn = db.connect()
    try:
        if before:
            cond = "date_end <= ?"
        else:
            cond = "date_start >= ?"
        row = conn.execute(
            f"SELECT COALESCE(SUM(clicks),0) clicks, COALESCE(SUM(impressions),0) impressions, "
            f"ROUND(AVG(NULLIF(position,0)),2) position, "
            f"CASE WHEN SUM(impressions)>0 THEN ROUND(1.0*SUM(clicks)/SUM(impressions),4) ELSE 0 END ctr, "
            f"COUNT(*) rows FROM performance_snapshots WHERE url=? AND {cond}",
            (url, change_date or "9999"),
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


def page_metrics(url: str) -> dict:
    """Snapshot yoksa mevcut search_console page metrikleri (geriye donuk uyum)."""
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT COALESCE(SUM(clicks),0) clicks, COALESCE(SUM(impressions),0) impressions, "
            "ROUND(AVG(NULLIF(position,0)),2) position, "
            "CASE WHEN SUM(impressions)>0 THEN ROUND(1.0*SUM(clicks)/SUM(impressions),4) ELSE 0 END ctr, "
            "COUNT(*) rows FROM search_console WHERE page=?", (url,)
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


def _baseline(url: str, change_date: str) -> dict:
    snap = _snapshot_metrics(url, change_date, before=True)
    if snap["rows"]:
        return {**snap, "source": "snapshot"}
    pm = page_metrics(url)
    return {**pm, "source": "search_console"}


def create(url: str, area: str, hypothesis: str, change_date: str,
           name: str | None = None, keyword: str | None = None, change_type: str | None = None) -> dict:
    baseline = _baseline(url, change_date)
    return repo.experiments.create(url, area, hypothesis, change_date, baseline,
                                   name=name, keyword=keyword, change_type=change_type)


def evaluate(eid: str) -> dict:
    exp = repo.experiments.get(eid)
    if not exp:
        raise ValueError("Deney bulunamadi.")
    base = exp["baseline"] or {}
    after = _snapshot_metrics(exp["url"], exp["change_date"], before=False)
    if not after["rows"]:
        after = {**page_metrics(exp["url"]), "source": "search_console"}

    enough = base.get("impressions", 0) > 0 and after.get("impressions", 0) > 0
    d_clicks = after["clicks"] - base.get("clicks", 0)
    d_pos = (base.get("position", 0) or 0) - (after["position"] or 0)  # pozitif = iyilesme

    notes = []
    if base.get("source") != "snapshot" or after.get("source") != "snapshot":
        notes.append("Tarih bazlı snapshot eksik; mevcut toplu veriyle kıyaslandı.")
    notes.append("Bu bir korelasyondur; mevsimsellik ve örneklem hacmi dikkate alınmalı.")

    if not enough:
        verdict = "inconclusive"
    elif d_clicks > 0 or d_pos > 0.5:
        verdict = "success"
    elif d_clicks < 0 or d_pos < -0.5:
        verdict = "fail"
    else:
        verdict = "inconclusive"

    result = {**after, "delta_clicks": d_clicks, "delta_position": round(d_pos, 2), "notes": notes}
    repo.experiments.set_result(eid, result, verdict)
    return repo.experiments.get(eid)


def analytics() -> dict:
    exps = repo.experiments.list()
    buckets = {"active": [], "completed": [], "pending": []}
    for e in exps:
        if e["result"]:
            buckets["completed"].append(e)
        else:
            buckets["pending"].append(e)
    by_verdict = {"success": 0, "fail": 0, "inconclusive": 0, "pending": 0}
    for e in exps:
        by_verdict[e["verdict"]] = by_verdict.get(e["verdict"], 0) + 1
    return {"total": len(exps), "pending": len(buckets["pending"]),
            "completed": len(buckets["completed"]), "by_verdict": by_verdict,
            "experiments": exps}
