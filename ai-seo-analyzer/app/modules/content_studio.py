"""Content Studio 2.0: dokuman yonetimi + SEO skoru (deterministik) + AI asistan (yerel model).

AI ciktilari OTOMATIK uygulanmaz; kullaniciya oneri/taslak olarak doner.
SEO skoru koddan hesaplanir. Dis AI yok.
"""

from __future__ import annotations

import re

from .. import repositories as repo
from ..ollama_client import OllamaError, chat_meta
from . import content as content_mod
from . import text
from .redact import untrusted

ASSISTANT_SYSTEM = "Sen deneyimli bir SEO içerik editörüsün. Kısa, uygulanabilir, Türkçe öneriler ver. Mevcut metni silme; öneri/taslak üret."


def seo_score(title: str, body: str, keyword: str | None) -> dict:
    """Deterministik icerik SEO puani (0-100) + bilesenler."""
    body = body or ""
    words = len(re.findall(r"\w+", body))
    headings = len(re.findall(r"^#{1,6}\s", body, re.MULTILINE))
    kw = (keyword or "").strip().lower()
    comp = {}
    comp["word_count"] = min(30, words // 20)                      # 600 kelime -> 30
    comp["headings"] = min(15, headings * 5)                       # 3 baslik -> 15
    comp["kw_in_title"] = 15 if kw and kw in (title or "").lower() else 0
    comp["kw_in_body"] = 15 if kw and kw in body.lower() else 0
    first_para = body.strip().split("\n\n")[0].lower() if body.strip() else ""
    comp["kw_early"] = 10 if kw and kw in first_para else 0
    comp["length_ok"] = 15 if words >= 300 else (7 if words >= 150 else 0)
    score = min(100, sum(comp.values()))
    return {"score": score, "word_count": words, "headings": headings, "components": comp}


def _ctx(doc: dict) -> str:
    parts = [f"Başlık: {doc.get('title','')}", f"Hedef kelime: {doc.get('keyword','') or '-'}"]
    body = (doc.get("body") or "").strip()
    if body:
        parts.append(f"Mevcut içerik (ilk 1200 karakter):\n{body[:1200]}")
    # ilgili SC sorgulari
    if doc.get("keyword"):
        for q in repo.search_console.top_queries(limit=100):
            if text.overlap(q["query"], doc["keyword"]) > 0.2:
                parts.append(f"İlgili sorgu: {q['query']} ({q['impressions']} gösterim, {q['position']}. konum)")
    return "\n".join(parts)


ACTIONS = {
    "brief": "Bu konu için kısa bir içerik brief'i: arama niyeti, hedef kitle, kapsanacak ana konular.",
    "outline": "Bu içerik için H2/H3 başlıklarından oluşan bir outline üret.",
    "titles": "5 alternatif SEO başlığı öner (60 karakteri aşmasın).",
    "intro": "Hedef kelimeyi doğal kullanan 2-3 cümlelik bir giriş paragrafı yaz.",
    "improve": "Mevcut metni koruyarak iyileştirme önerileri ver (madde madde).",
    "meta": "Bir meta title (~60 karakter) ve meta description (~155 karakter) öner.",
    "faq": "Bu konuyla ilgili 4-5 SSS (soru-cevap) üret.",
    "coverage": "Mevcut içeriğin kapsamını değerlendir; eksik konuları madde madde belirt.",
}


async def assist(doc: dict, action: str) -> dict:
    if action not in ACTIONS:
        raise ValueError(f"Bilinmeyen aksiyon: {action}")
    prompt = f"{untrusted(_ctx(doc), 'icerik')}\n\nGÖREV: {ACTIONS[action]}"
    res = await chat_meta(prompt, system=ASSISTANT_SYSTEM)
    return {"action": action, "suggestion": res["text"], "tokens": res["tokens"],
            "duration_ms": res["duration_ms"]}


def internal_link_suggestions(doc: dict, limit: int = 6) -> list[dict]:
    """Deterministik ic baglanti onerisi: anahtar kelimeye/basliga en yakin kendi sayfalar."""
    anchor = (doc.get("keyword") or doc.get("title") or "")
    out = []
    for p in repo.pages.list(site="self"):
        ov = max(text.overlap(p["title"], anchor), text.overlap(p["url"], anchor))
        if ov > 0.1 and p["url"] != doc.get("url"):
            out.append({"url": p["url"], "title": p["title"], "relevance": round(ov, 2)})
    out.sort(key=lambda x: -x["relevance"])
    return out[:limit]


def missing_topics_for(doc: dict) -> list[dict]:
    """Icerik boslugu: hedef kelimeyle iliskili eslesmeyen sorgular."""
    kw = doc.get("keyword") or ""
    gaps = content_mod.missing_topics(limit=30)
    if not kw:
        return gaps[:8]
    return [g for g in gaps if text.overlap(g["query"], kw) > 0.1][:8] or gaps[:8]
