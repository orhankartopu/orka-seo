"""L5 Decision Simulator — deterministik What-if senaryo karşılaştırma.

Geleceği kesin biliyormuş gibi davranmaz; açıklanabilir, deterministik, gerçek veriye
dayalı skorlama yapar. Monte Carlo yok. Hiçbir gerçek action çalıştırmaz (simülasyon).
Eksik veriyi sıfır kabul etmez; data_quality düşükse belirtir.
"""

from __future__ import annotations

from . import opportunities, content_performance

# Senaryo şablonları: açıklanabilir temel katsayılar (0-100 ölçeğinde niyet)
_SCENARIOS = {
    "optimize_existing": {"name": "Mevcut içerikleri optimize et", "base_impact": 55, "effort_per_unit": 3,
                          "cost": 20, "risk": 15, "reversibility": 90, "horizon": "medium",
                          "depends": ["mevcut sayfalar", "Search Console verisi"]},
    "new_content": {"name": "Yeni keyword cluster için içerik üret", "base_impact": 65, "effort_per_unit": 8,
                    "cost": 50, "risk": 35, "reversibility": 60, "horizon": "long",
                    "depends": ["içerik üretimi", "yeni keyword araştırması"]},
    "internal_linking": {"name": "İç linkleme + topical authority", "base_impact": 45, "effort_per_unit": 2,
                         "cost": 10, "risk": 10, "reversibility": 95, "horizon": "medium",
                         "depends": ["mevcut içerik ağı"]},
    "hybrid": {"name": "Hibrit (optimize + seçili yeni içerik + linkleme)", "base_impact": 70, "effort_per_unit": 5,
               "cost": 35, "risk": 25, "reversibility": 75, "horizon": "long",
               "depends": ["dengeli kaynak dağılımı"]},
}

_WEIGHTS = {"impact": 0.4, "confidence": 0.2, "effort": 0.15, "risk": 0.15, "reversibility": 0.1}


def _data_quality() -> tuple[str, float]:
    """Gerçek veri yoğunluğu → senaryo güveni çarpanı."""
    opp = len(opportunities.list_opportunities("inbox"))
    try:
        ci = len(content_performance.intelligence().get("items", []))
    except Exception:
        ci = 0
    if opp + ci >= 8:
        return "high", 1.0
    if opp + ci >= 3:
        return "medium", 0.8
    return "low", 0.55


def simulate(variables: dict | None = None) -> dict:
    """Tüm senaryoları verilen değişkenlerle deterministik puanlar ve karşılaştırır."""
    v = variables or {}
    units = max(int(v.get("content_count", 10)), 1)      # kaç sayfa/içerik
    hours = max(float(v.get("hours", 20)), 1)            # ayrılan efor
    horizon_days = int(v.get("horizon_days", 30))
    dq_label, dq_mult = _data_quality()

    scenarios = []
    for key, s in _SCENARIOS.items():
        # efor: birim başına efor × units, mevcut saatle normalize (kapasite baskısı)
        effort_needed = s["effort_per_unit"] * units
        capacity_ratio = min(hours / effort_needed, 1.0) if effort_needed else 1.0
        effort_score = round(min(effort_needed / max(hours, 1) * 20, 100), 1)  # yüksek = zor
        # etki: temel etki × kapasite × horizon faktörü × veri kalitesi
        horizon_factor = min(horizon_days / 30, 1.5)
        impact = round(s["base_impact"] * (0.6 + 0.4 * capacity_ratio) * min(horizon_factor, 1.3), 1)
        confidence = round(min(s["base_impact"] / 100 * dq_mult, 0.85), 2)
        # ağırlıklı skor (effort ve risk skoru düşürür)
        score = round(_WEIGHTS["impact"] * impact + _WEIGHTS["confidence"] * confidence * 100
                      + _WEIGHTS["effort"] * (100 - effort_score) + _WEIGHTS["risk"] * (100 - s["risk"])
                      + _WEIGHTS["reversibility"] * s["reversibility"], 1)
        # vaka bantları (confidence'tan deterministik)
        band = (1 - confidence) * impact * 0.5
        scenarios.append({
            "key": key, "name": s["name"], "horizon": s["horizon"],
            "expected_impact": impact, "base_case": impact,
            "best_case": round(impact + band, 1), "worst_case": round(max(impact - band, 0), 1),
            "effort_score": effort_score, "effort_hours_needed": round(effort_needed, 1),
            "cost": s["cost"], "risk": s["risk"], "reversibility": s["reversibility"],
            "confidence": confidence, "dependencies": s["depends"], "score": score,
        })
    scenarios.sort(key=lambda x: -x["score"])
    best = scenarios[0]
    runner = scenarios[1] if len(scenarios) > 1 else None
    return {
        "variables": {"content_count": units, "hours": hours, "horizon_days": horizon_days},
        "data_quality": dq_label,
        "scenarios": scenarios,
        "recommended": best["key"],
        "why_preferred": f"{best['name']} en yüksek ağırlıklı skoru aldı (etki/efor/risk/geri-alınabilirlik dengesi).",
        "what_could_change": ("Daha fazla saat ayrılırsa yeni-içerik senaryosu öne geçebilir; "
                              "veri kalitesi düşük olduğundan güven sınırlı." if runner else "Tek senaryo."),
        "note": "Deterministik tahmindir, garanti değildir. Senaryo seçmek action çalıştırmaz.",
        "deterministic": True,
    }
