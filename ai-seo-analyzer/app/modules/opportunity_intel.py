"""Phase 29 Stage 2 — Opportunity Intelligence 2.0.

Mevcut opportunities motorunu KORUR; üzerine çok-faktörlü, AÇIKLANABİLİR skor + priority + predicted/
actual ayrımı ekler. Yeni opportunity engine DEĞİL. Eksik veri sıfırla gizlenmez (NULL/INSUFFICIENT).
Ağırlıklar konfigüre edilebilir ve her faktörün skora katkısı açıklanır.
"""
from __future__ import annotations

from . import opportunities as opp_mod
from . import keyword_intent

# Konfigüre edilebilir ağırlıklar (toplam 100 referans). Gerekçe doc'ta. Değiştirilebilir.
DEFAULT_WEIGHTS = {
    "traffic_potential": 25,   # gösterim hacmi (gerçek SC)
    "ctr_gap": 20,             # beklenen-gözlenen CTR açığı (pozisyona göre)
    "position": 15,            # 8-20 arası "ulaşılabilir ilk sayfa" bonusu
    "intent_alignment": 15,    # ticari/transactional niyet → iş değeri
    "business_value": 10,      # dönüşüm yakınlığı (intent türevli)
    "ease": 15,                # düşük effort → yüksek katkı
}
# pozisyona göre beklenen CTR (kaba, yaygın SEO eğrisi — tahmin, kesin değil)
_EXPECTED_CTR = [(1, 0.28), (2, 0.15), (3, 0.10), (5, 0.07), (8, 0.04), (10, 0.03), (20, 0.015), (99, 0.005)]


def _expected_ctr(position: float | None) -> float | None:
    if not position:
        return None
    for maxpos, ctr in _EXPECTED_CTR:
        if position <= maxpos:
            return ctr
    return 0.005


def score_opportunity(factors: dict, weights: dict | None = None) -> dict:
    """factors: {impressions, clicks, position, intent, effort}. Eksik faktör skora KATILMAZ ve
    data_completeness'i düşürür (sıfırla gizlenmez). Açıklanabilir skor döner."""
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    impr = factors.get("impressions")
    clicks = factors.get("clicks")
    position = factors.get("position")
    intent = factors.get("intent")
    effort = factors.get("effort")
    contrib, explanation, available, total_factors = {}, [], 0, 6

    if impr is not None:
        tp = min(1.0, impr / 5000.0)
        contrib["traffic_potential"] = round(w["traffic_potential"] * tp, 1)
        explanation.append(f"trafik: {impr} gösterim → {contrib['traffic_potential']}")
        available += 1
    if impr not in (None, 0) and clicks is not None and position is not None:
        cur_ctr = clicks / impr if impr else 0
        exp_ctr = _expected_ctr(position) or 0
        gap = max(0.0, exp_ctr - cur_ctr)
        contrib["ctr_gap"] = round(w["ctr_gap"] * min(1.0, gap / 0.05), 1)
        explanation.append(f"CTR açığı: bekl {exp_ctr:.3f} vs gözl {cur_ctr:.3f} → {contrib['ctr_gap']}")
        available += 1
    if position is not None:
        pb = 1.0 if 8 <= position <= 20 else (0.5 if position <= 30 else 0.1)
        contrib["position"] = round(w["position"] * pb, 1)
        explanation.append(f"pozisyon {position} → {contrib['position']}")
        available += 1
    if intent is not None:
        ia = {"transactional": 1.0, "commercial_investigation": 0.85, "local": 0.7,
              "navigational": 0.3, "informational": 0.4, "mixed": 0.5}.get(intent, 0.5)
        contrib["intent_alignment"] = round(w["intent_alignment"] * ia, 1)
        contrib["business_value"] = round(w["business_value"] * ia, 1)
        explanation.append(f"niyet {intent} → hizalama {contrib['intent_alignment']}, iş değeri {contrib['business_value']}")
        available += 1
    if effort is not None:
        ease = max(0.0, 1.0 - (effort - 1) / 4.0)  # effort 1..5 → 1..0
        contrib["ease"] = round(w["ease"] * ease, 1)
        explanation.append(f"effort {effort} → kolaylık {contrib['ease']}")
        available += 1

    raw = sum(contrib.values())
    # mevcut ağırlıkların payına göre normalize (eksik faktör skoru şişirmesin/söndürmesin)
    used_weight = sum(w[k] for k in ("traffic_potential", "ctr_gap", "position", "intent_alignment",
                                     "business_value", "ease") if k in contrib)
    score = round(100 * raw / used_weight, 1) if used_weight else 0.0
    data_completeness = round(available / total_factors, 2)
    confidence = round(min(0.9, 0.3 + 0.6 * data_completeness), 2)
    return {"score": score, "factor_contributions": contrib, "scoring_explanation": "; ".join(explanation),
            "data_completeness": data_completeness, "confidence": confidence, "weights": w}


def classify_priority(score: float, data_completeness: float, confidence: float) -> str:
    # eksik verili fırsat yüksek skorla yanlış önceliklenmesin
    if data_completeness < 0.4:
        return "INSUFFICIENT_DATA"
    if score >= 80 and confidence >= 0.7:
        return "CRITICAL"
    if score >= 60:
        return "HIGH"
    if score >= 40:
        return "MEDIUM"
    return "LOW"


def predicted_impact(factors: dict) -> dict:
    """TAHMİN (gerçekleşmiş değil). CTR hedefe çıkarsa ek tık tahmini + açık belirsizlik."""
    impr = factors.get("impressions"); clicks = factors.get("clicks"); position = factors.get("position")
    if impr in (None, 0) or position is None:
        return {"type": "predicted", "available": False, "reason": "yetersiz veri",
                "note": "Tahmin için gösterim ve pozisyon gerekli."}
    cur_ctr = (clicks or 0) / impr
    exp_ctr = _expected_ctr(position) or cur_ctr
    gain = max(0, round(impr * max(0.0, exp_ctr - cur_ctr)))
    return {"type": "predicted", "available": True, "metric": "monthly_clicks_gain_estimate",
            "estimated_value": gain, "basis": f"{impr} gösterim × (bekl CTR {exp_ctr:.3f} − gözl {cur_ctr:.3f})",
            "confidence": "low-medium", "window": "~30 gün tahmini",
            "assumptions": ["pozisyon sabit kalır", "gösterim hacmi benzer", "CTR eğrisi yaklaşık"],
            "disclaimer": "TAHMİNDİR; gerçekleşmiş sonuç DEĞİLDİR. Doğrulama için SC zaman-serisi gerekir."}


def analyze(limit: int = 50, weights: dict | None = None) -> dict:
    """Mevcut opportunity queue'yu çok-faktörlü skor + priority + predicted impact ile zenginleştirir."""
    base = opp_mod.list_opportunities(status="inbox")[:limit]
    out = []
    for o in base:
        ev = o.get("evidence") or {}
        obs = ev.get("observed", {}) if isinstance(ev, dict) else {}
        kw = o.get("keywords") or ""
        intent = keyword_intent.classify_intent(kw)["dominant_intent"] if kw else None
        factors = {"impressions": obs.get("impressions"), "clicks": obs.get("clicks"),
                   "position": obs.get("position"), "intent": intent, "effort": o.get("effort")}
        sc = score_opportunity(factors, weights)
        prio = classify_priority(sc["score"], sc["data_completeness"], sc["confidence"])
        out.append({
            "opportunity_id": o["id"], "opportunity_type": o["type"], "target_url": o.get("url"),
            "target_keyword": kw or None, "score": sc["score"], "priority": prio,
            "confidence": sc["confidence"], "data_completeness": sc["data_completeness"],
            "scoring_explanation": sc["scoring_explanation"], "factor_contributions": sc["factor_contributions"],
            "intent": intent,
            # Phase 30 S1: SC kaynak kayıtları (provenance) analiz çıktısına taşınır → izlenebilirlik.
            "evidence": {"observed": obs, "source": "search_console/opportunities",
                         "source_records": ev.get("source_records")},
            "evidence_traceable": bool(ev.get("source_records")),
            "assumptions": ["skor faktörleri mevcut veriyle sınırlı"],
            "risks": (["mevsimsellik/algoritma etkisi ölçülmedi"] if factors["impressions"] else
                      ["veri yetersiz; öncelik düşük tutuldu"]),
            "predicted_impact": predicted_impact(factors),
            "actual_impact": {"status": "OUTCOME_PENDING",
                              "note": "Gerçek ölçüm yok; uygulama + SC zaman-serisi gerekir (Stage 5/6)."},
            "recommended_action": o.get("title"),
            "source_metadata": {"base_source": o.get("source"), "base_score": o.get("score")},
        })
    # priority sıralaması
    rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INSUFFICIENT_DATA": 4}
    out.sort(key=lambda x: (rank.get(x["priority"], 9), -x["score"]))
    by_prio = {}
    for x in out:
        by_prio[x["priority"]] = by_prio.get(x["priority"], 0) + 1
    return {"opportunities": out, "count": len(out), "by_priority": by_prio, "weights": {**DEFAULT_WEIGHTS, **(weights or {})}}
