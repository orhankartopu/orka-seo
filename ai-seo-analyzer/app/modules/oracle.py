"""Project Oracle — Intelligence Core (Phase 12).

Mevcut modüllerin verisini kullanarak proaktif intelligence üretir: değişiklik tespiti,
proje hafızası, günlük brief, en iyi hamle. Her insight kaynak tipini (observed/calculated/
inferred/predicted/ai_generated), kanıtını ve confidence'ını taşır. Veri yetersizse açıkça
'insufficient data' denir; anlamlı sinyal yoksa dürüstçe 'önemli değişiklik yok' denir.

İlkeler: tahmin ≠ kesin sonuç; korelasyon ≠ nedensellik; AI çıktısı gerçek kabul edilmez;
kritik mutation yok (yalnız insight + öneri → mevcut Action Engine + kullanıcı onayı).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from .. import db
from . import audit, opportunities, incidents, workflow_engine, action_engine, experiment_lab

SOURCE_TYPES = ["observed", "calculated", "inferred", "predicted", "ai_generated"]
_NOISE_PCT = 10.0  # bu eşiğin altındaki değişimler gürültü kabul edilir


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _insight(statement: str, source_type: str, confidence: str, category: str,
             evidence: dict | None = None, action: str | None = None) -> dict:
    return {"statement": statement, "source_type": source_type if source_type in SOURCE_TYPES else "inferred",
            "confidence": confidence, "category": category, "evidence": evidence or {}, "suggested_action": action}


# ================= CHANGE DETECTION =================
def _metrics_now() -> dict:
    conn = db.connect()
    try:
        def q(sql, p=()):
            return conn.execute(sql, p).fetchone()[0] or 0
        return {
            "sc_clicks": q("SELECT COALESCE(SUM(clicks),0) FROM search_console"),
            "sc_impressions": q("SELECT COALESCE(SUM(impressions),0) FROM search_console"),
            "opportunities_inbox": q("SELECT COUNT(*) FROM opportunities WHERE status='inbox'"),
            "tasks_open": q("SELECT COUNT(*) FROM seo_tasks WHERE status NOT IN ('completed','rejected')"),
            "workflows_active": q("SELECT COUNT(*) FROM workflows WHERE state NOT IN ('completed','cancelled') AND paused=0"),
            "experiments_active": q("SELECT COUNT(*) FROM experiments WHERE status IN ('planned','approved','implemented','measuring')"),
            "incidents_open": q("SELECT COUNT(*) FROM incidents WHERE status='open'"),
        }
    finally:
        conn.close()


def capture_snapshot() -> dict:
    """Mevcut metrikleri zaman serisine kaydeder (change detection baseline'ı zamanla oluşur)."""
    m = _metrics_now()
    conn = db.connect()
    try:
        for k, v in m.items():
            conn.execute("INSERT INTO oracle_metric_snapshots(metric,value,captured_at) VALUES (?,?,?)", (k, float(v), _now()))
        conn.commit()
    finally:
        conn.close()
    return {"captured": len(m), "metrics": m}


def detect_changes() -> dict:
    """Son iki anlık görüntü arasındaki anlamlı değişiklikleri (gürültü azaltmalı) döndürür."""
    conn = db.connect()
    try:
        metrics = [r[0] for r in conn.execute("SELECT DISTINCT metric FROM oracle_metric_snapshots").fetchall()]
        changes, insufficient = [], []
        for metric in metrics:
            rows = conn.execute("SELECT value,captured_at FROM oracle_metric_snapshots WHERE metric=? ORDER BY id DESC LIMIT 5",
                               (metric,)).fetchall()
            if len(rows) < 2:
                insufficient.append(metric)
                continue
            cur, base = rows[0][0], rows[1][0]
            if base == 0 and cur == 0:
                continue
            delta = cur - base
            pct = (delta / base * 100) if base else (100.0 if cur else 0.0)
            if abs(pct) < _NOISE_PCT and abs(delta) < 5:   # gürültü azaltma
                continue
            direction = "INCREASED" if delta > 0 else "DECREASED"
            if base == 0 and cur > 0:
                direction = "NEW"
            elif cur == 0 and base > 0:
                direction = "DISAPPEARED"
            # persistence: ardışık aynı yön
            persistence = 1
            for i in range(1, len(rows) - 1):
                d2 = rows[i][0] - rows[i + 1][0]
                if (d2 > 0) == (delta > 0) and d2 != 0:
                    persistence += 1
                else:
                    break
            mag = abs(pct)
            significance = "SIGNIFICANT" if mag >= 25 or persistence >= 3 else "MODERATE" if mag >= 10 else "MINOR"
            changes.append({
                "metric": metric, "baseline": base, "current": cur,
                "delta": round(delta, 1), "pct": round(pct, 1), "direction": direction,
                "magnitude": round(mag, 1), "persistence": persistence, "significance": significance,
                "confidence": "medium" if persistence >= 2 else "low",
                "source_type": "calculated",
            })
        changes.sort(key=lambda c: -c["magnitude"])
        return {"changes": changes, "insufficient_baseline": insufficient,
                "note": "Baseline zaman içinde biriken anlık görüntülerden; tek örnekte 'insufficient data'."}
    finally:
        conn.close()


# ================= PROJECT MEMORY =================
def add_node(ntype: str, title: str, detail: str = "", source: str = "system",
             source_type: str = "observed", confidence: float = 1.0, importance: float = 0.5,
             evidence: dict | None = None, dedup: bool = True) -> str | None:
    conn = db.connect()
    try:
        if dedup:
            ex = conn.execute("SELECT id FROM memory_nodes WHERE type=? AND title=? LIMIT 1", (ntype, title)).fetchone()
            if ex:
                conn.execute("UPDATE memory_nodes SET last_observed=? WHERE id=?", (_now(), ex[0]))
                conn.commit()
                return ex[0]
        nid = uuid.uuid4().hex[:12]
        conn.execute("INSERT INTO memory_nodes(id,type,title,detail,source,source_type,confidence,importance,"
                     "evidence,created_at,last_observed) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (nid, ntype, title[:160], detail[:400], source, source_type, confidence, importance,
                      json.dumps(evidence or {}, ensure_ascii=False), _now(), _now()))
        conn.commit()
        return nid
    finally:
        conn.close()


def add_edge(from_id: str, rel: str, to_id: str, confidence: float = 1.0) -> None:
    conn = db.connect()
    try:
        ex = conn.execute("SELECT 1 FROM memory_edges WHERE from_id=? AND rel=? AND to_id=?", (from_id, rel, to_id)).fetchone()
        if not ex:
            conn.execute("INSERT INTO memory_edges(from_id,rel,to_id,confidence,created_at) VALUES (?,?,?,?,?)",
                         (from_id, rel, to_id, confidence, _now()))
            conn.commit()
    finally:
        conn.close()


def sync_memory() -> dict:
    """Gerçek olaylardan hafıza üretir: onaylı aksiyonlar→kararlar, deney verdict'leri→sonuçlar,
    açık incident'lar→riskler. AI uydurması değil; observed/calculated kaynaklı."""
    added = 0
    proj = add_node("project", "ORHAN AI Ecosystem", "Kişisel AI operasyon + SEO Growth", source_type="observed", importance=1.0)
    conn = db.connect()
    try:
        # Kararlar: onaylanmış/tamamlanmış aksiyonlar
        for r in conn.execute("SELECT id,title,status FROM actions WHERE status IN ('APPROVED','COMPLETED') LIMIT 50").fetchall():
            nid = add_node("decision", f"Aksiyon onayı: {r[1]}"[:160], f"durum {r[2]}", source="action_engine", source_type="observed")
            if nid:
                add_edge(proj, "HAS_DECISION", nid); added += 1
        # Sonuçlar: deney verdict'leri
        for r in conn.execute("SELECT id,name,verdict,url FROM experiments WHERE verdict IS NOT NULL LIMIT 50").fetchall():
            nid = add_node("outcome", f"Deney sonucu: {r[1] or r[3]}"[:160], f"verdict {r[2]}", source="experiment_lab",
                           source_type="observed", confidence=0.7)
            if nid:
                add_edge(proj, "HAS_OUTCOME", nid); added += 1
        # Riskler: açık incident'lar
        for r in conn.execute("SELECT id,source,event FROM incidents WHERE status='open' LIMIT 20").fetchall():
            nid = add_node("risk", f"Açık olay: {r[1]}/{r[2]}"[:160], "incident açık", source="incidents", source_type="observed")
            if nid:
                add_edge(proj, "HAS_RISK", nid); added += 1
    finally:
        conn.close()
    audit.log("learning", "oracle_memory_sync", "memory", None, "system", f"{added} düğüm")
    return {"added": added, "project_id": proj}


def list_memory(ntype: str | None = None) -> list[dict]:
    conn = db.connect()
    try:
        if ntype:
            rows = conn.execute("SELECT * FROM memory_nodes WHERE type=? ORDER BY importance DESC, last_observed DESC LIMIT 200", (ntype,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM memory_nodes ORDER BY importance DESC, last_observed DESC LIMIT 200").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def relationships(node_id: str) -> dict:
    conn = db.connect()
    try:
        node = conn.execute("SELECT * FROM memory_nodes WHERE id=?", (node_id,)).fetchone()
        edges = conn.execute("SELECT from_id,rel,to_id FROM memory_edges WHERE from_id=? OR to_id=?", (node_id, node_id)).fetchall()
        rel = []
        for e in edges:
            other = e["to_id"] if e["from_id"] == node_id else e["from_id"]
            on = conn.execute("SELECT type,title FROM memory_nodes WHERE id=?", (other,)).fetchone()
            rel.append({"rel": e["rel"], "node": dict(on) if on else {"id": other}})
        return {"node": dict(node) if node else None, "relationships": rel}
    finally:
        conn.close()


def memory_summary() -> dict:
    conn = db.connect()
    try:
        by = {r[0]: r[1] for r in conn.execute("SELECT type, COUNT(*) FROM memory_nodes GROUP BY type").fetchall()}
        edges = conn.execute("SELECT COUNT(*) FROM memory_edges").fetchone()[0]
        return {"nodes": sum(by.values()), "by_type": by, "edges": edges}
    finally:
        conn.close()


# ================= STRATEGIC BEST MOVE (deterministik + açıklanabilir) =================
def best_move() -> dict:
    """Şu an için en iyi hamle: önceliklendirilmiş aksiyon/fırsatlardan deterministik seçim."""
    acts = action_engine.list_actions("active")
    acts = [a for a in acts if a["status"] in ("PENDING_APPROVAL", "DISCOVERED", "PLANNED")]
    opps = opportunities.list_opportunities("inbox")
    cand = None
    if acts:
        a = max(acts, key=lambda x: x.get("priority_score", 0))
        cand = {"kind": "action", "ref_id": a["id"], "title": a["title"],
                "why": f"{a['source']} · öncelik {a['priority']} (skor {round(a.get('priority_score',0))})",
                "benefit": "Onaylanıp yürütülürse ilgili iyileştirme uygulanır.",
                "effort": a.get("risk_level", "low"), "risk": a.get("risk_level", "low"),
                "confidence": "medium", "source_type": "calculated",
                "next_step": "Action Center'dan aç → AI Plan → Önizleme → Onay."}
    elif opps:
        o = max(opps, key=lambda x: x.get("score", 0))
        cand = {"kind": "opportunity", "ref_id": o["id"], "title": o["title"],
                "why": f"{o.get('source','')} · skor {round(o.get('score',0))}",
                "benefit": f"Etki {o.get('impact')}/efor {o.get('effort')}.",
                "effort": "low", "risk": "low", "confidence": o.get("data_confidence", "medium"),
                "source_type": "calculated",
                "next_step": "Fırsatı aç → görev/brief oluştur veya deney planla."}
    else:
        cand = {"kind": "none", "title": "Şu an acil bir hamle yok",
                "why": "Bekleyen yüksek öncelikli aksiyon veya fırsat yok.",
                "benefit": None, "effort": None, "risk": None, "confidence": "high",
                "source_type": "observed", "next_step": "Yeni veri import et veya keşif (discover) çalıştır."}
    cand["opportunity_cost"] = (f"{len(acts)+len(opps)-1} diğer öğe şimdilik beklerken bu seçildi."
                                if (len(acts) + len(opps)) > 1 else "Rakip öğe yok.")
    return cand


# ================= DAILY INTELLIGENCE BRIEF =================
def daily_brief(store: bool = True) -> dict:
    changes = detect_changes()["changes"]
    significant = [c for c in changes if c["significance"] in ("SIGNIFICANT", "MODERATE")]
    opps = opportunities.list_opportunities("inbox")
    inc = incidents.list_incidents("open")
    failed_actions = [a for a in action_engine.list_actions() if a["status"] in ("FAILED", "VERIFICATION_FAILED")]
    exp = experiment_lab.summary()

    what_changed = [_insight(
        f"{c['metric']}: {c['direction']} %{abs(c['pct'])} ({c['baseline']}→{c['current']}), kalıcılık {c['persistence']}",
        "calculated", c["confidence"], "change", {"metric": c["metric"]}) for c in significant[:5]]

    needs_attention = []
    for i in inc[:5]:
        needs_attention.append(_insight(f"Açık olay: {i['source']}/{i['event']}", "observed",
                                        "high" if i["severity"] == "critical" else "medium", "risk",
                                        {"incident_id": i["id"]}, "Operations › Olay Geçmişi"))
    for a in failed_actions[:3]:
        needs_attention.append(_insight(f"Başarısız aksiyon: {a['title']}", "observed", "medium", "risk",
                                        {"action_id": a["id"]}, "Action Center → incele"))
    for c in significant:
        if c["direction"] in ("DECREASED", "DISAPPEARED") and c["significance"] == "SIGNIFICANT":
            needs_attention.append(_insight(f"{c['metric']} belirgin düşüş (%{abs(c['pct'])})", "calculated",
                                            c["confidence"], "risk", {"metric": c["metric"]}, "Değişimi araştır"))

    new_opportunities = [_insight(f"{o['title']} (skor {round(o.get('score',0))})", "calculated",
                                  o.get("data_confidence", "medium"), "opportunity", {"opportunity_id": o["id"]},
                                  "Fırsatı aç") for o in opps[:5]]

    goal_progress = [_insight(
        f"Deney: {exp['positive_signals']} olumlu / {exp['negative_signals']} olumsuz / {exp['inconclusive']} belirsiz",
        "calculated", "medium", "progress", {"experiments": exp["by_status"]})] if exp["total"] else []

    bm = best_move()

    # Dürüstlük: hiçbir anlamlı sinyal yoksa
    has_signal = bool(what_changed or needs_attention or new_opportunities)
    headline = ("Bugün stratejini değiştirecek önemli bir değişiklik tespit edilmedi."
                if not has_signal else f"{len(what_changed)} önemli değişim, {len(needs_attention)} dikkat gerektiren konu.")

    brief = {
        "day": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "headline": headline,
        "what_changed": what_changed,
        "needs_attention": needs_attention,
        "new_opportunities": new_opportunities,
        "goal_progress": goal_progress,
        "best_move": bm,
        "ignore_for_now": _insight("Düşük öncelikli/gürültü değişimler brief dışı bırakıldı.", "calculated", "high", "meta")
                          if changes and not significant else None,
        "data_quality": {"insufficient_baseline": detect_changes()["insufficient_baseline"],
                         "note": "Zaman serisi kısa oldukça değişim güveni düşüktür."},
        "generated_at": _now(),
    }
    if store:
        conn = db.connect()
        try:
            conn.execute("INSERT INTO oracle_briefs(id,day,payload,created_at) VALUES (?,?,?,?)",
                         (uuid.uuid4().hex[:12], brief["day"], json.dumps(brief, ensure_ascii=False), _now()))
            conn.commit()
        finally:
            conn.close()
    return brief


def brief_history(limit: int = 30) -> list[dict]:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT day,payload,created_at FROM oracle_briefs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            try:
                out.append({"day": r[0], "created_at": r[2], **json.loads(r[1])})
            except (json.JSONDecodeError, TypeError):
                pass
        return out
    finally:
        conn.close()


# ================= UNIFIED INTELLIGENCE LOOP (pipeline) + OVERVIEW =================
def run_intelligence() -> dict:
    """Birleşik, kontrollü intelligence turu: data → memory → change → radar (üret+doğrula)
    → brief. Deterministik; kritik mutation YAPMAZ (yürütme Action Engine + onay üzerinden)."""
    from . import oracle_radar
    snap = capture_snapshot()
    mem = sync_memory()
    changes = detect_changes()
    radar_new = oracle_radar.generate()           # gelecek sinyalleri (gerçek veri varsa)
    radar_val = oracle_radar.validate_due()        # zamanı gelen tahminleri doğrula
    brief = daily_brief(store=True)
    audit.log("learning", "oracle_run", "oracle", None, "system",
              f"{len(changes['changes'])} değişim, {radar_new['created']} tahmin, {radar_val['validated']} doğrulandı")
    return {"snapshot": snap, "memory": mem, "changes": len(changes["changes"]),
            "predictions_created": radar_new["created"], "predictions_validated": radar_val["validated"],
            "brief_headline": brief["headline"]}


def overview() -> dict:
    from . import oracle_radar, oracle_missions
    ch = detect_changes()["changes"]
    significant = [c for c in ch if c["significance"] in ("SIGNIFICANT", "MODERATE")]
    opps = opportunities.list_opportunities("inbox")
    inc = incidents.list_incidents("open")
    radar = oracle_radar.summary()
    missions = oracle_missions.summary()
    foc = prioritize()
    return {
        "status": "online",
        "important_changes": len(significant),
        "new_opportunities": len(opps),
        "active_missions": missions["active"],
        "active_predictions": radar["active"],
        "prediction_accuracy": radar["accuracy"],
        "risks": len(inc),
        "best_move": best_move(),
        "do_now": foc["focus"]["DO_NOW"],
        "conflicts": len(foc["conflicts"]),
        "memory": memory_summary(),
        "data_quality_note": "Her insight kaynak tipi + confidence taşır; ölçülemeyen 'insufficient data'.",
        "generated_at": _now(),
    }


# ================= L7 STRATEGIC PRIORITIZER 2.0 =================
_FOCUS = {"do_now": 1, "next": 3}  # configurable focus limitleri


def prioritize() -> dict:
    """Tüm aday işleri DO_NOW/NEXT/DEFER/DONT_DO/BLOCKED olarak sınıflar; focus limiti +
    çakışma tespiti + açıklanabilirlik. Kullanıcıyı 20 işle boğmaz."""
    from . import oracle_missions
    cands = []
    for a in action_engine.list_actions("active"):
        if a["status"] in ("PENDING_APPROVAL", "DISCOVERED", "PLANNED"):
            cands.append({"kind": "action", "ref_id": a["id"], "title": a["title"],
                          "score": a.get("priority_score", 0), "risk": a.get("risk_level", "low"),
                          "url": a.get("payload", {}).get("url"), "confidence": "medium",
                          "mode": a.get("execution_mode")})
    for o in opportunities.list_opportunities("inbox"):
        cands.append({"kind": "opportunity", "ref_id": o["id"], "title": o["title"],
                      "score": o.get("score", 0), "risk": "low", "url": o.get("url"),
                      "confidence": o.get("data_confidence", "medium"), "mode": None})
    blocked_missions = [m for m in oracle_missions.list_missions("active") if m["status"] == "BLOCKED"]

    # çakışma: aynı URL için birden fazla aday
    from collections import Counter
    url_counts = Counter(c["url"] for c in cands if c.get("url"))
    conflicts = [{"url": u, "count": n} for u, n in url_counts.items() if n > 1]

    cands.sort(key=lambda c: -c["score"])
    buckets = {"DO_NOW": [], "NEXT": [], "DEFER": [], "DONT_DO": [], "BLOCKED": []}
    for i, c in enumerate(cands):
        # DONT_DO: düşük değer + yüksek risk + yürütülemez
        if c["score"] < 25 and c["risk"] == "high":
            bucket = "DONT_DO"
        elif i < _FOCUS["do_now"]:
            bucket = "DO_NOW"
        elif i < _FOCUS["do_now"] + _FOCUS["next"]:
            bucket = "NEXT"
        else:
            bucket = "DEFER"
        c["explain"] = {
            "why_now": f"Öncelik skoru {round(c['score'])} (en yüksekler önce).",
            "why_this": f"{c['kind']} · risk {c['risk']} · güven {c['confidence']}.",
            "if_not": "İlgili iyileştirme/fırsat beklemede kalır.",
            "alternative": "Listedeki bir sonraki öğe.",
            "opportunity_cost": f"{len(cands)-1} diğer öğe bu seçildiğinde bekler." if len(cands) > 1 else "Yok.",
        }
        buckets[bucket].append(c)
    for m in blocked_missions:
        buckets["BLOCKED"].append({"kind": "mission", "ref_id": m["id"], "title": m["title"],
                                   "reason": "Bağımlı görev tamamlanmadı."})
    return {
        "focus": buckets, "focus_limits": _FOCUS,
        "conflicts": conflicts,
        "total_candidates": len(cands),
        "note": "Focus limiti kullanıcıyı boğmaz; kalan işler DEFER/backlog. Her öğe açıklanabilir.",
    }


# ================= L9 LEARNING & OUTCOME CALIBRATION =================
def calibration() -> dict:
    """Confidence kalibrasyonu — yalnız gerçek, doğrulanmış sonuçlardan. Örneklem azsa dürüst.
    Model ağırlıklarını DEĞİŞTİRMEZ; yalnız ölçer (observed)."""
    from . import oracle_radar, opportunity_outcomes
    preds = [p for p in oracle_radar.list_predictions("VALIDATED")]
    # confidence bucket'ları
    buckets = {"0-20": [], "21-40": [], "41-60": [], "61-80": [], "81-100": []}
    def bucket_of(conf):
        pct = conf * 100
        return "0-20" if pct <= 20 else "21-40" if pct <= 40 else "41-60" if pct <= 60 else "61-80" if pct <= 80 else "81-100"
    for p in preds:
        buckets[bucket_of(p.get("confidence", 0))].append(p)
    cal = {}
    for b, items in buckets.items():
        n = len(items)
        confirmed = sum(1 for p in items if p.get("validation_result") == "confirmed")
        mid = {"0-20": 10, "21-40": 30, "41-60": 50, "61-80": 70, "81-100": 90}[b]
        actual = round(confirmed / n * 100, 1) if n else None
        cal[b] = {"count": n, "confirmed": confirmed, "failed": n - confirmed,
                  "actual_accuracy": actual,
                  "calibration_gap": round(actual - mid, 1) if actual is not None else None}
    total = len(preds)
    # fırsat sonuç kalitesi (reuse)
    try:
        opp_cal = opportunity_outcomes.calibration()
    except Exception:
        opp_cal = {}
    enough = total >= 5
    return {
        "prediction_sample": total,
        "status": "ok" if enough else "insufficient_sample",
        "prediction_accuracy": oracle_radar.accuracy(),
        "confidence_buckets": cal if enough else None,
        "opportunity_outcomes": {"sample": opp_cal.get("sample_size"), "measured": opp_cal.get("measured_outcomes"),
                                 "data_confidence": opp_cal.get("data_confidence")},
        "note": "Yalnız doğrulanmış tahmin/sonuç; unknown sonuçlar sayılmaz. Örneklem <5 ise bucket gösterilmez.",
    }
