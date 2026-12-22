"""ORACLE ONE — Proactive Intelligence Engine.

Oracle yalnız mesaj beklemez: planlı/olay-tetikli analizle ÖNEMLİ gündemleri kendisi keşfeder.
Her olay kullanıcıya bildirilmez — önce ÖNEM skoru hesaplanır; düşük değerliler elenir/biriktirilir.
Aynı olay tekrar gündem açmaz (dedup_key). Gündem yapısı: ne keşfettim / neden önemli / hangi kanıt /
benim görüşüm / alternatif / öneri / hangi karar.

Deterministik tetik değerlendirmesi (gerçek veriden). Uygulama kapalıyken de olaylar kaybolmaz
(kalıcı proactive_insights tablosu).
"""
from __future__ import annotations

import json
import uuid

from . import opportunity_intel, brand_brain, conversation_engine, audit
from .. import db

SURFACE_THRESHOLD = 0.5   # bu altı bildirime dönüşmez (biriktirilir/elenir)
# 7 boyutlu, YAPILANDIRILABİLİR önem ağırlıkları (toplam normalize edilir).
_W = {"brand_impact": 0.22, "urgency": 0.16, "evidence_confidence": 0.16,
      "opportunity_value": 0.16, "goal_alignment": 0.14, "time_sensitivity": 0.08,
      "user_relevance": 0.08}
# Geriye dönük takma adlar (eski dims anahtarları yeni boyutlara eşlenir).
_ALIAS = {"strategic_impact": "brand_impact", "opportunity_size": "opportunity_value"}


def _now() -> str:
    import datetime as dt
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _j(v):
    return json.dumps(v, ensure_ascii=False) if v is not None else None


def _score(dims: dict, weights: dict | None = None) -> tuple[float, dict]:
    w = {**_W, **(weights or {})}
    wsum = sum(w.values()) or 1.0
    # takma adları çöz
    d = dict(dims)
    for old, new in _ALIAS.items():
        if old in d and new not in d:
            d[new] = d[old]
    total = 0.0
    bd = {}
    for k, weight in w.items():
        v = float(d.get(k, 0.0))
        c = (weight / wsum) * v
        bd[k] = round(c, 3)
        total += c
    return round(total, 3), bd


# ---------------------------------------------------------- triggers (deterministic)
def _detect() -> list[dict]:
    """Mevcut sistemlerden tetik olaylarını toplar. Her olay dims + dedup_key taşır."""
    events: list[dict] = []

    # 1) Yüksek değerli SEO fırsatı
    try:
        opp = opportunity_intel.analyze(limit=10)
        for o in opp.get("opportunities", [])[:3]:
            prio = (o.get("priority") or "").upper()
            if prio in ("CRITICAL", "HIGH"):
                events.append({
                    "event_type": "high_value_opportunity",
                    "dedup_key": f"opp:{o.get('opportunity_id')}",
                    "title": f"Öncelikli fırsat: {o.get('target_keyword') or o.get('recommended_action')}",
                    "finding": o.get("scoring_explanation") or o.get("recommended_action"),
                    "evidence": {"opportunity_id": o.get("opportunity_id"), "priority": prio,
                                 "source": "opportunity_intel"},
                    "oracle_opinion": "Bu fırsat öncelikli; içerik/iç link yatırımı değerlendirilmeli.",
                    "alternative_view": "Düşük riskli alternatif: mevcut sayfayı iyileştir.",
                    "recommendation": "Stratejik brief oluşturup tartışalım.",
                    "decision_requested": "Bu fırsata yatırım yapılsın mı?",
                    "dims": {"strategic_impact": 0.7 if prio == "CRITICAL" else 0.55,
                             "evidence_confidence": float(o.get("confidence") or 0.5),
                             "urgency": 0.6 if prio == "CRITICAL" else 0.4,
                             "opportunity_size": 0.6, "user_relevance": 0.6},
                })
    except Exception:
        pass

    # 2) Marka bilgisinde çelişki
    try:
        for c in brand_brain.list_conflicts(status="open")[:3]:
            events.append({
                "event_type": "brand_conflict",
                "dedup_key": f"conflict:{c.get('id')}",
                "title": f"Marka bilgisi çelişkisi: {c.get('category')}·{c.get('attr')}",
                "finding": f"'{c.get('value_a')}' ({c.get('tier_a')}) vs '{c.get('value_b')}' ({c.get('tier_b')})",
                "evidence": {"conflict_id": c.get("id"), "source": "brand_conflicts"},
                "oracle_opinion": "Çelişki stratejik kararı bozabilir; çözülmeli.",
                "alternative_view": "Düşük güvenli değeri reddet veya kullanıcıya sor.",
                "recommendation": "Çelişkiyi çöz (resolve_conflict).",
                "decision_requested": "Hangi değer doğru?",
                "dims": {"strategic_impact": 0.6, "evidence_confidence": 0.7, "urgency": 0.5,
                         "opportunity_size": 0.3, "user_relevance": 0.7},
            })
    except Exception:
        pass

    # 3) Eksik marka bilgisi stratejik kararı engelliyor
    try:
        gaps = brand_brain.knowledge_gaps()
        glist = gaps.get("gaps") or []
        if len(glist) >= 5:
            events.append({
                "event_type": "blocking_brand_gap",
                "dedup_key": f"gaps:{len(glist)}",
                "title": f"{len(glist)} eksik marka bilgisi stratejik kararı sınırlıyor",
                "finding": "Hedef/kitle/otorite bilgileri eksik; brief güveni düşük kalıyor.",
                "evidence": {"gap_count": len(glist), "source": "brand_brain.knowledge_gaps"},
                "oracle_opinion": "Önce DISCOVERY ile temel marka bilgisini tamamlamalıyız.",
                "alternative_view": "Düşük güvenli kararla ilerle (riskli).",
                "recommendation": "Keşif sorularını cevapla.",
                "decision_requested": "Discovery sorularını şimdi cevaplayalım mı?",
                "dims": {"strategic_impact": 0.5, "evidence_confidence": 0.8, "urgency": 0.3,
                         "opportunity_size": 0.2, "user_relevance": 0.5},
            })
    except Exception:
        pass

    # 4) Süresi gelen deney (varsa)
    try:
        conn = db.connect()
        try:
            rows = conn.execute(
                "SELECT id,hypothesis FROM experiments WHERE status IN ('running','RUNNING') "
                "AND (review_at IS NOT NULL AND review_at <= ?) LIMIT 3", (_now(),)).fetchall()
        except Exception:
            rows = []
        finally:
            conn.close()
        for e in rows:
            events.append({
                "event_type": "experiment_due",
                "dedup_key": f"exp:{e['id']}",
                "title": "Süresi gelen deney değerlendirilmeli",
                "finding": e["hypothesis"] if "hypothesis" in e.keys() else str(e["id"]),
                "evidence": {"experiment_id": e["id"], "source": "experiments"},
                "oracle_opinion": "Deney sonucu ölçülmeli ve ders çıkarılmalı.",
                "alternative_view": "Deneyi uzat (veri azsa).",
                "recommendation": "Sonucu kaydet (measure_outcome).",
                "decision_requested": "Deney sonucu nedir?",
                "dims": {"strategic_impact": 0.5, "evidence_confidence": 0.6, "urgency": 0.6,
                         "opportunity_size": 0.4, "user_relevance": 0.5},
            })
    except Exception:
        pass

    return events


def _evidence_key(ev: dict) -> str:
    """dedup_key'e kanıt imzası ekler → aynı koşul tekrar sunulmaz; YENİ KANIT gelince yeniden değerlendirilir."""
    import hashlib
    sig = hashlib.sha1(json.dumps(ev.get("evidence"), sort_keys=True, ensure_ascii=False).encode(), usedforsecurity=False).hexdigest()[:8]
    return f"{ev['dedup_key']}:{sig}"


def _priority(importance: float) -> str:
    from . import event_bus
    return event_bus.severity_from_importance(importance)


def scan(weights: dict | None = None) -> dict:
    """Tetikleri değerlendir, önem skorla (7 boyut), olay kaydet, eşiği geçenleri (dedup) gündem üret.

    dedup kanıt-duyarlıdır: reddedilen gündem aynı koşulda tekrar açılmaz; yeni kanıt gelince yeni
    anahtar → yeniden değerlendirilir. Mevcut proactive_insights/notifications KORUNUR.
    """
    from . import event_bus
    events = _detect()
    created, suppressed, duplicate = 0, 0, 0
    by_priority: dict[str, int] = {}
    # Her insight KISA ömürlü transaction ile yazılır (event_bus ayrı bağlantı kullandığından DB lock önlenir).
    for ev in events:
        dims = dict(ev["dims"])
        dims.setdefault("goal_alignment", 0.5 if ev["event_type"] in ("blocking_brand_gap", "high_value_opportunity") else 0.4)
        dims.setdefault("time_sensitivity", dims.get("urgency", 0.4))
        score, bd = _score(dims, weights)
        sev = event_bus.severity_from_importance(score)
        full_key = _evidence_key(ev)
        event_bus.record_event(event_type=ev["event_type"], dedup_key=full_key,
                               entity=ev.get("title"), source="proactive_scan",
                               evidence_refs=ev.get("evidence"), severity=sev,
                               confidence=dims.get("evidence_confidence"))
        if score < SURFACE_THRESHOLD:
            suppressed += 1
            event_bus.mark_processed(full_key, state="suppressed")
            continue
        conn = db.connect()
        try:
            exists = conn.execute("SELECT id FROM proactive_insights WHERE dedup_key=?", (full_key,)).fetchone()
            if exists:
                duplicate += 1
                conn.close()
                continue
            iid = "pi_" + uuid.uuid4().hex[:12]
            prio = _priority(score)
            conn.execute(
                "INSERT INTO proactive_insights(id,event_type,dedup_key,title,finding,importance,"
                "importance_breakdown,evidence,oracle_opinion,alternative_view,recommendation,"
                "decision_requested,status,priority,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (iid, ev["event_type"], full_key, ev["title"], ev["finding"], score,
                 _j(bd), _j(ev["evidence"]), ev["oracle_opinion"], ev["alternative_view"],
                 ev["recommendation"], ev["decision_requested"], "open", prio, _now()))
            conn.commit()
        finally:
            conn.close()
        event_bus.mark_processed(full_key, state="insight_created", insight_id=iid)
        by_priority[prio] = by_priority.get(prio, 0) + 1
        created += 1
    audit.log("system", "proactive_scan", "proactive", None, "oracle",
              f"created={created} suppressed={suppressed} dup={duplicate}")
    return {"detected": len(events), "created": created, "suppressed_low_value": suppressed,
            "duplicate": duplicate, "threshold": SURFACE_THRESHOLD, "by_priority": by_priority}


def list_insights(status: str = "open", limit: int = 50) -> list[dict]:
    conn = db.connect()
    try:
        q = "SELECT * FROM proactive_insights"
        params: list = []
        if status and status != "all":
            q += " WHERE status=?"
            params.append(status)
        q += " ORDER BY importance DESC, created_at DESC LIMIT ?"
        params.append(limit)
        out = []
        for r in conn.execute(q, params).fetchall():
            d = dict(r)
            d["importance_breakdown"] = json.loads(d["importance_breakdown"]) if d.get("importance_breakdown") else None
            d["evidence"] = json.loads(d["evidence"]) if d.get("evidence") else None
            out.append(d)
        return out
    finally:
        conn.close()


def _set_status(iid: str, status: str, *, defer_until: str | None = None) -> dict:
    conn = db.connect()
    try:
        if not conn.execute("SELECT 1 FROM proactive_insights WHERE id=?", (iid,)).fetchone():
            raise ValueError("insight bulunamadı")
        conn.execute("UPDATE proactive_insights SET status=?, defer_until=?, updated_at=? WHERE id=?",
                     (status, defer_until, _now(), iid))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "proactive_status", "proactive", iid, "user", status)
    return {"insight_id": iid, "status": status}


def dismiss(iid: str) -> dict:
    return _set_status(iid, "dismissed")


def defer(iid: str, until: str) -> dict:
    return _set_status(iid, "deferred", defer_until=until)


def open_conversation(iid: str) -> dict:
    """Gündemi tartışmaya aç: insight'tan STRATEGIC konuşma başlatır, ilk mesaj gündem yapısıyla."""
    insights = [i for i in list_insights(status="all", limit=500) if i["id"] == iid]
    if not insights:
        raise ValueError("insight bulunamadı")
    ins = insights[0]
    conv = conversation_engine.start_conversation(mode="STRATEGIC", title=ins["title"])
    agenda = (f"Ne keşfettim: {ins['finding']}\n"
              f"Neden önemli: önem {ins['importance']} (öncelik {ins.get('priority') or '-'})\n"
              f"Kanıt: {json.dumps(ins.get('evidence'), ensure_ascii=False)}\n"
              f"Görüşüm: {ins['oracle_opinion']}\n"
              f"Alternatif yorum: {ins['alternative_view']}\n"
              f"Risk: Aksiyon alınmazsa fırsat/otorite kaybı veya sorunun büyümesi.\n"
              f"Önerim: {ins['recommendation']}\n"
              f"Senden beklediğim karar: {ins['decision_requested']}")
    conversation_engine._add_message(conv["conversation_id"], "oracle", agenda, msg_type="opinion",
                                     opinion={"basis": "proactive_insight", "insight_id": iid})
    conn = db.connect()
    try:
        conn.execute("UPDATE proactive_insights SET status='discussed', conversation_id=?, updated_at=? WHERE id=?",
                     (conv["conversation_id"], _now(), iid))
        conn.commit()
    finally:
        conn.close()
    return {"insight_id": iid, "conversation_id": conv["conversation_id"], "agenda": agenda}
