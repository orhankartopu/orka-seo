"""Phase 16 Behavioral Learning — Oracle hangi reasoning stratejisinin hangi koşulda daha
iyi sonuç verdiğini GERÇEK outcome'lardan öğrenir ve strateji SEÇİMİNİ uyarlar.

Bu MODEL AĞIRLIĞI EĞİTİMİ DEĞİLDİR. Ollama kendini eğitmez. Davranışsal öğrenme =
doğrulanmış deneyim + gerçek sonuçlarla strateji seçimini iyileştirmek.

Mevcut sistemleri YENİDEN ÜRETMEZ, koordine eder:
- Sınıflama: Phase 13 Cognitive (cognitive.classify) — kopyalanmaz.
- Yetenek uygunluğu: Phase 14 Self-Model.
- Deneyim/ders: Phase 15 Experience Engine (yalnız validated kullanılır).
- İzin: Phase 17 Autonomy (asla bypass edilmez, izin yükseltilmez).
GÜVENLİK: policy/permission/kill-switch değiştirmez, kod çalıştırmaz, mutation yapmaz —
yalnız gelecekteki strateji seçimini önerir. Yetersiz örneklemde deterministik baseline'a düşer.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from .. import db
from . import audit, cognitive, self_model, experience

# Eşikler (configurable + documented)
MIN_PRELIMINARY = 3   # 3-4: ön gözlem
MIN_COMPARE = 5       # >=5: temkinli karşılaştırmaya uygun
# Phase 28: adaptasyon için MUTLAK başarı tabanı. Baseline denenmemişse (sr bilinmiyor) sr=-1 sentinel
# kullanılıyordu; bu, %0 başarılı bir stratejinin bile baseline'ı geçip seçilmesine yol açıyordu (6c hatası).
# Bir strateji ancak mutlak başarısı bu tabanın üstündeyse "öğrenilmiş-daha-iyi" sayılır.
_ADAPT_MIN_SR = 0.5
STRONG_SAMPLE = 20    # >=20: daha güçlü kanıt
OUTCOMES = ("SUCCESS", "FAILURE", "PARTIAL", "INCONCLUSIVE", "PENDING", "UNKNOWN")

# Strateji kaydı — YALNIZ gerçekten uygulanmış reasoning modlarına karşılık gelir
# (mevcut Cognitive yetenekleri). Hayali bağımsız ajan DEĞİL.
STRATEGIES = [
    {"id": "DETERMINISTIC_FIRST", "name": "Deterministik Öncelikli", "cost": "low",
     "task_types": ["operational", "analytical", "optimization", "unknown"], "risk_compat": ["low", "medium"],
     "required_capability": "decision_making", "required_evidence": [],
     "limitations": ["Nitel derinlik sınırlı"], "tier": "fast"},
    {"id": "EVIDENCE_FIRST", "name": "Kanıt Öncelikli", "cost": "medium",
     "task_types": ["analytical", "diagnostic", "decision", "optimization"], "risk_compat": ["low", "medium", "high"],
     "required_capability": "memory_retrieval", "required_evidence": ["metrics", "baseline"],
     "limitations": ["Kanıt yoksa zayıf"], "tier": "standard"},
    {"id": "DEEP_REASONING", "name": "Derin Akıl Yürütme", "cost": "high",
     "task_types": ["strategic", "decision", "causal", "risk"], "risk_compat": ["medium", "high"],
     "required_capability": "decision_making", "required_evidence": ["metrics"],
     "limitations": ["Yüksek compute; yerel model açıkken değer katar"], "tier": "deep"},
    {"id": "CAUSAL_ANALYSIS", "name": "Nedensel Analiz", "cost": "medium",
     "task_types": ["causal", "diagnostic"], "risk_compat": ["low", "medium", "high"],
     "required_capability": "causal_analysis", "required_evidence": ["metric_timeseries"],
     "limitations": ["Korelasyon≠nedensellik; URL-seviye veri gerekir"], "tier": "deep"},
    {"id": "COUNTERFACTUAL_ANALYSIS", "name": "Karşı-Olgusal", "cost": "medium",
     "task_types": ["decision", "strategic", "optimization"], "risk_compat": ["low", "medium"],
     "required_capability": "decision_making", "required_evidence": [],
     "limitations": ["Deterministik what-if ile sınırlı"], "tier": "standard"},
    {"id": "HISTORICAL_EXPERIENCE", "name": "Geçmiş Deneyim", "cost": "low",
     "task_types": ["analytical", "decision", "diagnostic", "strategic"], "risk_compat": ["low", "medium"],
     "required_capability": "memory_retrieval", "required_evidence": [],
     "limitations": ["Yeterli doğrulanmış ders gerekir"], "tier": "standard"},
    {"id": "RISK_FIRST", "name": "Risk Öncelikli", "cost": "medium",
     "task_types": ["risk", "decision", "strategic"], "risk_compat": ["high"],
     "required_capability": "decision_making", "required_evidence": [],
     "limitations": ["Fırsat maliyetini öne almayabilir"], "tier": "deep"},
    {"id": "DATA_COLLECTION_FIRST", "name": "Önce Veri Topla", "cost": "low",
     "task_types": ["diagnostic", "causal", "predictive", "analytical"], "risk_compat": ["low", "medium", "high"],
     "required_capability": "decision_making", "required_evidence": [],
     "limitations": ["Karar gecikir"], "tier": "fast"},
    {"id": "ABSTAIN_AND_REQUEST_EVIDENCE", "name": "Çekimser Kal / Kanıt İste", "cost": "low",
     "task_types": ["decision", "strategic", "risk", "causal"], "risk_compat": ["low", "medium", "high"],
     "required_capability": "decision_making", "required_evidence": [],
     "limitations": ["İlerleme sağlamaz; yalnız güvenli durum"], "tier": "fast"},
]
_BY_ID = {s["id"]: s for s in STRATEGIES}
_COST_RANK = {"low": 1, "medium": 2, "high": 3}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _j(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def _event(etype: str, ref: str | None, detail: str) -> None:
    try:
        conn = db.connect()
        try:
            conn.execute("INSERT INTO behavioral_learning_events(event_type,ref,detail,created_at) VALUES (?,?,?,?)",
                         (etype, ref, detail[:300], _now()))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


# ================= STRATEGY REGISTRY =================
def _ensure_registry() -> None:
    conn = db.connect()
    try:
        have = {r[0] for r in conn.execute("SELECT id FROM behavioral_strategy_registry").fetchall()}
        for s in STRATEGIES:
            if s["id"] in have:
                continue
            conn.execute("INSERT INTO behavioral_strategy_registry(id,name,description,task_types,risk_compat,"
                         "compute_cost,required_evidence,required_capability,limitations,available,version,created_at)"
                         " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (s["id"], s["name"], s.get("name"), _j(s["task_types"]), _j(s["risk_compat"]),
                          s["cost"], _j(s["required_evidence"]), s["required_capability"], _j(s["limitations"]),
                          1, "1.0", _now()))
        conn.commit()
    finally:
        conn.close()


def _capability_available(cap_id: str) -> bool:
    """Self-Model'den yeteneğin gerçekten uygulanmış olup olmadığını okur (fake strateji önlenir)."""
    c = self_model.capability(cap_id)
    return bool(c) and c.get("implementation_status") == "implemented"


def strategies() -> list[dict]:
    _ensure_registry()
    conn = db.connect()
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM behavioral_strategy_registry ORDER BY id").fetchall()]
    finally:
        conn.close()
    for r in rows:
        for k in ("task_types", "risk_compat", "required_evidence", "limitations"):
            try:
                r[k] = json.loads(r[k]) if r.get(k) else []
            except (json.JSONDecodeError, TypeError):
                r[k] = []
        r["capability_available"] = _capability_available(r.get("required_capability", ""))
        perf = _performance(r["id"])
        r["historical_sample"] = perf["sample"]
        r["verified_success_rate"] = perf["success_rate"]
    return rows


def get_strategy(sid: str) -> dict | None:
    return next((s for s in strategies() if s["id"] == sid), None)


# ================= TASK CLASSIFICATION (reuse Cognitive) =================
def classify(problem: str) -> dict:
    """Phase 13 Cognitive sınıflayıcısını YENİDEN KULLANIR (kopyalamaz) + ek bağlam."""
    cls = cognitive.classify(problem)
    ev_types = cognitive._available_evidence_types()
    return {"category": cls["category"], "risk": cls["risk"], "method": cls["method"],
            "evidence_available": sorted(ev_types), "data_availability": "high" if len(ev_types) >= 4 else
            "medium" if ev_types else "low"}


# ================= PERFORMANCE (gerçek outcome'lardan) =================
def _performance(strategy_id: str, category: str | None = None) -> dict:
    conn = db.connect()
    try:
        q = "SELECT outcome, verification_status, duration_ms FROM behavioral_outcomes WHERE strategy=?"
        params = [strategy_id]
        if category:
            q += " AND category=?"
            params.append(category)
        rows = conn.execute(q, params).fetchall()
    finally:
        conn.close()
    verified = [r for r in rows if r[0] in ("SUCCESS", "FAILURE", "PARTIAL")]
    succ = sum(1 for r in verified if r[0] == "SUCCESS")
    fail = sum(1 for r in verified if r[0] == "FAILURE")
    part = sum(1 for r in verified if r[0] == "PARTIAL")
    decided = succ + fail
    ver = sum(1 for r in rows if r[1] == "verified")
    durs = [r[2] for r in rows if r[2]]
    sr = round(succ / decided, 3) if decided else None  # bilinmiyorsa None (uydurma yok)
    return {"sample": len(verified), "verified_success": succ, "verified_failure": fail, "partial": part,
            "success_rate": sr, "verification_rate": round(ver / len(rows), 2) if rows else None,
            "avg_duration_ms": round(sum(durs) / len(durs)) if durs else None,
            "confidence_level": ("strong" if len(verified) >= STRONG_SAMPLE else
                                 "cautious" if len(verified) >= MIN_COMPARE else
                                 "preliminary" if len(verified) >= MIN_PRELIMINARY else "insufficient")}


def performance(category: str | None = None) -> dict:
    out = {}
    for s in STRATEGIES:
        out[s["id"]] = _performance(s["id"], category)
    return {"category": category or "all", "by_strategy": out,
            "note": ("Metrikler gerçek behavioral_outcomes kayıtlarından; AI öz-değerlendirmesi DEĞİL. "
                     f"<{MIN_PRELIMINARY} örnek=yetersiz, {MIN_PRELIMINARY}-4=ön gözlem, "
                     f">={MIN_COMPARE}=karşılaştırılabilir, >={STRONG_SAMPLE}=güçlü.")}


# ================= STRATEGY SELECTION (explainable, evidence-based) =================
def select(problem: str, context: dict | None = None, resource_budget: str = "medium") -> dict:
    """Deterministik + kanıta dayalı strateji seçimi. Yetersiz geçmişte güvenli baseline.
    Mutation/izin değişikliği YOK; yalnız öneri. Her seçim açıklanabilir ve kaydedilir."""
    _ensure_registry()
    cls = classify(problem)
    cat, risk = cls["category"], cls["risk"]
    budget_rank = _COST_RANK.get(resource_budget, 2)

    # 1) uygun + uygulanmış yetenek + risk uyumlu + bütçeye sığan adaylar
    candidates = []
    for s in STRATEGIES:
        reasons = []
        if cat not in s["task_types"] and "unknown" not in s["task_types"]:
            continue
        if risk not in s["risk_compat"]:
            continue
        if not _capability_available(s["required_capability"]):
            continue
        over_budget = _COST_RANK[s["cost"]] > budget_rank
        perf = _performance(s["id"], cat)
        candidates.append({"id": s["id"], "name": s["name"], "cost": s["cost"], "over_budget": over_budget,
                           "sample": perf["sample"], "success_rate": perf["success_rate"],
                           "confidence_level": perf["confidence_level"]})

    # 2) baseline (deterministik, risk'e göre — Cognitive tier mantığıyla hizalı)
    baseline = ("DEEP_REASONING" if risk == "high" else "EVIDENCE_FIRST" if risk == "medium"
                else "DETERMINISTIC_FIRST")
    if not any(c["id"] == baseline for c in candidates):
        baseline = candidates[0]["id"] if candidates else "ABSTAIN_AND_REQUEST_EVIDENCE"

    # 3) tarihsel adaptasyon: yeterli örneklemli ve belirgin daha iyi aday varsa tercih et
    selected, source, reason, chosen_sample, conf = baseline, "deterministic_baseline", "", 0, 0.4
    eligible = [c for c in candidates if c["sample"] >= MIN_COMPARE and c["success_rate"] is not None and not c["over_budget"]]
    if eligible:
        best = max(eligible, key=lambda c: (c["success_rate"], c["sample"]))
        base_perf = next((c for c in candidates if c["id"] == baseline), None)
        base_sr = base_perf["success_rate"] if base_perf and base_perf["success_rate"] is not None else -1
        # yalnız belirgin fark (>=%10), mutlak başarı tabanını aşan ve tek örnekten değil
        if best["success_rate"] >= _ADAPT_MIN_SR and best["success_rate"] >= base_sr + 0.1 and best["id"] != baseline:
            selected, source = best["id"], "historical_adaptation"
            reason = (f"{cat} görevlerinde '{best['name']}' doğrulanmış başarı %{round(best['success_rate']*100)} "
                      f"(n={best['sample']}) baseline'dan yüksek.")
            chosen_sample, conf = best["sample"], round(min(0.5 + best["success_rate"] * 0.4, 0.9), 2)
        else:
            reason = f"Tarihsel kanıt baseline'ı değiştirecek kadar belirgin değil; güvenli baseline '{_BY_ID[baseline]['name']}'."
            conf = 0.45
    else:
        reason = (f"Yeterli doğrulanmış örneklem yok (>= {MIN_COMPARE}); deterministik baseline "
                  f"'{_BY_ID.get(baseline, {}).get('name', baseline)}' kullanıldı.")

    uncertainty = "yüksek" if chosen_sample < MIN_COMPARE else "orta" if chosen_sample < STRONG_SAMPLE else "düşük"
    decision = {
        "problem": problem, "category": cat, "risk": risk, "data_availability": cls["data_availability"],
        "selected_strategy": selected, "selected_name": _BY_ID.get(selected, {}).get("name", selected),
        "candidates": candidates, "reason": reason, "sample_size": chosen_sample,
        "confidence": conf, "uncertainty": uncertainty, "selection_source": source,
        "resource_budget": resource_budget,
        "note": ("Strateji ÖNERİSİDİR; yürütme Cognitive Engine + Action Engine + onay üzerinden. "
                 "Yetersiz örneklemde baseline; tek örnekten global tercih oluşmaz."),
    }
    did = _store_decision(decision, context)
    decision["decision_id"] = did
    audit.log("learning", "behavioral_select", "behavioral", did, "system", f"{cat}/{risk} → {selected} ({source})")
    return decision


def _store_decision(d: dict, context: dict | None) -> str:
    did = uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        conn.execute("INSERT INTO behavioral_decisions(id,task_ref,problem,category,risk,selected_strategy,"
                     "candidates,reason,evidence,sample_size,confidence,uncertainty,selection_source,created_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (did, (context or {}).get("task_ref"), d["problem"][:300], d["category"], d["risk"],
                      d["selected_strategy"], _j(d["candidates"]), d["reason"][:400], _j({"data": d["data_availability"]}),
                      d["sample_size"], d["confidence"], d["uncertainty"], d["selection_source"], _now()))
        conn.commit()
    finally:
        conn.close()
    _event("decision", did, f"{d['category']} → {d['selected_strategy']}")
    return did


# ================= OUTCOME COLLECTION (gerçek sonuçlardan) =================
def _episode_strategy(ep: dict) -> str:
    """Episode'u (gerçek görev) bir behavioral stratejiye deterministik eşler."""
    src = ep.get("source")
    strat = (ep.get("strategy") or "")
    if src == "cognitive":
        if "causal" in strat:
            return "CAUSAL_ANALYSIS"
        if "/deep" in strat:
            return "DEEP_REASONING"
        if "/standard" in strat:
            return "EVIDENCE_FIRST"
        return "DETERMINISTIC_FIRST"
    return "DETERMINISTIC_FIRST"


def _map_outcome(ep_outcome: str, verified: bool) -> str:
    return {"success": "SUCCESS", "failure": "FAILURE", "partial": "PARTIAL",
            "pending": "PENDING", "unknown": "UNKNOWN"}.get(ep_outcome, "UNKNOWN")


def sync_outcomes() -> dict:
    """Experience Engine episode'larından gerçek sonuçları behavioral_outcomes'a çeker (dedup).
    Eksik outcome başarı sayılmaz; doğrulanmamış yürütme 'verified' sayılmaz."""
    experience.sync_episodes()
    eps = experience.episodes(limit=500)
    created = 0
    conn = db.connect()
    try:
        for ep in eps:
            if ep.get("outcome") in (None, "pending"):
                continue  # eksik/bekleyen outcome kaydedilmez
            strat = _episode_strategy(ep)
            verified = bool(ep.get("verification_result"))
            outcome = _map_outcome(ep["outcome"], verified)
            ref = ep["id"]
            ex = conn.execute("SELECT id FROM behavioral_outcomes WHERE source='episode' AND source_ref=?", (ref,)).fetchone()
            if ex:
                continue
            conn.execute("INSERT INTO behavioral_outcomes(id,strategy,category,outcome,verification_status,"
                         "duration_ms,evidence_quality,source,source_ref,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (uuid.uuid4().hex[:12], strat, (ep.get("objective") or "unknown")[:40], outcome,
                          "verified" if verified else ("none" if outcome in ("PENDING", "UNKNOWN") else "unverified"),
                          ep.get("duration_ms") or 0, "n/a", "episode", ref, _now()))
            created += 1
        conn.commit()
    finally:
        conn.close()
    _event("outcome_sync", None, f"{created} outcome")
    audit.log("learning", "behavioral_outcome_sync", "behavioral", None, "system", f"{created} outcome")
    return {"synced": created, "total": _count("behavioral_outcomes")}


# ================= ADAPTATION (evidence-based, auditable) =================
def adapt() -> dict:
    """Her kategori için baseline vs en iyi doğrulanmış stratejiyi karşılaştırır; yeterli ve
    belirgin farkta adaptasyon ÖNERİR (accepted/rejected olarak kaydeder). Tek örnekten değişmez."""
    sync_outcomes()
    conn = db.connect()
    try:
        cats = [r[0] for r in conn.execute("SELECT DISTINCT category FROM behavioral_outcomes").fetchall()]
    finally:
        conn.close()
    created = 0
    for cat in cats:
        perfs = {s["id"]: _performance(s["id"], cat) for s in STRATEGIES}
        eligible = {k: v for k, v in perfs.items() if v["sample"] >= MIN_COMPARE and v["success_rate"] is not None}
        if len(eligible) < 2:
            status, reason, best, sample = "rejected", f"Karşılaştırma için yeterli örneklem yok (>= {MIN_COMPARE}).", None, 0
        else:
            best_id = max(eligible, key=lambda k: eligible[k]["success_rate"])
            others = [v["success_rate"] for k, v in eligible.items() if k != best_id]
            gap = eligible[best_id]["success_rate"] - (max(others) if others else 0)
            if gap >= 0.1:
                status, reason = "accepted", f"'{_BY_ID[best_id]['name']}' %{round(eligible[best_id]['success_rate']*100)} ile belirgin önde (fark %{round(gap*100)})."
                best, sample = best_id, eligible[best_id]["sample"]
            else:
                status, reason, best, sample = "rejected", "Fark belirgin değil (<%10); adaptasyon yapılmadı.", None, 0
        _record_adaptation(cat, best, reason, {k: eligible[k]["success_rate"] for k in eligible}, sample, status)
        created += 1
    return {"evaluated_categories": created,
            "note": "Adaptasyon yalnız yeterli örneklem + belirgin farkta kabul edilir; immutable karar geçmişi korunur."}


def _record_adaptation(category, to_behavior, reason, evidence, sample, status) -> None:
    conn = db.connect()
    try:
        conn.execute("INSERT INTO behavioral_adaptations(id,category,from_behavior,to_behavior,reason,evidence,"
                     "sample_size,status,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (uuid.uuid4().hex[:12], category, "baseline", to_behavior, reason[:300], _j(evidence),
                      sample, status, _now()))
        conn.commit()
    finally:
        conn.close()
    _event("adaptation", category, f"{status}: {to_behavior}")


def adaptations(limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM behavioral_adaptations ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()
    for r in rows:
        try:
            r["evidence"] = json.loads(r["evidence"]) if r.get("evidence") else {}
        except (json.JSONDecodeError, TypeError):
            r["evidence"] = {}
    return rows


# ================= READ =================
def decisions(limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT id,problem,category,risk,selected_strategy,selection_source,confidence,sample_size,created_at "
            "FROM behavioral_decisions ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()
    return rows


def get_decision(did: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM behavioral_decisions WHERE id=?", (did,)).fetchone()
        if not r:
            return None
        d = dict(r)
        for k in ("candidates", "evidence"):
            try:
                d[k] = json.loads(d[k]) if d.get(k) else []
            except (json.JSONDecodeError, TypeError):
                d[k] = []
        return d
    finally:
        conn.close()


def _count(table: str) -> int:
    conn = db.connect()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


def overview() -> dict:
    _ensure_registry()
    conn = db.connect()
    try:
        total_dec = conn.execute("SELECT COUNT(*) FROM behavioral_decisions").fetchone()[0]
        total_out = conn.execute("SELECT COUNT(*) FROM behavioral_outcomes WHERE outcome IN ('SUCCESS','FAILURE','PARTIAL')").fetchone()[0]
        pending = conn.execute("SELECT COUNT(*) FROM behavioral_outcomes WHERE outcome='PENDING'").fetchone()[0]
        adapts = conn.execute("SELECT COUNT(*) FROM behavioral_adaptations WHERE status='accepted'").fetchone()[0]
    finally:
        conn.close()
    eligible = sum(1 for s in STRATEGIES if _performance(s["id"])["sample"] >= MIN_COMPARE)
    return {
        "total_decisions": total_dec, "verified_outcomes": total_out, "pending_outcomes": pending,
        "strategies_registered": len(STRATEGIES),
        "strategies_with_sufficient_sample": eligible,
        "accepted_adaptations": adapts,
        "note": ("Davranışsal öğrenme = strateji seçimini gerçek sonuçlarla iyileştirmek (model eğitimi DEĞİL). "
                 "Yetersiz örneklemde deterministik baseline; güvenlik/izin asla değişmez."),
    }


def analytics() -> dict:
    perf = performance()
    ranked = sorted(
        [{"strategy": k, "sample": v["sample"], "success_rate": v["success_rate"], "confidence": v["confidence_level"]}
         for k, v in perf["by_strategy"].items() if v["sample"] >= MIN_PRELIMINARY],
        key=lambda x: (x["success_rate"] or 0, x["sample"]), reverse=True)
    return {"ranked_strategies": ranked, "eligible_for_comparison": [r for r in ranked if r["sample"] >= MIN_COMPARE],
            "note": "Yalnız >= {} örnekli stratejiler sıralanır; karşılaştırma >= {} gerektirir.".format(MIN_PRELIMINARY, MIN_COMPARE)}
