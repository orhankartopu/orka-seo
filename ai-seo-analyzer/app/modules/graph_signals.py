"""WS3 — Knowledge Graph consumption: deterministik graph sinyalleri (karar-vericiye bağlam).

"KG ada" sorununu kapatır: ilişki verisini (page_topics/crawl_links/search_console + content_profiles)
TÜKETİR ve opportunity analizine bağlam sağlar. Yeni graph DB YOK; mevcut tablolar + Stage 3 cannibalization
yeniden kullanılır (naive algoritma DEĞİL). Deterministik; LLM yok; veri yoksa no-op + missing işaretli.

Her sinyal: source_nodes, relationship, evidence, strength/confidence, missing_data, provenance.
Performans: ilişkiler TEK sefer batch yüklenir (read-model); opportunity başına graph traversal YOK (N+1 yok).
"""
from __future__ import annotations

from collections import defaultdict

from .. import db
from . import keyword_intent as ki


class GraphReadModel:
    """Graph ilişkilerini bir kez yükleyen sınırlı read-model (reusable; N+1 önler)."""

    def __init__(self, site: str = "self"):
        self.site = site
        conn = db.connect()
        try:
            # topic ↔ page (page_topics) — yalnız self sayfalar
            self.page_topics: dict[str, list] = defaultdict(list)   # url -> [(topic, weight)]
            self.topic_pages: dict[str, list] = defaultdict(list)   # topic -> [(url, weight)]
            for r in conn.execute(
                "SELECT pt.url, pt.topic, pt.weight FROM page_topics pt "
                "JOIN pages p ON p.url=pt.url WHERE p.site=?", (site,)).fetchall():
                self.page_topics[r["url"]].append((r["topic"], r["weight"]))
                self.topic_pages[r["topic"]].append((r["url"], r["weight"]))
            # internal links (crawl_links)
            self.links: set[tuple] = set()
            for r in conn.execute("SELECT from_url, to_url FROM crawl_links WHERE is_internal=1").fetchall():
                self.links.add((r["from_url"], r["to_url"]))
            # content profiles (intent + sc)
            self.profiles: dict[str, dict] = {}
            for r in conn.execute("SELECT url, primary_topic, search_intent, sc_performance FROM content_profiles").fetchall():
                self.profiles[r["url"]] = dict(r)
        finally:
            conn.close()

    # ---- Related pages: paylaşılan topic'lerle bağlı sayfalar ----
    def related_pages(self, url: str, limit: int = 10) -> dict:
        mine = {t for t, _ in self.page_topics.get(url, [])}
        if not mine:
            return {"url": url, "related": [], "missing_data": True,
                    "note": "Bu sayfa için topic ilişkisi yok (topic extraction gerekli).",
                    "provenance": "page_topics"}
        scored = []
        for other, topics in self.page_topics.items():
            if other == url:
                continue
            shared = mine & {t for t, _ in topics}
            if shared:
                strength = round(len(shared) / len(mine | {t for t, _ in topics}), 2)
                scored.append({"url": other, "relationship": "SHARES_TOPIC",
                               "shared_topics": sorted(shared), "strength": strength,
                               "linked": (url, other) in self.links or (other, url) in self.links})
        scored.sort(key=lambda x: -x["strength"])
        return {"url": url, "related": scored[:limit], "missing_data": False,
                "provenance": "page_topics+crawl_links",
                "note": "Paylaşılan topic'lere dayalı (deterministik)."}

    # ---- Topic authority: coverage ≠ authority ----
    def topic_authority(self, topic: str) -> dict:
        pages = self.topic_pages.get(topic, [])
        if not pages:
            return {"topic": topic, "found": False, "missing_data": True, "provenance": "page_topics"}
        intents = defaultdict(int)
        measured = clicks = 0
        primary = 0
        for url, _ in pages:
            prof = self.profiles.get(url) or {}
            if prof.get("primary_topic") == topic:
                primary += 1
            if prof.get("search_intent"):
                intents[prof["search_intent"]] += 1
            import json
            sc = {}
            try:
                sc = json.loads(prof.get("sc_performance") or "{}")
            except (ValueError, TypeError):
                sc = {}
            if sc.get("measured"):
                measured += 1
                clicks += sc.get("clicks", 0)
        return {"topic": topic, "found": True, "page_count": len(pages), "primary_pages": primary,
                "intent_distribution": dict(intents),
                "sc_measured_pages": measured, "sc_clicks": clicks, "missing_sc": measured == 0,
                "missing_data": False, "provenance": "page_topics+content_profiles",
                "authority_note": "Kapsam (coverage) otorite KANITI değildir."}

    # ---- Internal link potential: aynı topic ama linksiz sayfalar ----
    def internal_link_potential(self, url: str, limit: int = 10) -> dict:
        rel = self.related_pages(url, limit=50)
        if rel["missing_data"]:
            return {"url": url, "candidates": [], "missing_data": True, "provenance": "page_topics+crawl_links"}
        cands = []
        for r in rel["related"]:
            if r["strength"] >= 0.2 and not r["linked"]:
                cands.append({"source": r["url"], "target": url, "relationship": "SHARES_TOPIC",
                              "shared_topics": r["shared_topics"], "strength": r["strength"],
                              "evidence": f"{len(r['shared_topics'])} ortak topic, mevcut iç link YOK",
                              "existing_link": False})
        cands.sort(key=lambda x: -x["strength"])
        return {"url": url, "candidates": cands[:limit], "count": len(cands),
                "missing_data": len(cands) == 0, "provenance": "page_topics+crawl_links",
                "note": "Zayıf ilişkilerde (strength<0.2) link önerilmez."}

    # ---- Keyword → page: Stage 3 cannibalization (naive DEĞİL) ----
    def keyword_page_map(self, query: str) -> dict:
        conn = db.connect()
        try:
            rows = conn.execute(
                "SELECT page, SUM(clicks) clicks, SUM(impressions) impressions, "
                "ROUND(AVG(NULLIF(position,0)),2) position FROM search_console "
                "WHERE query=? AND page IS NOT NULL AND page<>'' GROUP BY page", (query,)).fetchall()
        finally:
            conn.close()
        urls = []
        for r in rows:
            prof = self.profiles.get(r["page"]) or {}
            urls.append({"url": r["page"], "clicks": r["clicks"], "impressions": r["impressions"],
                         "position": r["position"], "intent": prof.get("search_intent")})
        if len(urls) <= 1:
            return {"query": query, "pages": [u["url"] for u in urls], "cannibalization": None,
                    "missing_data": len(urls) == 0, "provenance": "search_console(page-dim)",
                    "note": "Tek/sıfır sayfa — page-dim yoksa karar verilemez."}
        # Stage 3 risk-seviyeli cannibalization (naive keywords2 DEĞİL)
        risk = ki.cannibalization_risk(query, urls)
        return {"query": query, "pages": [u["url"] for u in urls], "cannibalization": risk,
                "missing_data": False, "provenance": "search_console+keyword_intent(Stage3)"}


def opportunity_graph_context(url: str | None, keyword: str | None, *, model: GraphReadModel | None = None) -> dict:
    """Bir fırsat için graph bağlamı (V2'ye beslenir). Veri yoksa her alan missing işaretli."""
    gm = model or GraphReadModel()
    ctx: dict = {"provenance": "knowledge_graph(page_topics/crawl_links/search_console)"}
    if url:
        rp = gm.related_pages(url)
        il = gm.internal_link_potential(url)
        ctx["related_pages"] = rp["related"][:5]
        ctx["related_pages_missing"] = rp["missing_data"]
        ctx["internal_link_candidates"] = il["candidates"][:5]
        ctx["internal_link_count"] = il.get("count", 0)
        mine = gm.page_topics.get(url, [])
        ctx["primary_topic"] = (max(mine, key=lambda x: x[1])[0] if mine else None)
        if ctx["primary_topic"]:
            ta = gm.topic_authority(ctx["primary_topic"])
            ctx["topic_authority"] = {k: ta[k] for k in ("page_count", "primary_pages", "missing_sc") if k in ta}
            ctx["topic_coverage_pages"] = ta.get("page_count", 0)
    if keyword:
        km = gm.keyword_page_map(keyword)
        ctx["keyword_pages"] = km["pages"]
        ctx["cannibalization"] = km.get("cannibalization")
    return ctx
