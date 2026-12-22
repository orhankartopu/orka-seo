"""Sistem endpoint'leri: kok bilgi ve saglik kontrolu."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from .. import net_security as netsec
from ..engine.core import engine
from ..ollama_client import OllamaError
from ..schemas import HealthResponse

router = APIRouter(tags=["system"])


@router.get("/")
async def root(request: Request) -> dict:
    ip = request.client.host if request.client else None
    local = netsec.is_loopback(ip) and netsec.local_authorized(request.headers, request.cookies, request.method)
    if not local and not netsec.verify_token(request.headers.get("X-Device-Token")):
        return {"service": "local-ai-control-center"}
    return {
        "service": "local-ai-control-center",
        "model": engine.models.get_active(),
        "ui": "/ui",
        "endpoints": ["/health", "/chat", "/agent", "/conversations", "/tools",
                      "/models", "/tasks", "/memory", "/history", "/docs"],
    }


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    model = engine.models.get_active()
    try:
        version = await engine.client.version()
        available = await engine.client.model_available(model)
    except OllamaError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return HealthResponse(
        status="ok" if available else "model_eksik",
        ollama=version, model=model, model_available=available,
    )
