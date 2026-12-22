"""Yerel Ollama istemcisi (SEO icgorusu icin). Dis AI yok; yalnizca yerel model.

Gercek SEO verisi Claude Code'a gonderilmez; yalnizca yerel modele ozet veri sunulur.
"""

from __future__ import annotations

import httpx

from .config import settings
from .modules.redact import UNTRUSTED_RULE


class OllamaError(RuntimeError):
    pass


async def chat_meta(prompt: str, system: str | None = None) -> dict:
    """Yerel modele sor; metin + sure/token meta doner."""
    messages = []
    if system:
        messages.append({"role": "system", "content": f"{system}\n{UNTRUSTED_RULE}"})
    messages.append({"role": "user", "content": prompt})
    payload = {"model": settings.MODEL, "messages": messages, "stream": False}
    try:
        async with httpx.AsyncClient(timeout=settings.REQUEST_TIMEOUT, trust_env=False) as client:
            r = await client.post(f"{settings.OLLAMA_URL}/api/chat", json=payload)
            r.raise_for_status()
            data = r.json()
            content = (data.get("message") or {}).get("content", "").strip()
    except (ValueError, AttributeError) as exc:
        raise OllamaError("Model gecersiz yanit dondurdu.") from exc
    except httpx.HTTPError as exc:
        raise OllamaError(f"Yerel model cagrisi basarisiz: {exc}") from exc
    if not content:
        raise OllamaError("Model bos yanit dondurdu.")
    return {"text": content, "duration_ms": round(data.get("total_duration", 0) / 1e6, 1),
            "tokens": data.get("eval_count", 0), "model": settings.MODEL}


async def summarize(prompt: str, system: str | None = None) -> str:
    return (await chat_meta(prompt, system))["text"]
