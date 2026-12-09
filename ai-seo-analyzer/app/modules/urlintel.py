"""URL Intelligence Center: her URL icin tum sinyalleri birlestiren kapsamli profil.

Mevcut verilerden (pages, search_console, content_analysis, crawl_links) uretir;
yeni ham veri uydurmaz. Olmayan sinyaller bos/None doner.
"""

from __future__ import annotations

from .. import db
from .. import repositories as repo
from . import technical as technical_mod


def _sc_for(url: str) -> dict:
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT COALESCE(SUM(clicks),0) clicks, COALESCE(SUM(impressions),0) impressions, "
            "ROUND(AVG(NULLIF(position,0)),2) position, "
            "CASE WHEN SUM(impressions)>0 THEN ROUND(1.0*SUM(clicks)/SUM(impressions),4) ELSE 0 END ctr "
            "FROM search_console WHERE page=?", (url,)
        ).fetchone()
        queries = conn.execute(
            "SELECT query, clicks, impressions, position FROM search_console WHERE page=? "
            "ORDER BY clicks DESC LIMIT 20", (url,)
        ).fetchall()
        return {"metrics": dict(row), "queries": [dict(q) for q in queries]}
    finally:
        conn.close()


def _links_for(url: str) -> dict:
    conn = db.connect()
    try:
        inb = conn.execute("SELECT COUNT(*) FROM crawl_links WHERE to_url=? AND is_internal=1", (url,)).fetchone()[0]
        outb = conn.execute("SELECT COUNT(*) FROM crawl_links WHERE from_url=? AND is_internal=1", (url,)).fetchone()[0]
        ext = conn.execute("SELECT COUNT(*) FROM crawl_links WHERE from_url=? AND is_internal=0", (url,)).fetchone()[0]
        return {"inbound_internal": inb, "outbound_internal": outb, "outbound_external": ext}
    finally:
        conn.close()


def list_urls() -> list[dict]:
    pages = repo.pages.list(site="self")
    content = {c["url"]: c for c in repo.content.list()}
    out = []
    for p in pages:
        c = content.get(p["url"], {})
        sc = _sc_for(p["url"])["metrics"]
        out.append({
            "url": p["url"], "status": p["status"], "title": p["title"],
            "word_count": p["word_count"], "issues": len(p["issues"]),
            "intent": c.get("intent"), "content_score": round(c.get("score", 0)) if c else None,
            "clicks": sc["clicks"], "impressions": sc["impressions"], "position": sc["position"],
            "matched_queries": len(c.get("matched_queries", [])) if c else 0,
        })
    out.sort(key=lambda r: (-(r["content_score"] or 0), -r["clicks"]))
    return out


def profile(url: str) -> dict | None:
    page = repo.pages.get(url)
    if not page:
        return None
    content = next((c for c in repo.content.list() if c["url"] == url), None)
    sc = _sc_for(url)
    issues = [technical_mod.classify(i) | {"issue": i} for i in page["issues"]]
    return {
        "url": url,
        "technical": {
            "status": page["status"], "redirect_to": page["redirect_to"],
            "title": page["title"], "title_len": len(page["title"] or ""),
            "meta_description": page["meta_description"], "meta_len": len(page["meta_description"] or ""),
            "h1": page["h1"], "h1_count": page["h1_count"], "canonical": page["canonical"],
            "word_count": page["word_count"], "images_total": page["images_total"],
            "images_missing_alt": page["images_missing_alt"], "crawled_at": page["crawled_at"],
        },
        "links": _links_for(url),
        "search_console": sc,
        "content": content,
        "issues": issues,
        "ai_suggestions": (content or {}).get("suggestions", ""),
    }
