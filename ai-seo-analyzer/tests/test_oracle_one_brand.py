"""ORACLE ONE — Brand Brain testleri (izole SEO_DB).

Güven enforcement, provenance, çelişki tespiti, discovery soruları, stratejik versiyonlama.
Sentetik veri; gerçek marka gerçeği değil. Canlı DB'ye yazılmaz.
"""
import os
import uuid

os.environ.setdefault("SEO_DB", f"/tmp/claude-501/brand_{uuid.uuid4().hex[:8]}.db")

import pytest
from app import db
from app.modules import brand_brain as bb

db.init_db()


# ---------- Migration ----------
def test_1_migration_033_tables():
    conn = db.connect()
    try:
        tabs = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert {"brand_knowledge", "brand_knowledge_history", "brand_conflicts",
                "discovery_questions", "brand_goals"} <= tabs
    finally:
        conn.close()


# ---------- Confidence enforcement (Oracle VERIFIED yapamaz) ----------
def test_2_oracle_cannot_self_verify():
    with pytest.raises(bb.TierViolation):
        bb.upsert_knowledge(category="identity", attr="vision", value="x", confidence_tier="VERIFIED",
                            source_type="model_inference", owner="oracle")


def test_3_verified_requires_source():
    with pytest.raises(bb.TierViolation):
        bb.upsert_knowledge(category="identity", attr="mission", value="x", confidence_tier="VERIFIED",
                            source_type="website", owner="user")  # source_reference yok
    ok = bb.upsert_knowledge(category="identity", attr="mission", value="x", confidence_tier="VERIFIED",
                             source_type="website", source_reference="https://x.com", owner="user")
    assert ok["knowledge"]["confidence_tier"] == "VERIFIED"


def test_4_user_confirmed_requires_owner_user():
    with pytest.raises(bb.TierViolation):
        bb.upsert_knowledge(category="voice", attr="tone", value="profesyonel", confidence_tier="USER_CONFIRMED",
                            owner="system")
    ok = bb.upsert_knowledge(category="voice", attr="tone", value="profesyonel", confidence_tier="USER_CONFIRMED",
                             source_type="user_input", owner="user")
    assert ok["knowledge"]["confidence_tier"] == "USER_CONFIRMED" and ok["knowledge"]["owner"] == "user"


# ---------- Conflict detection ----------
def test_5_low_tier_cannot_overwrite_high_creates_conflict():
    bb.upsert_knowledge(category="identity", attr="positioning", value="İstanbul WordPress uzmanı",
                        confidence_tier="USER_CONFIRMED", source_type="user_input", owner="user")
    res = bb.upsert_knowledge(category="identity", attr="positioning", value="Genel ajans",
                              confidence_tier="INFERRED", source_type="model_inference", owner="oracle")
    assert res["action"] == "conflict" and "conflict_id" in res
    # mevcut (yüksek güven) aktif kalır
    assert bb.get_knowledge("identity", "positioning")["value"] == "İstanbul WordPress uzmanı"
    assert len(bb.list_conflicts("open")) >= 1


def test_6_high_tier_supersedes_with_history():
    bb.upsert_knowledge(category="audience", attr="needs", value="eski", confidence_tier="INFERRED",
                        source_type="model_inference", owner="oracle")
    bb.upsert_knowledge(category="audience", attr="needs", value="yeni (kullanıcı)", confidence_tier="USER_CONFIRMED",
                        source_type="user_input", owner="user")
    k = bb.get_knowledge("audience", "needs")
    assert k["value"] == "yeni (kullanıcı)" and k["confidence_tier"] == "USER_CONFIRMED"
    assert len(bb.history(k["id"])) >= 1   # geçmiş korundu


# ---------- Unknown not fabricated / gaps ----------
def test_7_gaps_list_missing_unknown():
    g = bb.knowledge_gaps()
    attrs = {(x["category"], x["attr"]) for x in g["gaps"]}
    # henüz girilmemiş bir nitelik gap olmalı
    assert ("competitive", "competitors") in attrs


def test_8_discover_proposes_not_verified():
    res = bb.discover()
    assert res["proposed_knowledge"] >= 1
    # discover hiçbir şeyi VERIFIED yapmaz
    for k in bb.list_knowledge():
        if k["owner"] == "oracle":
            assert k["confidence_tier"] in ("PROPOSED", "INFERRED", "OBSERVED")


# ---------- Discovery questions dedup + answer ----------
def test_9_questions_deduped_and_prioritized():
    bb.discover()
    q1 = bb.list_questions("open", limit=100)
    bb.discover()   # ikinci kez → yeni soru üretmez (dedup)
    q2 = bb.list_questions("open", limit=100)
    assert len(q2) == len(q1)
    # öncelik sıralı
    pr = [x["priority"] for x in q2]
    assert pr == sorted(pr, reverse=True)


def test_10_answer_creates_user_confirmed_and_closes():
    qs = [q for q in bb.list_questions("open", limit=100)]
    assert qs
    qid = qs[0]["id"]
    res = bb.answer_question(qid, "Cevabım", actor="user")
    assert res["knowledge"]["confidence_tier"] == "USER_CONFIRMED"
    # soru kapandı → tekrar açık listede yok
    assert qid not in {q["id"] for q in bb.list_questions("open", limit=100)}


# ---------- Strategic context versioning ----------
def test_11_goal_versioning_preserves_history():
    g = bb.create_goal("goal", "Marka otoritesini büyüt", rationale="brand authority")
    g2 = bb.supersede_goal(g["id"], "Marka otoritesini 12 ayda büyüt", rationale="revize")
    assert g2["version"] == 2 and g2["status"] == "active"
    old = bb.get_goal(g["id"])
    assert old["status"] == "superseded" and old["superseded_by"] == g2["id"]   # eski korundu
    active = [x["id"] for x in bb.list_goals()]
    assert g2["id"] in active and g["id"] not in active


# ---------- Summary ----------
def test_12_summary_structure():
    s = bb.summary()
    assert "by_tier" in s and "gaps" in s and "open_questions" in s and "open_conflicts" in s
    assert s["verified"] >= 1   # test_3/4'ten
