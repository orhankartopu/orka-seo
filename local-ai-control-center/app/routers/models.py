"""Model endpoint'leri: listele, aktif model, bilgi, degistir."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..engine.core import engine
from ..ollama_client import OllamaError
from ..schemas import ModelSelect

router = APIRouter(prefix="/models", tags=["models"])


@router.get("")
async def list_models() -> list[dict]:
    try:
        return await engine.models.list_models()
    except OllamaError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/active")
async def active_model() -> dict:
    return {"active": engine.models.get_active()}


@router.post("/active")
async def set_active(req: ModelSelect) -> dict:
    try:
        active = await engine.models.set_active(req.model)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OllamaError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"active": active}


@router.get("/info")
async def model_info(model: str | None = None) -> dict:
    try:
        return await engine.models.model_info(model)
    except OllamaError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
