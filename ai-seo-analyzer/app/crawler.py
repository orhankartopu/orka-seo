"""Yerel site crawler (Technical SEO cekirdegi).

- httpx ile sayfa ceker, stdlib html.parser ile ayristirir (yeni bagimlilik yok).
- Title, meta description, canonical, H1'ler, ic/dis baglantilar, gorsel alt metinleri,
  kelime sayisi, HTTP status, redirect toplar; sorunlari (issues) hesaplar.
- Yalnizca herkese acik sayfalar; kibar: sayfa siniri, zaman asimi, kucuk gecikme, net User-Agent.

Gercek SEO verisi yerel SQLite'ta tutulur; disari/Claude Code'a gonderilmez.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlparse, urlunparse

import httpx

from . import db
from .net_guard import assert_url_safe, asafe_get, safe_async_client, SSRFBlocked

USER_AGENT = "OrhanSEOAnalyzer/0.1 (+local; research)"
DEFAULT_MAX_PAGES = 25
FETCH_TIMEOUT = 15.0
POLITE_DELAY = 0.3
MAX_PAGES_LIMIT = 100
MAX_LINKS_PER_PAGE = 2000
MAX_CRAWL_SECONDS = 900
MAX_CONCURRENT_CRAWLS = 2
_active_crawls = 0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class _Extractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.meta_description = ""
        self.canonical = ""
        self.h1s: list[str] = []
        self.h2s: list[str] = []
        self.h3s: list[str] = []
        self.links: list[str] = []
        self.images: list[tuple[str, str | None]] = []
        self._in_title = False
        self._in_h1 = False
        self._h1_buf: list[str] = []
        self._hx: str | None = None       # aktif h2/h3 etiketi
        self._hx_buf: list[str] = []
        self._skip = 0  # script/style/noscript icinde
        self.text_parts: list[str] = []
        # Phase 29 Stage 7.1 — tazelik/indexability sinyalleri (meta/time; HTTP header ayrica _fetch'te).
        self.robots_noindex = False
        self.published_at = ""
        self.modified_at = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "h1":
            self._in_h1 = True
            self._h1_buf = []
        elif tag in ("h2", "h3"):
            self._hx = tag
            self._hx_buf = []
        elif tag == "meta":
            name = (a.get("name") or "").lower()
            prop = (a.get("property") or "").lower()
            content = (a.get("content") or "").strip()
            if name == "description":
                self.meta_description = content
            elif name == "robots" and "noindex" in content.lower():
                self.robots_noindex = True
            elif prop in ("article:published_time", "og:article:published_time"):
                self.published_at = self.published_at or content
            elif prop in ("article:modified_time", "og:updated_time"):
                self.modified_at = self.modified_at or content
        elif tag == "time":
            dt = (a.get("datetime") or "").strip()
            if dt:
                self.modified_at = self.modified_at or dt
        elif tag == "link" and (a.get("rel") or "").lower() == "canonical":
            self.canonical = (a.get("href") or "").strip()
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"].strip())
        elif tag == "img":
            self.images.append((a.get("src", ""), a.get("alt")))

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag == "h1":
            self._in_h1 = False
            txt = " ".join(self._h1_buf).strip()
            if txt:
                self.h1s.append(txt)
        elif tag in ("h2", "h3") and self._hx == tag:
            txt = " ".join(self._hx_buf).strip()
            self._hx = None
            if txt:
                (self.h2s if tag == "h2" else self.h3s).append(txt)

    def handle_data(self, data):
        if self._skip:
            return
        if self._in_title:
            self.title_parts.append(data)
        if self._in_h1:
            self._h1_buf.append(data)
        if self._hx:
            self._hx_buf.append(data)
        s = data.strip()
        if s:
            self.text_parts.append(s)

    def excerpt(self, max_chars: int = 8192) -> str:
        """Gövde metninin GÜVENLİ, sınırlı özeti (tam gövde saklanmaz — depolama/RAM).
        Rakip/dış içerik güvenilmez veridir; yalnız düz metin, talimat değil."""
        body = " ".join(" ".join(self.text_parts).split())
        return body[:max_chars]

    @property
    def title(self) -> str:
        return " ".join(" ".join(self.title_parts).split()).strip()

    @property
    def word_count(self) -> int:
        return len(" ".join(self.text_parts).split())


def _domain(url: str) -> str:
    return urlparse(url).netloc.lower().replace("www.", "")


def _norm_url(url: str) -> str:
    """Fragmani at, bos yolu '/' yap (host ve host/ ayni sayilsin)."""
    url = urldefrag(url)[0]
    p = urlparse(url)
    return urlunparse((p.scheme, p.netloc, p.path or "/", "", p.query, ""))


def _issues(page: dict) -> list[str]:
    out = []
    if page["status"] and page["status"] >= 400:
        out.append(f"HTTP {page['status']}")
    if page["redirect_to"]:
        out.append("yönlendirme")
    if not page["title"]:
        out.append("title yok")
    elif len(page["title"]) > 65:
        out.append("title çok uzun")
    if not page["meta_description"]:
        out.append("meta description yok")
    elif len(page["meta_description"]) > 165:
        out.append("meta description çok uzun")
    if page["h1_count"] == 0:
        out.append("H1 yok")
    elif page["h1_count"] > 1:
        out.append("birden fazla H1")
    if page["images_missing_alt"] > 0:
        out.append(f"{page['images_missing_alt']} görselde alt yok")
    if page["word_count"] < 150 and page["status"] and page["status"] < 400:
        out.append("içerik az (<150 kelime)")
    if not page["canonical"]:
        out.append("canonical yok")
    return out


async def _fetch(client: httpx.AsyncClient, url: str) -> dict:
    try:
        assert_url_safe(url)  # SSRF: loopback/özel ağ/metadata engellenir
    except SSRFBlocked as exc:
        return {"status": None, "error": f"SSRF engellendi: {exc}", "html": None, "redirect_to": None, "url": url}
    try:
        r = await asafe_get(client, url)
    except (httpx.HTTPError, SSRFBlocked) as exc:
        return {"status": None, "error": str(exc), "html": None, "redirect_to": None, "url": url}
    redirect_to = None
    if r.is_redirect or r.status_code in (301, 302, 307, 308):
        redirect_to = r.headers.get("location")
    html = r.text if "text/html" in r.headers.get("content-type", "") else None
    return {"status": r.status_code, "html": html, "redirect_to": redirect_to, "url": str(r.url),
            "last_modified": r.headers.get("last-modified")}


async def crawl_site(start_url: str, max_pages: int = DEFAULT_MAX_PAGES,
                     site: str = "self", check_links: bool = True) -> dict:
    """Ayni alan adinda BFS tarama; pages/crawl_links tablolarina yazar."""
    global _active_crawls
    if _active_crawls >= MAX_CONCURRENT_CRAWLS:
        raise RuntimeError("Eşzamanlı tarama sınırı dolu; süren tarama bitince tekrar deneyin.")
    _active_crawls += 1
    try:
        return await _crawl_site(start_url, min(max_pages, MAX_PAGES_LIMIT), site, check_links)
    finally:
        _active_crawls -= 1


async def _crawl_site(start_url: str, max_pages: int, site: str, check_links: bool) -> dict:
    if not start_url.startswith("http"):
        start_url = "https://" + start_url
    assert_url_safe(start_url)  # SSRF: başlangıç URL'si loopback/özel ağ/metadata olamaz
    root_domain = _domain(start_url)
    seen: set[str] = set()
    queue: list[tuple[str, int]] = [(_norm_url(start_url), 0)]
    crawled: list[dict] = []
    all_links: list[tuple[str, str, bool]] = []  # from, to, is_internal
    ts = _now()

    headers = {"User-Agent": USER_AGENT}
    robots_skipped = 0
    deadline = time.monotonic() + MAX_CRAWL_SECONDS
    async with safe_async_client(timeout=FETCH_TIMEOUT, headers=headers) as client:
        # Phase 26: robots.txt disallow kurallarına SAYGI (etik tarama). stdlib robotparser; SSRF-korumalı fetch.
        rp = None
        if os.getenv("SEO_IGNORE_ROBOTS", "0") not in ("1", "true", "True"):
            try:
                from urllib.robotparser import RobotFileParser
                robots_url = f"{urlparse(start_url).scheme}://{urlparse(start_url).netloc}/robots.txt"
                rb = await asafe_get(client, robots_url)
                rp = RobotFileParser()
                rp.parse(rb.text.splitlines() if rb.status_code == 200 else [])
            except (httpx.HTTPError, SSRFBlocked, Exception):
                rp = None
        while queue and len(crawled) < max_pages and time.monotonic() < deadline:
            url, depth = queue.pop(0)
            if url in seen:
                continue
            seen.add(url)
            if rp is not None and not rp.can_fetch(USER_AGENT, url):
                robots_skipped += 1
                continue  # robots.txt disallow → bu URL çekilmez
            res = await _fetch(client, url)
            ex = _Extractor()
            if res["html"]:
                try:
                    ex.feed(res["html"])
                except Exception:
                    pass
            # baglantilar
            internal_count = 0
            for href in ex.links[:MAX_LINKS_PER_PAGE]:
                try:
                    absu = _norm_url(urljoin(url, href))
                except ValueError:
                    continue  # bozuk href taramayı düşürmesin
                if not absu.startswith("http"):
                    continue
                is_internal = _domain(absu) == root_domain
                all_links.append((url, absu, is_internal))
                if is_internal:
                    internal_count += 1
                    queued = {u for u, _ in queue}
                    if absu not in seen and absu not in queued and len(seen) + len(queue) < max_pages * 3:
                        queue.append((absu, depth + 1))
            missing_alt = sum(1 for _, alt in ex.images if not (alt or "").strip())
            # Stage 7.1: indexability (meta robots noindex veya redirect) — gözlemlenen sinyal.
            indexable = 0 if (ex.robots_noindex or res["redirect_to"]) else 1
            page = {
                "site": site, "domain": root_domain, "url": url,
                "status": res["status"], "redirect_to": res["redirect_to"],
                "title": ex.title, "meta_description": ex.meta_description,
                "h1": ex.h1s[0] if ex.h1s else "", "h1_count": len(ex.h1s),
                "canonical": ex.canonical, "word_count": ex.word_count,
                "images_total": len(ex.images), "images_missing_alt": missing_alt,
                "internal_links": internal_count, "depth": depth,
                # Stage 7.1 — Content Inventory alanları
                "headings": {"h2": ex.h2s[:40], "h3": ex.h3s[:60]},
                "content_excerpt": ex.excerpt(),
                "published_at": ex.published_at or None,
                "last_modified": ex.modified_at or res.get("last_modified") or None,
                "indexable": indexable,
                "data_source": "crawler",
            }
            page["issues"] = _issues(page)
            crawled.append(page)
            await asyncio.sleep(POLITE_DELAY)

        # kirik ic baglanti kontrolu (sinirli HEAD)
        broken = 0
        if check_links:
            internal_targets = {to for _, to, isi in all_links if isi}
            known = {p["url"]: p["status"] for p in crawled}
            to_check = [u for u in internal_targets
                        if u not in known and (rp is None or rp.can_fetch(USER_AGENT, u))][:40]
            link_status: dict[str, int | None] = {}
            for u in to_check:
                try:
                    # follow_redirects=False: bir sayfanın 127.0.0.1'e yönlendirmesini izlemeyiz (SSRF)
                    r = await asafe_get(client, u, method="HEAD")
                    link_status[u] = r.status_code
                except (httpx.HTTPError, SSRFBlocked):
                    link_status[u] = None
                await asyncio.sleep(POLITE_DELAY)
            for u in internal_targets:
                st = known.get(u, link_status.get(u))
                if st and st >= 400:
                    broken += 1

    import uuid
    run_id = uuid.uuid4().hex[:12]
    _persist(crawled, all_links, root_domain, ts, run_id, site)
    return {
        "domain": root_domain, "site": site, "pages_crawled": len(crawled),
        "with_issues": sum(1 for p in crawled if p["issues"]),
        "broken_internal_links": broken, "crawl_run_id": run_id,
        "robots_skipped": robots_skipped,
    }


def _persist(pages: list[dict], links: list[tuple[str, str, bool]], domain: str, ts: str,
             run_id: str | None = None, site: str = "self") -> None:
    conn = db.connect()
    try:
        if run_id:
            conn.execute("INSERT INTO crawl_runs(id,domain,source,pages,started_at) VALUES (?,?,?,?,?)",
                         (run_id, domain, "crawl", len(pages), ts))
            for p in pages:
                conn.execute(
                    "INSERT INTO crawl_results(crawl_run_id,url,status,title,word_count,issues_count,depth,crawled_at) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (run_id, p["url"], p["status"], p["title"], p["word_count"],
                     len(p["issues"]), p.get("depth"), ts),
                )
        for p in pages:
            headings = json.dumps(p.get("headings") or {"h2": [], "h3": []}, ensure_ascii=False)
            conn.execute(
                "INSERT INTO pages(site,domain,url,status,redirect_to,title,meta_description,h1,h1_count,"
                "canonical,word_count,images_total,images_missing_alt,internal_links,issues,crawled_at,"
                "headings,content_excerpt,published_at,last_modified,indexable,data_source) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(url) DO UPDATE SET site=excluded.site,status=excluded.status,"
                "redirect_to=excluded.redirect_to,title=excluded.title,meta_description=excluded.meta_description,"
                "h1=excluded.h1,h1_count=excluded.h1_count,canonical=excluded.canonical,"
                "word_count=excluded.word_count,images_total=excluded.images_total,"
                "images_missing_alt=excluded.images_missing_alt,internal_links=excluded.internal_links,"
                "issues=excluded.issues,crawled_at=excluded.crawled_at,"
                "headings=excluded.headings,content_excerpt=excluded.content_excerpt,"
                "published_at=excluded.published_at,last_modified=excluded.last_modified,"
                "indexable=excluded.indexable,data_source=excluded.data_source",
                (p["site"], p["domain"], p["url"], p["status"], p["redirect_to"], p["title"],
                 p["meta_description"], p["h1"], p["h1_count"], p["canonical"], p["word_count"],
                 p["images_total"], p["images_missing_alt"], p["internal_links"],
                 json.dumps(p["issues"], ensure_ascii=False), ts,
                 headings, p.get("content_excerpt"), p.get("published_at"),
                 p.get("last_modified"), p.get("indexable"), p.get("data_source")),
            )
        conn.execute("DELETE FROM crawl_links WHERE domain=?", (domain,))
        for frm, to, isi in links:
            conn.execute(
                "INSERT INTO crawl_links(domain,from_url,to_url,is_internal,crawled_at) VALUES (?,?,?,?,?)",
                (domain, frm, to, 1 if isi else 0, ts),
            )
        conn.commit()
    finally:
        conn.close()
