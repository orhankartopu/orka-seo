"""SEO Outcome Attribution — Opportunity → Task → Experiment → URL → Implementation →
Search Console gozlemi → Sonuc zincirini olcer.

Katmanlar acikca ayrilir:
- observed:    Search Console / performance_snapshots'tan DOGRUDAN gelen
- calculated:  gozlemden deterministik hesap (delta'lar)
- interpretation: (opsiyonel) yerel AI yorumu — cagiran taraf ekler
- attribution: eylem ile gozlem arasindaki OLASI iliski; nedensellik otomatik iddia edilmez

Zayif/yetersiz durumlar acikca 'weak'/'inconclusive' isaretlenir.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .. import db
from . import experiments as exp_mod


def _has_url_data(url: str) -> dict:
    conn = db.connect()
    try:
        snap = conn.execute("SELECT COUNT(*) FROM performance_snapshots WHERE url=?", (url,)).fetchone()[0]
        page = conn.execute("SELECT COUNT(*) FROM search_console WHERE page=? AND page!=''", (url,)).fetchone()[0]
        return {"snapshots": snap, "sc_page_rows": page}
    finally:
        conn.close()


def for_url(url: str, change_date: str | None = None) -> dict:
    """Bir URL + (varsa) degisiklik tarihi icin olcum katmanlarini dondur."""
    avail = _has_url_data(url)
    before = exp_mod._snapshot_metrics(url, change_date or "9999", before=True) if change_date else {}
    after = exp_mod._snapshot_metrics(url, change_date or "0000", before=False) if change_date else {}
    current = exp_mod.page_metrics(url)

    observed = {
        "url": url,
        "current": {k: current.get(k) for k in ("clicks", "impressions", "ctr", "position", "rows")},
        "before": {k: before.get(k) for k in ("clicks", "impressions", "ctr", "position", "rows")} if before else None,
        "after": {k: after.get(k) for k in ("clicks", "impressions", "ctr", "position", "rows")} if after else None,
        "source": "performance_snapshots" if avail["snapshots"] else ("search_console" if avail["sc_page_rows"] else "none"),
    }

    calculated = None
    if change_date and before.get("rows") and after.get("rows"):
        calculated = {
            "delta_clicks": after["clicks"] - before["clicks"],
            "delta_impressions": after["impressions"] - before["impressions"],
            "delta_ctr": round((after.get("ctr", 0) or 0) - (before.get("ctr", 0) or 0), 4),
            "delta_position": round((before.get("position", 0) or 0) - (after.get("position", 0) or 0), 2),
            "new_queries": _query_delta(url, change_date),
        }

    # Atif gucu: URL-seviye veri + orneklem + eszamanli degisiklik
    concurrent = _concurrent(url, change_date) if change_date else 0
    strength, reasons = _attribution_strength(avail, before, after, concurrent, change_date)

    return {
        "url": url,
        "data_availability": avail,
        "observed": observed,
        "calculated": calculated,
        "attribution": {
            "strength": strength,           # strong | moderate | weak | inconclusive
            "causality": "not_established",  # nedensellik otomatik kurulmaz
            "concurrent_changes": concurrent,
            "reasons": reasons,
        },
        "measured_at": datetime.now(timezone.utc).isoformat(),
    }


def _attribution_strength(avail: dict, before: dict, after: dict, concurrent: int,
                          change_date: str | None) -> tuple[str, list[str]]:
    reasons = []
    if not change_date:
        return "inconclusive", ["Değişiklik tarihi yok; önce/sonra kıyaslanamaz."]
    if not avail["snapshots"] and not avail["sc_page_rows"]:
        reasons.append("URL-seviye veri yok (Search Console 'page' sütunu boş); atıf kurulamaz.")
        return "inconclusive", reasons
    if not (before.get("rows") and after.get("rows")):
        reasons.append("Değişiklik tarihine göre önce veya sonra dönem verisi eksik.")
        return "weak", reasons
    tot = (after.get("impressions", 0) or 0)
    if tot < 50:
        reasons.append(f"Örneklem küçük ({tot} gösterim); sinyal gürültülü olabilir.")
    if concurrent:
        reasons.append(f"Aynı URL'de {concurrent} eşzamanlı değişiklik; tek nedene atıf zayıf.")
    reasons.append("Mevsimsellik ve algoritma dalgalanması dışlanamaz.")
    if not avail["snapshots"]:
        reasons.append("Tarih bazlı snapshot yok; toplu veriyle yaklaşık kıyas.")
        return "weak", reasons
    if concurrent == 0 and tot >= 200:
        return "moderate", reasons
    return "weak", reasons


def _concurrent(url: str, change_date: str | None) -> int:
    if not change_date:
        return 0
    conn = db.connect()
    try:
        return conn.execute(
            "SELECT COUNT(*) FROM experiments WHERE url=? AND implemented_date IS NOT NULL "
            "AND ABS(julianday(implemented_date)-julianday(?))<=14", (url, change_date)).fetchone()[0]
    finally:
        conn.close()


def _query_delta(url: str, change_date: str) -> dict:
    """Degisiklik oncesi/sonrasi URL icin sorgu kazanimi/kaybi (snapshot varsa)."""
    conn = db.connect()
    try:
        before = {r[0] for r in conn.execute(
            "SELECT DISTINCT query FROM performance_snapshots WHERE url=? AND date_end<=? AND query IS NOT NULL",
            (url, change_date)).fetchall()}
        after = {r[0] for r in conn.execute(
            "SELECT DISTINCT query FROM performance_snapshots WHERE url=? AND date_start>=? AND query IS NOT NULL",
            (url, change_date)).fetchall()}
        return {"gained": len(after - before), "lost": len(before - after), "stable": len(before & after)}
    finally:
        conn.close()


def chain(opportunity_id: str) -> dict:
    """Firsat -> gorev -> deney -> URL -> sonuc zincirini (mevcut kayitlardan) kurar."""
    conn = db.connect()
    try:
        opp = conn.execute("SELECT * FROM opportunities WHERE id=?", (opportunity_id,)).fetchone()
        if not opp:
            return {"error": "Fırsat bulunamadı."}
        opp = dict(opp)
        exps = [dict(r) for r in conn.execute(
            "SELECT id,status,verdict,url,implemented_date FROM experiments WHERE opportunity_id=?",
            (opportunity_id,)).fetchall()]
    finally:
        conn.close()
    url = opp.get("url")
    attr = for_url(url, exps[0]["implemented_date"] if exps and exps[0].get("implemented_date") else None) if url else None
    return {"opportunity": {k: opp.get(k) for k in ("id", "type", "title", "url", "score", "status")},
            "experiments": exps, "attribution": attr}
