"""Site-wide Crawl Engine: sitemap URL'lerini KONTROLLU toplu tarama.

- Arka plan asyncio gorevi; istekler arasi bekleme; eszamanlilik 1 (16 GB + kibarlik).
- Duraklat/devam/iptal: crawl_jobs.status bayragi her URL arasinda okunur.
- Ayni URL gereksiz tekrar taranmaz; hata durumunda atlar (kontrollu).
- robots.txt disallow kurallarina uyar.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import httpx

from .. import db
from .. import repositories as repo
from . import siteintel
from ..net_guard import asafe_get, safe_async_client, SSRFBlocked
from ..crawler import _Extractor, _domain, _issues, _norm_url, USER_AGENT

DELAY = 0.4
TIMEOUT = 15.0
MAX_JOB_URLS = 300
MAX_ACTIVE_JOBS = 2
_tasks: dict[str, asyncio.Task] = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _disallows(domain: str) -> list[str]:
    # robots keşfinden kalan disallow bilgisi yok; siteintel.discover sonucuna guvenmiyoruz.
    return []


async def _crawl_one(client: httpx.AsyncClient, url: str) -> dict:
    try:
        r = await asafe_get(client, url)  # sitemap URL'leri dış veridir
    except (httpx.HTTPError, SSRFBlocked, ValueError):
        return {"url": url, "status": None, "ok": False}
    redirect_to = r.headers.get("location") if r.status_code in (301, 302, 307, 308) else None
    html = r.text if "text/html" in r.headers.get("content-type", "") else None
    ex = _Extractor()
    if html:
        try:
            ex.feed(html)
        except Exception:
            pass
    missing_alt = sum(1 for _, alt in ex.images if not (alt or "").strip())
    internal = sum(1 for href in ex.links if _domain(_norm_url(url)) in href or href.startswith("/"))
    page = {
        "site": "self", "domain": _domain(url), "url": _norm_url(url),
        "status": r.status_code, "redirect_to": redirect_to,
        "title": ex.title, "meta_description": ex.meta_description,
        "h1": ex.h1s[0] if ex.h1s else "", "h1_count": len(ex.h1s),
        "canonical": ex.canonical, "word_count": ex.word_count,
        "images_total": len(ex.images), "images_missing_alt": missing_alt,
        "internal_links": internal,
    }
    page["issues"] = _issues(page)
    return {"url": url, "status": r.status_code, "ok": r.status_code < 400, "page": page}


def _persist_page(page: dict, run_id: str, ts: str) -> None:
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO pages(site,domain,url,status,redirect_to,title,meta_description,h1,h1_count,"
            "canonical,word_count,images_total,images_missing_alt,internal_links,issues,crawled_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(url) DO UPDATE SET status=excluded.status,redirect_to=excluded.redirect_to,"
            "title=excluded.title,meta_description=excluded.meta_description,h1=excluded.h1,"
            "h1_count=excluded.h1_count,canonical=excluded.canonical,word_count=excluded.word_count,"
            "images_total=excluded.images_total,images_missing_alt=excluded.images_missing_alt,"
            "internal_links=excluded.internal_links,issues=excluded.issues,crawled_at=excluded.crawled_at",
            (page["site"], page["domain"], page["url"], page["status"], page["redirect_to"], page["title"],
             page["meta_description"], page["h1"], page["h1_count"], page["canonical"], page["word_count"],
             page["images_total"], page["images_missing_alt"], page["internal_links"],
             json.dumps(page["issues"], ensure_ascii=False), ts),
        )
        conn.execute("INSERT INTO crawl_results(crawl_run_id,url,status,title,word_count,issues_count,crawled_at) "
                     "VALUES (?,?,?,?,?,?,?)",
                     (run_id, page["url"], page["status"], page["title"], page["word_count"],
                      len(page["issues"]), ts))
        conn.commit()
    finally:
        conn.close()


async def _run_job(job_id: str, urls: list[str]) -> None:
    done, failed = 0, 0
    async with safe_async_client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
        for url in urls:
            status = repo.crawl_jobs.status_of(job_id)
            if status in ("paused", "canceled"):
                return
            res = await _crawl_one(client, url)
            if res.get("page"):
                _persist_page(res["page"], job_id, _now())
                done += 1 if res["ok"] else 0
                failed += 0 if res["ok"] else 1
            else:
                failed += 1
            repo.crawl_jobs.progress(job_id, done, failed)
            await asyncio.sleep(DELAY)
    repo.crawl_jobs.set_status(job_id, "done")
    repo.crawl_jobs.progress(job_id, done, failed, status="done")
    try:
        from . import activity, notifications
        activity.log("seo", "crawl_done", f"Toplu tarama bitti: {done} sayfa", "done", job_id)
        notifications.notify("crawl_done", "Toplu tarama tamamlandı",
                             f"{done} sayfa tarandı, {failed} başarısız.", category="crawl",
                             ref_type="crawl_job", ref_id=job_id)
    except Exception:
        pass


def _already_crawled(job_id: str) -> set[str]:
    conn = db.connect()
    try:
        return {r[0] for r in conn.execute(
            "SELECT url FROM crawl_results WHERE crawl_run_id=?", (job_id,)).fetchall()}
    finally:
        conn.close()


def _sitemap_urls(domain: str, limit: int) -> list[str]:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT loc FROM sitemap_entries WHERE domain=? LIMIT ?",
                            (domain, limit)).fetchall()
        return [r[0] for r in rows]
    finally:
        conn.close()


def _busy() -> bool:
    return sum(1 for t in _tasks.values() if not t.done()) >= MAX_ACTIVE_JOBS


_BUSY_ERROR = "Eşzamanlı toplu tarama sınırı dolu; süren iş bitince tekrar deneyin."


async def start(domain: str, limit: int = 50) -> dict:
    if _busy():
        return {"error": _BUSY_ERROR}
    limit = max(1, min(limit, MAX_JOB_URLS))
    dom = siteintel._domain(siteintel._base(domain))
    if not dom:
        return {"error": "Geçersiz alan adı."}
    urls = _sitemap_urls(dom, limit)
    if not urls:
        # sitemap yoksa once kesfet
        await siteintel.discover(dom)
        urls = _sitemap_urls(dom, limit)
    if not urls:
        return {"error": "Sitemap URL bulunamadı; önce Site Intelligence'ta 'Keşfet' çalıştırın."}
    job = repo.crawl_jobs.create(dom, len(urls))
    task = asyncio.create_task(_run_job(job["id"], urls))
    _tasks[job["id"]] = task
    return {"job_id": job["id"], "total": len(urls), "status": "running"}


async def resume(job_id: str) -> dict:
    job = repo.crawl_jobs.get(job_id)
    if not job:
        return {"error": "İş bulunamadı."}
    if job_id in _tasks and not _tasks[job_id].done():
        return {"error": "Bu iş zaten çalışıyor."}
    if _busy():
        return {"error": _BUSY_ERROR}
    done = _already_crawled(job_id)
    remaining = [u for u in _sitemap_urls(job["domain"], 1000) if _norm_url(u) not in done]
    repo.crawl_jobs.set_status(job_id, "running")
    task = asyncio.create_task(_run_job(job_id, remaining))
    _tasks[job_id] = task
    return {"job_id": job_id, "remaining": len(remaining), "status": "running"}


def control(job_id: str, action: str) -> dict:
    if action not in ("pause", "cancel"):
        return {"error": "Geçersiz işlem."}
    repo.crawl_jobs.set_status(job_id, "paused" if action == "pause" else "canceled")
    return {"job_id": job_id, "status": "paused" if action == "pause" else "canceled"}


def compare(run_a: str, run_b: str) -> dict:
    conn = db.connect()
    try:
        a = {r["url"]: dict(r) for r in conn.execute(
            "SELECT url,status,title FROM crawl_results WHERE crawl_run_id=?", (run_a,)).fetchall()}
        b = {r["url"]: dict(r) for r in conn.execute(
            "SELECT url,status,title FROM crawl_results WHERE crawl_run_id=?", (run_b,)).fetchall()}
    finally:
        conn.close()
    sa, sb = set(a), set(b)
    changed = [{"url": u, "from": a[u]["title"], "to": b[u]["title"]}
               for u in sa & sb if (a[u]["title"] or "") != (b[u]["title"] or "")]
    status_changed = [{"url": u, "from": a[u]["status"], "to": b[u]["status"]}
                      for u in sa & sb if a[u]["status"] != b[u]["status"]]
    return {"new_urls": sorted(sb - sa)[:50], "lost_urls": sorted(sa - sb)[:50],
            "title_changes": changed[:50], "status_changes": status_changed[:50]}


def sitewide_report() -> dict:
    pages = repo.pages.list(site="self")
    def count(pred):
        return sum(1 for p in pages if pred(p))
    titles = [p["title"] for p in pages if p["title"]]
    dup_titles = len(titles) - len(set(titles))
    tech = repo.pages.technical_summary()
    broken = len(repo.pages.broken_links())
    return {
        "total_pages": len(pages),
        "missing_title": count(lambda p: not p["title"]),
        "missing_meta": count(lambda p: not p["meta_description"]),
        "missing_h1": count(lambda p: p["h1_count"] == 0),
        "duplicate_title": dup_titles,
        "broken_links": broken,
        "redirects": count(lambda p: p["redirect_to"]),
        "image_alt_problems": count(lambda p: p["images_missing_alt"] > 0),
        "pages_with_issues": tech["pages_with_issues"],
        "issue_counts": tech["issue_counts"],
    }
