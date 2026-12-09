"""Web yonetim arayuzu: /ui tek sayfa uygulamasini sunar (ek frontend teknolojisi yok)."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["ui"])
_INDEX = Path(__file__).resolve().parent / "index.html"


@router.get("/ui", response_class=HTMLResponse)
async def ui() -> str:
    return _INDEX.read_text(encoding="utf-8")
