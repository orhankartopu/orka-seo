"""Phase 18 Weakness & Opportunity Engine — Oracle kendi zayıflıklarını GERÇEK verilerle
keşfeder (tahmin etmez), kök neden araştırır ve ölçülebilir geliştirme fırsatlarına çevirir.

Mevcut sistemleri YENİDEN ÜRETMEZ; onların çıktısını okur ve ilişkilendirir:
Self-Model (yetenek), Experience (sonuç), Behavioral (strateji), Cognitive (karar/belirsizlik),
Action/Incident (güvenilirlik). DETERMINISTIK — LLM gerektirmez.

İLKELER: kanıtsız bulgu CONFIRMED değil; küçük örneklemden kesin hüküm yok; policy DENY tek
başına zayıflık değil; veri yoksa NOT_MEASURED/INSUFFICIENT_EVIDENCE. Priority şeffaf+deterministik;
eksik veride UNRANKED. Mutation/kod çalıştırma YOK — yalnız analiz + kontrollü inceleme görevi.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone

from .. import db
from . import audit, self_model, experience, behavioral_learning

_MIN_SAMPLE = 5          # güvenilir değerlendirme için
_LOW_SR = 0.6            # bunun altı başarı oranı güvenilirlik sorunu işareti
CATEGORIES = ["CAPABILITY_WEAKNESS", "VALIDATION_GAP", "DATA_GAP", "DECISION_QUALITY",
              "STRATEGY_PERFORMANCE", "RELIABILITY", "PERFORMANCE", "SECURITY", "ARCHITECTURE", "OBSERVABILITY"]
_SEV_RANK = {"low": 1, "medium": 2, "high": 3}
_COMPLEXITY_RANK = {"low": 1, "medium": 2, "high": 3}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _j(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def _loads(v, default=None):
    try:
        return json.loads(v) if v else (default if default is not None else {})
    except (json.JSONDecodeError, TypeError):
        return default if default is not None else {}


# ================= WEAKNESS DETECTION =================
def detect() -> dict:
    """Tüm gerçek kaynakları tarar, zayıflıkları tespit/günceller (dedup). Idempotent:
    aynı dedup_key güncellenir, çift kayıt olmaz."""
    t0 = time.time()
    found = []
    sources = []

    # A) Self-Model — yetenek zayıflıkları (Phase 14 weakness tohumunu kategoriye çevir)
    try:
        for w in self_model.weaknesses()["weaknesses"]:
            cat = {"CAPABILITY_GAP": "CAPABILITY_WEAKNESS", "TEST_GAP": "VALIDATION_GAP",
                   "RELIABILITY_GAP": "RELIABILITY", "DATA_GAP": "DATA_GAP"}.get(w["type"], "CAPABILITY_WEAKNESS")
            found.append(_mk(cat, cap=w["capability"], module="self_model",
                             title=f"{w['capability']} — {cat}",
                             desc=w["evidence"], evidence={"source": w["evidence"]},
                             evidence_source="self_model", sample=w.get("sample_size", 0),
                             severity=w["severity"],
                             investigation="Yetenek için test senaryoları ekle veya gerçek kullanım verisi topla."))
        sources.append("self_model")
    except Exception:
        pass

    # B) Experience — çelişkili/yetersiz dersler + yüksek başarısızlık
    try:
        for les in experience.lessons():
            if les["validation_status"] == "contradictory":
                found.append(_mk("DECISION_QUALITY", cap=None, module="experience",
                                 title=f"Çelişkili sonuç deseni: {les['pattern_key']}",
                                 desc=les["lesson"], evidence={"sample": les["sample_size"], "contradicting": les.get("contradicting_evidence")},
                                 evidence_source="experience", sample=les["sample_size"], severity="medium",
                                 investigation="Koşulları ayrıştır: deseni alt-bağlamlara böl, her birinde ayrı örneklem topla."))
        ov = experience.overview()
        if ov["failed"] >= 3 and ov["failed"] > ov["successful"]:
            found.append(_mk("RELIABILITY", cap=None, module="experience",
                             title="Başarısız sonuç oranı yüksek",
                             desc=f"{ov['failed']} başarısız / {ov['successful']} başarılı episode.",
                             evidence={"failed": ov["failed"], "successful": ov["successful"]},
                             evidence_source="experience", sample=ov["failed"] + ov["successful"], severity="high",
                             investigation="Başarısız episode'ları kategoriye göre incele; ortak kök nedeni ara."))
        sources.append("experience")
    except Exception:
        pass

    # C) Behavioral — düşük performanslı strateji + veri yetersizliği (baseline≠zayıflık)
    try:
        perf = behavioral_learning.performance()["by_strategy"]
        for sid, p in perf.items():
            if p["sample"] >= _MIN_SAMPLE and p["success_rate"] is not None and p["success_rate"] < _LOW_SR:
                found.append(_mk("STRATEGY_PERFORMANCE", cap=None, module="behavioral_learning",
                                 title=f"Strateji düşük performans: {sid}",
                                 desc=f"'{sid}' doğrulanmış başarı %{round(p['success_rate']*100)} (n={p['sample']}).",
                                 evidence={"success_rate": p["success_rate"], "sample": p["sample"]},
                                 evidence_source="behavioral", sample=p["sample"], severity="medium",
                                 investigation="Stratejiyi hangi kategorilerde başarısız olduğuna göre ayrıştır; alternatif karşılaştır."))
        bov = behavioral_learning.overview()
        if bov["total_decisions"] >= 5 and bov["strategies_with_sufficient_sample"] == 0:
            found.append(_mk("DATA_GAP", cap=None, module="behavioral_learning",
                             title="Strateji öğrenimi için örneklem yetersiz",
                             desc=f"{bov['total_decisions']} karar ama hiçbir stratejide yeterli doğrulanmış örneklem yok.",
                             evidence={"decisions": bov["total_decisions"], "verified": bov["verified_outcomes"]},
                             evidence_source="behavioral", sample=bov["verified_outcomes"], severity="low",
                             investigation="Daha fazla görevi sonuna kadar (verification) çalıştır; outcome biriktir."))
        sources.append("behavioral")
    except Exception:
        pass

    # D) Cognitive — karar kalitesi (NEED_MORE_DATA/BLOCKED sıklığı)
    try:
        conn = db.connect()
        rows = {r[0]: r[1] for r in conn.execute(
            "SELECT decision, COUNT(*) FROM cognitive_sessions GROUP BY decision").fetchall()}
        total = sum(rows.values())
        conn.close()
        need = rows.get("NEED_MORE_DATA", 0) + rows.get("BLOCKED", 0) + rows.get("DEFER", 0)
        if total >= 5 and need / total >= 0.6:
            found.append(_mk("DECISION_QUALITY", cap="decision_making", module="cognitive",
                             title="Kararların çoğu veri yetersizliğinden erteleniyor",
                             desc=f"{need}/{total} cognitive oturum NEED_MORE_DATA/BLOCKED/DEFER.",
                             evidence={"need_more_data": need, "total": total, "distribution": rows},
                             evidence_source="cognitive", sample=total, severity="medium",
                             investigation="Hangi veri türünün eksik olduğunu knowledge-gap kayıtlarından çıkar; o veriyi topla."))
        sources.append("cognitive")
    except Exception:
        pass

    # E) Action/Incident — güvenilirlik (başarısız yürütme; policy DENY HARİÇ)
    try:
        conn = db.connect()
        failed = conn.execute("SELECT COUNT(*) FROM actions WHERE status='FAILED'").fetchone()[0]
        inc = conn.execute("SELECT COUNT(*) FROM incidents WHERE status!='resolved'").fetchone()[0] if \
            conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='incidents'").fetchone() else 0
        conn.close()
        if failed >= 3:
            found.append(_mk("RELIABILITY", cap="action_execution", module="action_engine",
                             title="Aksiyon yürütme başarısızlıkları",
                             desc=f"{failed} aksiyon FAILED durumunda.",
                             evidence={"failed_actions": failed},
                             evidence_source="action", sample=failed, severity="high",
                             investigation="FAILED aksiyonların execution hatalarını incele; executor başına grupla."))
        if inc >= 1:
            found.append(_mk("RELIABILITY", cap=None, module="incidents",
                             title="Açık incident kayıtları",
                             desc=f"{inc} çözülmemiş incident.",
                             evidence={"open_incidents": inc}, evidence_source="incident", sample=inc, severity="medium",
                             investigation="Incident'leri önem sırasına göre çöz; tekrar edeni kök nedenle ilişkilendir."))
        sources.append("action")
    except Exception:
        pass

    # persist (dedup) + kök neden
    persisted = 0
    for w in found:
        wid = _upsert_weakness(w)
        if wid:
            _ensure_root_causes(wid, w)
            persisted += 1

    # opportunities üret
    opps = generate_opportunities()
    dur = int((time.time() - t0) * 1000)
    conn = db.connect()
    try:
        conn.execute("INSERT INTO oracle_weakness_scans(weaknesses_found,opportunities_generated,sources_scanned,"
                     "duration_ms,created_at) VALUES (?,?,?,?,?)",
                     (persisted, opps["generated"], _j(sources), dur, _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("learning", "weakness_scan", "weakness", None, "system", f"{persisted} zayıflık, {opps['generated']} fırsat")
    return {"weaknesses_found": persisted, "opportunities_generated": opps["generated"],
            "sources_scanned": sources, "duration_ms": dur,
            "note": "Yalnız gerçek veriden; kanıtsız bulgu CONFIRMED değil; veri yoksa NOT_MEASURED."}


def _mk(category, *, cap, module, title, desc, evidence, evidence_source, sample, severity, investigation) -> dict:
    # kanıt yeterliliğine göre durum — kanıtsız CONFIRMED olmaz
    status = "INSUFFICIENT_EVIDENCE" if sample < 3 else ("DETECTED" if sample < _MIN_SAMPLE else "CONFIRMED")
    confidence = round(min(0.3 + sample * 0.06, 0.9), 2) if sample else 0.2
    return {"category": category, "affected_capability": cap, "affected_module": module,
            "dedup_key": f"{category}:{evidence_source}:{cap or module}:{title[:40]}",
            "title": title, "description": desc, "evidence": evidence, "evidence_source": evidence_source,
            "sample_size": sample, "confidence": confidence, "severity": severity,
            "impact": _impact(severity, sample), "status": status, "suggested_investigation": investigation}


def _impact(severity: str, sample: int) -> str:
    if severity == "high":
        return "Yüksek — sistem güvenilirliği/karar kalitesini etkileyebilir."
    if severity == "medium":
        return "Orta — ilgili yetenekte doğruluk/verim kaybı olabilir."
    return "Düşük — çoğunlukla veri birikimiyle çözülür."


def _upsert_weakness(w: dict) -> str | None:
    conn = db.connect()
    try:
        ex = conn.execute("SELECT id, frequency FROM oracle_weaknesses WHERE dedup_key=?", (w["dedup_key"],)).fetchone()
        if ex:
            # tekrar görüldü: frekans +1, güncel kanıt/örneklem, kullanıcı durumu (DISMISSED/RESOLVED) korunur
            cur_status = conn.execute("SELECT status FROM oracle_weaknesses WHERE id=?", (ex[0],)).fetchone()[0]
            new_status = cur_status if cur_status in ("DISMISSED", "RESOLVED", "INVESTIGATING") else w["status"]
            conn.execute("UPDATE oracle_weaknesses SET evidence=?, sample_size=?, confidence=?, severity=?, "
                         "description=?, frequency=frequency+1, status=?, last_evaluated_at=? WHERE id=?",
                         (_j(w["evidence"]), w["sample_size"], w["confidence"], w["severity"], w["description"],
                          new_status, _now(), ex[0]))
            conn.commit()
            return ex[0]
        wid = uuid.uuid4().hex[:12]
        conn.execute("INSERT INTO oracle_weaknesses(id,dedup_key,title,description,category,affected_capability,"
                     "affected_module,evidence,evidence_source,sample_size,confidence,severity,impact,frequency,"
                     "status,suggested_investigation,related_weaknesses,detected_at,last_evaluated_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (wid, w["dedup_key"], w["title"], w["description"], w["category"], w["affected_capability"],
                      w["affected_module"], _j(w["evidence"]), w["evidence_source"], w["sample_size"], w["confidence"],
                      w["severity"], w["impact"], 1, w["status"], w["suggested_investigation"], _j([]), _now(), _now()))
        conn.commit()
        return wid
    finally:
        conn.close()


# ================= ROOT CAUSE ANALYSIS =================
_ROOT_CAUSE_TEMPLATES = {
    "CAPABILITY_WEAKNESS": [
        ("Yetenek henüz uygulanmadı", "Modül mevcut değil; yetenek tanımlı ama kodu yok.", "module eksik", "Eğer modül varsa bu neden geçersiz."),
        ("Örneklem çok küçük", "Gerçek kullanım verisi birikmemiş olabilir.", "düşük sample_size", "Yeterli örneklem varsa geçersiz."),
    ],
    "VALIDATION_GAP": [
        ("Test kapsamı eksik", "Yetenek için otomatik test senaryosu yok.", "test referansı bulunamadı", "Test eklendiyse geçersiz."),
        ("Gerçek kullanım yok", "Test var ama üretim/outcome verisi yok.", "sample_size=0", "Kullanım verisi varsa geçersiz."),
    ],
    "STRATEGY_PERFORMANCE": [
        ("Strateji bu bağlama uygun değil", "Seçilen reasoning stratejisi görev türüyle uyumsuz olabilir.", "düşük başarı oranı", "Kategori ayrıştırılınca bazı bağlamlarda başarılı olabilir."),
        ("Girdi/veri kalitesi düşük", "Strateji doğru ama besleyen veri yetersiz.", "veri boşlukları", "Veri kalitesi yüksekse geçersiz."),
        ("Örneklem küçük", "Sonuç dalgalanması örneklemden olabilir.", "n sınırlı", "Büyük örneklemde oran sabitse geçersiz."),
    ],
    "DECISION_QUALITY": [
        ("Veri eksikliği kararı engelliyor", "Karar için gereken kanıt türü sistemde yok.", "NEED_MORE_DATA sıklığı", "Veri mevcutsa geçersiz."),
        ("Doğrulama mekanizması yetersiz", "Sonuç ölçülemediği için karar belirsiz kalıyor.", "verification yok", "Doğrulama varsa geçersiz."),
    ],
    "RELIABILITY": [
        ("Yürütme hatası (executor)", "Belirli bir executor tekrar başarısız oluyor olabilir.", "FAILED aksiyonlar", "Hatalar dağınıksa tek executor nedeni geçersiz."),
        ("Harici servis/bağlantı", "Dış bağımlılık yanıt vermemiş olabilir.", "zaman aşımı kalıpları", "Hatalar dahili ise geçersiz."),
    ],
    "DATA_GAP": [
        ("Yeterli outcome birikmedi", "Sistem yeni; görevler henüz sonuçlanmadı.", "düşük verified sayısı", "Yeterli sonuç varsa geçersiz."),
    ],
}


def _ensure_root_causes(wid: str, w: dict) -> None:
    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM oracle_root_causes WHERE weakness_id=? LIMIT 1", (wid,)).fetchone():
            return  # zaten var; tekrar üretme (immutable hipotezler)
        templates = _ROOT_CAUSE_TEMPLATES.get(w["category"], [("Belirsiz", "Yeterli kanıt yok.", "-", "-")])
        for (hyp, expl, support, counter) in templates:
            conn.execute("INSERT INTO oracle_root_causes(id,weakness_id,hypothesis,explanation,supporting_evidence,"
                         "counter_evidence,confidence,additional_data_needed,validation_method,causality,created_at) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (uuid.uuid4().hex[:12], wid, hyp, expl, _j([support]), _j([counter]),
                          round(min(0.2 + w["sample_size"] * 0.05, 0.7), 2),
                          "Daha fazla örneklem / kategori ayrıştırma",
                          "İlgili kaynaktan ek veri topla ve oranı yeniden ölç.", "not_established", _now()))
        conn.commit()
    finally:
        conn.close()


# ================= OPPORTUNITY ENGINE =================
def generate_opportunities() -> dict:
    """Tespit edilen (DISMISSED olmayan) zayıflıkları ölçülebilir fırsatlara çevirir (dedup)."""
    conn = db.connect()
    try:
        weaks = [dict(r) for r in conn.execute(
            "SELECT * FROM oracle_weaknesses WHERE status NOT IN ('DISMISSED','RESOLVED')").fetchall()]
    finally:
        conn.close()
    generated = 0
    for w in weaks:
        opp = _opportunity_for(w)
        if _upsert_opportunity(opp) == "created":
            generated += 1
    return {"generated": generated}


def _opportunity_for(w: dict) -> dict:
    cap = w["affected_capability"] or w["affected_module"]
    # somut + ölçülebilir başarı kriteri (kötü "AI'yı geliştir" değil)
    crit_map = {
        "VALIDATION_GAP": f"'{cap}' için en az 20 test senaryosu ekle; ≥%90'ında beklenen sonucu üret; önceki/sonraki maturity karşılaştır.",
        "CAPABILITY_WEAKNESS": f"'{cap}' modülünü uygula veya gerçek kullanım verisi topla; en az 5 doğrulanmış kullanım biriktir.",
        "STRATEGY_PERFORMANCE": f"'{cap}' stratejisini kategori bazında ayrıştır; en az 10 doğrulanmış sonuçla başarı oranını ≥%70'e çıkar.",
        "DECISION_QUALITY": "Eksik veri türünü belirle ve topla; NEED_MORE_DATA oranını %60 altına indir (en az 10 oturumda ölç).",
        "RELIABILITY": f"'{cap}' için FAILED/ incident kök nedenini çöz; sonraki 10 çalıştırmada başarısızlığı sıfıra indir.",
        "DATA_GAP": "Daha fazla görevi verification'a kadar çalıştır; en az 5 stratejide ≥5 doğrulanmış örneklem biriktir.",
    }
    complexity = {"CAPABILITY_WEAKNESS": "high", "STRATEGY_PERFORMANCE": "medium", "VALIDATION_GAP": "medium",
                  "RELIABILITY": "medium", "DECISION_QUALITY": "low", "DATA_GAP": "low"}.get(w["category"], "medium")
    phase = {"CAPABILITY_WEAKNESS": "Phase 19 (Improvement Lab)", "STRATEGY_PERFORMANCE": "Phase 16 devam",
             "VALIDATION_GAP": "Phase 20 (Validation)", "DATA_GAP": "Operasyonel (veri biriktirme)"}.get(w["category"], "Phase 19")
    return {"dedup_key": f"opp:{w['dedup_key']}", "title": f"{cap} — {w['category']} giderme",
            "description": w["description"], "source_weaknesses": [w["id"]],
            "target_capabilities": [w["affected_capability"]] if w["affected_capability"] else [],
            "expected_benefit": w["impact"],
            "measurable_success_criteria": crit_map.get(w["category"], f"'{cap}' için ölçülebilir iyileşme hedefi tanımla ve önce/sonra karşılaştır."),
            "estimated_complexity": complexity, "estimated_risk": "low",
            "estimated_resource_cost": complexity, "dependencies": [],
            "recommended_phase": phase, "confidence": w["confidence"],
            "weakness": w}


def _upsert_opportunity(opp: dict) -> str:
    w = opp["weakness"]
    score, factors = _priority(opp, w)
    conn = db.connect()
    try:
        ex = conn.execute("SELECT id, status FROM oracle_opportunities WHERE dedup_key=?", (opp["dedup_key"],)).fetchone()
        if ex:
            # kullanıcı durumunu koru; yalnız skoru güncelle
            keep = ex[1] if ex[1] in ("ACCEPTED", "REJECTED", "DEFERRED", "COMPLETED") else "PROPOSED"
            conn.execute("UPDATE oracle_opportunities SET priority_score=?, priority_factors=?, confidence=?, "
                         "description=?, status=?, updated_at=? WHERE id=?",
                         (score, _j(factors), opp["confidence"], opp["description"], keep, _now(), ex[0]))
            conn.commit()
            return "updated"
        oid = uuid.uuid4().hex[:12]
        conn.execute("INSERT INTO oracle_opportunities(id,dedup_key,title,description,source_weaknesses,"
                     "target_capabilities,expected_benefit,measurable_success_criteria,estimated_complexity,"
                     "estimated_risk,estimated_resource_cost,dependencies,recommended_phase,priority_score,"
                     "priority_factors,confidence,status,created_at,updated_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (oid, opp["dedup_key"], opp["title"], opp["description"], _j(opp["source_weaknesses"]),
                      _j(opp["target_capabilities"]), opp["expected_benefit"], opp["measurable_success_criteria"],
                      opp["estimated_complexity"], opp["estimated_risk"], opp["estimated_resource_cost"],
                      _j(opp["dependencies"]), opp["recommended_phase"], score, _j(factors), opp["confidence"],
                      "PROPOSED", _now(), _now()))
        conn.commit()
        return "created"
    finally:
        conn.close()


# ================= DETERMINISTIC PRIORITIZATION =================
def _priority(opp: dict, w: dict):
    """Şeffaf, deterministik skor. Eksik kanıtta None (UNRANKED)."""
    if w["sample_size"] < 3 or w["confidence"] is None:
        return None, {"reason": "INSUFFICIENT_DATA — kanıt yetersiz, skor üretilmedi."}
    sev = _SEV_RANK.get(w["severity"], 1) / 3          # 0..1
    conf = w["confidence"]                              # 0..1
    freq = min(w.get("frequency", 1) / 5, 1)           # 0..1
    complexity = _COMPLEXITY_RANK.get(opp["estimated_complexity"], 2) / 3
    risk = _SEV_RANK.get(opp["estimated_risk"], 1) / 3
    # fayda yönlü (+), maliyet/risk/karmaşıklık ters (−). Ağırlıklar şeffaf.
    score = round(100 * (0.35 * sev + 0.25 * conf + 0.15 * freq - 0.15 * complexity - 0.10 * risk), 1)
    score = max(score, 0.0)
    return score, {"severity": round(sev, 2), "confidence": round(conf, 2), "frequency": round(freq, 2),
                   "complexity_penalty": round(complexity, 2), "risk_penalty": round(risk, 2),
                   "formula": "100*(0.35*severity + 0.25*confidence + 0.15*frequency - 0.15*complexity - 0.10*risk)"}


# ================= STATE TRANSITIONS =================
_WEAK_STATES = {"DETECTED", "INVESTIGATING", "CONFIRMED", "HYPOTHESIS", "INSUFFICIENT_EVIDENCE", "RESOLVED", "DISMISSED"}
_OPP_STATES = {"PROPOSED", "UNDER_REVIEW", "ACCEPTED", "REJECTED", "DEFERRED", "COMPLETED", "SUPERSEDED"}


def set_weakness_status(wid: str, status: str, actor: str = "user") -> dict:
    if status not in _WEAK_STATES:
        raise ValueError("Geçersiz durum.")
    conn = db.connect()
    try:
        if not conn.execute("SELECT 1 FROM oracle_weaknesses WHERE id=?", (wid,)).fetchone():
            raise ValueError("Zayıflık bulunamadı.")
        conn.execute("UPDATE oracle_weaknesses SET status=?, last_evaluated_at=? WHERE id=?", (status, _now(), wid))
        conn.commit()
    finally:
        conn.close()
    audit.log("learning", "weakness_status", "weakness", wid, actor, status)
    return get_weakness(wid)


def set_opportunity_status(oid: str, status: str, actor: str = "user") -> dict:
    if status not in _OPP_STATES:
        raise ValueError("Geçersiz durum.")
    conn = db.connect()
    try:
        if not conn.execute("SELECT 1 FROM oracle_opportunities WHERE id=?", (oid,)).fetchone():
            raise ValueError("Fırsat bulunamadı.")
        conn.execute("UPDATE oracle_opportunities SET status=?, updated_at=? WHERE id=?", (status, _now(), oid))
        conn.commit()
    finally:
        conn.close()
    audit.log("learning", "opportunity_status", "opportunity", oid, actor, status)
    return get_opportunity(oid)


def create_investigation(oid: str, actor: str = "user") -> dict:
    """Kabul edilen fırsat için Action Engine'de KONTROLLÜ inceleme görevi oluşturur (preview_only;
    yürütme/kod değişikliği YOK; onay gate korunur). Mevcut Action Engine yeniden üretilmez."""
    opp = get_opportunity(oid)
    if not opp:
        raise ValueError("Fırsat bulunamadı.")
    from . import action_engine as ae
    aid = ae._create("weakness_opportunity", f"oracle://opportunity/{oid}", "growth_opportunity_review",
                     f"İnceleme: {opp['title']}"[:120], opp["measurable_success_criteria"][:200],
                     {"opportunity_id": oid}, {"source": "phase18"},
                     ae._priority(70, 50, 60, 20, 10), "low", opp.get("confidence") or 0.5)
    conn = db.connect()
    try:
        conn.execute("UPDATE oracle_opportunities SET investigation_action_id=?, status='UNDER_REVIEW', updated_at=? WHERE id=?",
                     (aid, _now(), oid))
        conn.commit()
    finally:
        conn.close()
    audit.log("learning", "opportunity_investigation", "opportunity", oid, actor, f"action {aid}")
    return {"opportunity_id": oid, "action_id": aid, "status": "UNDER_REVIEW",
            "note": "Yalnız inceleme görevi (preview_only) oluşturuldu; otomatik yürütme/kod değişikliği yok, onay gerekir."}


# ================= READ =================
def _weak_row(r) -> dict:
    d = dict(r)
    d["evidence"] = _loads(d.get("evidence"))
    d["related_weaknesses"] = _loads(d.get("related_weaknesses"), [])
    return d


def weaknesses(category: str | None = None, status: str | None = None) -> list[dict]:
    conn = db.connect()
    try:
        q = "SELECT * FROM oracle_weaknesses"
        cond, params = [], []
        if category:
            cond.append("category=?"); params.append(category)
        if status:
            cond.append("status=?"); params.append(status)
        if cond:
            q += " WHERE " + " AND ".join(cond)
        q += " ORDER BY CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, confidence DESC"
        return [_weak_row(r) for r in conn.execute(q, params).fetchall()]
    finally:
        conn.close()


def get_weakness(wid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM oracle_weaknesses WHERE id=?", (wid,)).fetchone()
        if not r:
            return None
        d = _weak_row(r)
        d["root_causes"] = [dict(rc) | {"supporting_evidence": _loads(rc["supporting_evidence"], []),
                                        "counter_evidence": _loads(rc["counter_evidence"], [])}
                            for rc in conn.execute("SELECT * FROM oracle_root_causes WHERE weakness_id=? ORDER BY confidence DESC", (wid,)).fetchall()]
        return d
    finally:
        conn.close()


def _opp_row(r) -> dict:
    d = dict(r)
    for k in ("source_weaknesses", "target_capabilities", "dependencies", "priority_factors"):
        d[k] = _loads(d.get(k), [] if k != "priority_factors" else {})
    d["ranked"] = d.get("priority_score") is not None
    return d


def opportunities(status: str | None = None) -> list[dict]:
    conn = db.connect()
    try:
        if status:
            rows = conn.execute("SELECT * FROM oracle_opportunities WHERE status=? ORDER BY priority_score DESC NULLS LAST", (status,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM oracle_opportunities ORDER BY priority_score DESC NULLS LAST").fetchall()
        return [_opp_row(r) for r in rows]
    finally:
        conn.close()


def get_opportunity(oid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM oracle_opportunities WHERE id=?", (oid,)).fetchone()
        return _opp_row(r) if r else None
    finally:
        conn.close()


def overview() -> dict:
    conn = db.connect()
    try:
        total_w = conn.execute("SELECT COUNT(*) FROM oracle_weaknesses").fetchone()[0]
        by_cat = {r[0]: r[1] for r in conn.execute("SELECT category, COUNT(*) FROM oracle_weaknesses GROUP BY category").fetchall()}
        by_status = {r[0]: r[1] for r in conn.execute("SELECT status, COUNT(*) FROM oracle_weaknesses GROUP BY status").fetchall()}
        total_o = conn.execute("SELECT COUNT(*) FROM oracle_opportunities").fetchone()[0]
        open_o = conn.execute("SELECT COUNT(*) FROM oracle_opportunities WHERE status IN ('PROPOSED','UNDER_REVIEW')").fetchone()[0]
        last_scan = conn.execute("SELECT created_at FROM oracle_weakness_scans ORDER BY created_at DESC LIMIT 1").fetchone()
    finally:
        conn.close()
    caps = len(self_model.capabilities())
    return {"total_capabilities": caps, "total_weaknesses": total_w, "weaknesses_by_category": by_cat,
            "confirmed": by_status.get("CONFIRMED", 0), "insufficient_evidence": by_status.get("INSUFFICIENT_EVIDENCE", 0),
            "total_opportunities": total_o, "open_opportunities": open_o,
            "last_scan": last_scan[0] if last_scan else None,
            "note": ("Zayıflıklar gerçek Self-Model/Experience/Behavioral/Cognitive/Action verisinden; "
                     "kanıtsız bulgu CONFIRMED değil. Yüksek öncelik = otomatik uygulama DEĞİL. "
                     "Phase 18 analiz+fırsat üretir; kod üretimi/sandbox (Phase 19+) henüz yok.")}


def scans(limit: int = 50) -> list[dict]:
    conn = db.connect()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM oracle_weakness_scans ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()
    for r in rows:
        r["sources_scanned"] = _loads(r.get("sources_scanned"), [])
    return rows
