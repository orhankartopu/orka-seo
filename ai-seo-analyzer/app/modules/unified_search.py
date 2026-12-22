"""Unified Search: iki projedeki bilgileri tek aramada bulur.

SEO tarafi: SQLite tablolarinda anahtar kelime aramasi. Knowledge base (RAG) icin
LACC'in /rag/search ucu cagrilir (erisilemezse atlanir). Gercek verilerden sonuc.
"""

from __future__ import annotations

from datetime import datetime, timezone

import httpx

from .. import db
from . import bridge_auth

LACC_URL = "http://127.0.0.1:8000"

# (tablo, baslik_kolonu, tip, ek_kolon)
SOURCES = [
    ("seo_tasks", "title", "SEO Task", "id"),
    ("content_documents", "title", "Content", "id"),
    ("pages", "url", "URL", "url"),
    ("opportunities", "title", "Opportunity", "id"),
    ("agent_runs", "task", "Agent Run", "id"),
    ("agent_workflows", "goal", "Workflow", "id"),
    ("experiments", "name", "Experiment", "id"),
    ("automation_rules_v2", "name", "Automation Rule", "id"),
    ("notifications", "title", "Notification", "id"),
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def search(query: str, limit_per: int = 6) -> dict:
    q = f"%{query.lower()}%"
    results = []
    conn = db.connect()
    try:
        for table, col, typ, idcol in SOURCES:
            try:
                rows = conn.execute(
                    f"SELECT {idcol} AS ref, {col} AS title FROM {table} "
                    f"WHERE LOWER({col}) LIKE ? LIMIT ?", (q, limit_per)).fetchall()
            except Exception:
                continue
            for r in rows:
                if r["title"]:
                    results.append({"type": typ, "title": str(r["title"])[:120],
                                    "ref": str(r["ref"]), "source": "ai-seo-analyzer"})
        # sorgular (search_console)
        try:
            for r in conn.execute("SELECT DISTINCT query FROM search_console WHERE LOWER(query) LIKE ? LIMIT ?",
                                  (q, limit_per)).fetchall():
                results.append({"type": "Keyword", "title": r[0], "ref": r[0], "source": "ai-seo-analyzer"})
        except Exception:
            pass
        conn.execute("INSERT INTO search_history(query,results,created_at) VALUES (?,?,?)",
                     (query, len(results), _now()))
        conn.commit()
    finally:
        conn.close()
    return {"query": query, "count": len(results), "results": results}


async def search_all(query: str) -> dict:
    """SEO + (erisilebiliyorsa) LACC bilgi tabani."""
    base = search(query)
    kb = []
    try:
        async with httpx.AsyncClient(timeout=6) as c:
            r = await c.post(f"{LACC_URL}/rag/search", json={"query": query, "k": 4},
                             headers=bridge_auth.outgoing_headers())
            if r.status_code < 400:
                for h in r.json():
                    kb.append({"type": "Knowledge", "title": f"{h['document']} — {h.get('section') or ''}",
                               "ref": h["document_id"], "source": "local-ai-control-center",
                               "score": h.get("score")})
    except httpx.HTTPError:
        pass
    base["results"] = base["results"] + kb
    base["count"] = len(base["results"])
    base["knowledge_base"] = len(kb)
    base["lacc_reachable"] = bool(kb) or None
    return base


def history(limit: int = 15) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT query, results, created_at FROM search_history ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()
