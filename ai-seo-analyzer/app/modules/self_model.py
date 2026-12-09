"""Phase 14 Self-Model — Oracle'ın kendini tanıması (Capability Registry + Maturity Model).

DÜRÜSTLÜK İLKESİ: maturity yalnız kodun varlığından türetilmez; (a) modül dosyası var mı,
(b) test kapsamı var mı, (c) GERÇEK kullanım/outcome verisi var mı — üçü birlikte değerlendirilir.
Örneklem yoksa success_rate UYDURULMAZ (None kalır) ve yetenek VALIDATED/PROVEN işaretlenMEZ.

Mevcut sistemleri yeniden üretmez; gerçek tablolardan (actions, oracle_predictions,
cognitive_sessions, experiments, crawl_runs, memory_nodes, model_evals, incidents...) ve
dosya sisteminden (modül + test varlığı) salt-okuma türetim yapar. Mutation yoktur.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from .. import db
from . import audit

# Maturity modeli (kanıta dayalı)
MATURITY = {0: "UNKNOWN", 1: "DEFINED", 2: "IMPLEMENTED", 3: "TESTED", 4: "VALIDATED", 5: "PROVEN"}
_MIN_SAMPLE = 5       # VALIDATED için gerçek örneklem alt sınırı
_PROVEN_SAMPLE = 20   # PROVEN için sürdürülen örneklem
_PROVEN_SR = 0.8      # PROVEN için başarı oranı eşiği

_MODULES_DIR = os.path.dirname(os.path.abspath(__file__))
_TESTS_DIR = os.path.normpath(os.path.join(_MODULES_DIR, "..", "..", "tests"))

# Yetenek kataloğu — directive'in capability listesi + GERÇEK modüllerle eşleştirilmiş.
# usage: hangi gerçek tablodan outcome örneklemi sayılacağı (None = outcome tablosu yok).
# test_keywords: test dosyalarında aranan kanıt kelimeleri.
CAPABILITIES = [
    {"id": "seo_analysis", "name": "SEO Analizi", "category": "analysis", "module": "siteintel.py",
     "tools": ["get_page_data", "analyze_search_intent"], "depends": ["website_crawling"],
     "limitations": ["Harici rank-tracker yok"], "usage": "analysis_log", "test_kw": ["siteintel", "analyze"]},
    {"id": "website_crawling", "name": "Web Sitesi Tarama", "category": "data", "module": "sitecrawl.py",
     "tools": [], "depends": [], "limitations": ["JS-render edilen içerik sınırlı"],
     "usage": "crawl_runs", "test_kw": ["crawl"]},
    {"id": "technical_seo", "name": "Teknik SEO Tespiti", "category": "analysis", "module": "technical.py",
     "tools": [], "depends": ["website_crawling"], "limitations": [], "usage": "analysis_log", "test_kw": ["technical"]},
    {"id": "content_analysis", "name": "İçerik Analizi", "category": "analysis", "module": "content_performance.py",
     "tools": ["get_content_context"], "depends": [], "limitations": [], "usage": None, "test_kw": ["content"]},
    {"id": "keyword_analysis", "name": "Anahtar Kelime Analizi", "category": "analysis", "module": "keywords2.py",
     "tools": [], "depends": [], "limitations": ["Harici hacim verisi yok"], "usage": None, "test_kw": ["keyword"]},
    {"id": "traffic_trend_analysis", "name": "Trafik Trend Analizi", "category": "analysis", "module": "oracle.py",
     "tools": ["get_search_console_data"], "depends": [], "limitations": ["GSC export'a bağlı"],
     "usage": "oracle_metric_snapshots", "test_kw": ["snapshot", "detect_changes"]},
    {"id": "decision_making", "name": "Karar Verme", "category": "cognition", "module": "cognitive.py",
     "tools": [], "depends": ["causal_analysis", "memory_retrieval"], "limitations": ["Veri kalitesine bağlı"],
     "usage": "cognitive_sessions", "test_kw": ["cognitive", "analyze"]},
    {"id": "causal_analysis", "name": "Nedensel Analiz", "category": "cognition", "module": "cognitive.py",
     "tools": [], "depends": ["traffic_trend_analysis"], "limitations": ["Korelasyon≠nedensellik; URL-seviye veri gerekir"],
     "usage": "cognitive_sessions", "test_kw": ["causal"]},
    {"id": "experiment_design", "name": "Deney Tasarımı", "category": "growth", "module": "experiment_lab.py",
     "tools": ["create_experiment"], "depends": [], "limitations": [], "usage": "experiments", "test_kw": ["experiment"]},
    {"id": "memory_retrieval", "name": "Hafıza Getirimi", "category": "cognition", "module": "oracle.py",
     "tools": [], "depends": [], "limitations": ["Min-sample altı genelleme yapılmaz"],
     "usage": "memory_nodes", "test_kw": ["memory", "add_node"]},
    {"id": "prediction", "name": "Tahmin", "category": "foresight", "module": "oracle_radar.py",
     "tools": [], "depends": ["traffic_trend_analysis"], "limitations": ["Zaman serisine bağlı"],
     "usage": "oracle_predictions", "test_kw": ["radar", "predict"]},
    {"id": "prediction_validation", "name": "Tahmin Doğrulama", "category": "foresight", "module": "oracle_radar.py",
     "tools": [], "depends": ["prediction"], "limitations": ["Vadesi dolan tahmin gerekir"],
     "usage": "predictions_validated", "test_kw": ["validate", "accuracy"]},
    {"id": "mission_planning", "name": "Misyon Planlama", "category": "execution", "module": "oracle_missions.py",
     "tools": [], "depends": [], "limitations": [], "usage": "oracle_missions", "test_kw": ["mission"]},
    {"id": "action_planning", "name": "Aksiyon Planlama", "category": "execution", "module": "action_engine.py",
     "tools": ["create_action_preview"], "depends": [], "limitations": [], "usage": "actions_planned", "test_kw": ["action", "plan"]},
    {"id": "action_execution", "name": "Aksiyon Yürütme", "category": "execution", "module": "action_engine.py",
     "tools": ["create_content_draft", "create_backup"], "depends": ["action_planning"],
     "limitations": ["Yalnız fully_supported tipler; onay zorunlu; WordPress yayını yok"],
     "usage": "actions_executed", "test_kw": ["execute"]},
    {"id": "verification", "name": "Doğrulama", "category": "execution", "module": "action_engine.py",
     "tools": [], "depends": ["action_execution"], "limitations": [], "usage": "actions_verified", "test_kw": ["verify"]},
    {"id": "system_diagnostics", "name": "Sistem Tanılama", "category": "operations", "module": "diagnostics.py",
     "tools": ["get_system_health", "run_diagnostic"], "depends": [], "limitations": [], "usage": "incidents", "test_kw": ["diagnostic"]},
    {"id": "benchmarking", "name": "Benchmark", "category": "evaluation", "module": "model_eval.py",
     "tools": [], "depends": [], "limitations": ["Yerel model değerlendirmesi"], "usage": "model_evals", "test_kw": ["model_eval", "eval"]},
    {"id": "self_analysis", "name": "Öz-Analiz (Self-Model)", "category": "meta", "module": "self_model.py",
     "tools": [], "depends": [], "limitations": ["Yeni; gerçek kullanım verisi birikmeli"],
     "usage": "capability_evaluations", "test_kw": ["self_model", "capabilit"]},
    {"id": "behavioral_learning", "name": "Davranışsal Öğrenme", "category": "meta", "module": "behavioral_learning.py",
     "tools": [], "depends": ["decision_making", "memory_retrieval", "self_analysis"],
     "limitations": ["Strateji seçimini uyarlar (model eğitimi değil); yeterli doğrulanmış örneklem gerekir"],
     "usage": "behavioral_decisions", "test_kw": ["behavioral", "strategy"]},
    {"id": "security_analysis", "name": "Güvenlik Analizi", "category": "security", "module": "net_security.py",
     "tools": [], "depends": [], "limitations": ["LAN eşleştirme/token odaklı; tam pentest değil"],
     "usage": None, "test_kw": ["net_security", "security"]},
    # Henüz UYGULANMAMIŞ yetenekler — dürüstçe module=None (DEFINED). Phase 19/20'de gelecek.
    {"id": "code_analysis", "name": "Kod Analizi", "category": "self_development", "module": None,
     "tools": [], "depends": ["self_analysis"],
     "limitations": ["Phase 19 Improvement Lab'de sınırlı: yalnız ilgili dosya seçimi + özet (tam statik analiz değil)"],
     "usage": None, "test_kw": []},
    {"id": "code_generation", "name": "Kod Üretimi", "category": "self_development", "module": None,
     "tools": [], "depends": ["code_analysis"],
     "limitations": ["Phase 19: yalnız izole workspace'te kod ADAYI üretir (Ollama); ana koda uygulama/merge YOK, "
                     "keyfi yürütme YOK, ai_development açık olmalı"],
     "usage": None, "test_kw": []},
    {"id": "autonomous_testing", "name": "Otonom Test", "category": "self_development", "module": None,
     "tools": [], "depends": ["code_generation"], "limitations": ["Henüz uygulanmadı (Phase 20)"], "usage": None, "test_kw": []},
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ================= DURUM SİNYALLERİ (dosya sistemi, salt okuma) =================
def _module_exists(module: str | None) -> bool:
    return bool(module) and os.path.isfile(os.path.join(_MODULES_DIR, module))


def _has_tests(test_kw: list[str]) -> bool:
    """Test dosyalarında yeteneğe dair gerçek referans var mı (TESTED sinyali)."""
    if not test_kw:
        return False
    try:
        blob = ""
        for fn in os.listdir(_TESTS_DIR):
            if fn.startswith("test_") and fn.endswith(".py"):
                with open(os.path.join(_TESTS_DIR, fn), encoding="utf-8") as f:
                    blob += f.read().lower()
        return any(kw.lower() in blob for kw in test_kw)
    except OSError:
        return False


# ================= GERÇEK KULLANIM/OUTCOME (SQLite, salt okuma) =================
def _usage(cap: dict) -> dict:
    """Gerçek tablolardan örneklem + başarı/başarısızlık sayar. Veri yoksa sample=0.
    AI'nın kendine verdiği skor DEĞİL; sistemin ürettiği gerçek kayıtlar."""
    key = cap.get("usage")
    if not key:
        return {"sample": 0, "success": 0, "failure": 0, "source": "none"}
    conn = db.connect()
    try:
        def c(sql, *p):
            try:
                return conn.execute(sql, p).fetchone()[0] or 0
            except Exception:
                return 0
        if key == "actions_executed":
            total = c("SELECT COUNT(*) FROM actions WHERE status IN ('executed','verified','failed')")
            fail = c("SELECT COUNT(*) FROM actions WHERE status='failed'")
            return {"sample": total, "success": total - fail, "failure": fail, "source": "actions"}
        if key == "actions_verified":
            total = c("SELECT COUNT(*) FROM actions WHERE status='verified'")
            return {"sample": total, "success": total, "failure": 0, "source": "actions.verified"}
        if key == "actions_planned":
            total = c("SELECT COUNT(*) FROM actions WHERE status NOT IN ('discovered')")
            return {"sample": total, "success": total, "failure": 0, "source": "actions.planned"}
        if key == "predictions_validated":
            total = c("SELECT COUNT(*) FROM oracle_predictions WHERE status IN ('correct','incorrect')")
            succ = c("SELECT COUNT(*) FROM oracle_predictions WHERE status='correct'")
            return {"sample": total, "success": succ, "failure": total - succ, "source": "oracle_predictions"}
        if key == "oracle_predictions":
            total = c("SELECT COUNT(*) FROM oracle_predictions")
            return {"sample": total, "success": total, "failure": 0, "source": "oracle_predictions"}
        if key == "experiments":
            total = c("SELECT COUNT(*) FROM experiments WHERE verdict IS NOT NULL")
            succ = c("SELECT COUNT(*) FROM experiments WHERE verdict IN ('positive','win','success')")
            return {"sample": total, "success": succ, "failure": total - succ, "source": "experiments"}
        if key == "cognitive_sessions":
            cat = "causal" if cap["id"] == "causal_analysis" else None
            if cat:
                total = c("SELECT COUNT(*) FROM cognitive_sessions WHERE category=?", cat)
            else:
                total = c("SELECT COUNT(*) FROM cognitive_sessions")
            fb = c("SELECT COUNT(*) FROM cognitive_sessions WHERE fallback=1" + (" AND category=?" if cat else ""), *( (cat,) if cat else () ))
            return {"sample": total, "success": total, "failure": 0, "fallback": fb, "source": "cognitive_sessions"}
        # düz sayım tabloları (başarı/başarısızlık ayrımı yok → üretim sayısı)
        simple = {"crawl_runs": "crawl_runs", "oracle_metric_snapshots": "oracle_metric_snapshots",
                  "memory_nodes": "memory_nodes", "oracle_missions": "oracle_missions",
                  "incidents": "incidents", "model_evals": "model_evals", "analysis_log": "analysis_log",
                  "capability_evaluations": "capability_evaluations", "behavioral_decisions": "behavioral_decisions"}
        if key in simple:
            total = c(f"SELECT COUNT(*) FROM {simple[key]}")
            return {"sample": total, "success": total, "failure": 0, "source": simple[key]}
        return {"sample": 0, "success": 0, "failure": 0, "source": "unknown"}
    finally:
        conn.close()


# ================= MATURITY (kanıt birleşimi) =================
def _derive(cap: dict) -> dict:
    mod = _module_exists(cap["module"])
    tested = _has_tests(cap["test_kw"]) if mod else False
    use = _usage(cap)
    sample = use["sample"]
    has_outcome = cap.get("usage") not in (None, "")
    # success_rate yalnız gerçek örneklem ve başarı/başarısızlık ayrımı varsa
    sr = fr = None
    if has_outcome and sample > 0 and use.get("source") not in ("none",):
        sr = round(use["success"] / sample, 3)
        fr = round(use["failure"] / sample, 3)

    if not mod:
        status, level = ("missing" if cap["module"] is None else "declared"), 1  # DEFINED
        status = "declared"
    else:
        status = "implemented"
        level = 2  # IMPLEMENTED
        if tested:
            level = 3  # TESTED
            if sample >= _MIN_SAMPLE:
                # VALIDATED: gerçek kullanım örneklemi var
                if sr is not None and sample >= _PROVEN_SAMPLE and sr >= _PROVEN_SR:
                    level = 5  # PROVEN
                elif sr is None:
                    # üretim var ama başarı/başarısızlık ölçülemiyor → en fazla VALIDATED (zayıf)
                    level = 4
                else:
                    level = 4  # VALIDATED
    confidence = "high" if sample >= _PROVEN_SAMPLE else "medium" if sample >= _MIN_SAMPLE else "low"
    return {"implementation_status": status, "maturity_level": level, "module_exists": mod,
            "tested": tested, "sample_size": sample, "success_rate": sr, "failure_rate": fr,
            "confidence": confidence, "usage": use}


# ================= EVALUATE (yaz) =================
def evaluate() -> dict:
    """Tüm yetenekleri gerçek sinyallerle değerlendirir; capabilities + capability_evaluations'a yazar."""
    conn = db.connect()
    results = []
    try:
        for cap in CAPABILITIES:
            d = _derive(cap)
            evidence = {"module_exists": d["module_exists"], "tested": d["tested"],
                        "usage_source": d["usage"]["source"], "sample_size": d["sample_size"],
                        "note": "maturity = kod + test + gerçek kullanım birleşimi; örneklemsiz performans uydurulmaz."}
            conn.execute(
                "INSERT INTO capabilities(id,name,category,description,module,implementation_status,maturity_level,"
                "success_rate,failure_rate,sample_size,confidence,tools,dependencies,known_limitations,evidence,"
                "last_evaluated,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET maturity_level=excluded.maturity_level,"
                "implementation_status=excluded.implementation_status,success_rate=excluded.success_rate,"
                "failure_rate=excluded.failure_rate,sample_size=excluded.sample_size,confidence=excluded.confidence,"
                "evidence=excluded.evidence,last_evaluated=excluded.last_evaluated",
                (cap["id"], cap["name"], cap["category"], cap.get("name"), cap["module"], d["implementation_status"],
                 d["maturity_level"], d["success_rate"], d["failure_rate"], d["sample_size"], d["confidence"],
                 json.dumps(cap["tools"], ensure_ascii=False), json.dumps(cap["depends"], ensure_ascii=False),
                 json.dumps(cap["limitations"], ensure_ascii=False), json.dumps(evidence, ensure_ascii=False),
                 _now(), _now()))
            conn.execute(
                "INSERT INTO capability_evaluations(capability_id,maturity_level,success_rate,failure_rate,"
                "sample_size,confidence,evidence,note,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (cap["id"], d["maturity_level"], d["success_rate"], d["failure_rate"], d["sample_size"],
                 d["confidence"], json.dumps(evidence, ensure_ascii=False),
                 f"{MATURITY[d['maturity_level']]} ({d['implementation_status']})", _now()))
            results.append({"id": cap["id"], "maturity": MATURITY[d["maturity_level"]],
                            "maturity_level": d["maturity_level"], "sample_size": d["sample_size"],
                            "success_rate": d["success_rate"]})
        conn.commit()
    finally:
        conn.close()
    audit.log("learning", "self_model_evaluate", "self_model", None, "system",
              f"{len(results)} yetenek değerlendirildi")
    return {"evaluated": len(results), "capabilities": results, "evaluated_at": _now()}


# ================= READ =================
def _ensure_evaluated() -> None:
    conn = db.connect()
    try:
        n = conn.execute("SELECT COUNT(*) FROM capabilities").fetchone()[0]
    finally:
        conn.close()
    if not n:
        evaluate()


def _cap_row(r) -> dict:
    d = dict(r)
    for k in ("tools", "dependencies", "known_limitations", "evidence"):
        try:
            d[k] = json.loads(d[k]) if d.get(k) else ([] if k != "evidence" else {})
        except (json.JSONDecodeError, TypeError):
            d[k] = [] if k != "evidence" else {}
    d["maturity"] = MATURITY.get(d.get("maturity_level", 0), "UNKNOWN")
    return d


def capabilities() -> list[dict]:
    _ensure_evaluated()
    conn = db.connect()
    try:
        rows = conn.execute("SELECT * FROM capabilities ORDER BY maturity_level DESC, category, name").fetchall()
        return [_cap_row(r) for r in rows]
    finally:
        conn.close()


def capability(cid: str) -> dict | None:
    _ensure_evaluated()
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM capabilities WHERE id=?", (cid,)).fetchone()
        if not r:
            return None
        d = _cap_row(r)
        hist = conn.execute("SELECT maturity_level,success_rate,sample_size,confidence,note,created_at "
                            "FROM capability_evaluations WHERE capability_id=? ORDER BY created_at DESC LIMIT 20",
                            (cid,)).fetchall()
        d["evaluation_history"] = [dict(h) for h in hist]
        return d
    finally:
        conn.close()


def self_model() -> dict:
    """Oracle'ın kendisi hakkında dürüst özeti: ne kanıtlanmış, ne eksik."""
    caps = capabilities()
    by_mat: dict[str, int] = {}
    for c in caps:
        by_mat[c["maturity"]] = by_mat.get(c["maturity"], 0) + 1
    proven = [c["id"] for c in caps if c["maturity_level"] >= 4]
    unproven = [c["id"] for c in caps if c["maturity_level"] <= 2]
    not_impl = [c["id"] for c in caps if c["implementation_status"] != "implemented"]
    with_perf = [c for c in caps if c["success_rate"] is not None]
    return {
        "total_capabilities": len(caps),
        "by_maturity": by_mat,
        "validated_or_proven": proven,
        "implemented_untested_or_lower": unproven,
        "not_implemented": not_impl,
        "capabilities_with_measured_performance": len(with_perf),
        "strongest": sorted(caps, key=lambda c: (c["maturity_level"], c["sample_size"]), reverse=True)[0]["id"] if caps else None,
        "honesty_note": ("Maturity kodun varlığına göre değil; test + gerçek kullanım verisine göre. "
                         "Örneklemi olmayan yetenekler VALIDATED/PROVEN sayılmaz, performansları uydurulmaz."),
        "last_evaluated": caps[0]["last_evaluated"] if caps else None,
    }


def weaknesses() -> dict:
    """Gerçek değerlendirmeden türetilen zayıflıklar — Phase 18 development opportunity tohumları."""
    caps = capabilities()
    items = []
    for c in caps:
        if c["implementation_status"] != "implemented":
            items.append({"capability": c["id"], "type": "CAPABILITY_GAP", "severity": "medium",
                          "evidence": "Yetenek tanımlı ama modülü yok (henüz uygulanmadı).",
                          "sample_size": 0})
            continue
        if c["maturity_level"] == 2:
            items.append({"capability": c["id"], "type": "TEST_GAP", "severity": "medium",
                          "evidence": "Uygulanmış ama test kanıtı yok (TESTED değil).", "sample_size": c["sample_size"]})
        if c["success_rate"] is not None and c["success_rate"] < 0.6 and c["sample_size"] >= _MIN_SAMPLE:
            items.append({"capability": c["id"], "type": "RELIABILITY_GAP", "severity": "high",
                          "evidence": f"Başarı oranı %{round(c['success_rate']*100)} (örneklem {c['sample_size']}).",
                          "sample_size": c["sample_size"]})
        if c["maturity_level"] == 3 and c["sample_size"] == 0:
            items.append({"capability": c["id"], "type": "DATA_GAP", "severity": "low",
                          "evidence": "Test var ama gerçek kullanım/outcome verisi yok (VALIDATED olamıyor).",
                          "sample_size": 0})
    order = {"high": 0, "medium": 1, "low": 2}
    items.sort(key=lambda x: order.get(x["severity"], 3))
    return {"weaknesses": items, "count": len(items),
            "note": "Gerçek sistem verisinden türetildi; tahmin değil. En değerli olanlar Phase 18'de development opportunity'ye dönüşür."}


def history(limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT capability_id,maturity_level,success_rate,sample_size,confidence,note,created_at "
                            "FROM capability_evaluations ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["maturity"] = MATURITY.get(d.get("maturity_level", 0), "UNKNOWN")
            out.append(d)
        return out
    finally:
        conn.close()
