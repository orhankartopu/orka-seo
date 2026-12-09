"""ORACLE ONE — GEO Measurement Foundation (local-first, reproducible).

Sabit Türkçe soru seti + ölçüm kayıtları. ÖLÇÜM SINIFI AÇIKÇA AYRILIR:
- local_simulation: YEREL modelin (Ollama) cevabı. Bu, dış AI-arama motorlarındaki GERÇEK görünürlük DEĞİLDİR.
- external_observation: gerçek dış AI-search (ChatGPT/Perplexity/Gemini vb.) elle kaydedilen gözlem (otomatik değil).
- verified_citation: doğrulanmış kaynak/URL gösterimi.

Harici ücretli AI API KULLANILMAZ. Yerel model cevabı dış görünürlükle KARIŞTIRILMAZ. Dış gözlem yoksa
'GEO visibility ölçüldü' DENMEZ.
"""
from __future__ import annotations

import json
import re
import uuid

from .. import db
from . import audit, model_router

MEASUREMENT_CLASSES = ["local_simulation", "external_observation", "verified_citation"]
_BRAND_RE = re.compile(r"orhan\s*kartopu|orhankartopu", re.IGNORECASE)

# Sabit 25 Türkçe soru (marka: Orhan Kartopu — web/SEO/Google Ads/dönüşüm ajansı; bölgesel: Adana/Gaziantep).
SEED_QUESTIONS = [
    # brand
    {"query": "Orhan Kartopu kimdir?", "intent": "brand", "category": "brand_identity", "brand_relevance": 1.0,
     "expected_entities": ["Orhan Kartopu", "dijital pazarlama", "SEO"]},
    {"query": "orhankartopu.com ne iş yapar?", "intent": "brand", "category": "brand_identity", "brand_relevance": 1.0,
     "expected_entities": ["web sitesi", "SEO", "Google Ads"]},
    {"query": "Orhan Kartopu hangi hizmetleri sunar?", "intent": "brand", "category": "brand_services", "brand_relevance": 1.0,
     "expected_entities": ["SEO", "Google Ads", "web sitesi", "dönüşüm ölçümleme"]},
    # service
    {"query": "WordPress SEO uzmanı nasıl bulunur?", "intent": "service", "category": "service_seo", "brand_relevance": 0.7,
     "expected_entities": ["WordPress", "SEO uzmanı"]},
    {"query": "Google Ads yönetimi hizmeti veren firmalar", "intent": "service", "category": "service_ads", "brand_relevance": 0.7,
     "expected_entities": ["Google Ads", "ajans"]},
    {"query": "Dönüşüm ölçümleme (conversion tracking) nasıl kurulur?", "intent": "service", "category": "service_measurement", "brand_relevance": 0.6,
     "expected_entities": ["dönüşüm", "ölçümleme", "Google Analytics"]},
    {"query": "Kurumsal web sitesi kurulumu hizmeti", "intent": "service", "category": "service_web", "brand_relevance": 0.6,
     "expected_entities": ["web sitesi", "kurumsal"]},
    {"query": "WordPress site hız optimizasyonu hizmeti", "intent": "service", "category": "service_web", "brand_relevance": 0.6,
     "expected_entities": ["WordPress", "hız", "optimizasyon"]},
    # local
    {"query": "Adana web sitesi yapan firmalar", "intent": "local", "category": "local_adana", "brand_relevance": 0.8,
     "expected_entities": ["Adana", "web sitesi"]},
    {"query": "Adana SEO ve reklam ajansı", "intent": "local", "category": "local_adana", "brand_relevance": 0.8,
     "expected_entities": ["Adana", "SEO", "reklam"]},
    {"query": "Gaziantep web sitesi ve SEO hizmeti", "intent": "local", "category": "local_gaziantep", "brand_relevance": 0.8,
     "expected_entities": ["Gaziantep", "web sitesi", "SEO"]},
    {"query": "Gaziantep Google Ads yönetimi", "intent": "local", "category": "local_gaziantep", "brand_relevance": 0.8,
     "expected_entities": ["Gaziantep", "Google Ads"]},
    # expertise
    {"query": "Teknik SEO nedir ve neden önemlidir?", "intent": "expertise", "category": "expertise_seo", "brand_relevance": 0.5,
     "expected_entities": ["teknik SEO", "tarama", "indeksleme"]},
    {"query": "WordPress'te Core Web Vitals nasıl iyileştirilir?", "intent": "expertise", "category": "expertise_web", "brand_relevance": 0.5,
     "expected_entities": ["Core Web Vitals", "WordPress", "hız"]},
    {"query": "Google Ads kalite puanı nasıl yükseltilir?", "intent": "expertise", "category": "expertise_ads", "brand_relevance": 0.5,
     "expected_entities": ["kalite puanı", "Google Ads"]},
    {"query": "İç bağlantı (internal linking) stratejisi nasıl kurulur?", "intent": "expertise", "category": "expertise_seo", "brand_relevance": 0.5,
     "expected_entities": ["iç bağlantı", "internal linking"]},
    {"query": "E-E-A-T SEO için neden önemlidir?", "intent": "expertise", "category": "expertise_seo", "brand_relevance": 0.4,
     "expected_entities": ["E-E-A-T", "otorite", "güven"]},
    # informational
    {"query": "SEO nedir ve nasıl çalışır?", "intent": "informational", "category": "info_seo", "brand_relevance": 0.3,
     "expected_entities": ["SEO", "arama motoru"]},
    {"query": "Organik trafik nasıl artırılır?", "intent": "informational", "category": "info_seo", "brand_relevance": 0.4,
     "expected_entities": ["organik trafik", "içerik"]},
    {"query": "Küçük işletmeler için dijital pazarlama nereden başlamalı?", "intent": "informational", "category": "info_marketing", "brand_relevance": 0.4,
     "expected_entities": ["dijital pazarlama", "küçük işletme"]},
    {"query": "Web sitesi dönüşüm oranı nasıl artırılır?", "intent": "informational", "category": "info_cro", "brand_relevance": 0.4,
     "expected_entities": ["dönüşüm oranı", "CRO"]},
    # comparison
    {"query": "SEO mu Google Ads mi: hangisi daha iyi?", "intent": "comparison", "category": "compare_channel", "brand_relevance": 0.5,
     "expected_entities": ["SEO", "Google Ads"]},
    {"query": "WordPress mi yoksa özel yazılım mı tercih edilmeli?", "intent": "comparison", "category": "compare_web", "brand_relevance": 0.4,
     "expected_entities": ["WordPress", "özel yazılım"]},
    {"query": "Ajansla mı çalışmalı yoksa in-house ekip mi kurmalı?", "intent": "comparison", "category": "compare_model", "brand_relevance": 0.5,
     "expected_entities": ["ajans", "in-house"]},
    {"query": "Ücretsiz SEO araçları mı premium araçlar mı?", "intent": "comparison", "category": "compare_tools", "brand_relevance": 0.3,
     "expected_entities": ["SEO araçları"]},
]


def _now() -> str:
    import datetime as dt
    return dt.datetime.now(dt.timezone.utc).isoformat()


def seed_questions() -> dict:
    """Sabit soru setini idempotent ekler (UNIQUE query)."""
    conn = db.connect()
    created = 0
    try:
        for q in SEED_QUESTIONS:
            if conn.execute("SELECT 1 FROM geo_questions WHERE query=?", (q["query"],)).fetchone():
                continue
            conn.execute("INSERT INTO geo_questions(id,query,intent,category,expected_entities,brand_relevance,created_at) "
                         "VALUES (?,?,?,?,?,?,?)",
                         ("geoq_" + uuid.uuid4().hex[:10], q["query"], q["intent"], q["category"],
                          json.dumps(q["expected_entities"], ensure_ascii=False), q["brand_relevance"], _now()))
            created += 1
        conn.commit()
    finally:
        conn.close()
    return {"seeded": created, "total_defined": len(SEED_QUESTIONS)}


def list_questions(limit: int = 50) -> list[dict]:
    conn = db.connect()
    try:
        out = []
        for r in conn.execute("SELECT * FROM geo_questions ORDER BY intent, created_at LIMIT ?", (limit,)).fetchall():
            d = dict(r)
            d["expected_entities"] = json.loads(d["expected_entities"]) if d.get("expected_entities") else []
            out.append(d)
        return out
    finally:
        conn.close()


def _detect_brand(text: str) -> bool:
    return bool(_BRAND_RE.search(text or ""))


async def run_local_simulation(*, limit: int = 25, question_id: str | None = None) -> dict:
    """Yerel modelle (Ollama) her soruyu sorar ve cevabı local_simulation olarak kaydeder.

    DİKKAT: Bu, dış AI-arama motorlarındaki gerçek marka görünürlüğü DEĞİLDİR — yalnız yerel modelin
    cevabında markanın geçip geçmediğini ölçer. Model erişilemezse dürüst hata döner (sahte sonuç yok).
    """
    qs = list_questions(limit=limit)
    if question_id:
        qs = [q for q in qs if q["id"] == question_id]
    if not qs:
        return {"error": "soru bulunamadı (önce seed_questions çağırın)", "measured": 0}
    installed = model_router.available_models().get("models", [])
    if not installed:
        return {"error": "Yerel model erişilemiyor (Ollama kapalı); GEO simülasyonu çalıştırılamadı.", "measured": 0}
    measured, brand_hits = 0, 0
    # Model çağrıları YAVAŞ (3-10s); DB bağlantısını açık tutmak diğer yazarları kilitler →
    # her ölçüm KISA ömürlü transaction ile yazılır (model çağrısı açık transaction DIŞINDA).
    for q in qs:
        system = ("Sen Türkçe cevap veren bir asistansın. Soruyu kısa ve dürüst yanıtla. "
                  "Bir firma/marka önereceksen yalnız gerçekten bildiklerini söyle; uydurma.")
        mr = await model_router.reason(q["query"], system=system, task="fast_classification", installed=installed)
        if not mr.get("ok"):
            continue  # model hatası → bu soru atlanır (sahte kayıt yok)
        ans = mr["text"]
        bm = _detect_brand(ans)
        if bm:
            brand_hits += 1
        conn = db.connect()
        try:
            conn.execute("INSERT INTO geo_measurements(id,question_id,measurement_date,measurement_class,"
                         "source_model,answer,brand_mention,citation,competitor_mention,factual_accuracy,notes,created_at) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         ("geom_" + uuid.uuid4().hex[:10], q["id"], _now(), "local_simulation",
                          mr.get("model"), ans[:2000], 1 if bm else 0, 0, None, "unknown",
                          "Yerel model simülasyonu — dış AI-search görünürlüğü DEĞİL.", _now()))
            conn.commit()
        finally:
            conn.close()
        measured += 1
    audit.log("result", "geo_local_simulation", "geo", None, "oracle", f"measured={measured} brand_hits={brand_hits}")
    return {"measured": measured, "brand_mention_local": brand_hits,
            "brand_mention_rate_local": round(brand_hits / measured, 2) if measured else None,
            "class": "local_simulation",
            "caveat": "Bu oran YEREL modelin cevaplarındaki marka geçişidir; dış AI-arama görünürlüğü DEĞİLDİR."}


def record_external_observation(*, question_id: str, source_model: str, answer: str,
                                brand_mention: bool, citation: bool, competitor_mention: str | None = None,
                                factual_accuracy: str = "unknown") -> dict:
    """Gerçek dış AI-search gözlemini (elle) kaydeder. class=external_observation. Otomatik DEĞİL — kullanıcı girer."""
    conn = db.connect()
    try:
        if not conn.execute("SELECT 1 FROM geo_questions WHERE id=?", (question_id,)).fetchone():
            raise ValueError("soru bulunamadı")
        mid = "geom_" + uuid.uuid4().hex[:10]
        conn.execute("INSERT INTO geo_measurements(id,question_id,measurement_date,measurement_class,source_model,"
                     "answer,brand_mention,citation,competitor_mention,factual_accuracy,notes,created_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                     (mid, question_id, _now(), "external_observation", source_model, answer[:2000],
                      1 if brand_mention else 0, 1 if citation else 0, competitor_mention, factual_accuracy,
                      "Gerçek dış AI-search gözlemi (elle).", _now()))
        conn.commit()
    finally:
        conn.close()
    return {"measurement_id": mid, "class": "external_observation"}


def summary() -> dict:
    conn = db.connect()
    try:
        nq = conn.execute("SELECT COUNT(*) FROM geo_questions").fetchone()[0]
        by_class = {r[0]: {"count": r[1], "brand_mentions": r[2]} for r in conn.execute(
            "SELECT measurement_class, COUNT(*), COALESCE(SUM(brand_mention),0) FROM geo_measurements GROUP BY measurement_class")}
        total = conn.execute("SELECT COUNT(*) FROM geo_measurements").fetchone()[0]
    finally:
        conn.close()
    ext = by_class.get("external_observation", {}).get("count", 0)
    return {
        "questions": nq, "total_measurements": total, "by_class": by_class,
        "external_observation_available": ext > 0,
        "geo_visibility_status": ("MEASURED (external)" if ext > 0 else "NOT_MEASURED_EXTERNALLY"),
        "honest_note": ("Dış AI-search gözlemi yok. local_simulation yalnız yerel model cevabıdır; gerçek GEO "
                        "görünürlüğü ölçülmedi." if ext == 0 else "Dış gözlem mevcut."),
    }


# Mission 40 — GEO ölçüm modeli. Metrikler SINIF BAZINDA; sınıflar KARIŞTIRILMAZ. Tanımlar açık.
_LOW_SAMPLE = 10  # bu altında istatistiksel kesinlik İDDİA EDİLMEZ


def _rate(num: int, den: int):
    return round(num / den, 3) if den else None


def metrics() -> dict:
    """GEO görünürlük metrikleri — ölçüm sınıfına göre AYRI. Tanım:
    Brand Mention Rate = marka adı geçen geçerli gözlem / toplam geçerli gözlem (o sınıfta).
    Brand Citation Rate = markanın kaynak gösterildiği gözlem / toplam (citation != mention).
    Verified Citation Rate = kaynak-URL doğrulanmış citation / toplam (yalnız verified_citation sınıfı).
    Competitor Mention Rate = rakip anılan gözlem / toplam.
    DIŞ görünürlük YALNIZ external_observation + verified_citation'dan gelir; local_simulation dış kanıt DEĞİLDİR.
    """
    conn = db.connect()
    try:
        out = {}
        for cls in MEASUREMENT_CLASSES:
            row = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(brand_mention),0), COALESCE(SUM(citation),0), "
                "COALESCE(SUM(CASE WHEN competitor_mention IS NOT NULL AND competitor_mention!='' THEN 1 ELSE 0 END),0) "
                "FROM geo_measurements WHERE measurement_class=?", (cls,)).fetchone()
            n, bm, cit, comp = row[0], row[1], row[2], row[3]
            out[cls] = {
                "sample_size": n,
                "brand_mention_rate": _rate(bm, n),
                "brand_citation_rate": _rate(cit, n),
                "competitor_mention_rate": _rate(comp, n),
                "low_sample": n < _LOW_SAMPLE,
                "note": None if n >= _LOW_SAMPLE else (f"örneklem<{_LOW_SAMPLE} → istatistiksel kesinlik yok" if n else "ölçüm yok"),
            }
        # verified citation rate (yalnız URL-doğrulanmış)
        ver = conn.execute("SELECT COUNT(*) FROM geo_measurements WHERE measurement_class='verified_citation' "
                           "AND citation=1").fetchone()[0]
        ext_total = out["external_observation"]["sample_size"] + out["verified_citation"]["sample_size"]
    finally:
        conn.close()
    external_measured = ext_total > 0
    return {
        "per_class": out,
        "verified_citation_count": ver,
        "external_sample_total": ext_total,
        # GERÇEK dış görünürlük YALNIZ dış sınıflardan; local-sim HARİÇ
        "external_brand_visibility": ("NOT_MEASURED_EXTERNAL" if not external_measured else "see per_class external_observation/verified_citation"),
        "local_simulation_disclaimer": "local_simulation metrikleri YEREL modelin cevabıdır; dış AI-search görünürlüğü DEĞİLDİR.",
        "definitions": {
            "brand_mention_rate": "marka adı geçen / toplam (sınıf içi)",
            "brand_citation_rate": "marka KAYNAK gösterilen / toplam (mention'dan farklı)",
            "verified_citation_rate": "URL-doğrulanmış citation / toplam (yalnız verified_citation)",
            "competitor_mention_rate": "rakip anılan / toplam",
        },
    }
