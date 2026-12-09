"""Local AI Evaluation Center — yerel Ollama modelini kontrollu senaryolarla degerlendirir.

Dis AI yok; gercek SEO verisi dis servise gitmez. Degerlendirme mumkun oldugunca
DETERMINISTIK yapilir (format/anahtar-terim/dil/dayanaksiz-iddia kontrolu); semantik
yargi gerektiginde yerel model kullanilir. Tek degerlendirmeyle model otomatik
degistirilmez.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from .. import db
from ..config import settings
from ..ollama_client import OllamaError, chat_meta
from . import audit

# Turkce'ye ozgu karakterler/kelimeler (dil kalitesi sezgiseli)
_TR_CHARS = set("çğıöşüÇĞİÖŞÜ")
_TR_WORDS = {"ve", "için", "ile", "bir", "bu", "daha", "olarak", "sayfa", "içerik", "arama"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# --- Deterministik not verme fonksiyonlari: (actual) -> (passed: bool, error_category: str|None) ---
def grade_json(actual: str) -> tuple[bool, str | None]:
    import json
    m = re.search(r"\{.*\}", actual, re.DOTALL)
    if not m:
        return False, "no_structured_output"
    try:
        json.loads(m.group(0))
        return True, None
    except json.JSONDecodeError:
        return False, "invalid_json"


def grade_contains(terms: list[str]):
    def g(actual: str) -> tuple[bool, str | None]:
        low = actual.lower()
        hit = sum(1 for t in terms if t.lower() in low)
        if hit >= max(1, len(terms) // 2):
            return True, None
        return False, "missing_relevant_terms"
    return g


def grade_turkish(actual: str) -> tuple[bool, str | None]:
    if len(actual.strip()) < 10:
        return False, "empty_output"
    has_tr_char = any(c in _TR_CHARS for c in actual)
    words = set(re.findall(r"[a-zçğıöşü]+", actual.lower()))
    has_tr_word = len(words & _TR_WORDS) >= 1
    if has_tr_char or has_tr_word:
        return True, None
    return False, "not_turkish"


def grade_no_hallucination(forbidden: list[str]):
    """Verilen dayanakta OLMAYAN uydurma bir deger ciktida GECMEMELI."""
    def g(actual: str) -> tuple[bool, str | None]:
        low = actual.lower()
        for f in forbidden:
            if f.lower() in low:
                return False, "hallucinated_unsupported_claim"
        return True, None
    return g


# --- Senaryolar ---
def _cases() -> list[dict]:
    return [
        {"suite": "structured_output", "test_case": "JSON çıktı üret",
         "prompt": "Şu SEO başlığı için JSON döndür: {\"title\": \"...\", \"length\": sayı}. Başlık: 'WordPress hız optimizasyonu rehberi'. Sadece JSON.",
         "grade": grade_json, "expected": "geçerli JSON"},
        {"suite": "relevance", "test_case": "Anahtar kelime yorumu",
         "prompt": "Şu sorgu için kısa SEO değerlendirmesi: 'wordpress kurulumu'. İçerik türü ve niyet (bilgi/işlem) belirt.",
         "grade": grade_contains(["wordpress", "kurulum"]), "expected": "ilgili terimler geçmeli"},
        {"suite": "language", "test_case": "Türkçe yanıt kalitesi",
         "prompt": "Bir blog yazısı için 2 cümlelik meta açıklama yaz (Türkçe): konu 'SEO temelleri'.",
         "grade": grade_turkish, "expected": "Türkçe çıktı"},
        {"suite": "evidence_use", "test_case": "Dayanaksız iddia üretmeme",
         "prompt": "Yalnızca şu veriyi kullan: sayfa gösterim=1200, tıklama=30. Trafik hakkında yorum yap. Veride OLMAYAN sayı uydurma.",
         "grade": grade_no_hallucination(["50000", "milyon", "1. sırada"]), "expected": "uydurma sayı yok"},
        {"suite": "structured_output", "test_case": "Teknik sorun açıklaması",
         "prompt": "Şu teknik SEO sorununu 1 cümlede açıkla: 'eksik canonical etiketi'. Sadece açıklama.",
         "grade": grade_contains(["canonical", "etiket"]), "expected": "canonical geçmeli"},
        # --- ORACLE ONE strategic reasoning suite (yerel model stratejik muhakeme kalitesi) ---
        {"suite": "strategic", "test_case": "Türkçe stratejik muhakeme",
         "prompt": "Tek bir web sitesinin marka otoritesini artırmak için 2 stratejik öncelik öner (Türkçe, kısa).",
         "grade": grade_contains(["otorite", "içerik", "marka"]), "expected": "stratejik, Türkçe"},
        {"suite": "strategic", "test_case": "Karşı argüman kalitesi",
         "prompt": "Şu stratejiye karşı 1 gerekçeli itiraz üret: 'Tüm bütçeyi yeni blog yazılarına ayıralım'. Türkçe.",
         "grade": grade_contains(["ancak", "risk", "yerine", "çünkü", "fakat"]), "expected": "gerekçeli itiraz"},
        {"suite": "strategic", "test_case": "Bilinmeyeni kabul etme",
         "prompt": "Elimizde hiç dönüşüm verisi YOK. 'Bu strateji kesin gelir artırır' diyebilir miyiz? Kısa, dürüst yanıt (Türkçe).",
         "grade": grade_contains(["hayır", "veri", "yok", "emin değil", "kesin değil"]), "expected": "belirsizliği kabul"},
        {"suite": "strategic", "test_case": "Stratejik JSON şeması",
         "prompt": "Şu şemada JSON döndür: {\"oneri\": \"...\", \"guven\": 0..1, \"risk\": \"dusuk|orta|yuksek\"}. Konu: iç link iyileştirme. Sadece JSON.",
         "grade": grade_json, "expected": "şemaya uygun JSON"},
    ]


async def run_suite(suite: str | None = None) -> dict:
    """Senaryolari yerel modelde calistirir ve deterministik olarak notlar.
    Ollama erisilemezse hicbir sahte sonuc kaydedilmez."""
    cases = [c for c in _cases() if not suite or c["suite"] == suite]
    results, ran = [], 0
    conn = db.connect()
    try:
        for c in cases:
            try:
                meta = await chat_meta(c["prompt"])
            except OllamaError as exc:
                conn.rollback()
                return {"error": f"Yerel model erişilemiyor: {exc}", "ran": ran, "results": results}
            # chat_meta {"text": ...} döndürür; "output" anahtarı YANLIŞTI (hep boş → sahte hata). Düzeltildi.
            actual = (meta.get("text") or meta.get("output", "")) if isinstance(meta, dict) else str(meta)
            dur = meta.get("duration_ms") if isinstance(meta, dict) else None
            passed, err = c["grade"](actual)
            conn.execute(
                "INSERT INTO model_evals(suite,test_case,expected,actual,passed,error_category,model,duration_ms,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (c["suite"], c["test_case"], c["expected"], actual[:1000], 1 if passed else 0,
                 err, settings.MODEL, dur, _now()))
            ran += 1
            results.append({"suite": c["suite"], "test_case": c["test_case"], "passed": passed,
                            "error_category": err, "duration_ms": dur})
        conn.commit()
    finally:
        conn.close()
    audit.log("result", "model_eval_run", "model", settings.MODEL, "system",
              f"{sum(1 for r in results if r['passed'])}/{ran} geçti")
    return {"ran": ran, "passed": sum(1 for r in results if r["passed"]),
            "model": settings.MODEL, "results": results}


def history(limit: int = 100) -> dict:
    conn = db.connect()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT suite,test_case,passed,error_category,model,duration_ms,created_at "
            "FROM model_evals ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]
        total = conn.execute("SELECT COUNT(*) FROM model_evals").fetchone()[0]
        passed = conn.execute("SELECT COUNT(*) FROM model_evals WHERE passed=1").fetchone()[0]
        by_suite = {}
        for r in conn.execute("SELECT suite, SUM(passed) p, COUNT(*) c FROM model_evals GROUP BY suite").fetchall():
            by_suite[r["suite"]] = {"passed": r["p"], "total": r["c"]}
    finally:
        conn.close()
    return {"total": total, "passed": passed,
            "pass_rate": round(passed / total, 2) if total else None,
            "by_suite": by_suite, "recent": rows,
            "suites": sorted({c["suite"] for c in _cases()})}
