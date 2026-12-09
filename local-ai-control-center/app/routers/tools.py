"""Arac endpoint'leri: listele ve tek bir araci calistir."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..engine.core import engine
from ..schemas import ToolRunRequest

router = APIRouter(prefix="/tools", tags=["tools"])


@router.get("")
async def list_tools() -> list[dict]:
    return engine.tools.as_dicts()


@router.post("/{name}/run")
async def run_tool(name: str, req: ToolRunRequest) -> dict:
    tool = engine.tools.get(name)
    if not tool:
        raise HTTPException(status_code=404, detail="Arac bulunamadi.")
    try:
        result = tool.run(req.input)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"{type(exc).__name__}: {exc}") from exc
    return {"tool": name, "input": req.input, "result": result}
