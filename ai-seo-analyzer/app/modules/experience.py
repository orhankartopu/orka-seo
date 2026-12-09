"""Phase 15 Experience Engine — gerçek görev sonuçlarını yeniden kullanılabilir deneyime
ve DOĞRULANMIŞ derse çevirir.

İLKELER (dürüstlük):
- Episode'lar GERÇEK kayıtlardan türetilir (Action Engine, Cognitive, Predictions, Experiments);
  anlamsız olay kaydedilmez, (source, source_ref) ile tekilleştirilir.
- Korelasyon nedensellik olarak sunulmaz; tek başarılı deneyim evrensel kural yapılmaz.
- Yetersiz veri YETERSİZ kalır; eksik outcome başarı sayılmaz; çelişkili kanıt KORUNUR.
- Memory Graph (memory_nodes) yeniden üretilmez; doğrulanan ders oraya düğüm+kenar olarak bağlanır.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from .. import db
from . import audit, oracle

_MIN_SAMPLE = 3          # bir deseni ders adayı yapmak için asgari episode
_VALIDATE_SAMPLE = 5     # 'validated' için asgari örneklem
_OUTCOME = ("success", "failure", "partial", "unknown", "pending")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _j(v) -> str:
    return json.dumps(v, ensure_ascii=False)


# ================= EPISODE KAYDI (gerçek kaynaklardan) =================
def record_episode(source: str, source_ref: str, *, task: str, objective: str = "", context: str = "",
                   strategy: str = "", decision: str = "", action_taken: str = "", execution_result: str = "",
                   verification_result: str = "", outcome: str = "unknown", prediction: str = "",
                   actual_outcome: str = "", errors: str = "", user_corrections: str = "",
                   duration_ms: int = 0, confidence: float | None = None, data: dict | None = None) -> str | None:
    """Tek bir anlamlı episode kaydeder. (source, source_ref) tekil — tekrar kaydı birleştirir/günceller."""
    if outcome not in _OUTCOME:
        outcome = "unknown"
    conn = db.connect()
    try:
        ex = conn.execute("SELECT id FROM oracle_episodes WHERE source=? AND source_ref=?",
                          (source, source_ref)).fetchone()
        if ex:
            # outcome/doğrulama güncellenebilir (ör. tahmin sonradan doğrulandı) — çift kayıt olmaz
            conn.execute("UPDATE oracle_episodes SET outcome=?, actual_outcome=?, verification_result=?, "
                         "execution_result=?, data=? WHERE id=?",
                         (outcome, actual_outcome, verification_result, execution_result,
                          _j(data or {}), ex[0]))
            conn.commit()
            return ex[0]
        eid = uuid.uuid4().hex[:12]
        conn.execute("INSERT INTO oracle_episodes(id,source,source_ref,task,context,objective,strategy,decision,"
                     "action_taken,execution_result,verification_result,outcome,prediction,actual_outcome,errors,"
                     "user_corrections,duration_ms,confidence,data,created_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (eid, source, source_ref, task[:200], context[:400], objective[:200], strategy[:80],
                      decision[:200], action_taken[:200], execution_result[:300], verification_result[:200],
                      outcome, prediction[:200], actual_outcome[:200], errors[:300], user_corrections[:300],
                      duration_ms, confidence, _j(data or {}), _now()))
        conn.commit()
        return eid
    finally:
        conn.close()


def sync_episodes() -> dict:
    """Gerçek sistemden yeni/bitmiş görevleri tarar, episode'a çevirir (dedup). Mutation yapmaz."""
    created = 0
    conn = db.connect()
    try:
        # 1) Action Engine — tamamlanan/başarısız aksiyonlar (en zengin yaşam döngüsü)
        try:
            rows = conn.execute("SELECT id,type,title,status,plan,execution,verification,confidence FROM actions "
                                "WHERE status IN ('COMPLETED','FAILED','VERIFIED')").fetchall()
        except Exception:
            rows = []
        for r in rows:
            d = dict(r)
            plan = _loads(d.get("plan")); exe = _loads(d.get("execution")); ver = _loads(d.get("verification"))
            outcome = "success" if d["status"] in ("COMPLETED", "VERIFIED") else "failure"
            vr = ver.get("verdict", "") if isinstance(ver, dict) else ""
            if record_episode("action", d["id"], task=d["title"] or d["type"], objective=d["type"],
                              strategy=(plan.get("objective", "") if isinstance(plan, dict) else "")[:60] or d["type"],
                              decision="execute", action_taken=d["type"],
                              execution_result=str(exe.get("result", exe))[:200] if isinstance(exe, dict) else "",
                              verification_result=vr, outcome=outcome, confidence=d.get("confidence")):
                created += 1
        # 2) Cognitive oturumları
        try:
            crows = conn.execute("SELECT id,problem,category,tier,decision,confidence FROM cognitive_sessions").fetchall()
        except Exception:
            crows = []
        for r in crows:
            d = dict(r)
            record_episode("cognitive", d["id"], task=d["problem"], objective=d["category"],
                           strategy=f"{d['category']}/{d['tier']}", decision=d["decision"] or "",
                           outcome="pending", confidence=d.get("confidence"))
            created += 1
        # 3) Doğrulanmış tahminler (gerçek prediction→actual)
        try:
            prows = conn.execute("SELECT id,statement,type,validation_result,accuracy_score,status FROM oracle_predictions "
                                 "WHERE validation_result IS NOT NULL").fetchall()
        except Exception:
            prows = []
        for r in prows:
            d = dict(r)
            oc = "success" if d["validation_result"] == "confirmed" else (
                "failure" if d["validation_result"] == "not_confirmed" else "unknown")
            record_episode("prediction", d["id"], task=d["statement"] or d["type"], objective=d["type"],
                           strategy="prediction", prediction=d["statement"] or "",
                           actual_outcome=d["validation_result"], outcome=oc,
                           confidence=d.get("accuracy_score"))
            created += 1
        # 4) Sonuçlanmış deneyler
        try:
            erows = conn.execute("SELECT id,url,hypothesis,verdict FROM experiments WHERE verdict IS NOT NULL "
                                 "AND verdict!='pending'").fetchall()
        except Exception:
            erows = []
        for r in erows:
            d = dict(r)
            oc = "success" if d["verdict"] == "success" else ("failure" if d["verdict"] == "fail" else "partial")
            record_episode("experiment", d["id"], task=d["hypothesis"] or f"Deney {d['url']}", objective="experiment",
                           strategy="experiment", actual_outcome=d["verdict"], outcome=oc)
            created += 1
    finally:
        conn.close()
    audit.log("learning", "experience_sync", "experience", None, "system", f"{created} episode senkron")
    return {"synced": created, "total": _count("oracle_episodes"), "at": _now()}


def _loads(v):
    try:
        return json.loads(v) if v else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def _count(table: str) -> int:
    conn = db.connect()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


# ================= EXPERIENCE EXTRACTION (desen → ders adayı) =================
def extract() -> dict:
    """Episode'ları desene göre gruplar (strateji+sonuç), yeterli örneklemde ders adayı üretir.
    Tek örnekten kural çıkarmaz; çelişkili kanıt korunur; nedensellik iddia edilmez."""
    conn = db.connect()
    try:
        eps = [dict(r) for r in conn.execute(
            "SELECT id,strategy,outcome,source,task FROM oracle_episodes WHERE outcome!='pending'").fetchall()]
    finally:
        conn.close()
    # desen anahtarı: strateji (küçük harf). Her desende başarı/başarısızlık dağılımı.
    groups: dict[str, dict] = {}
    for e in eps:
        key = (e["strategy"] or e["source"] or "unknown").lower().strip()[:60]
        g = groups.setdefault(key, {"ids": [], "success": 0, "failure": 0, "partial": 0, "tasks": []})
        g["ids"].append(e["id"])
        g[e["outcome"]] = g.get(e["outcome"], 0) + 1
        if len(g["tasks"]) < 3:
            g["tasks"].append(e["task"][:60])

    created, updated, skipped = 0, 0, 0
    for key, g in groups.items():
        sample = len(g["ids"])
        if sample < _MIN_SAMPLE:
            skipped += 1
            continue
        succ, fail = g["success"], g["failure"]
        decided = succ + fail
        sr = round(succ / decided, 2) if decided else None
        contradicting = []
        # çelişki: hem belirgin başarı hem başarısızlık varsa koru
        if succ and fail and min(succ, fail) / max(succ, fail) >= 0.34:
            contradicting.append(f"{succ} başarı / {fail} başarısızlık — karışık sonuç")
        if sr is None:
            status, conf, lesson = "insufficient_data", 0.2, f"'{key}' için sonuç verisi yetersiz."
        elif contradicting:
            status, conf = "contradictory", 0.3
            lesson = f"'{key}' sonuçları karışık; koşula bağlı — tek yönlü kural çıkarılamaz."
        elif sample >= _VALIDATE_SAMPLE and sr >= 0.7:
            status, conf = "validated", round(min(0.4 + sr * 0.5, 0.9), 2)
            lesson = f"'{key}' yaklaşımı bu koşullarda yüksek başarı gösterdi (%{round(sr*100)}, n={sample}). Korelasyon; nedensellik kanıtlanmadı."
        elif sample >= _VALIDATE_SAMPLE and sr <= 0.3:
            status, conf = "validated", round(min(0.4 + (1 - sr) * 0.5, 0.9), 2)
            lesson = f"'{key}' yaklaşımı bu koşullarda düşük başarı gösterdi (%{round(sr*100)}, n={sample}). Gözden geçirilmeli."
        else:
            status, conf = "reviewing", 0.4
            lesson = f"'{key}' için eğilim var (%{round(sr*100) if sr is not None else '?'}, n={sample}) ama doğrulama için örneklem/kesinlik yetersiz."
        r = _upsert_lesson(key, lesson, g["ids"], {"success": succ, "failure": fail, "partial": g.get("partial", 0),
                                                    "sample": sample, "success_rate": sr, "examples": g["tasks"]},
                           sample, conf, status, contradicting)
        created += r == "created"
        updated += r == "updated"
    audit.log("learning", "experience_extract", "experience", None, "system",
              f"{created} yeni + {updated} güncel ders; {skipped} yetersiz")
    return {"lessons_created": created, "lessons_updated": updated, "patterns_skipped_insufficient": skipped,
            "note": "Tek örnekten kural çıkarılmaz; çelişkili kanıt korunur; nedensellik iddia edilmez."}


def _upsert_lesson(pattern_key, lesson, ep_ids, evidence, sample, conf, status, contradicting) -> str:
    conn = db.connect()
    try:
        ex = conn.execute("SELECT id FROM oracle_lessons WHERE pattern_key=?", (pattern_key,)).fetchone()
        if ex:
            conn.execute("UPDATE oracle_lessons SET lesson=?, source_episodes=?, evidence=?, sample_size=?, "
                         "confidence=?, validation_status=?, contradicting_evidence=? WHERE id=?",
                         (lesson, _j(ep_ids), _j(evidence), sample, conf, status, _j(contradicting), ex[0]))
            conn.commit()
            return "updated"
        lid = uuid.uuid4().hex[:12]
        conn.execute("INSERT INTO oracle_lessons(id,lesson,pattern_key,source_episodes,evidence,sample_size,"
                     "confidence,validation_status,contradicting_evidence,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (lid, lesson, pattern_key, _j(ep_ids), _j(evidence), sample, conf, status,
                      _j(contradicting), _now()))
        conn.commit()
        return "created"
    finally:
        conn.close()


# ================= LESSON DOĞRULAMA (Memory Graph entegrasyonu) =================
def validate_lesson(lid: str, actor: str = "user") -> dict:
    """Bir dersi doğrular ve Memory Graph'a (semantic/strategic düğüm) bağlar. Yetersiz/çelişkili
    ders doğrulanamaz — dürüstçe reddedilir."""
    les = get_lesson(lid)
    if not les:
        raise ValueError("Ders bulunamadı.")
    if les["sample_size"] < _VALIDATE_SAMPLE:
        raise ValueError(f"Doğrulama için yetersiz örneklem (n={les['sample_size']} < {_VALIDATE_SAMPLE}).")
    if les["validation_status"] == "contradictory":
        raise ValueError("Çelişkili kanıt içeren ders doğrulanamaz; önce çelişki çözülmeli.")
    # Memory Graph'a bağla (reuse — yeni depo değil)
    nid = oracle.add_node("strategy", les["lesson"][:120], f"pattern: {les['pattern_key']}",
                          source="experience", source_type="observed",
                          confidence=les["confidence"] or 0.6,
                          evidence={"lesson_id": lid, "sample": les["sample_size"]})
    conn = db.connect()
    try:
        conn.execute("UPDATE oracle_lessons SET validation_status='validated', memory_node_id=?, last_validated=? "
                     "WHERE id=?", (nid, _now(), lid))
        conn.commit()
    finally:
        conn.close()
    audit.log("learning", "lesson_validated", "lesson", lid, actor, les["pattern_key"])
    return get_lesson(lid)


# ================= READ =================
def _ep_row(r) -> dict:
    d = dict(r)
    d["data"] = _loads(d.get("data"))
    return d


def episodes(limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        return [_ep_row(r) for r in conn.execute(
            "SELECT * FROM oracle_episodes ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()


def get_episode(eid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM oracle_episodes WHERE id=?", (eid,)).fetchone()
        return _ep_row(r) if r else None
    finally:
        conn.close()


def _lesson_row(r) -> dict:
    d = dict(r)
    for k in ("source_episodes", "evidence", "contradicting_evidence"):
        d[k] = _loads(d.get(k))
    return d


def lessons(status: str | None = None, limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        if status:
            rows = conn.execute("SELECT * FROM oracle_lessons WHERE validation_status=? ORDER BY sample_size DESC LIMIT ?",
                                (status, limit)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM oracle_lessons ORDER BY sample_size DESC, created_at DESC LIMIT ?",
                                (limit,)).fetchall()
        return [_lesson_row(r) for r in rows]
    finally:
        conn.close()


def get_lesson(lid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM oracle_lessons WHERE id=?", (lid,)).fetchone()
        return _lesson_row(r) if r else None
    finally:
        conn.close()


def overview() -> dict:
    conn = db.connect()
    try:
        total = conn.execute("SELECT COUNT(*) FROM oracle_episodes").fetchone()[0]
        by_outcome = {r[0]: r[1] for r in conn.execute(
            "SELECT outcome, COUNT(*) FROM oracle_episodes GROUP BY outcome").fetchall()}
        by_status = {r[0]: r[1] for r in conn.execute(
            "SELECT validation_status, COUNT(*) FROM oracle_lessons GROUP BY validation_status").fetchall()}
        last = conn.execute("SELECT MAX(last_validated) FROM oracle_lessons").fetchone()[0]
        total_lessons = conn.execute("SELECT COUNT(*) FROM oracle_lessons").fetchone()[0]
    finally:
        conn.close()
    return {
        "total_episodes": total, "episodes_by_outcome": by_outcome,
        "successful": by_outcome.get("success", 0), "failed": by_outcome.get("failure", 0),
        "total_lessons": total_lessons, "lessons_by_status": by_status,
        "validated_lessons": by_status.get("validated", 0),
        "pending_validation": by_status.get("reviewing", 0) + by_status.get("new", 0),
        "last_validated": last,
        "note": ("Değerler gerçek episode/ders kayıtlarından. Eksik outcome başarı sayılmaz; "
                 "yetersiz/çelişkili dersler doğrulanmış sayılmaz."),
    }


def analytics() -> dict:
    conn = db.connect()
    try:
        by_source = {r[0]: r[1] for r in conn.execute(
            "SELECT source, COUNT(*) FROM oracle_episodes GROUP BY source").fetchall()}
        by_strategy = [{"strategy": r[0], "n": r[1]} for r in conn.execute(
            "SELECT strategy, COUNT(*) FROM oracle_episodes WHERE strategy!='' GROUP BY strategy "
            "ORDER BY COUNT(*) DESC LIMIT 10").fetchall()]
        decided = conn.execute("SELECT COUNT(*) FROM oracle_episodes WHERE outcome IN ('success','failure')").fetchone()[0]
        succ = conn.execute("SELECT COUNT(*) FROM oracle_episodes WHERE outcome='success'").fetchone()[0]
    finally:
        conn.close()
    return {"episodes_by_source": by_source, "top_strategies": by_strategy,
            "measured_success_rate": round(succ / decided, 2) if decided else None,
            "decided_sample": decided,
            "note": "Başarı oranı yalnız sonuçlanmış (success/failure) episode'lardan; pending hariç."}
