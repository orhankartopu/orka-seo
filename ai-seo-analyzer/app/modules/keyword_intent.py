"""Phase 29 Stage 3 — Keyword & Intent Intelligence 2.0.

keywords2.py'yi KORUR (eski API bozulmaz); bu modül daha doğru, kanıtlı ve belirsizlik-bilinçli
intent sınıflandırması, çok-sinyalli clustering ve risk-seviyeli cannibalization sağlar.

İlkeler:
- Deterministik-öncelik: intent sınıflandırması KURAL tabanlıdır (TR+EN), LLM gerektirmez.
- Semantic sinyal (clustering) bge-m3 embedding ile OPSİYONELDİR; Ollama kapalıysa lexical'e düşer.
- Veri yoksa uydurma yok: INSUFFICIENT_DATA / düşük confidence + uncertainty.
- Her sınıflandırmanın kaynağı (source) ve kanıtı (evidence) kaydedilir.
"""
from __future__ import annotations

import re
from . import text

INTENTS = ["informational", "navigational", "commercial_investigation", "transactional", "local", "mixed"]

# Deterministik sinyaller (folded metin üzerinde). Raw-substring + token birlikte kullanılır.
_SIG_SUBSTR = {
    "informational": ["nedir", "ne demek", "nasil", "neden", " niye", "rehber", "ornek", "ipucu",
                      "ayarlari", "ayari", "what is", "how to", "how do", "guide", "tutorial", "why ",
                      "meaning", "definition", "ogren"],
    "commercial_investigation": ["fiyat", "ucret", "pricing", "price", "cost", "en iyi", "best ",
                                 "karsilastirma", " vs ", " mi ", " mu ", " mi?", "comparison", "review",
                                 "inceleme", "araclari", "araci", "tools", "alternatif", "alternative",
                                 "top 10", "hangisi"],
    "transactional": ["satin al", "satinal", " satin", "buy ", "order ", "siparis", "abonelik",
                      "subscription", "subscribe", "checkout", "sepete", "satis", "indirim kodu", "demo al"],
    "navigational": ["login", "giris", "sign in", "signin", "sign-in", "oturum", "panel", "dashboard",
                     "console", "hesabim", "account", "portal"],
    "local": ["yakinimda", "yakinimdaki", "near me", "nearby", "cevremde",
              "istanbul", "ankara", "izmir", "bursa", "antalya", "new york", "london", "berlin",
              " ajansi", " ajans", "agency", " sehir"],
}
_BRAND_TOKENS = {"orhan", "kartopu"}  # site sahibi markası → navigational sinyali


def _score_intents(query: str) -> dict:
    f = " " + text.fold(query) + " "
    toks = text.tokens(query)
    scores = {k: 0.0 for k in INTENTS if k != "mixed"}
    evidence = {k: [] for k in scores}
    for intent, pats in _SIG_SUBSTR.items():
        for p in pats:
            if p in f:
                scores[intent] += 1.0
                evidence[intent].append(p.strip())
    # marka → navigational (sorgu çoğunlukla markadan ibaretse güçlü)
    if toks & _BRAND_TOKENS:
        scores["navigational"] += 1.0
        evidence["navigational"].append("brand")
    return scores, evidence


def classify_intent(query: str) -> dict:
    """5-sınıf + mixed. dominant/secondary/confidence/evidence/uncertainty/source/distribution döner.
    Deterministik; kaynaksız kesin iddia yok."""
    scores, evidence = _score_intents(query)
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    top_intent, top_score = ranked[0]
    second_intent, second_score = ranked[1]
    total = sum(scores.values())
    if top_score == 0:
        # hiç sinyal yok → mixed (belirsiz); kesin sınıf iddia etme
        return {"dominant_intent": "mixed", "secondary_intent": None, "confidence": 0.3,
                "evidence": [], "uncertainty": "Belirgin niyet sinyali yok; karma/belirsiz.",
                "source": "deterministic_rules", "intent_distribution": {}}
    # mixed: ilk iki sınıf da sinyal almış ve yakınsa
    mixed = second_score > 0 and (top_score - second_score) < 1.0 and top_intent != second_intent
    dist = {k: round(v / total, 2) for k, v in scores.items() if v > 0}
    if mixed:
        conf = 0.5
        unc = (f"Birden fazla baskın niyet ({top_intent}+{second_intent}); "
               f"tek sınıfa indirgemek belirsiz.")
        return {"dominant_intent": top_intent, "secondary_intent": second_intent, "confidence": conf,
                "evidence": sorted(set(evidence[top_intent] + evidence[second_intent])),
                "uncertainty": unc, "source": "deterministic_rules", "intent_distribution": dist,
                "mixed": True}
    conf = 0.85 if top_score >= 2 else 0.65
    unc = None if top_score >= 2 else "Tek sinyale dayanıyor; orta güven."
    return {"dominant_intent": top_intent,
            "secondary_intent": second_intent if second_score > 0 else None,
            "confidence": conf, "evidence": sorted(set(evidence[top_intent])),
            "uncertainty": unc, "source": "deterministic_rules", "intent_distribution": dist}


# ---------- clustering 2.0 ----------
def _char_ngrams(s: str, n: int = 3) -> set[str]:
    f = text.fold(s).replace(" ", "")
    return {f[i:i + n] for i in range(len(f) - n + 1)} if len(f) >= n else {f}


def _ngram_sim(a: str, b: str) -> float:
    na, nb = _char_ngrams(a), _char_ngrams(b)
    if not na or not nb:
        return 0.0
    return len(na & nb) / len(na | nb)


def _token_sim(a: str, b: str) -> float:
    return text.overlap(a, b)


def _embed_batch(queries: list[str]) -> list | None:
    """bge-m3 embedding (Ollama); erişilemezse None (fallback). Küçük liste için tek geçiş."""
    try:
        import httpx
        from ..config import settings
        vecs = []
        with httpx.Client(timeout=15, trust_env=False) as c:
            for q in queries:
                r = c.post(f"{settings.OLLAMA_URL}/api/embeddings", json={"model": "bge-m3", "prompt": q})
                r.raise_for_status()
                v = r.json().get("embedding")
                if not v:
                    return None
                vecs.append(v)
        return vecs
    except Exception:
        return None


def _cosine(a, b) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    import math
    s = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return s / (na * nb)


def cluster_queries(items: list[dict], *, use_semantic: bool = True, sim_threshold: float = 0.7) -> list[int]:
    """items: [{"query": ...}]. Çok-sinyalli greedy clustering: AYNI/UYUMLU intent ZORUNLU +
    (lexical token, char-ngram, opsiyonel semantic) en yüksek benzerlik eşiği. cluster id listesi döner
    (girdiyle aynı sırada). Embedding yalnızca kelime benzerliği başına değil, intent uyumuyla BİRLİKTE
    kullanılır (embedding tek başına aynı amaç kanıtı sayılmaz)."""
    queries = [it["query"] for it in items]
    n = len(queries)
    intents = [classify_intent(q)["dominant_intent"] for q in queries]
    emb = _embed_batch(queries) if use_semantic else None
    assigned = [None] * n
    cid = 0
    order = sorted(range(n), key=lambda i: -len(queries[i]))  # uzun/bilgi yoğun seed önce
    for i in order:
        if assigned[i] is not None:
            continue
        cid += 1
        assigned[i] = cid
        for j in order:
            if assigned[j] is not None:
                continue
            # intent uyumu ZORUNLU (biri mixed olabilir)
            if not (intents[i] == intents[j] or "mixed" in (intents[i], intents[j])):
                continue
            sim = max(_token_sim(queries[i], queries[j]), _ngram_sim(queries[i], queries[j]))
            if emb is not None:
                sim = max(sim, _cosine(emb[i], emb[j]))
            if sim >= sim_threshold:
                assigned[j] = cid
    return assigned


# ---------- cannibalization 2.0 ----------
def cannibalization_risk(query: str, urls: list[dict]) -> dict:
    """Çok-sinyalli risk. urls: [{"url","intent","clicks","impressions","position"}].
    Sadece aynı sorguya >1 URL = cannibalization DEĞİL. Risk: LOW/MEDIUM/HIGH/INSUFFICIENT_DATA."""
    evidence = []
    if len(urls) <= 1:
        return {"query": query, "competing_urls": [u["url"] for u in urls], "dominant_url": urls[0]["url"] if urls else None,
                "risk_level": "LOW", "confidence": 0.8, "evidence": ["tek URL — rekabet yok"],
                "observation_window": "single_snapshot", "recommended_action": "yok", "uncertainty": None}
    total_impr = sum(u.get("impressions", 0) for u in urls)
    total_clicks = sum(u.get("clicks", 0) for u in urls)
    # veri yetersizliği: çok düşük gösterim/tık → kesin karar verme
    if total_impr < 50 or total_clicks == 0:
        return {"query": query, "competing_urls": [u["url"] for u in urls],
                "dominant_url": None, "risk_level": "INSUFFICIENT_DATA", "confidence": 0.3,
                "evidence": [f"toplam gösterim {total_impr}, tık {total_clicks} — kesin karar için yetersiz"],
                "observation_window": "single_snapshot",
                "recommended_action": "daha uzun gözlem/daha fazla veri topla",
                "uncertainty": "Tek anlık görüntü + düşük hacim; neden-sonuç çıkarılamaz."}
    dominant = max(urls, key=lambda u: (u.get("clicks", 0), u.get("impressions", 0)))
    intents = {u.get("intent") for u in urls if u.get("intent")}
    same_intent = len(intents) <= 1
    if same_intent:
        evidence.append("URL'ler aynı arama niyetini hedefliyor")
        risk = "HIGH"
        conf = 0.7
        action = f"Birincil URL ({dominant['url']}) belirle; diğerlerini birleştir/yönlendir veya farklılaştır."
    else:
        evidence.append(f"URL'ler FARKLI niyet taşıyor ({sorted(intents)}) — genelde gerçek cannibalization değil")
        risk = "MEDIUM"
        conf = 0.5
        action = "Niyet ayrışması olabilir; sayfaları niyete göre ayrıştır, aceleci birleştirme yapma."
    evidence.append(f"{len(urls)} URL aynı sorguda; toplam gösterim {total_impr}")
    return {"query": query, "competing_urls": [u["url"] for u in urls], "dominant_url": dominant["url"],
            "risk_level": risk, "confidence": conf, "evidence": evidence,
            "observation_window": "single_snapshot", "recommended_action": action,
            "uncertainty": "Tek Search Console anlık görüntüsü; zaman içi doğrulama önerilir."}
