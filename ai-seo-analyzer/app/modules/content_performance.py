"""Content Performance Loop + Refresh Intelligence.

Icerikleri/URL'leri Search Console verisiyle eslestirir, performansi izler, guncelleme
firsatlari uretir. Belirsiz eslesme kesin gibi gosterilmez (match_confidence).
Mevcut icerik DEGISTIRILMEZ; guncelleme yeni taslak/versiyon olarak onerilir.
"""

from __future__ import annotations

from .. import db
from .. import repositories as repo


def _page_metrics(url: str) -> dict:
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT COALESCE(SUM(clicks),0) clicks, COALESCE(SUM(impressions),0) impressions, "
            "ROUND(AVG(NULLIF(position,0)),2) position, COUNT(*) rows, "
            "CASE WHEN SUM(impressions)>0 THEN ROUND(1.0*SUM(clicks)/SUM(impressions),4) ELSE 0 END ctr "
            "FROM search_console WHERE page=?", (url,)).fetchone()
        return dict(row)
    finally:
        conn.close()


def _top_queries(url: str, limit: int = 5) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT query, clicks, impressions, position FROM search_console WHERE page=? "
            "ORDER BY impressions DESC LIMIT ?", (url, limit)).fetchall()]
    finally:
        conn.close()


def performance(url: str) -> dict:
    m = _page_metrics(url)
    match_confidence = "high" if m["rows"] > 0 else "low"
    return {"url": url, "metrics": m, "queries": _top_queries(url),
            "match_confidence": match_confidence,
            "note": None if m["rows"] else "Sayfa bazlı Search Console verisi yok (sorgu export'unda page sütunu eksik)."}


def content_table() -> list[dict]:
    """Content Library dokumanlarini URL performansiyla birlestirir."""
    out = []
    for d in repo.content_docs.list():
        perf = _page_metrics(d["url"]) if d.get("url") else {"clicks": 0, "impressions": 0, "position": None, "rows": 0, "ctr": 0}
        out.append({**d, "performance": perf,
                    "match_confidence": "high" if perf.get("rows") else ("low" if d.get("url") else "none")})
    return out


def refresh_opportunities() -> list[dict]:
    """Guncellenmesi gereken icerik/sayfalari deterministik tespit eder."""
    opps = []
    content_by_url = {c["url"]: c for c in repo.content.list()}
    for p in repo.pages.list(site="self"):
        url = p["url"]
        m = _page_metrics(url)
        c = content_by_url.get(url, {})
        title = p["title"] or url
        reason = None
        impact = 3
        observed = {"impressions": m["impressions"], "position": m["position"], "ctr": m["ctr"],
                    "content_score": round(c.get("score", 0)) if c else None}
        conf = "high" if m["rows"] > 0 else "low"

        # Yuksek gosterim + dusuk CTR
        if m["impressions"] > 300 and m["ctr"] < 0.01:
            reason = "Yüksek gösterim, düşük CTR — başlık/meta iyileştirilmeli."
            impact = 4
        # 2. sayfa konumu (11-20): ilk sayfaya tasima potansiyeli
        elif m["position"] and 11 <= m["position"] <= 20 and m["impressions"] > 100:
            reason = f"{m['position']}. konum (2. sayfa) — içerik güçlendirilerek ilk sayfaya taşınabilir."
            impact = 4
        # Dusuk icerik skoru
        elif c and c.get("score", 100) < 45:
            reason = f"İçerik skoru düşük ({round(c['score'])}) — kapsam ve yapı geliştirilmeli."
            impact = 3
        # Az icerik
        elif p["word_count"] < 300 and p["status"] and p["status"] < 400:
            reason = f"İçerik kısa ({p['word_count']} kelime) — genişletilmeli."
            impact = 3

        if reason:
            opps.append({"url": url, "title": title, "keyword": (c.get("intent") if c else None),
                         "impact": impact, "reason": reason, "observed": observed, "confidence": conf,
                         "impressions": m["impressions"], "position": m["position"] or 0})
    opps.sort(key=lambda x: -x["impressions"])
    return opps[:20]


def _trend(url: str) -> dict | None:
    """performance_snapshots'tan URL icin iki donem trendi (varsa)."""
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT date_start,date_end,SUM(clicks) c,SUM(impressions) i,AVG(NULLIF(position,0)) p "
            "FROM performance_snapshots WHERE url=? GROUP BY date_start,date_end ORDER BY date_start", (url,)).fetchall()
        if len(rows) < 2:
            return None
        a, b = dict(rows[0]), dict(rows[-1])
        return {"d_clicks": (b["c"] or 0) - (a["c"] or 0),
                "d_impressions": (b["i"] or 0) - (a["i"] or 0),
                "d_position": round((a["p"] or 0) - (b["p"] or 0), 2),
                "periods": len(rows)}
    finally:
        conn.close()


def _competing_urls(url: str) -> list[str]:
    """Ayni sorgu icin baska URL'ler siralaniyor mu (yamyamlasma sinyali)."""
    conn = db.connect()
    try:
        qs = [r[0] for r in conn.execute(
            "SELECT DISTINCT query FROM search_console WHERE page=? AND page!=''", (url,)).fetchall()]
        if not qs:
            return []
        marks = ",".join("?" * len(qs))
        others = conn.execute(
            f"SELECT DISTINCT page FROM search_console WHERE query IN ({marks}) AND page!=? AND page!='' ",
            (*qs, url)).fetchall()
        return [r[0] for r in others][:5]
    finally:
        conn.close()


def intelligence() -> dict:
    """Content Performance Intelligence — sayfalari eyleme donuk siniflara ayirir.
    Her oneride kanit, kaynak, guven, gerekce, beklenen etki, efor. Otomatik yazim/yayin YOK."""
    items = []
    content_by_url = {c["url"]: c for c in repo.content.list()}
    for p in repo.pages.list(site="self"):
        url = p["url"]
        m = _page_metrics(url)
        c = content_by_url.get(url, {})
        trend = _trend(url)
        conf = "high" if m["rows"] > 0 else ("low" if (p.get("word_count") or 0) else "none")
        classification, reason, action, impact, effort = "leave_unchanged", \
            "Belirgin sorun yok; mevcut durumu koru.", "İzlemeye devam et.", 2, 1

        if trend and trend["d_clicks"] < 0 and trend["d_impressions"] <= 0:
            classification, reason, action, impact, effort = "losing_traffic", \
                f"Trafik düşüyor (Δtık {trend['d_clicks']}, Δgös {trend['d_impressions']}).", \
                "İçerik tazeleme brief'i oluştur.", 4, 3
        elif trend and trend["d_position"] < -1:
            classification, reason, action, impact, effort = "declining_rankings", \
                f"Sıralama geriliyor (Δkonum {trend['d_position']}).", \
                "Hedef sorgu kapsamını güçlendir.", 4, 3
        elif m["impressions"] > 300 and m["ctr"] < 0.01:
            classification, reason, action, impact, effort = "impressions_no_clicks", \
                f"Yüksek gösterim ({m['impressions']}), düşük CTR ({round(m['ctr']*100,2)}%).", \
                "Başlık/meta'yı tıklama odaklı yenile.", 4, 2
        elif m["position"] and 11 <= m["position"] <= 20 and m["impressions"] > 100:
            classification, reason, action, impact, effort = "should_expand", \
                f"{m['position']}. konum (2. sayfa) — ilk sayfaya taşıma potansiyeli.", \
                "İçerik derinliğini artır (H2/H3 ekle).", 4, 3
        elif len(_competing_urls(url)) >= 1:
            classification, reason, action, impact, effort = "competing_url", \
                f"Aynı sorgular için başka URL(ler) de sıralanıyor ({len(_competing_urls(url))}).", \
                "Yamyamlaşmayı incele; birleştirme/ayrıştırma değerlendir.", 3, 3
        elif (p.get("word_count") or 0) < 300 and (p.get("status") or 0) < 400:
            classification, reason, action, impact, effort = "should_consolidate", \
                f"Çok kısa içerik ({p.get('word_count')} kelime).", \
                "Genişlet veya ilgili sayfayla birleştir.", 3, 3
        elif c and c.get("score", 100) < 45:
            classification, reason, action, impact, effort = "should_expand", \
                f"İçerik skoru düşük ({round(c['score'])}).", "Kapsam ve yapıyı geliştir.", 3, 3

        items.append({
            "url": url, "title": p["title"] or url, "classification": classification,
            "evidence": {"impressions": m["impressions"], "clicks": m["clicks"],
                         "position": m["position"], "ctr": m["ctr"], "trend": trend},
            "data_source": "performance_snapshots+search_console" if trend else "search_console",
            "date_range": f"{trend['periods']} dönem" if trend else "toplu",
            "confidence": conf, "reason": reason, "expected_impact": impact, "effort": effort,
            "recommended_action": action,
        })
    # eyleme donuk olanlar once
    order = {"losing_traffic": 0, "declining_rankings": 1, "impressions_no_clicks": 2,
             "should_expand": 3, "competing_url": 4, "should_consolidate": 5, "leave_unchanged": 9}
    items.sort(key=lambda x: (order.get(x["classification"], 8), -x["evidence"]["impressions"]))
    buckets = {}
    for it in items:
        buckets[it["classification"]] = buckets.get(it["classification"], 0) + 1
    return {"items": items, "counts": buckets,
            "note": "Sınıflar deterministik; otomatik içerik değişikliği/yayını yapılmaz. Brief yalnızca kanıt gerektiğinde."}


def refresh_brief(url: str) -> dict:
    """Bir URL icin guncelleme brief'i (gercek veriye dayali, deterministik kisim)."""
    p = repo.pages.get(url)
    if not p:
        raise ValueError("Sayfa bulunamadı (önce tara).")
    m = _page_metrics(url)
    queries = _top_queries(url, limit=8)
    c = next((x for x in repo.content.list() if x["url"] == url), None)
    recommendations = []
    if m["impressions"] > 300 and m["ctr"] < 0.01:
        recommendations.append("Meta title/description'ı tıklama odaklı yenile.")
    if m["position"] and 11 <= m["position"] <= 20:
        recommendations.append("Hedef sorgu için içerik derinliğini artır (H2/H3 bölümleri ekle).")
    if p["word_count"] < 400:
        recommendations.append("İçeriği genişlet (300+ kelime hedefle).")
    if p["h1_count"] != 1:
        recommendations.append("Tek, net bir H1 kullan.")
    if not recommendations:
        recommendations.append("Belirgin bir performans sorunu yok; mevcut sorguları koruyacak küçük güncellemeler yeterli.")
    return {
        "url": url, "title": p["title"],
        "observed": {"impressions": m["impressions"], "clicks": m["clicks"], "position": m["position"], "ctr": m["ctr"]},
        "match_confidence": "high" if m["rows"] else "low",
        "target_queries": [q["query"] for q in queries],
        "keep_sections": "Mevcut içeriği silme; yeni versiyon olarak güncelle.",
        "recommendations": recommendations,
        "note": None if m["rows"] else "Sayfa bazlı SC verisi yok; öneriler sayfa yapısına dayanıyor.",
    }
