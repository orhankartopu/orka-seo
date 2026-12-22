"""Cross-project bridge: baska projeden (AI SEO Analyzer) gelen gorevleri kabul eder.

Gorev yerel ajan motoruyla calistirilir; kaynak proje bilgisi korunur. Dis AI yok.
"""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..engine.core import engine
from ..ollama_client import OllamaError
from .. import bridge_auth

router = APIRouter(prefix="/bridge", tags=["bridge"])

SEO_URL = "http://127.0.0.1:8100"


class BridgeTask(BaseModel):
    summary: str = Field(..., min_length=2, max_length=20_000)
    source_project: str = "ai-seo-analyzer"
    task_type: str = "analysis"
    target_agent: str | None = None  # bilgi amacli


@router.get("/ping")
async def ping() -> dict:
    return {"service": "local-ai-control-center", "accepts_tasks": True,
            "model": engine.models.get_active()}


@router.post("/task", dependencies=[Depends(bridge_auth.require_bridge_token)])
async def accept_task(req: BridgeTask) -> dict:
    """Gelen gorevi LACC ajaniyla calistirir, sonucu ve kaynak bilgisini doner.
    Mutasyon ucu: paylasimli X-Bridge-Token gerektirir."""
    prompt = f"[{req.source_project} · {req.task_type}] {req.summary}"
    try:
        # Kopru gorevi web kaynakli metin tasiyabilir: ajan yalniz salt-okuma araci calistirir.
        res = await engine.agent.run_task(prompt, source="bridge", max_level="read")
    except OllamaError as exc:
        raise HTTPException(503, str(exc)) from exc
    return {
        "accepted": True,
        "source_project": req.source_project,
        "task_type": req.task_type,
        "tool_used": res.tool_used,
        "result": res.result,
    }


class ToSeo(BaseModel):
    summary: str = Field(..., min_length=2)
    task_type: str = "seo_analysis"


@router.post("/to-seo")
async def send_to_seo(req: ToSeo) -> dict:
    """LACC -> AI SEO Analyzer gorev gonderir (SEO kapaliysa dayanikli)."""
    try:
        async with httpx.AsyncClient(timeout=180, trust_env=False) as client:
            r = await client.post(f"{SEO_URL}/bridge/accept",
                                  json={"summary": req.summary, "source_project": "local-ai-control-center",
                                        "task_type": req.task_type},
                                  headers=bridge_auth.outgoing_headers())
            r.raise_for_status()
            return {"status": "done", "seo_response": r.json()}
    except httpx.HTTPError as exc:
        return {"status": "offline", "error": f"SEO Analyzer erişilemiyor: {exc}"}
