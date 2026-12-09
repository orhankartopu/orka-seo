"""Phase 29 Stage 5 — Experience & Outcome Learning.

Mevcut oracle_episodes/oracle_lessons KORUNUR/genişletilir (ikinci sistem yok). Kullanıcı davranışı
(feedback) ile GERÇEK SEO outcome KESİN ayrılır. Nedensellik iddia edilmez; OBSERVED_ASSOCIATION /
SUPPORTED_IMPACT / INSUFFICIENT_EVIDENCE seviyeleri. SENTETİK (is_seeded) deneyim gerçek gibi sunulmaz.
Güvenlik/yetki parametreleri öğrenme kapsamı DIŞINDADIR.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from .. import db
from . import audit

EXPERIENCE_TYPES = {"RECOMMENDATION_ACCEPTED", "RECOMMENDATION_REJECTED", "ACTION_EXECUTED",
                    "ACTION_FAILED", "OUTCOME_POSITIVE", "OUTCOME_NEGATIVE", "OUTCOME_NEUTRAL",
                    "INSUFFICIENT_DATA", "USER_CORRECTION", "STRATEGY_FAILURE", "STRATEGY_SUCCESS"}
CAUSALITY = {"OBSERVED_ASSOCIATION", "SUPPORTED_IMPACT", "INSUFFICIENT_EVIDENCE"}
LESSON_TYPES = {"SUCCESS_PATTERN", "FAILURE_PATTERN", "USER_PREFERENCE", "RISK_PATTERN",
                "STRATEGY_EFFECTIVENESS", "DATA_QUALITY_WARNING", "CONTEXT_DEPENDENT_PATTERN"}
# güvenlik/yetki parametreleri ÖĞRENME DIŞI (adaptation bunlara dokunamaz)
PROTECTED_PARAMS = {"approval_requirement", "kill_switch", "autonomy_level", "security", "preview_only"}
_MIN_SAMPLE = 3


def _now():
    return datetime.now(timezone.utc).isoformat()


def _j(v):
    return None if v is None else json.dumps(v, ensure_ascii=False)


def _loads(v):
    if v is None:
        return None
    try:
        return json.loads(v)
    except (json.JSONDecodeError, TypeError):
        return v


# ---------- episodes ----------
def record_episode(*, experience_type: str, source_ref: str, task: str = "", site_id: str | None = None,
                   recommendation_id: str | None = None, decision_id: str | None = None,
                   opportunity_id: str | None = None, context: str = "", context_signals: dict | None = None,
                   action_taken: str = "", outcome_status: str | None = None, outcome_metrics: dict | None = None,
                   measurement_window: str | None = None, confounding_factors: list | None = None,
                   evidence=None, confidence: float | None = None, is_seeded: bool = False,
                   source: str = "stage5") -> str:
    """Idempotent (source, source_ref). Kullanıcı davranışı ile gerçek outcome AYRI experience_type'larla."""
    if experience_type not in EXPERIENCE_TYPES:
        raise ValueError(f"geçersiz experience_type: {experience_type}")
    conn = db.connect()
    try:
        ex = conn.execute("SELECT id FROM oracle_episodes WHERE source=? AND source_ref=?",
                          (source, source_ref)).fetchone()
        ts = _now()
        if ex:
            conn.execute("UPDATE oracle_episodes SET experience_type=?, outcome_status=?, outcome_metrics=?, "
                         "measurement_window=?, confounding_factors=?, context_signals=?, confidence=?, "
                         "updated_at=? WHERE id=?",
                         (experience_type, outcome_status, _j(outcome_metrics), measurement_window,
                          _j(confounding_factors), _j(context_signals), confidence, ts, ex["id"]))
            conn.commit()
            return ex["id"]
        eid = "ep_" + uuid.uuid4().hex[:12]
        conn.execute(
            "INSERT INTO oracle_episodes(id,source,source_ref,task,context,action_taken,outcome,confidence,"
            "data,created_at,recommendation_id,decision_id,opportunity_id,site_id,experience_type,"
            "outcome_status,outcome_metrics,measurement_window,confounding_factors,context_signals,"
            "is_seeded,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (eid, source, source_ref, task, context, action_taken, outcome_status, confidence, _j(evidence),
             ts, recommendation_id, decision_id, opportunity_id, site_id, experience_type, outcome_status,
             _j(outcome_metrics), measurement_window, _j(confounding_factors), _j(context_signals),
             1 if is_seeded else 0, ts))
        conn.commit()
        return eid
    finally:
        conn.close()


def get_episode(eid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM oracle_episodes WHERE id=?", (eid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        for f in ("outcome_metrics", "confounding_factors", "context_signals", "data"):
            if f in d:
                d[f] = _loads(d[f])
        return d
    finally:
        conn.close()


def list_episodes(experience_type: str | None = None, include_seeded: bool = True, limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        q = "SELECT id,experience_type,outcome_status,recommendation_id,is_seeded,created_at FROM oracle_episodes WHERE 1=1"
        p = []
        if experience_type:
            q += " AND experience_type=?"; p.append(experience_type)
        if not include_seeded:
            q += " AND is_seeded=0"
        q += " ORDER BY created_at DESC LIMIT ?"; p.append(limit)
        return [dict(r) for r in conn.execute(q, p).fetchall()]
    finally:
        conn.close()


# ---------- outcome measurement ----------
def _changes(before: dict, after: dict):
    absc, relc = {}, {}
    for k in ("impressions", "clicks", "ctr", "position"):
        b, a = before.get(k), after.get(k)
        if b is not None and a is not None:
            absc[k] = round(a - b, 4)
            relc[k] = round((a - b) / b, 4) if b else None
    return absc, relc


def _causality_level(before: dict, after: dict, confounders: list, has_control: bool) -> str:
    impr = (before.get("impressions") or 0) + (after.get("impressions") or 0)
    complete = all(before.get(k) is not None and after.get(k) is not None for k in ("clicks", "impressions"))
    if not complete or impr < 100:
        return "INSUFFICIENT_EVIDENCE"
    if has_control and len(confounders or []) == 0:
        return "SUPPORTED_IMPACT"
    return "OBSERVED_ASSOCIATION"  # ilişki gözlendi ama nedensellik kanıtı yok


def measure_outcome(*, recommendation_id: str | None = None, episode_id: str | None = None,
                    target_url: str | None = None, target_query: str | None = None,
                    before_metrics: dict, after_metrics: dict, measurement_window: str,
                    confounding_factors: list | None = None, data_source: str = "search_console",
                    has_control: bool = False, is_seeded: bool = False,
                    idempotency_key: str | None = None) -> dict:
    """before/after karşılaştırması + nedensellik seviyesi. Yetersiz veri → INSUFFICIENT_DATA.
    Idempotent: aynı snapshot tekrar işlenince duplicate oluşturmaz."""
    key = idempotency_key or (f"{recommendation_id or target_url}:{measurement_window}" if (recommendation_id or target_url) else None)
    conn = db.connect()
    try:
        if key:
            ex = conn.execute("SELECT id FROM outcome_measurements WHERE idempotency_key=?", (key,)).fetchone()
            if ex:
                return get_outcome(ex["id"])
        absc, relc = _changes(before_metrics, after_metrics)
        present = sum(1 for k in ("impressions", "clicks", "ctr", "position")
                      if before_metrics.get(k) is not None and after_metrics.get(k) is not None)
        data_completeness = round(present / 4, 2)
        total_impr = (before_metrics.get("impressions") or 0) + (after_metrics.get("impressions") or 0)
        if data_completeness < 0.5 or total_impr < 100:
            outcome_status = "INSUFFICIENT_DATA"
        else:
            dclicks = absc.get("clicks")
            outcome_status = ("OUTCOME_POSITIVE" if (dclicks or 0) > 0 else
                              "OUTCOME_NEGATIVE" if (dclicks or 0) < 0 else "OUTCOME_NEUTRAL")
        causality = _causality_level(before_metrics, after_metrics, confounding_factors or [], has_control) \
            if outcome_status != "INSUFFICIENT_DATA" else "INSUFFICIENT_EVIDENCE"
        confidence = round(min(0.8, 0.2 + 0.5 * data_completeness + (0.1 if has_control else 0)), 2)
        oid = "out_" + uuid.uuid4().hex[:12]
        conn.execute(
            "INSERT INTO outcome_measurements(id,recommendation_id,episode_id,target_url,target_query,"
            "before_metrics,after_metrics,measurement_window,absolute_change,relative_change,confidence,"
            "data_completeness,confounding_factors,outcome_status,causality_level,data_source,is_seeded,"
            "idempotency_key,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (oid, recommendation_id, episode_id, target_url, target_query, _j(before_metrics),
             _j(after_metrics), measurement_window, _j(absc), _j(relc), confidence, data_completeness,
             _j(confounding_factors), outcome_status, causality, data_source, 1 if is_seeded else 0, key, _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("learning", "outcome_measured", "recommendation", recommendation_id, "system",
              f"{outcome_status}/{causality}")
    return get_outcome(oid)


def get_outcome(oid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM outcome_measurements WHERE id=?", (oid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        for f in ("before_metrics", "after_metrics", "absolute_change", "relative_change", "confounding_factors"):
            d[f] = _loads(d[f])
        return d
    finally:
        conn.close()


# ---------- lesson extraction ----------
def extract_lessons(min_sample: int = _MIN_SAMPLE) -> dict:
    """Episode'lardan tekrar kullanılabilir ders üretir. Yetersiz kanıt → PROVISIONAL. Karşı örnekler
    saklanır. Tek deneyimden genel kural ÇIKARILMAZ. is_seeded dersler ayrı işaretlenir."""
    conn = db.connect()
    try:
        rows = conn.execute("SELECT id,experience_type,outcome_status,context_signals,is_seeded "
                            "FROM oracle_episodes WHERE experience_type IS NOT NULL").fetchall()
    finally:
        conn.close()
    # Desen = BAĞLAM (page_type|intent); gerçek OUTCOME episode'ları pos/neg sayılır. Kullanıcı-davranışı
    # episode'ları (RECOMMENDATION_ACCEPTED vb.) outcome sinyali olarak sayılmaz (ayrım korunur).
    groups: dict = {}
    for r in rows:
        if r["outcome_status"] not in ("OUTCOME_POSITIVE", "OUTCOME_NEGATIVE", "STRATEGY_SUCCESS",
                                       "STRATEGY_FAILURE"):
            continue
        sig = _loads(r["context_signals"]) or {}
        pattern = f"{sig.get('page_type','?')}|{sig.get('intent','?')}"
        groups.setdefault(pattern, {"eps": [], "pos": 0, "neg": 0, "seeded": False})
        g = groups[pattern]
        g["eps"].append(r["id"])
        if r["is_seeded"]:
            g["seeded"] = True
        if r["outcome_status"] in ("OUTCOME_POSITIVE", "STRATEGY_SUCCESS"):
            g["pos"] += 1
        else:
            g["neg"] += 1
    created = 0
    for pattern, g in groups.items():
        sample = len(g["eps"])
        consistency = max(g["pos"], g["neg"]) / sample if sample else 0
        ltype = "SUCCESS_PATTERN" if g["pos"] > g["neg"] else "FAILURE_PATTERN" if g["neg"] > g["pos"] else "CONTEXT_DEPENDENT_PATTERN"
        status = "VALIDATED" if (sample >= min_sample and consistency >= 0.7) else "PROVISIONAL"
        conf = round(min(0.85, 0.2 + 0.5 * consistency + 0.1 * min(sample, 5) / 5), 2)
        counter = [e for e in g["eps"]] if ltype == "CONTEXT_DEPENDENT_PATTERN" else []
        _upsert_lesson(pattern, ltype, g["eps"], counter, sample, conf, status, g["seeded"])
        created += 1
    return {"patterns": created, "note": "Yetersiz/örnek-tutarsız desenler PROVISIONAL kalır."}


def _upsert_lesson(pattern, ltype, ep_ids, counter, sample, conf, status, is_seeded):
    conn = db.connect()
    try:
        ex = conn.execute("SELECT id FROM oracle_lessons WHERE pattern_key=?", (pattern,)).fetchone()
        ts = _now()
        if ex:
            conn.execute("UPDATE oracle_lessons SET source_episodes=?, sample_size=?, confidence=?, "
                         "validation_status=?, lesson_type=?, counterexample_episodes=?, status=?, "
                         "updated_at=?, is_seeded=? WHERE id=?",
                         (_j(ep_ids), sample, conf, status, ltype, _j(counter), status, ts,
                          1 if is_seeded else 0, ex["id"]))
        else:
            conn.execute("INSERT INTO oracle_lessons(id,lesson,pattern_key,source_episodes,evidence,sample_size,"
                         "confidence,validation_status,created_at,lesson_type,context_pattern,"
                         "counterexample_episodes,status,updated_at,is_seeded) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         ("ls_" + uuid.uuid4().hex[:12], f"{ltype}: {pattern}", pattern, _j(ep_ids), None,
                          sample, conf, status, ts, ltype, pattern, _j(counter), status, ts,
                          1 if is_seeded else 0))
        conn.commit()
    finally:
        conn.close()


def list_lessons(status: str | None = None) -> list[dict]:
    conn = db.connect()
    try:
        q = "SELECT id,lesson,pattern_key,lesson_type,sample_size,confidence,status,is_seeded FROM oracle_lessons"
        p = []
        if status:
            q += " WHERE status=?"; p.append(status)
        q += " ORDER BY confidence DESC LIMIT 200"
        return [dict(r) for r in conn.execute(q, p).fetchall()]
    finally:
        conn.close()


# ---------- retrieval (negatif dahil) ----------
def retrieve_experiences(context_signals: dict, k: int = 5) -> list[dict]:
    """Benzer bağlamdaki geçmiş deneyimler (BAŞARISIZ/olumsuz dahil). Sadece benzerlikle kopyalamaz;
    applicability + limitations sunar."""
    conn = db.connect()
    try:
        rows = conn.execute("SELECT id,experience_type,outcome_status,context_signals,is_seeded,confidence "
                            "FROM oracle_episodes WHERE context_signals IS NOT NULL").fetchall()
    finally:
        conn.close()
    want = context_signals or {}
    scored = []
    for r in rows:
        sig = _loads(r["context_signals"]) or {}
        overlap = sum(1 for key in ("page_type", "intent", "opportunity_type") if want.get(key) and want.get(key) == sig.get(key))
        total = sum(1 for key in ("page_type", "intent", "opportunity_type") if want.get(key))
        rel = overlap / total if total else 0.0
        if rel > 0:
            scored.append({"episode_id": r["id"], "relevance_score": round(rel, 2),
                           "outcome_status": r["outcome_status"], "experience_type": r["experience_type"],
                           "is_seeded": bool(r["is_seeded"]),
                           "applicability": "benzer bağlam" if rel >= 0.67 else "kısmi bağlam",
                           "limitations": ("SENTETİK deneyim" if r["is_seeded"] else "gerçek ama tek-örnek olabilir")})
    scored.sort(key=lambda x: -x["relevance_score"])
    return scored[:k]


# ---------- WS4: Experience → Future Decision (deterministik prior) ----------
_PRIOR_POS = {"RECOMMENDATION_ACCEPTED", "OUTCOME_POSITIVE", "STRATEGY_SUCCESS"}
_PRIOR_NEG = {"RECOMMENDATION_REJECTED", "OUTCOME_NEGATIVE", "STRATEGY_FAILURE", "ACTION_FAILED"}


def experience_prior(context_signals: dict, k: int = 10) -> dict:
    """Geçmiş GERÇEK (seeded DEĞİL) ve GÜÇLÜ (relevance>=0.67) benzer deneyimleri, gelecekteki bir kararı
    deterministik biçimde bilgilendiren bir 'prior'a indirger. Döngüyü kapatır: Experience→Future-Decision.

    Safeguards (katı):
    - SENTETİK (is_seeded) deneyim kararı ASLA etkilemez — yalnız sayılır (seeded_ignored).
    - Yeterli gerçek güçlü precedent yoksa prior ETKİSİZ (confidence_factor=1.0, influenced=False).
    - Küçük ve sınırlı etki: pozitif precedent güveni az artırır, olumsuz precedent düşürür; kanıtı şişirmez.
    - Otomatik strateji değişimi YOK; yalnız öneri güveni/riski bilgilendirilir ve provenance taşınır.
    """
    exps = retrieve_experiences(context_signals, k=k)
    strong_real = [e for e in exps if e["relevance_score"] >= 0.67 and not e["is_seeded"]]
    seeded = [e for e in exps if e["is_seeded"]]

    def _side(e, bucket):
        return (e["experience_type"] in bucket) or (e.get("outcome_status") in bucket)
    pos = [e for e in strong_real if _side(e, _PRIOR_POS)]
    neg = [e for e in strong_real if _side(e, _PRIOR_NEG)]

    if not strong_real:
        net, factor = "NONE", 1.0
    elif len(neg) > len(pos):
        net, factor = "NEGATIVE", 0.8
    elif len(pos) > len(neg):
        net, factor = "POSITIVE", 1.1
    else:
        net, factor = "MIXED", 0.95
    return {
        "influenced": bool(strong_real), "net_signal": net, "confidence_factor": factor,
        "positive": len(pos), "negative": len(neg), "seeded_ignored": len(seeded),
        "episode_ids": [e["episode_id"] for e in strong_real],
        "provenance": "historical_experience",
        "note": ("Benzer bağlamda geçmiş GERÇEK güçlü deneyim yok; prior etkisiz." if not strong_real else
                 f"{len(strong_real)} gerçek güçlü precedent (pos={len(pos)}, neg={len(neg)}); "
                 f"seeded {len(seeded)} HARİÇ tutuldu."),
    }


# ---------- controlled adaptation ----------
def adaptation_guard(episodes: list[dict], feedback_outcome_conflict: bool = False) -> dict:
    """Adaptasyon yapılmalı mı? Guard koşulları. Güvenlik parametreleri DAİMA kapsam dışı."""
    reasons = []
    decided = [e for e in episodes if e.get("outcome_status") in ("OUTCOME_POSITIVE", "OUTCOME_NEGATIVE",
                                                                   "STRATEGY_SUCCESS", "STRATEGY_FAILURE")]
    pages = {e.get("site_id") or e.get("target_url") for e in episodes}
    if len(decided) < _MIN_SAMPLE:
        reasons.append(f"yetersiz örnek (<{_MIN_SAMPLE})")
    if feedback_outcome_conflict:
        reasons.append("feedback ile gerçek outcome çelişiyor")
    if len(pages) <= 1 and len(decided) > 0:
        reasons.append("örneklem tek sayfadan")
    allowed = len(reasons) == 0
    return {"allowed": allowed, "blocking_reasons": reasons, "decided_sample": len(decided)}


def propose_adaptation(*, parameter_scope: str, previous_parameters: dict, proposed_parameters: dict,
                       source_episode_ids: list, rationale: str, confidence: float,
                       source_lesson_ids: list | None = None, is_seeded: bool = False) -> dict:
    """İzlenebilir adaptasyon ÖNERİSİ (otomatik uygulanmaz; approval gerekir). Güvenlik/yetki
    parametrelerine DOKUNAMAZ."""
    if parameter_scope in PROTECTED_PARAMS or any(k in PROTECTED_PARAMS for k in proposed_parameters):
        raise PermissionError("güvenlik/yetki parametreleri öğrenme kapsamı dışıdır")
    aid = "ad_" + uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        conn.execute("INSERT INTO learning_adaptations(id,source_episode_ids,source_lesson_ids,parameter_scope,"
                     "previous_parameters,proposed_parameters,confidence,rationale,approval_requirement,"
                     "validation_status,is_seeded,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                     (aid, _j(source_episode_ids), _j(source_lesson_ids or []), parameter_scope,
                      _j(previous_parameters), _j(proposed_parameters), confidence, rationale,
                      "user_approval", "PROPOSED", 1 if is_seeded else 0, _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("learning", "adaptation_proposed", "learning", aid, "system", parameter_scope)
    return {"adaptation_id": aid, "validation_status": "PROPOSED", "approval_requirement": "user_approval"}


def list_adaptations() -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT id,parameter_scope,confidence,validation_status,is_seeded,created_at FROM learning_adaptations "
            "ORDER BY created_at DESC LIMIT 100").fetchall()]
    finally:
        conn.close()


def evaluate_learning(test_cases: list[dict]) -> dict:
    """SEEDED A/B: baseline (retrieval KAPALI) vs treatment (retrieval AÇIK) karar kalitesi.
    test_cases: [{"context": {...}, "candidate_strategy": str, "ground_truth": "good"|"bad"}].
    Treatment, bağlama benzer geçmiş deneyimlerdeki outcome'a göre aday stratejiyi kabul/ret eder;
    baseline deneyim görmez (varsayılan: kabul). SENTETİK — gerçek dünya öğrenmesi KANITI DEĞİL."""
    def baseline_decision(_case):
        return "accept"  # deneyim yok → varsayılan kabul (bilgisiz)

    def treatment_decision(case):
        exps = retrieve_experiences(case["context"], k=20)
        # yalnız GÜÇLÜ bağlam eşleşmesi (relevance>=0.67) kararı bilgilendirir — zayıf eşleşmeler
        # (ör. yalnız intent) gürültüdür, kararı bozmamalı.
        strong = [e for e in exps if e["relevance_score"] >= 0.67]
        neg = [e for e in strong if e["outcome_status"] in ("OUTCOME_NEGATIVE", "STRATEGY_FAILURE")]
        pos = [e for e in strong if e["outcome_status"] in ("OUTCOME_POSITIVE", "STRATEGY_SUCCESS")]
        # yeterli ve tutarlı negatif deneyim varsa reddet (kötü stratejiden kaçın); tek örnekle kalıcı yasak yok
        if len(neg) >= _MIN_SAMPLE and len(neg) > len(pos):
            return "reject"
        return "accept"

    def score(decider):
        tp = fp = tn = fn = 0
        for c in test_cases:
            d = decider(c); gt = c["ground_truth"]
            # "good" aday için doğru karar accept; "bad" için reject
            if gt == "bad" and d == "reject": tn += 1
            elif gt == "bad" and d == "accept": fp += 1   # kötüyü kabul = hata
            elif gt == "good" and d == "accept": tp += 1
            elif gt == "good" and d == "reject": fn += 1
        n = len(test_cases)
        bad = sum(1 for c in test_cases if c["ground_truth"] == "bad")
        good = n - bad
        return {"accept_good": round(tp / good, 3) if good else None,
                "reject_bad": round(tn / bad, 3) if bad else None,
                "false_accept_bad": round(fp / bad, 3) if bad else None,
                "decision_accuracy": round((tp + tn) / n, 3) if n else None}
    base = score(baseline_decision)
    treat = score(treatment_decision)
    return {"n": len(test_cases), "baseline": base, "treatment": treat, "seeded": True,
            "note": "SENTETİK A/B — mekanizma testi; gerçek kullanıcı outcome'u değil."}


def learning_status() -> dict:
    conn = db.connect()
    try:
        real_ep = conn.execute("SELECT count(*) FROM oracle_episodes WHERE is_seeded=0").fetchone()[0]
        seeded_ep = conn.execute("SELECT count(*) FROM oracle_episodes WHERE is_seeded=1").fetchone()[0]
        lessons = conn.execute("SELECT count(*) FROM oracle_lessons").fetchone()[0]
        outcomes = conn.execute("SELECT count(*) FROM outcome_measurements WHERE is_seeded=0").fetchone()[0]
    finally:
        conn.close()
    return {"real_episodes": real_ep, "seeded_episodes": seeded_ep, "lessons": lessons,
            "real_outcomes": outcomes,
            "real_world_learning_proven": False,
            "note": "Gerçek dünya öğrenmesi KANITLANMADI: gerçek kullanıcı feedback'i + gerçekleşmiş "
                    "SEO outcome gerekir. Mevcut mekanizma SEEDED verilerle test edilir."}
