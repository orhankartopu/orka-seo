"""ORACLE ONE — Brand Brain. Markayı GÜVEN SEVİYESİ + PROVENANCE ile tanır.

İlkeler:
- Oracle ÇIKARSADIĞI bilgiyi kendiliğinden VERIFIED yapamaz (confidence enforcement).
- Kullanıcı onaylı bilgi doğru kaynakla (USER_CONFIRMED + owner=user) saklanır.
- Çelişkili iddialar gizlenmez: brand_conflicts kaydı açılır; düşük güven yüksek güveni sessizce EZEMEZ.
- Bilinmeyen bilgi UYDURULMAZ (UNKNOWN / knowledge gap).
- Aynı soru tekrar üretilmez (discovery_questions UNIQUE(category,attr) + cevaplanmışı atlar).
- Değişiklikler brand_knowledge_history'ye yazılır (geçmiş kaybolmaz).
İkinci bir evidence sistemi değildir: ortak kanıt sözleşmesi (value/source/confidence/limitations) buradadır;
ilişkiler mevcut Knowledge Graph ile kurulabilir. LLM çıktısı doğrulanmış karar olarak saklanmaz.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from .. import db
from ..config import settings
from . import audit

TIERS = ["VERIFIED", "USER_CONFIRMED", "OBSERVED", "INFERRED", "PROPOSED", "UNKNOWN"]
_RANK = {t: len(TIERS) - i for i, t in enumerate(TIERS)}  # VERIFIED en yüksek
CATEGORIES = ["identity", "audience", "service", "authority", "competitive", "voice"]
# Kategori başına beklenen çekirdek nitelikler (gap tespiti + soru üretimi için).
EXPECTED = {
    "identity": ["brand_name", "website", "industry", "vision", "mission", "values", "positioning",
                 "differentiation", "brand_promise"],
    "audience": ["segments", "needs", "problems", "buying_motivation", "objections"],
    "service": ["services", "primary_service", "benefit", "problem_solved"],
    "authority": ["expertise", "proof", "references", "trust_signals"],
    "competitive": ["competitors", "market_gaps", "strengths", "weaknesses"],
    "voice": ["tone", "terminology", "avoid", "narration_level"],
}
# Stratejik önem (soru önceliği).
_IMPORTANCE = {"positioning": 1.0, "vision": 0.95, "differentiation": 0.95, "segments": 0.9, "values": 0.85,
               "primary_service": 0.9, "proof": 0.85, "tone": 0.7, "competitors": 0.8}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TierViolation(ValueError):
    pass


def _validate_tier(tier: str, source_type: str | None, owner: str | None, source_reference: str | None) -> None:
    """GÜVEN ENFORCEMENT. Oracle/sistem kendiliğinden VERIFIED/USER_CONFIRMED üretemez."""
    if tier not in TIERS:
        raise TierViolation(f"geçersiz confidence_tier: {tier}")
    if tier == "VERIFIED" and not (source_type in ("website", "user_input") and source_reference):
        raise TierViolation("VERIFIED yalnız doğrulanabilir kaynak (website/user_input) + source_reference ile.")
    if tier == "USER_CONFIRMED" and owner != "user":
        raise TierViolation("USER_CONFIRMED yalnız owner=user ile saklanır.")


def _row(r) -> dict:
    return dict(r) if r else None


def get_knowledge(category: str, attr: str, entity_ref: str | None = None) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM brand_knowledge WHERE category=? AND attr=? AND "
                         "IFNULL(entity_ref,'')=IFNULL(?,'') AND status='active'",
                         (category, attr, entity_ref)).fetchone()
        return _row(r)
    finally:
        conn.close()


def upsert_knowledge(*, category: str, attr: str, value: str, confidence_tier: str,
                     source_type: str | None = None, source_reference: str | None = None,
                     owner: str = "system", entity_ref: str | None = None,
                     impact: str | None = None, limitations: str | None = None,
                     actor: str = "system", reason: str = "") -> dict:
    """Marka bilgisi ekler/günceller. Güven enforcement + çelişki tespiti + geçmiş.
    Döner: {knowledge, conflict (varsa), action: created|updated|superseded|conflict}."""
    if category not in CATEGORIES:
        raise ValueError(f"geçersiz category: {category}")
    _validate_tier(confidence_tier, source_type, owner, source_reference)
    existing = get_knowledge(category, attr, entity_ref)
    ts = _now()
    conn = db.connect()
    try:
        if existing and (existing["value"] or "") == (value or ""):
            # aynı değer → yalnız tazele (verified_at/updated_at)
            conn.execute("UPDATE brand_knowledge SET confidence_tier=?, verified_at=?, updated_at=? WHERE id=?",
                         (confidence_tier if _RANK[confidence_tier] >= _RANK[existing["confidence_tier"]]
                          else existing["confidence_tier"],
                          ts if confidence_tier in ("VERIFIED", "USER_CONFIRMED") else existing["verified_at"],
                          ts, existing["id"]))
            conn.commit()
            return {"knowledge": get_knowledge(category, attr, entity_ref), "action": "updated"}
        if existing and _RANK[confidence_tier] < _RANK[existing["confidence_tier"]]:
            # DÜŞÜK güven, YÜKSEK güveni EZEMEZ → çelişki kaydı (mevcut aktif kalır)
            cid = "cf_" + uuid.uuid4().hex[:12]
            conn.execute("INSERT INTO brand_conflicts(id,category,attr,entity_ref,value_a,value_b,tier_a,tier_b,"
                         "knowledge_id,status,created_at) VALUES (?,?,?,?,?,?,?,?,?, 'open',?)",
                         (cid, category, attr, entity_ref, existing["value"], value,
                          existing["confidence_tier"], confidence_tier, existing["id"], ts))
            conn.commit()
            audit.log("learning", "brand_conflict", "brand_knowledge", existing["id"], actor, f"{category}.{attr}")
            return {"knowledge": existing, "conflict_id": cid, "action": "conflict"}
        kid = existing["id"] if existing else "bk_" + uuid.uuid4().hex[:12]
        if existing:
            conn.execute("INSERT INTO brand_knowledge_history(knowledge_id,prev_value,new_value,prev_tier,new_tier,"
                         "actor,reason,created_at) VALUES (?,?,?,?,?,?,?,?)",
                         (kid, existing["value"], value, existing["confidence_tier"], confidence_tier, actor, reason, ts))
            conn.execute("UPDATE brand_knowledge SET value=?, confidence_tier=?, source_type=?, source_reference=?,"
                         "owner=?, impact=?, limitations=?, verified_at=?, updated_at=? WHERE id=?",
                         (value, confidence_tier, source_type, source_reference, owner, impact, limitations,
                          ts if confidence_tier in ("VERIFIED", "USER_CONFIRMED") else None, ts, kid))
            action = "superseded"
        else:
            conn.execute("INSERT INTO brand_knowledge(id,category,attr,value,entity_ref,confidence_tier,source_type,"
                         "source_reference,owner,impact,limitations,observed_at,verified_at,status,created_at,updated_at) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?, 'active',?,?)",
                         (kid, category, attr, value, entity_ref, confidence_tier, source_type, source_reference,
                          owner, impact, limitations, ts,
                          ts if confidence_tier in ("VERIFIED", "USER_CONFIRMED") else None, ts, ts))
            action = "created"
        conn.commit()
    finally:
        conn.close()
    audit.log("learning", f"brand_knowledge_{action}", "brand_knowledge", kid, actor, f"{category}.{attr}={confidence_tier}")
    return {"knowledge": get_knowledge(category, attr, entity_ref), "action": action}


def list_knowledge(category: str | None = None) -> list[dict]:
    conn = db.connect()
    try:
        q = "SELECT * FROM brand_knowledge WHERE status='active'"
        p = []
        if category:
            q += " AND category=?"; p.append(category)
        q += " ORDER BY category, attr"
        return [_row(r) for r in conn.execute(q, p).fetchall()]
    finally:
        conn.close()


def history(knowledge_id: str) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM brand_knowledge_history WHERE knowledge_id=? ORDER BY id DESC", (knowledge_id,)).fetchall()]
    finally:
        conn.close()


def list_conflicts(status: str = "open") -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM brand_conflicts WHERE status=? ORDER BY created_at DESC", (status,)).fetchall()]
    finally:
        conn.close()


def resolve_conflict(cid: str, *, keep: str, actor: str = "user") -> dict:
    """Çelişkiyi çöz: keep='a' (mevcut) | 'b' (yeni değer). 'b' seçilirse yeni değer USER_CONFIRMED olur."""
    conn = db.connect()
    try:
        c = conn.execute("SELECT * FROM brand_conflicts WHERE id=?", (cid,)).fetchone()
        if not c:
            raise ValueError("conflict bulunamadı")
        c = dict(c)
    finally:
        conn.close()
    if keep == "b":
        upsert_knowledge(category=c["category"], attr=c["attr"], value=c["value_b"], entity_ref=c["entity_ref"],
                         confidence_tier="USER_CONFIRMED", source_type="user_input", owner="user",
                         actor=actor, reason=f"conflict {cid} resolved -> b")
    conn = db.connect()
    try:
        conn.execute("UPDATE brand_conflicts SET status='resolved', resolution=?, resolved_at=? WHERE id=?",
                     (f"kept_{keep}", _now(), cid))
        conn.commit()
    finally:
        conn.close()
    audit.log("user_decision", "brand_conflict_resolved", "brand_conflict", cid, actor, f"kept_{keep}")
    return {"conflict_id": cid, "kept": keep, "status": "resolved"}


def knowledge_gaps() -> dict:
    """Eksik marka bilgileri (UNKNOWN). Beklenen nitelikler − mevcut aktif bilgiler."""
    present = {(k["category"], k["attr"]) for k in list_knowledge()}
    gaps = []
    for cat, attrs in EXPECTED.items():
        for a in attrs:
            if (cat, a) not in present:
                gaps.append({"category": cat, "attr": a, "importance": _IMPORTANCE.get(a, 0.5)})
    gaps.sort(key=lambda g: -g["importance"])
    return {"gaps": gaps, "count": len(gaps)}


# ---------- Discovery Engine ----------
def discover() -> dict:
    """Mevcut site/içerik verisinden marka bilgisi ÖNERİR (PROPOSED/OBSERVED; VERIFIED YAPMAZ) +
    eksikler için öncelikli sorular üretir. Mevcut kaynakları kontrol eder; aynı soruyu tekrar sormaz."""
    from .. import repositories as repo
    proposed = 0
    # identity.website (gözlem), brand_name (öneri) — config'ten, uydurma değil
    site = settings.TARGET_SITE
    if not get_knowledge("identity", "website"):
        upsert_knowledge(category="identity", attr="website", value=site, confidence_tier="OBSERVED",
                         source_type="system_observation", source_reference="config", owner="system",
                         actor="oracle", reason="discovery"); proposed += 1
    if not get_knowledge("identity", "brand_name"):
        upsert_knowledge(category="identity", attr="brand_name", value=site.split(".")[0].replace("-", " ").title(),
                         confidence_tier="PROPOSED", source_type="model_inference", owner="oracle",
                         limitations="Site adından çıkarım; kullanıcı onayı gerekir.", actor="oracle",
                         reason="discovery"); proposed += 1
    # service öneri: crawl edilmiş sayfa başlıklarından (PROPOSED)
    try:
        pages = [p for p in repo.pages.list(site="self") if p.get("title")][:8]
    except Exception:
        pages = []
    for p in pages:
        if not get_knowledge("service", "services", entity_ref=p["url"]):
            upsert_knowledge(category="service", attr="services", value=p["title"], entity_ref=p["url"],
                             confidence_tier="INFERRED", source_type="system_observation",
                             source_reference=p["url"], owner="oracle",
                             limitations="Sayfa başlığından çıkarım.", actor="oracle", reason="discovery"); proposed += 1
    # Gap → öncelikli sorular (dedup UNIQUE(category,attr); cevaplanmışı atlar)
    questions = _generate_questions()
    return {"proposed_knowledge": proposed, "questions_created": questions,
            "note": "Öneriler PROPOSED/INFERRED; kullanıcı onayı ile USER_CONFIRMED olur. Hiçbir bilgi VERIFIED yapılmadı."}


_Q_TEXT = {
    ("identity", "vision"): "Markanın vizyonu nedir (uzun vadeli hedef)?",
    ("identity", "positioning"): "Markayı sektörde nasıl konumlandırıyorsun (kime, hangi vaatle)?",
    ("identity", "differentiation"): "Rakiplerden temel farkınız nedir?",
    ("identity", "values"): "Markanın temel değerleri nelerdir?",
    ("identity", "mission"): "Markanın misyonu nedir?",
    ("identity", "brand_promise"): "Markanın müşteriye verdiği temel vaat nedir?",
    ("identity", "industry"): "Markanın sektörü/alt sektörü nedir?",
    ("audience", "segments"): "Hedef müşteri segmentlerin kimler?",
    ("audience", "needs"): "Müşterilerin temel ihtiyaçları neler?",
    ("audience", "problems"): "Müşterilerin çözmek istediği problemler neler?",
    ("audience", "buying_motivation"): "Müşteriler neden satın alıyor (motivasyon)?",
    ("audience", "objections"): "Satın almadan önceki başlıca itirazlar neler?",
    ("service", "primary_service"): "Ticari olarak en öncelikli hizmetin hangisi?",
    ("service", "benefit"): "Ana hizmetin sağladığı temel fayda nedir?",
    ("service", "problem_solved"): "Ana hizmetin çözdüğü problem nedir?",
    ("authority", "proof"): "Uzmanlığını kanıtlayan referans/vaka/başarı var mı?",
    ("authority", "expertise"): "Hangi alanlarda uzmansın?",
    ("authority", "references"): "Paylaşılabilir referans/müşteri var mı?",
    ("authority", "trust_signals"): "Güven sinyalleri (sertifika, yıl, sayı) neler?",
    ("competitive", "competitors"): "Başlıca rakiplerin kimler (domain)?",
    ("competitive", "market_gaps"): "Sence pazarda hangi boşluklar var?",
    ("competitive", "strengths"): "Markanın güçlü yönleri neler?",
    ("competitive", "weaknesses"): "Markanın zayıf yönleri neler?",
    ("voice", "tone"): "Marka dili/tonu nasıl olmalı (ör. profesyonel, samimi)?",
    ("voice", "terminology"): "Kullanılması/kaçınılması gereken terimler var mı?",
    ("voice", "avoid"): "İçerikte kaçınılması gereken ifadeler neler?",
    ("voice", "narration_level"): "Anlatım seviyesi (uzman/başlangıç) ne olmalı?",
}


def _generate_questions() -> int:
    gaps = knowledge_gaps()["gaps"]
    conn = db.connect()
    created = 0
    try:
        for g in gaps:
            key = (g["category"], g["attr"])
            if key not in _Q_TEXT:
                continue
            # zaten açık/cevaplı soru varsa tekrar üretme (UNIQUE(category,attr) + cevap kontrolü)
            ex = conn.execute("SELECT status FROM discovery_questions WHERE category=? AND attr=?", key).fetchone()
            if ex:
                continue
            conn.execute("INSERT INTO discovery_questions(id,question,category,attr,priority,rationale,status,created_at) "
                         "VALUES (?,?,?,?,?,?, 'open',?)",
                         ("q_" + uuid.uuid4().hex[:10], _Q_TEXT[key], g["category"], g["attr"], g["importance"],
                          "Eksik marka bilgisi (knowledge gap).", _now()))
            created += 1
        conn.commit()
    finally:
        conn.close()
    return created


def list_questions(status: str = "open", limit: int = 20) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM discovery_questions WHERE status=? ORDER BY priority DESC, created_at LIMIT ?",
            (status, limit)).fetchall()]
    finally:
        conn.close()


def answer_question(qid: str, answer: str, actor: str = "user") -> dict:
    """Kullanıcı cevabı → USER_CONFIRMED bilgi + soru kapanır. Aynı soru tekrar sorulmaz."""
    conn = db.connect()
    try:
        q = conn.execute("SELECT * FROM discovery_questions WHERE id=?", (qid,)).fetchone()
        if not q:
            raise ValueError("soru bulunamadı")
        q = dict(q)
        conn.execute("UPDATE discovery_questions SET status='answered', answer=?, answered_at=? WHERE id=?",
                     (answer, _now(), qid))
        conn.commit()
    finally:
        conn.close()
    res = upsert_knowledge(category=q["category"], attr=q["attr"], value=answer, confidence_tier="USER_CONFIRMED",
                           source_type="user_input", owner="user", actor=actor, reason=f"answered {qid}")
    return {"question_id": qid, "knowledge": res["knowledge"], "action": res["action"]}


# ---------- Strategic context (versioned goals) ----------
def create_goal(goal_type: str, statement: str, *, rationale: str | None = None, actor: str = "user") -> dict:
    if goal_type not in ("goal", "objective", "constraint", "hypothesis", "priority"):
        raise ValueError("geçersiz goal_type")
    gid = "goal_" + uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        conn.execute("INSERT INTO brand_goals(id,goal_type,statement,status,version,rationale,created_at) "
                     "VALUES (?,?,?, 'active',1,?,?)", (gid, goal_type, statement, rationale, _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("user_decision", "brand_goal_created", "brand_goal", gid, actor, goal_type)
    return get_goal(gid)


def supersede_goal(gid: str, new_statement: str, *, rationale: str | None = None, actor: str = "user") -> dict:
    """Hedefi yeni versiyonla değiştir; ESKİ versiyon KORUNUR (status=superseded)."""
    old = get_goal(gid)
    if not old:
        raise ValueError("goal bulunamadı")
    ngid = "goal_" + uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        conn.execute("INSERT INTO brand_goals(id,goal_type,statement,status,version,rationale,created_at) "
                     "VALUES (?,?,?, 'active',?,?,?)",
                     (ngid, old["goal_type"], new_statement, (old["version"] or 1) + 1, rationale, _now()))
        conn.execute("UPDATE brand_goals SET status='superseded', superseded_by=? WHERE id=?", (ngid, gid))
        conn.commit()
    finally:
        conn.close()
    audit.log("user_decision", "brand_goal_superseded", "brand_goal", ngid, actor, f"from={gid}")
    return get_goal(ngid)


def get_goal(gid: str) -> dict | None:
    conn = db.connect()
    try:
        return _row(conn.execute("SELECT * FROM brand_goals WHERE id=?", (gid,)).fetchone())
    finally:
        conn.close()


def list_goals(include_superseded: bool = False) -> list[dict]:
    conn = db.connect()
    try:
        q = "SELECT * FROM brand_goals" + ("" if include_superseded else " WHERE status='active'") + " ORDER BY created_at DESC"
        return [dict(r) for r in conn.execute(q).fetchall()]
    finally:
        conn.close()


def summary() -> dict:
    """Brand intelligence özeti: güven dağılımı, kategori kapsamı, eksikler, açık sorular, çelişkiler."""
    kn = list_knowledge()
    by_tier, by_cat = {}, {}
    for k in kn:
        by_tier[k["confidence_tier"]] = by_tier.get(k["confidence_tier"], 0) + 1
        by_cat[k["category"]] = by_cat.get(k["category"], 0) + 1
    gaps = knowledge_gaps()
    return {
        "brand": settings.TARGET_SITE,
        "knowledge_count": len(kn), "by_tier": by_tier, "by_category": by_cat,
        "verified": by_tier.get("VERIFIED", 0) + by_tier.get("USER_CONFIRMED", 0),
        "inferred_or_proposed": by_tier.get("INFERRED", 0) + by_tier.get("PROPOSED", 0),
        "gaps": gaps["count"], "open_questions": len(list_questions("open", limit=100)),
        "open_conflicts": len(list_conflicts("open")), "active_goals": len(list_goals()),
        "note": "VERIFIED/USER_CONFIRMED = güvenilir; INFERRED/PROPOSED = Oracle çıkarımı (onay bekler). "
                "Eksik bilgi UNKNOWN (uydurulmaz).",
    }
