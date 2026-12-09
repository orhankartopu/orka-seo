"""Competitor Analysis: rakip tarama, baslik/kelime ortusme, icerik boslugu."""

from __future__ import annotations

from collections import Counter

from .. import crawler
from .. import repositories as repo
from . import text


async def crawl(domain: str, max_pages: int = 15) -> dict:
    repo.competitors.add(domain)
    return await crawler.crawl_site(domain, max_pages=max_pages, site="competitor")


def _keywords(pages: list[dict]) -> Counter:
    c: Counter = Counter()
    for p in pages:
        for tok in text.tokens(p["title"]):
            c[tok] += 1
    return c


def compare() -> dict:
    self_pages = repo.pages.list(site="self")
    comp_pages = repo.pages.list(site="competitor")
    self_kw = _keywords(self_pages)
    comp_kw = _keywords(comp_pages)

    overlap_kw = sorted((self_kw & comp_kw).items(), key=lambda x: -x[1])
    # Rakipte sik, bizde yok: icerik boslugu
    gaps = sorted(((k, v) for k, v in comp_kw.items() if k not in self_kw),
                  key=lambda x: -x[1])

    by_domain: dict[str, int] = {}
    for p in comp_pages:
        by_domain[p["domain"]] = by_domain.get(p["domain"], 0) + 1

    return {
        "self_pages": len(self_pages),
        "competitor_pages": len(comp_pages),
        "competitors": by_domain,
        "shared_keywords": [{"keyword": k, "count": v} for k, v in overlap_kw[:20]],
        "content_gaps": [{"keyword": k, "competitor_pages": v} for k, v in gaps[:20]],
    }
