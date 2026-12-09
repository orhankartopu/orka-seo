"""Ajan endpoint'i: bir gorevi calistir (plan -> arac -> sonuc)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..engine.core import engine
from ..ollama_client import OllamaError
from ..schemas import AgentRequest, AgentResponse

router = APIRouter(tags=["agent"])


@router.post("/agent", response_model=AgentResponse)
async def run_agent(req: AgentRequest) -> AgentResponse:
    try:
        return await engine.agent.run_task(req.task, conversation_id=req.conversation_id)
    except OllamaError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
