"""Unified Monitoring: iki servis + Ollama + veritabani + sistem saglik ozeti.

Olculmeyen metrikler (ornegin bellek) UYDURULMAZ; 'ölçülmüyor' olarak isaretlenir.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import httpx

from .. import db
from .. import repositories as repo
from ..config import settings

LACC_URL = "http://127.0.0.1:8000"


async def _ping(url: str) -> dict:
    t0 = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=4) as client:
            r = await client.get(url)
            return {"up": r.status_code < 500, "status": r.status_code,
                    "ms": round((time.perf_counter() - t0) * 1000, 1)}
    except httpx.HTTPError:
        return {"up": False, "status": None, "ms": None}


async def overview() -> dict:
    # Ollama
    ollama = await _ping(f"{settings.OLLAMA_URL}/api/version")
    ollama_ver = None
    if ollama["up"]:
        try:
            async with httpx.AsyncClient(timeout=4) as c:
                ollama_ver = (await c.get(f"{settings.OLLAMA_URL}/api/version")).json().get("version")
        except httpx.HTTPError:
            pass
    # LACC servisi
    lacc = await _ping(f"{LACC_URL}/health")
    # DB
    db_path = Path(settings.DB_PATH)
    db_size = db_path.stat().st_size if db_path.exists() else 0
    conn = db.connect()
    try:
        counts = {
            "pages": conn.execute("SELECT COUNT(*) FROM pages").fetchone()[0],
            "search_console": conn.execute("SELECT COUNT(*) FROM search_console").fetchone()[0],
            "seo_tasks": conn.execute("SELECT COUNT(*) FROM seo_tasks").fetchone()[0],
            "content_documents": conn.execute("SELECT COUNT(*) FROM content_documents").fetchone()[0],
            "agent_runs": conn.execute("SELECT COUNT(*) FROM agent_runs").fetchone()[0],
            "experiments": conn.execute("SELECT COUNT(*) FROM experiments").fetchone()[0],
        }
        running_tasks = conn.execute("SELECT COUNT(*) FROM seo_tasks WHERE status='in_progress'").fetchone()[0]
        agent_errors = conn.execute("SELECT COUNT(*) FROM agent_runs WHERE status='error'").fetchone()[0]
        avg_agent_ms = conn.execute("SELECT ROUND(AVG(duration_ms),1) FROM agent_runs WHERE duration_ms>0").fetchone()[0]
        active_crawls = conn.execute("SELECT COUNT(*) FROM crawl_jobs WHERE status IN ('running','paused')").fetchone()[0]
    finally:
        conn.close()
    # disk
    du = shutil.disk_usage(str(db_path.parent))
    return {
        "seo_service": {"up": True, "target": settings.TARGET_SITE},
        "lacc_service": {**lacc, "url": LACC_URL},
        "ollama": {**ollama, "version": ollama_ver, "model": settings.MODEL},
        "model_avg_response_ms": avg_agent_ms,
        "task_queue": {"in_progress": running_tasks, "total": counts["seo_tasks"]},
        "agent_errors": agent_errors,
        "active_crawls": active_crawls,
        "database": {"path": db_path.name, "size_kb": round(db_size / 1024, 1), "counts": counts},
        "disk": {"free_gb": round(du.free / 1e9, 1), "total_gb": round(du.total / 1e9, 1)},
        "memory": "ölçülmüyor (psutil kurulu değil)",
    }
