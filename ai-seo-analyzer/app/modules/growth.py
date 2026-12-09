"""Growth Intelligence 2.0: performance_snapshots + tarih bazli import + donem karsilastirma.

Tarih bazli veri yoksa trend/grafik URETILMEZ; hangi verinin eksik oldugu belirtilir.
Hesaplar deterministik koddan.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .. import db
from .. import importer as imp


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def import_snapshot(path: Path, date_start: str, date_end: str, source: str = "search_console") -> int:
    rows = imp._read(path)
    ts = _now()
    conn = db.connect()
    try:
        n = 0
        for r in rows:
            query = imp._pick(r, "query", "sorgu", "top queries", "en cok yapilan sorgular")
            page = imp._pick(r, "page", "sayfa", "landing page", "adres", "url")
            if query is None and page is None:
                continue
            conn.execute(
                "INSERT INTO performance_snapshots(date_start,date_end,url,query,clicks,impressions,ctr,position,source,imported_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (date_start, date_end, page, query,
                 imp._to_int(imp._pick(r, "clicks", "tiklamalar", "tiklama")),
                 imp._to_int(imp._pick(r, "impressions", "gosterimler", "gosterim")),
                 imp._ctr(imp._pick(r, "ctr", "to", "tiklama orani")),
                 imp._to_float(imp._pick(r, "position", "pozisyon", "ortalama konum", "konum")),
                 source, ts),
            )
            n += 1
        conn.commit()
        return n
    finally:
        conn.close()


def ranges() -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT date_start, date_end, COUNT(*) rows, SUM(clicks) clicks, SUM(impressions) impressions "
            "FROM performance_snapshots GROUP BY date_start, date_end ORDER BY date_start").fetchall()]
    finally:
        conn.close()


def _range_map(date_start: str) -> dict:
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT query, SUM(clicks) clicks, SUM(impressions) impressions, AVG(NULLIF(position,0)) position "
            "FROM performance_snapshots WHERE date_start=? GROUP BY query", (date_start,)).fetchall()
        return {r[0]: {"clicks": r[1], "impressions": r[2], "position": round(r[3] or 0, 2)} for r in rows}
    finally:
        conn.close()


def compare(before_start: str, after_start: str) -> dict:
    a, b = _range_map(before_start), _range_map(after_start)
    if not a or not b:
        return {"error": "Karşılaştırma için iki tarih aralığı da gerekli.",
                "available": [r["date_start"] for r in ranges()]}
    keys = set(a) | set(b)
    rows = []
    for q in keys:
        av, bv = a.get(q), b.get(q)
        rows.append({
            "query": q,
            "clicks_before": (av or {}).get("clicks", 0), "clicks_after": (bv or {}).get("clicks", 0),
            "delta_clicks": (bv or {}).get("clicks", 0) - (av or {}).get("clicks", 0),
            "pos_before": (av or {}).get("position"), "pos_after": (bv or {}).get("position"),
            "delta_position": round(((av or {}).get("position") or 0) - ((bv or {}).get("position") or 0), 2),
            "status": "new" if not av else "lost" if not bv else "changed",
        })
    growing_kw = sorted([r for r in rows if r["delta_clicks"] > 0], key=lambda x: -x["delta_clicks"])[:15]
    declining_kw = sorted([r for r in rows if r["delta_clicks"] < 0], key=lambda x: x["delta_clicks"])[:15]
    new_q = [r for r in rows if r["status"] == "new"][:15]
    lost_q = [r for r in rows if r["status"] == "lost"][:15]
    return {
        "before": before_start, "after": after_start,
        "totals": {
            "clicks_before": sum((a[q]["clicks"]) for q in a),
            "clicks_after": sum((b[q]["clicks"]) for q in b),
        },
        "growing_keywords": growing_kw, "declining_keywords": declining_kw,
        "new_keywords": new_q, "lost_keywords": lost_q,
    }


def trend() -> dict:
    r = ranges()
    if not r:
        return {"has_data": False,
                "message": "Zaman serisi için tarih bazlı Search Console export'u gerekli. "
                           "Growth > 'Snapshot içe aktar' ile tarih aralığı belirterek CSV ekleyin."}
    series = [{"date": x["date_start"], "clicks": x["clicks"], "impressions": x["impressions"]} for x in r]
    return {"has_data": True, "series": series, "ranges": r}
