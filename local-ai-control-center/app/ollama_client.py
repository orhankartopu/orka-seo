"""Ollama yerel sunucusuyla konusan istemci.

Tum cagirilar yerel Ollama'ya (varsayilan 127.0.0.1:11434) gider. Dis/bulut AI yok.
chat() metin + meta (sure, token sayilari) doner.
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass

import httpx

from .config import settings


class OllamaError(RuntimeError):
    """Ollama'ya ulasilamadiginda veya hatali yanit dondugunde."""


# Phase 27 (C): sınırlı eşzamanlılık. Ollama tek GPU modelinde üretimi zaten SERİLEŞTİRİR; M3/16GB'de
# sınırsız eşzamanlı istek + qwen⇄nomic bellek-baskısı reload'u 120s timeout'a yol açıyordu. Bu semafor
# model çağrılarını kontrollü serileştirir (varsayılan 1) → thrash yerine düzgün kuyruk. Kök-neden çözümü;
# timeout'u yükseltmek DEĞİL. LACC_OLLAMA_CONCURRENCY ile ayarlanır.
_MODEL_CONCURRENCY = max(1, int(os.getenv("LACC_OLLAMA_CONCURRENCY", "1")))
_model_sem = asyncio.Semaphore(_MODEL_CONCURRENCY)


@dataclass
class ChatResult:
    content: str
    model: str
    duration_ms: float
    tokens_prompt: int
    tokens_completion: int


class OllamaClient:
    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or settings.OLLAMA_URL).rstrip("/")
        self.timeout = settings.REQUEST_TIMEOUT

    async def version(self) -> str:
        try:
            async with httpx.AsyncClient(timeout=10, trust_env=False) as client:
                r = await client.get(f"{self.base_url}/api/version")
                r.raise_for_status()
                return r.json().get("version", "bilinmiyor")
        except httpx.HTTPError as exc:
            raise OllamaError(f"Ollama sunucusuna ulasilamadi: {exc}") from exc

    async def list_models(self) -> list[dict]:
        try:
            async with httpx.AsyncClient(timeout=10, trust_env=False) as client:
                r = await client.get(f"{self.base_url}/api/tags")
                r.raise_for_status()
                return r.json().get("models", [])
        except httpx.HTTPError as exc:
            raise OllamaError(f"Model listesi alinamadi: {exc}") from exc

    async def model_names(self) -> list[str]:
        return [m.get("name", "") for m in await self.list_models()]

    async def model_available(self, model: str) -> bool:
        base = model.split(":")[0]
        return any(n == model or n.split(":")[0] == base for n in await self.model_names())

    async def show_model(self, model: str) -> dict:
        try:
            async with httpx.AsyncClient(timeout=15, trust_env=False) as client:
                r = await client.post(f"{self.base_url}/api/show", json={"model": model})
                r.raise_for_status()
                data = r.json()
        except httpx.HTTPError as exc:
            raise OllamaError(f"Model bilgisi alinamadi: {exc}") from exc
        details = data.get("details", {})
        return {
            "model": model,
            "family": details.get("family"),
            "parameter_size": details.get("parameter_size"),
            "quantization": details.get("quantization_level"),
        }

    async def chat(self, message: str, model: str, system: str | None = None,
                   options: dict | None = None) -> ChatResult:
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": message})
        return await self.chat_messages(messages, model, options=options)

    async def chat_messages(self, messages: list[dict[str, str]], model: str,
                            options: dict | None = None) -> ChatResult:
        payload = {"model": model, "messages": messages, "stream": False}
        if options:  # Mission 43: num_ctx/temperature/num_predict vb. (verilmezse Ollama varsayılanı)
            opts = dict(options)
            ka = opts.pop("keep_alive", None)  # keep_alive Ollama'da üst-düzey alandır, options içinde değil
            if ka is not None:
                payload["keep_alive"] = ka
            if opts:
                payload["options"] = opts
        try:
            async with _model_sem:  # kontrollü serileştirme (thrash önleme)
                async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
                    r = await client.post(f"{self.base_url}/api/chat", json=payload)
                    r.raise_for_status()
                    data = r.json()
        except httpx.HTTPError as exc:
            raise OllamaError(f"Model cagrisi basarisiz: {exc}") from exc

        content = (data.get("message") or {}).get("content", "").strip()
        if not content:
            raise OllamaError("Model bos yanit dondurdu.")
        return ChatResult(
            content=content,
            model=model,
            duration_ms=round(data.get("total_duration", 0) / 1e6, 1),
            tokens_prompt=data.get("prompt_eval_count", 0),
            tokens_completion=data.get("eval_count", 0),
        )

    async def embed(self, text: str, model: str) -> list[float]:
        """Yerel embedding modeliyle metin vektoru (dis API yok)."""
        try:
            async with _model_sem:  # kontrollü serileştirme (thrash önleme)
                async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
                    r = await client.post(f"{self.base_url}/api/embeddings",
                                          json={"model": model, "prompt": text})
                    r.raise_for_status()
                    data = r.json()
        except httpx.HTTPError as exc:
            raise OllamaError(f"Embedding cagrisi basarisiz: {exc}") from exc
        vec = data.get("embedding")
        if not vec:
            raise OllamaError("Embedding modeli bos vektor dondurdu.")
        return vec
