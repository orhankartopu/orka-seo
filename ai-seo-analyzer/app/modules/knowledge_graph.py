"""Phase 29 Stage 2 — SEO Knowledge Graph (mevcut memory_nodes/memory_edges ÜZERİNDE).

İkinci graph sistemi DEĞİL: aynı tablolar; SEO varlıkları type+entity_id ile, ilişkiler provenance+
evidence ile temsil edilir. Yalnız GERÇEK veriden (crawl/SC/keyword) node/edge üretir; desteklenmeyen
ilişki kesin olarak kaydedilmez (düşük confidence veya hiç). Idempotent; soft-delete (active).
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from .. import db
from .. import repositories as repo
from ..config import settings
from . import audit, text, keyword_intent

ENTITY_TYPES = {"website", "url", "page", "keyword", "keyword_cluster", "topic", "search_intent",
                "content", "search_query", "seo_opportunity", "competitor"}
RELATION_TYPES = {"HAS_PAGE", "TARGETS", "BELONGS_TO", "REPRESENTS", "COVERS", "COMPETES_WITH",
                  "SUPPORTS", "HAS_INTENT", "GENERATES", "AFFECTS", "RECEIVES_TRAFFIC"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def upsert_entity(entity_type: str, canonical: str, title: str = "", properties: dict | None = None,
                  source_type: str = "system_observation", source_id: str | None = None,
                  confidence: float = 1.0) -> str:
    """type+entity_id(canonical) ile dedup; varsa günceller (idempotent). node id döner."""
    if entity_type not in ENTITY_TYPES:
        raise ValueError(f"geçersiz entity_type: {entity_type}")
    canonical = (canonical or "").strip()
    if not canonical:
        raise ValueError("canonical gerekli")
    conn = db.connect()
    try:
        ex = conn.execute("SELECT id FROM memory_nodes WHERE type=? AND entity_id=? LIMIT 1",
                          (entity_type, canonical)).fetchone()
        ts = _now()
        if ex:
            conn.execute("UPDATE memory_nodes SET title=?, detail=?, source_type=?, confidence=?, "
                         "last_observed=?, updated_at=?, active=1 WHERE id=?",
                         (title[:160] or canonical[:160], json.dumps(properties or {}, ensure_ascii=False)[:1000],
                          source_type, confidence, ts, ts, ex["id"]))
            conn.commit()
            return ex["id"]
        nid = "kg_" + uuid.uuid4().hex[:12]
        conn.execute("INSERT INTO memory_nodes(id,type,title,detail,source,source_type,confidence,importance,"
                     "evidence,created_at,last_observed,entity_id,updated_at,active) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
                     (nid, entity_type, title[:160] or canonical[:160],
                      json.dumps(properties or {}, ensure_ascii=False)[:1000], "knowledge_graph",
                      source_type, confidence, 0.5, None, ts, ts, canonical, ts))
        conn.commit()
        return nid
    finally:
        conn.close()


def add_relation(from_id: str, relation_type: str, to_id: str, *, confidence: float = 1.0,
                 evidence: str | None = None, provenance: str = "system_observation") -> bool:
    """Idempotent (from,rel,to). İlişki veriyle desteklenmeli; düşük güven açıkça kaydedilir."""
    if relation_type not in RELATION_TYPES:
        raise ValueError(f"geçersiz relation_type: {relation_type}")
    conn = db.connect()
    try:
        ex = conn.execute("SELECT id FROM memory_edges WHERE from_id=? AND rel=? AND to_id=?",
                          (from_id, relation_type, to_id)).fetchone()
        ts = _now()
        if ex:
            conn.execute("UPDATE memory_edges SET confidence=?, evidence=?, provenance=?, updated_at=?, active=1 "
                         "WHERE id=?", (confidence, evidence, provenance, ts, ex["id"]))
            conn.commit()
            return False
        conn.execute("INSERT INTO memory_edges(from_id,rel,to_id,confidence,created_at,evidence,provenance,"
                     "updated_at,active) VALUES (?,?,?,?,?,?,?,?,1)",
                     (from_id, relation_type, to_id, confidence, ts, evidence, provenance, ts))
        conn.commit()
        return True
    finally:
        conn.close()


def deactivate_entity(node_id: str) -> bool:
    """Soft-delete: node ve ilişkili edge'leri inactive yapar (kullanıcı verisi silinmez)."""
    conn = db.connect()
    try:
        cur = conn.execute("UPDATE memory_nodes SET active=0, updated_at=? WHERE id=?", (_now(), node_id))
        conn.execute("UPDATE memory_edges SET active=0, updated_at=? WHERE from_id=? OR to_id=?",
                     (_now(), node_id, node_id))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def ingest_seo_graph(*, max_queries: int = 200, max_pages: int = 200) -> dict:
    """GERÇEK veriden SEO grafiği kurar (idempotent). Kaynak yoksa o node üretilmez."""
    site = settings.TARGET_SITE
    website = upsert_entity("website", site, site, {"role": "target"}, source_type="system_observation")
    stats = {"website": 1, "pages": 0, "keywords": 0, "queries": 0, "clusters": 0, "intents": 0,
             "edges": 0, "skipped_no_data": []}
    # Sayfalar (crawl)
    try:
        pages = repo.pages.list(site="self")[:max_pages]
    except Exception:
        pages = []
    if not pages:
        stats["skipped_no_data"].append("pages")
    page_nodes = {}
    for p in pages:
        pid = upsert_entity("page", p["url"], p.get("title", ""), {"title": p.get("title")},
                            source_type="system_observation", source_id="crawler")
        page_nodes[p["url"]] = pid
        if add_relation(website, "HAS_PAGE", pid, confidence=1.0, evidence="crawl", provenance="SYSTEM_OBSERVATION"):
            stats["edges"] += 1
        stats["pages"] += 1
    # SC sorguları + keyword + intent
    try:
        queries = repo.search_console.top_queries(limit=max_queries, order="impressions")
    except Exception:
        queries = []
    if not queries:
        stats["skipped_no_data"].append("search_console")
    intent_nodes = {}
    for q in queries:
        qtext = q["query"]
        qnode = upsert_entity("search_query", qtext, qtext,
                              {"clicks": q.get("clicks"), "impressions": q.get("impressions"),
                               "position": q.get("position")},
                              source_type="connected_source", source_id="search_console")
        stats["queries"] += 1
        knode = upsert_entity("keyword", qtext, qtext, source_type="connected_source", source_id="search_console")
        stats["keywords"] += 1
        ic = keyword_intent.classify_intent(qtext)
        intent = ic["dominant_intent"]
        inode = intent_nodes.get(intent) or upsert_entity("search_intent", intent, intent,
                                                          source_type="model_inference")
        intent_nodes[intent] = inode
        # keyword HAS_INTENT intent — güven = intent confidence (model çıkarımı provenance)
        if add_relation(knode, "HAS_INTENT", inode, confidence=ic["confidence"],
                        evidence=json.dumps(ic["evidence"], ensure_ascii=False), provenance="MODEL_INFERENCE"):
            stats["edges"] += 1
        # best page eşleşmesi (crawl title/url overlap) → page TARGETS keyword (düşük güvenle)
        best_url, best_ov = None, 0.0
        for p in pages:
            ov = max(text.overlap(p.get("title", ""), qtext), text.overlap(p["url"], qtext))
            if ov > best_ov:
                best_url, best_ov = p["url"], ov
        if best_url and best_ov >= 0.12:
            if add_relation(page_nodes[best_url], "TARGETS", knode, confidence=round(min(best_ov, 0.9), 2),
                            evidence=f"title/url overlap={best_ov:.2f}", provenance="SYSTEM_OBSERVATION"):
                stats["edges"] += 1
            # page RECEIVES_TRAFFIC query (SC gerçek)
            if add_relation(page_nodes[best_url], "RECEIVES_TRAFFIC", qnode,
                            confidence=0.9, evidence="search_console", provenance="CONNECTED_SOURCE"):
                stats["edges"] += 1
    stats["intents"] = len(intent_nodes)

    # Phase 29 Stage 7.2 — GERÇEK topic verisi (page_topics) → topic node + page COVERS topic.
    # Mevcut sözlük kullanılır (topic / COVERS). Idempotent; kaynaksız topic üretilmez.
    stats["topics"] = 0
    conn = db.connect()
    try:
        prows = [dict(r) for r in conn.execute(
            "SELECT url, topic, weight, confidence, source FROM page_topics").fetchall()]
        page_lookup = dict(page_nodes)
        for r in prows:
            turl = r["url"]
            if turl not in page_lookup:
                nid = _find_node(conn, "page", turl)
                if nid:
                    page_lookup[turl] = nid
    finally:
        conn.close()
    if not prows:
        stats["skipped_no_data"].append("page_topics")
    topic_nodes: dict[str, str] = {}
    for r in prows:
        turl, topic = r["url"], (r["topic"] or "").strip()
        if not topic:
            continue
        tnode = topic_nodes.get(topic)
        if not tnode:
            tnode = upsert_entity("topic", topic, topic, {"source": r["source"] or "deterministic"},
                                  source_type="model_inference", source_id="topic_intel")
            topic_nodes[topic] = tnode
            stats["topics"] += 1
        pnode = page_lookup.get(turl)
        if pnode and add_relation(pnode, "COVERS", tnode,
                                  confidence=round(float(r["confidence"] or 0.5), 2),
                                  evidence=f"page_topics weight={r['weight']}", provenance="MODEL_INFERENCE"):
            stats["edges"] += 1

    audit.log("learning", "kg_ingest", "memory", None, "system",
              f"pages={stats['pages']} queries={stats['queries']} topics={stats['topics']} edges={stats['edges']}")
    return stats


# ---------- queries (sınırlı, döngüsüz) ----------
def _node(conn, nid):
    r = conn.execute("SELECT id,type,entity_id,title,confidence FROM memory_nodes WHERE id=?", (nid,)).fetchone()
    return dict(r) if r else None


def entity_relationships(node_id: str, limit: int = 50) -> dict:
    conn = db.connect()
    try:
        node = _node(conn, node_id)
        if not node:
            return {"error": "node bulunamadı"}
        edges = conn.execute(
            "SELECT from_id,rel,to_id,confidence,provenance,evidence FROM memory_edges "
            "WHERE (from_id=? OR to_id=?) AND active=1 LIMIT ?", (node_id, node_id, limit)).fetchall()
        rels = []
        for e in edges:
            other_id = e["to_id"] if e["from_id"] == node_id else e["from_id"]
            direction = "out" if e["from_id"] == node_id else "in"
            rels.append({"relation": e["rel"], "direction": direction, "confidence": e["confidence"],
                         "provenance": e["provenance"], "node": _node(conn, other_id)})
        return {"node": node, "relationships": rels, "count": len(rels)}
    finally:
        conn.close()


def _find_node(conn, entity_type, canonical):
    r = conn.execute("SELECT id FROM memory_nodes WHERE type=? AND entity_id=? AND active=1 LIMIT 1",
                     (entity_type, canonical)).fetchone()
    return r["id"] if r else None


def page_knowledge(url: str, limit: int = 50) -> dict:
    conn = db.connect()
    try:
        pid = _find_node(conn, "page", url)
    finally:
        conn.close()
    if not pid:
        return {"url": url, "found": False, "note": "Bu URL için graph node yok (crawl/ingest gerekli)."}
    rel = entity_relationships(pid, limit)
    targets = [r["node"] for r in rel["relationships"] if r["relation"] == "TARGETS"]
    queries = [r["node"] for r in rel["relationships"] if r["relation"] == "RECEIVES_TRAFFIC"]
    return {"url": url, "found": True, "targets_keywords": targets, "receives_queries": queries,
            "all_relationships": rel["relationships"]}


def keyword_knowledge(keyword: str, limit: int = 50) -> dict:
    conn = db.connect()
    try:
        kid = _find_node(conn, "keyword", keyword)
    finally:
        conn.close()
    if not kid:
        return {"keyword": keyword, "found": False, "note": "Bu keyword için graph node yok."}
    rel = entity_relationships(kid, limit)
    pages = [r["node"] for r in rel["relationships"] if r["relation"] == "TARGETS"]
    intents = [r["node"] for r in rel["relationships"] if r["relation"] == "HAS_INTENT"]
    return {"keyword": keyword, "found": True, "targeted_by_pages": pages, "intents": intents,
            "all_relationships": rel["relationships"]}


def overview() -> dict:
    conn = db.connect()
    try:
        by_type = {r["type"]: r["c"] for r in conn.execute(
            "SELECT type, count(*) c FROM memory_nodes WHERE active=1 GROUP BY type").fetchall()}
        total_nodes = conn.execute("SELECT count(*) FROM memory_nodes WHERE active=1").fetchone()[0]
        total_edges = conn.execute("SELECT count(*) FROM memory_edges WHERE active=1").fetchone()[0]
        by_rel = {r["rel"]: r["c"] for r in conn.execute(
            "SELECT rel, count(*) c FROM memory_edges WHERE active=1 GROUP BY rel").fetchall()}
        # orphan: aktif ama hiç aktif edge'i olmayan node
        orphans = conn.execute(
            "SELECT count(*) FROM memory_nodes n WHERE n.active=1 AND NOT EXISTS "
            "(SELECT 1 FROM memory_edges e WHERE e.active=1 AND (e.from_id=n.id OR e.to_id=n.id))").fetchone()[0]
        return {"nodes": total_nodes, "edges": total_edges, "nodes_by_type": by_type,
                "edges_by_relation": by_rel, "orphan_nodes": orphans}
    finally:
        conn.close()
