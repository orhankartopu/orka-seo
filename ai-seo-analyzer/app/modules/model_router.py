"""ORACLE ONE — Local AI Model Router. Harici AI API YOK; yalnız yerel Ollama.

Görev türüne göre yerel model seçer. Model yoksa OTOMATİK İNDİRMEZ — mevcut modele düşer ve bunu
dürüstçe bildirir. Model başarısız olursa sahte başarı üretmez (ok=False döner).
MacBook Air M3 16GB: eşzamanlı inference yapılmaz; aşamalar sıralı çağrılır.
"""
from __future__ import annotations

import asyncio

import httpx

from ..config import settings
from .. import ollama_client

# Model çağrı kuyruğu: aynı anda yalnız 1 yerel inference (M3 16GB; kaynak sınırı + global MODEL override güvenliği).
_MODEL_LOCK = asyncio.Lock()

# Görev türü → tercih sırası (yerel modeller). İlk MEVCUT olan seçilir; indirme YOK.
TASK_PREFERENCES = {
    "fast_classification": ["qwen2.5:3b", "llama3.2:3b", "phi3:mini"],
    "context_summarization": ["qwen2.5:3b", "llama3.1:8b"],
    "strategic_reasoning": ["qwen2.5:7b", "llama3.1:8b", "qwen2.5:3b"],
    "debate": ["qwen2.5:7b", "llama3.1:8b", "qwen2.5:3b"],
    "evidence_analysis": ["qwen2.5:7b", "qwen2.5:3b"],
    "final_synthesis": ["qwen2.5:7b", "llama3.1:8b", "qwen2.5:3b"],
}
_DEFAULT = settings.MODEL  # qwen2.5:3b


def available_models() -> dict:
    """Yerel Ollama'daki modelleri listeler. Ollama kapalıysa DÜRÜST hata döner (sahte liste yok)."""
    try:
        r = httpx.get(f"{settings.OLLAMA_URL}/api/tags", timeout=5.0, trust_env=False)
        r.raise_for_status()
        tags = [m.get("name") for m in r.json().get("models", [])]
        return {"ok": True, "models": tags, "default": _DEFAULT}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "models": [], "default": _DEFAULT}


def route(task: str, *, installed: list[str] | None = None) -> dict:
    """Görev için model seçer. Tercih edilen yoksa mevcut default'a düşer ve downgrade=True işaretler."""
    prefs = TASK_PREFERENCES.get(task, [_DEFAULT])
    if installed is None:
        info = available_models()
        installed = info.get("models", [])
    chosen = next((m for m in prefs if m in installed), None)
    if chosen:
        return {"task": task, "model": chosen, "downgrade": chosen != prefs[0], "preferred": prefs[0]}
    # Hiçbir tercih yüklü değil → default'a düş (indirme YOK)
    fallback = _DEFAULT if (not installed or _DEFAULT in installed) else (installed[0] if installed else _DEFAULT)
    return {"task": task, "model": fallback, "downgrade": True, "preferred": prefs[0],
            "note": "Tercih edilen model yüklü değil; otomatik indirme yapılmaz."}


async def reason(prompt: str, *, system: str | None = None, task: str = "strategic_reasoning",
                 installed: list[str] | None = None) -> dict:
    """Yerel modelle muhakeme. Başarısızlıkta ok=False (sahte başarı YOK). Model adını settings üzerinden kullanır."""
    r = route(task, installed=installed)
    # Kuyruk: eşzamanlı inference engellenir (kaynak sınırı + global MODEL override yarış koşulu önlenir).
    async with _MODEL_LOCK:
        try:
            orig = settings.MODEL
            try:
                settings.MODEL = r["model"]
                meta = await ollama_client.chat_meta(prompt, system)
            finally:
                settings.MODEL = orig
            return {"ok": True, "text": meta["text"], "model": meta["model"],
                    "duration_ms": meta["duration_ms"], "tokens": meta.get("tokens"),
                    "routing": r}
        except ollama_client.OllamaError as exc:
            return {"ok": False, "error": str(exc), "model": r["model"], "routing": r}
        except Exception as exc:
            return {"ok": False, "error": f"beklenmeyen: {exc}", "model": r["model"], "routing": r}


def recommend_upgrade(installed: list[str] | None = None) -> dict:
    """Daha güçlü yerel model ÖNERİR ama indirmez. Kullanıcı onayı gerektiğini belirtir."""
    if installed is None:
        installed = available_models().get("models", [])
    has_7b = any("7b" in m or "8b" in m for m in installed)
    if has_7b:
        return {"upgrade_needed": False, "note": "Stratejik muhakeme için yeterli yerel model mevcut."}
    return {"upgrade_needed": True, "suggestion": "qwen2.5:7b (Türkçe stratejik muhakeme için)",
            "action_required": "Kullanıcı onayıyla `ollama pull qwen2.5:7b` — otomatik indirilmez.",
            "ram_note": "7B model ~5-6GB RAM; M3 16GB'de tek seferde bir model."}
