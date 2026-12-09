"""Keyword Intelligence 2.0: deterministik clustering, cannibalization, kw->URL eslesme.

Kural: cluster ve puanlama KOD tarafinda (benzerlik + niyet + URL eslesme + SC verisi).
LLM tek karar mekanizmasi degil. Arama hacmi/zorluk gibi olmayan veriler uydurulmaz.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from .. import db
from .. import repositories as repo
from . import text

TRANSACTIONAL = {"fiyat", "satin", "kurulum", "hizmet", "danismanlik", "siparis", "teklif", "yonetim", "reklam"}
INFORMATIONAL = {"nedir", "nasil", "neden", "rehber", "ornek", "ipucu", "blog"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def classify_intent(query: str) -> str:
    # Turkce ekleri tolere etmek icin kok alt-dize eslemesi ("kurulumu" -> "kurulum").
    joined = " ".join(text.tokens(query))
    if any(root in joined for root in TRANSACTIONAL):
        return "ticari"
    if any(root in joined for root in INFORMATIONAL):
        return "bilgilendirici"
    return "karma"


def _best_url(query: str, pages: list[dict]) -> tuple[str | None, float]:
    best, score = None, 0.0
    for p in pages:
        ov = max(text.overlap(p["title"], query), text.overlap(p["url"], query))
        if ov > score:
            best, score = p["url"], ov
    return best, round(score, 2)


def build() -> dict:
    """Cluster + url eslesme uretir; keyword_clusters ve url_keywords tablolarina yazar."""
    queries = repo.search_console.top_queries(limit=300, order="impressions")
    pages = repo.pages.list(site="self")
    ts = _now()

    # kw -> URL eslesme
    mapping = []
    for q in queries:
        url, ov = _best_url(q["query"], pages)
        mapping.append({**q, "url": url if ov >= 0.12 else None, "match": ov,
                        "intent": classify_intent(q["query"])})

    # deterministik greedy clustering (token benzerligi + niyet)
    remaining = sorted(mapping, key=lambda x: -x["impressions"])
    clusters = []
    used = set()
    for seed in remaining:
        if seed["query"] in used:
            continue
        seed_tokens = text.tokens(seed["query"])
        members = [seed]
        used.add(seed["query"])
        for cand in remaining:
            if cand["query"] in used:
                continue
            ov = len(seed_tokens & text.tokens(cand["query"])) / max(1, len(seed_tokens | text.tokens(cand["query"])))
            if ov >= 0.3 and cand["intent"] == seed["intent"]:
                members.append(cand)
                used.add(cand["query"])
        label = max(seed_tokens, key=len) if seed_tokens else seed["query"]
        clusters.append({"id": uuid.uuid4().hex[:12], "label": label, "intent": seed["intent"],
                         "members": members,
                         "clicks": sum(m["clicks"] for m in members),
                         "impressions": sum(m["impressions"] for m in members)})

    conn = db.connect()
    try:
        conn.execute("DELETE FROM keyword_clusters")
        conn.execute("DELETE FROM url_keywords")
        for c in clusters:
            conn.execute("INSERT INTO keyword_clusters(id,label,intent,size,clicks,impressions,created_at) "
                         "VALUES (?,?,?,?,?,?,?)",
                         (c["id"], c["label"], c["intent"], len(c["members"]), c["clicks"], c["impressions"], ts))
            for m in c["members"]:
                conn.execute("INSERT INTO url_keywords(query,url,clicks,impressions,position,cluster_id,created_at) "
                             "VALUES (?,?,?,?,?,?,?)",
                             (m["query"], m["url"], m["clicks"], m["impressions"], m["position"], c["id"], ts))
        conn.commit()
    finally:
        conn.close()
    return {"clusters": len(clusters), "mapped_queries": len(mapping),
            "unmapped": sum(1 for m in mapping if not m["url"])}


def clusters() -> list[dict]:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT * FROM keyword_clusters ORDER BY impressions DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["members"] = [dict(m) for m in conn.execute(
                "SELECT query,url,clicks,impressions,position FROM url_keywords WHERE cluster_id=? "
                "ORDER BY impressions DESC", (d["id"],)).fetchall()]
            out.append(d)
        return out
    finally:
        conn.close()


def mapping() -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT query,url,clicks,impressions,position,cluster_id FROM url_keywords "
            "ORDER BY impressions DESC").fetchall()]
    finally:
        conn.close()


def cannibalization() -> list[dict]:
    """Ayni sorguya birden fazla URL'nin eslestigi durumlar (content_analysis esleme tabanli)."""
    by_query: dict[str, list] = {}
    for c in repo.content.list():
        for mq in c["matched_queries"]:
            by_query.setdefault(mq["query"], []).append({"url": c["url"], "overlap": mq.get("overlap", 0)})
    out = []
    for q, urls in by_query.items():
        if len(urls) > 1:
            out.append({"query": q, "urls": sorted(urls, key=lambda x: -x["overlap"])})
    out.sort(key=lambda x: -len(x["urls"]))
    return out
