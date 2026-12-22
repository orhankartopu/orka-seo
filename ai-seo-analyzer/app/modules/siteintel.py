"""Site Intelligence Engine: sitemap/robots kesfi, orphan/redirect analizi, crawl history.

Yalnizca herkese acik kaynaklar (robots.txt, sitemap.xml). Kibar: zaman asimi, sinirli URL.
Sayisal hesaplar deterministik koddan; LLM kullanilmaz.
"""

from __future__ import annotations

import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import httpx

from .. import db
from .. import repositories as repo
from ..net_guard import asafe_get, safe_async_client, SSRFBlocked

UA = "OrhanSEOAnalyzer/0.2 (+local)"
TIMEOUT = 15.0
MAX_SITEMAP_URLS = 500
MAX_SITEMAP_FETCHES = 50
MAX_SITEMAP_BYTES = 10 * 1024 * 1024


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower().replace("www.", "")
    except ValueError:
        return ""  # bozuk URL hiçbir alan adıyla eşleşmez


def _base(domain: str) -> str:
    if domain.startswith(("http://", "https://")):
        return domain.rstrip("/")
    return "https://" + domain.rstrip("/")


async def _get(client: httpx.AsyncClient, url: str) -> httpx.Response | None:
    try:
        # SSRF denetimli ve boyut sınırlı; yönlendirme izlenmez
        return await asafe_get(client, url, max_bytes=MAX_SITEMAP_BYTES)
    except (httpx.HTTPError, SSRFBlocked):
        return None


def _parse_robots(text: str) -> dict:
    sitemaps, disallow = [], []
    for line in text.splitlines():
        line = line.strip()
        if line.lower().startswith("sitemap:"):
            sitemaps.append(line.split(":", 1)[1].strip())
        elif line.lower().startswith("disallow:"):
            v = line.split(":", 1)[1].strip()
            if v:
                disallow.append(v)
    return {"sitemaps": sitemaps, "disallow": disallow[:50]}


def _parse_sitemap(xml_text: str) -> dict:
    """urlset -> {urls}, sitemapindex -> {children}."""
    if "<!DOCTYPE" in xml_text or "<!ENTITY" in xml_text:
        return {"urls": [], "children": []}  # sitemap DTD içermez (entity bombası engeli)
    try:
        root = ET.fromstring(xml_text.encode("utf-8"))  # nosec B314 - DTD yukarida reddedildi
    except (ET.ParseError, ValueError):
        return {"urls": [], "children": []}
    tag = root.tag.split("}")[-1]
    locs = [e.text.strip() for e in root.iter() if e.tag.split("}")[-1] == "loc" and e.text]
    if tag == "sitemapindex":
        return {"urls": [], "children": locs}
    return {"urls": locs, "children": []}


async def discover(domain: str) -> dict:
    base = _base(domain)
    dom = _domain(base)
    run_id = uuid.uuid4().hex[:12]
    ts = _now()
    robots = {"sitemaps": [], "disallow": []}
    sitemap_locs: list[str] = []
    async with safe_async_client(timeout=TIMEOUT, headers={"User-Agent": UA}) as client:
        r = await _get(client, base + "/robots.txt")
        if r is not None and r.status_code < 400 and r.text:
            robots = _parse_robots(r.text)
        candidates = list(robots["sitemaps"]) or [base + "/sitemap.xml", base + "/sitemap_index.xml"]
        seen_sm: set[str] = set()
        to_fetch = list(candidates)
        while to_fetch and len(sitemap_locs) < MAX_SITEMAP_URLS and len(seen_sm) < MAX_SITEMAP_FETCHES:
            sm = to_fetch.pop(0)
            if sm in seen_sm:
                continue
            seen_sm.add(sm)
            sr = await _get(client, sm)
            if sr is None or sr.status_code >= 400:
                continue
            parsed = _parse_sitemap(sr.text)
            to_fetch.extend(parsed["children"][:20])
            for loc in parsed["urls"]:
                if _domain(loc) == dom:
                    sitemap_locs.append(loc)
                if len(sitemap_locs) >= MAX_SITEMAP_URLS:
                    break

    sitemap_locs = list(dict.fromkeys(sitemap_locs))
    conn = db.connect()
    try:
        conn.execute("INSERT INTO crawl_runs(id,domain,source,sitemap_urls,started_at,note) VALUES (?,?,?,?,?,?)",
                     (run_id, dom, "sitemap", len(sitemap_locs), ts,
                      f"{len(robots['sitemaps'])} sitemap bildirimi"))
        conn.execute("DELETE FROM sitemap_entries WHERE domain=?", (dom,))
        for loc in sitemap_locs:
            conn.execute("INSERT INTO sitemap_entries(domain,loc,crawl_run_id,discovered_at) VALUES (?,?,?,?)",
                         (dom, loc, run_id, ts))
        conn.commit()
    finally:
        conn.close()
    return {"domain": dom, "robots_found": bool(robots["sitemaps"] or robots["disallow"]),
            "declared_sitemaps": robots["sitemaps"], "disallow_rules": len(robots["disallow"]),
            "sitemap_urls": len(sitemap_locs)}


def _sitemap_locs(domain: str) -> set[str]:
    conn = db.connect()
    try:
        return {r[0] for r in conn.execute(
            "SELECT loc FROM sitemap_entries WHERE domain=?", (domain,)).fetchall()}
    finally:
        conn.close()


def _norm(u: str) -> str:
    p = urlparse(u)
    return f"{p.scheme}://{p.netloc}{p.path or '/'}".rstrip("/") or u


def site_overview(domain: str | None = None) -> dict:
    pages = repo.pages.list(site="self")
    if not pages:
        return {"crawled": 0, "sitemap": 0, "note": "Önce tarama yapın."}
    dom = domain or pages[0]["domain"]
    sitemap = {_norm(u) for u in _sitemap_locs(dom)}
    crawled = {_norm(p["url"]) for p in pages}

    # orphan: ic gelen baglantisi olmayan sayfa (homepage haric)
    conn = db.connect()
    try:
        inbound = {r[0] for r in conn.execute(
            "SELECT DISTINCT to_url FROM crawl_links WHERE is_internal=1").fetchall()}
    finally:
        conn.close()
    inbound_n = {_norm(u) for u in inbound}
    roots = {f"https://{dom}", f"https://www.{dom}"}
    orphans = [p["url"] for p in pages
               if _norm(p["url"]) not in inbound_n and _norm(p["url"]) not in {_norm(r) for r in roots}]

    redirects = [{"url": p["url"], "to": p["redirect_to"]} for p in pages if p["redirect_to"]]
    # canonical uyumsuzlugu
    canon_mismatch = [{"url": p["url"], "canonical": p["canonical"]}
                      for p in pages if p["canonical"] and _norm(p["canonical"]) != _norm(p["url"])]

    return {
        "domain": dom,
        "crawled": len(crawled),
        "sitemap": len(sitemap),
        "in_sitemap_not_crawled": sorted(sitemap - crawled)[:50],
        "crawled_not_in_sitemap": sorted(crawled - sitemap)[:50],
        "orphans": orphans[:50],
        "redirects": redirects[:50],
        "canonical_mismatch": canon_mismatch[:50],
        "max_depth": max((p.get("depth") or 0 for p in pages), default=0),
        "has_sitemap": len(sitemap) > 0,
    }


def crawl_history(limit: int = 30) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM crawl_runs ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()


def architecture() -> dict:
    """Sayfalarin derinlik ve ic baglanti iliskisi (basit site mimarisi)."""
    pages = repo.pages.list(site="self")
    by_depth: dict[int, list[dict]] = {}
    for p in pages:
        d = p.get("depth") or 0
        by_depth.setdefault(d, []).append({"url": p["url"], "internal_links": p["internal_links"]})
    conn = db.connect()
    try:
        edges = [{"from": r[0], "to": r[1]} for r in conn.execute(
            "SELECT from_url,to_url FROM crawl_links WHERE is_internal=1 LIMIT 300").fetchall()]
    finally:
        conn.close()
    return {"levels": [{"depth": d, "pages": by_depth[d]} for d in sorted(by_depth)],
            "edges": edges, "page_count": len(pages)}
