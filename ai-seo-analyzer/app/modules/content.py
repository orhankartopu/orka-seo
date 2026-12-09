"""Content Intelligence: sayfa analizi, arama niyeti, sorgu-sayfa eslemesi, oneriler.

Phase 29 Stage 7.1 — Content Inventory: her sayfa icin turetilmis Content Profile
(envanter + intent + SC performansi). Topic/quality cikarimi Stage 7.2'de. Deterministik;
LLM kullanilmaz. Eksik alan acik isaretlenir (sahte veri uretilmez)."""

from __future__ import annotations

from datetime import datetime, timezone

from .. import db
from .. import repositories as repo
from . import text

TRANSACTIONAL = {"fiyat", "satin", "kurulum", "hizmet", "danismanlik", "siparis", "teklif", "al"}
INFORMATIONAL = {"nedir", "nasil", "neden", "rehber", "ornek", "ipucu", "blog"}


def _intent(page: dict) -> str:
    toks = text.tokens(page["title"]) | text.tokens(page["url"])
    if toks & TRANSACTIONAL:
        return "ticari"
    if toks & INFORMATIONAL:
        return "bilgilendirici"
    return "karma"


def _match_queries(page: dict, queries: list[dict]) -> list[dict]:
    """Sayfa basligi/URL'si ile ortusen Search Console sorgulari."""
    scored = []
    for q in queries:
        ov = max(text.overlap(page["title"], q["query"]), text.overlap(page["url"], q["query"]))
        if ov > 0.12:
            scored.append({"query": q["query"], "clicks": q["clicks"],
                           "impressions": q["impressions"], "position": q["position"],
                           "overlap": round(ov, 2)})
    scored.sort(key=lambda x: (-x["overlap"], -x["impressions"]))
    return scored[:8]


def _suggestions(page: dict, matched: list[dict]) -> list[str]:
    out = []
    if not page["meta_description"]:
        out.append("Meta description ekle (150-160 karakter).")
    if page["h1_count"] == 0:
        out.append("Sayfaya tek ve net bir H1 ekle.")
    elif page["h1_count"] > 1:
        out.append("Birden fazla H1 var; tek H1'e indir.")
    if page["word_count"] < 300:
        out.append(f"Icerik kisa ({page['word_count']} kelime); kapsami genislet.")
    if matched:
        best = matched[0]
        if best["position"] > 10:
            out.append(f"'{best['query']}' sorgusunda {best['position']}. siradasin; "
                       "bu sorguyu basliga/baslik altina daha guclu islemeyi dene.")
    if not matched:
        out.append("Bu sayfa hicbir Search Console sorgusuyla net eslesmedi; hedef kelimeyi netlestir.")
    return out


def analyze_all() -> dict:
    """Kendi site sayfalarini analiz eder; content_analysis tablosuna yazar."""
    self_pages = [p for p in repo.pages.list(site="self") if p["status"] and p["status"] < 400]
    queries = repo.search_console.top_queries(limit=200)
    analyzed = 0
    for p in self_pages:
        matched = _match_queries(p, queries)
        intent = _intent(p)
        # basit icerik puani (0-100)
        score = 0
        score += 25 if p["title"] else 0
        score += 20 if p["meta_description"] else 0
        score += 15 if p["h1_count"] == 1 else 0
        score += min(25, p["word_count"] // 40)
        score += min(15, len(matched) * 3)
        sugg = _suggestions(p, matched)
        repo.content.upsert(p["url"], intent, matched, float(score), " ".join(sugg))
        analyzed += 1
    return {"analyzed": analyzed, "missing_topics": missing_topics(queries, self_pages)}


# ----------------------------------------------------------------------------
# Phase 29 Stage 7.1 — Content Inventory & Content Profile (deterministik)
# ----------------------------------------------------------------------------

# Envanter alanlarinin tam listesi; eksikleri raporlamak icin.
INVENTORY_FIELDS = ["title", "meta_description", "h1", "headings", "content_excerpt",
                    "word_count", "canonical", "indexable", "internal_links",
                    "published_at", "last_modified"]


def _sc_for_page(url: str) -> dict:
    """Sayfa icin Search Console toplami (gercek veri; yoksa rows=0)."""
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS rows, COALESCE(SUM(clicks),0) AS clicks, "
            "COALESCE(SUM(impressions),0) AS impressions, COALESCE(AVG(position),0) AS position "
            "FROM search_console WHERE page=?", (url,)).fetchone()
        rows = row["rows"] or 0
        clicks = row["clicks"] or 0
        impr = row["impressions"] or 0
        ctr = round(clicks / impr, 4) if impr else 0.0
        return {"rows": rows, "clicks": clicks, "impressions": impr,
                "ctr": ctr, "position": round(row["position"] or 0, 1),
                "measured": rows > 0}
    finally:
        conn.close()


def _depth(word_count: int | None) -> str:
    wc = word_count or 0
    if wc == 0:
        return "unknown"
    if wc < 300:
        return "thin"
    if wc < 900:
        return "standard"
    return "deep"


def _content_format(page: dict) -> str:
    """Kaba, gozlemlenebilir bicim sinifi (deterministik; kesinlik iddia etmez)."""
    url = (page.get("url") or "").lower()
    if any(s in url for s in ("/blog", "/makale", "/yazi", "/haber", "/article")):
        return "article"
    if any(s in url for s in ("/kategori", "/category", "/etiket", "/tag")):
        return "listing"
    if (page.get("url") or "").rstrip("/").count("/") <= 2:
        return "landing"
    return "page"


def _freshness(last_modified: str | None, published_at: str | None) -> dict:
    """Tazelik: tarih varsa yas kovasi; yoksa 'unknown' (uydurma yok)."""
    raw = last_modified or published_at
    if not raw:
        return {"label": "unknown", "age_days": None, "source": None}
    try:
        s = raw.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - dt).days
    except (ValueError, TypeError):
        return {"label": "unparsed", "age_days": None, "source": raw[:40]}
    label = "fresh" if age < 180 else ("aging" if age < 540 else "stale")
    return {"label": label, "age_days": age,
            "source": "last_modified" if last_modified else "published_at"}


def _missing_fields(page: dict) -> list[str]:
    out = []
    for f in INVENTORY_FIELDS:
        v = page.get(f)
        if f == "headings":
            h = v or {}
            if not (h.get("h2") or h.get("h3")):
                out.append("headings")
        elif f == "indexable":
            if v is None:
                out.append(f)
        elif f in ("word_count", "internal_links"):
            if not v:
                out.append(f)
        elif not v:
            out.append(f)
    return out


def build_profile(url: str, *, queries: list[dict] | None = None, persist: bool = True) -> dict:
    """Tek sayfa icin Content Profile (Stage 7.1: envanter + intent + SC).
    Topic/quality/semantic_entities Stage 7.2'de doldurulur (simdilik None)."""
    page = repo.pages.get(url)
    if not page:
        return {"url": url, "found": False, "note": "Sayfa crawl edilmemis."}
    queries = queries if queries is not None else repo.search_console.top_queries(limit=200)
    matched = _match_queries(page, queries)
    sc = _sc_for_page(url)
    missing = _missing_fields(page)
    completeness = round(1 - len(missing) / len(INVENTORY_FIELDS), 2)
    # Guven: envanter tamligi + SC olcumu (deterministik, kaba).
    confidence = round(0.6 * completeness + (0.4 if sc["measured"] else 0.0), 2)
    profile = {
        "url": url,
        "primary_topic": None,          # Stage 7.2
        "secondary_topics": None,       # Stage 7.2
        "search_intent": _intent(page),
        "primary_keyword": matched[0]["query"] if matched else None,
        "secondary_keywords": [m["query"] for m in matched[1:6]] if len(matched) > 1 else [],
        "semantic_entities": None,      # Stage 7.2
        "content_format": _content_format(page),
        "content_depth": _depth(page.get("word_count")),
        "freshness": _freshness(page.get("last_modified"), page.get("published_at")),
        "quality": None,                # Stage 7.2
        "sc_performance": sc,
        "data_completeness": completeness,
        "confidence": confidence,
        "is_seeded": 0,
        "source": page.get("data_source") or "crawler",
    }
    if persist:
        # repo, JSON alanlarini (secondary_*/semantic_entities/quality/sc_performance/freshness) kendi serize eder.
        repo.content_profiles.upsert(url, profile)
    profile["missing_fields"] = missing
    return profile


def build_all_profiles(site: str = "self") -> dict:
    """Tum (self) sayfalar icin profil uretir. Idempotent (upsert)."""
    pages = repo.pages.list(site=site)
    queries = repo.search_console.top_queries(limit=200)
    built = 0
    for p in pages:
        build_profile(p["url"], queries=queries, persist=True)
        built += 1
    return {"profiles_built": built, "site": site,
            "note": "Stage 7.1 envanter profili; topic/quality Stage 7.2'de doldurulacak."}


def inventory(site: str = "self", limit: int = 50, offset: int = 0) -> dict:
    """Content Inventory: sayfa + profil + eksik-alan bayragi (sayfali)."""
    all_pages = repo.pages.list(site=site)
    total = len(all_pages)
    profiles = {p["url"]: p for p in repo.content_profiles.list()}
    window = all_pages[offset:offset + limit]
    items = []
    for p in window:
        prof = profiles.get(p["url"])
        items.append({
            "url": p["url"], "title": p.get("title") or "", "status": p.get("status"),
            "word_count": p.get("word_count"), "h1_count": p.get("h1_count"),
            "headings": p.get("headings") or {}, "canonical": p.get("canonical"),
            "indexable": p.get("indexable"), "internal_links": p.get("internal_links"),
            "published_at": p.get("published_at"), "last_modified": p.get("last_modified"),
            "has_excerpt": bool(p.get("content_excerpt")),
            "search_intent": (prof or {}).get("search_intent"),
            "content_format": (prof or {}).get("content_format"),
            "content_depth": (prof or {}).get("content_depth"),
            "freshness": (prof or {}).get("freshness"),
            "data_completeness": (prof or {}).get("data_completeness"),
            "profiled": prof is not None,
            "missing_fields": _missing_fields(p),
        })
    with_profile = sum(1 for it in items if it["profiled"])
    return {"site": site, "total": total, "limit": limit, "offset": offset,
            "returned": len(items), "with_profile": with_profile, "items": items,
            "note": "Envanter gercek crawl verisinden; eksik alanlar acik. Topic/quality Stage 7.2."}


def missing_topics(queries: list[dict] | None = None, self_pages: list[dict] | None = None,
                   limit: int = 15) -> list[dict]:
    """Yuksek gosterimli ama hicbir sayfayla iyi eslesmeyen sorgular (icerik firsati)."""
    queries = queries or repo.search_console.top_queries(limit=200, order="impressions")
    self_pages = self_pages if self_pages is not None else repo.pages.list(site="self")
    gaps = []
    for q in queries:
        best = max((max(text.overlap(p["title"], q["query"]), text.overlap(p["url"], q["query"]))
                    for p in self_pages), default=0.0)
        if best < 0.12 and q["impressions"] > 0:
            gaps.append({"query": q["query"], "impressions": q["impressions"],
                         "position": q["position"], "best_match": round(best, 2)})
    gaps.sort(key=lambda x: -x["impressions"])
    return gaps[:limit]
