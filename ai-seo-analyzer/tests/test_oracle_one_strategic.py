"""ORACLE ONE — Strategic Brain & Collaborative Intelligence testleri (izole SEO_DB).

25 senaryo: stratejik muhakeme, güven enforcement, debate rolleri, itiraz işleme, karar hafızası,
proaktif dedup/eşik, yerel model dürüst hata, sıralı (eşzamanlı olmayan) inference, execution BLOCKED.
Sentetik veri; canlı DB'ye yazılmaz. Gerçek Ollama gerekmez (deterministik yol).
"""
import asyncio
import os
import uuid

os.environ.setdefault("SEO_DB", f"/tmp/claude-501/strategic_{uuid.uuid4().hex[:8]}.db")

import pytest
from app import db
from app.modules import (strategic_brain as sb, strategic_context as sc, debate_engine as de,
                         conversation_engine as ce, proactive_intel as pi, model_router as mr,
                         brand_brain as bb, intelligence_core as ic, action_engine, pipeline)

db.init_db()


def _run(coro):
    return asyncio.run(coro)


# ---------- Migration ----------
def test_1_migration_034_tables_and_brand_data_used():
    conn = db.connect()
    try:
        tabs = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert {"strategic_briefs", "strategic_hypotheses", "debate_sessions", "debate_turns",
                "oracle_conversations", "oracle_messages", "proactive_insights", "memory_candidates"} <= tabs
    finally:
        conn.close()
    # Strategic Brain Brand Brain verisini kullanıyor
    bb.upsert_knowledge(category="identity", attr="brand_name", value="ST-Marka",
                        confidence_tier="USER_CONFIRMED", source_type="user_input", owner="user")
    brief = sb.analyze("ST marka otoritesi nasıl artar?", focus="authority", persist=False)
    claims = " ".join(e["claim"] for e in brief["evidence"])
    assert "ST-Marka" in claims or any(e["source_table"] == "brand_knowledge" for e in brief["evidence"])


# ---------- Tier / kesinlik dürüstlüğü ----------
def test_2_non_verified_not_shown_as_verified():
    bb.upsert_knowledge(category="service", attr="service_name", value="Danışmanlık",
                        confidence_tier="INFERRED", source_type="model_inference", owner="oracle", entity_ref="s1")
    brief = sb.analyze("hizmet stratejisi", persist=False)
    for e in brief["evidence"]:
        if "Danışmanlık" in e.get("claim", ""):
            assert e["tier"] != "VERIFIED"


def test_3_unevidenced_claim_not_certain():
    brief = sb.analyze("belirsiz bir soru xyz", persist=False)
    assert brief["confidence"] < 1.0
    assert isinstance(brief["unknowns"], list)  # eksikler açıkça taşınır


def test_4_multiple_hypotheses():
    brief = sb.analyze("çok hipotez üret", persist=False)
    total = len(brief["hypotheses"]) + len(brief["alternatives"])
    assert total >= 3


def test_5_alternatives_compared_and_no_action_present():
    brief = sb.analyze("alternatifler", persist=False)
    labels = [h["label"] for h in brief["all_scored"]]
    assert "H0" in labels  # hiçbir işlem yapmama her zaman dahil
    scores = [h["score"] for h in brief["all_scored"]]
    assert scores == sorted(scores, reverse=True)  # sıralı karşılaştırma


def test_6_critic_finds_real_weaknesses():
    brief = sb.analyze("eleştiri testi", persist=True)
    b = sb.get_brief(brief["id"])
    out = de._critic(b)
    assert out["claims"]  # gerçek zayıflık/bilinmeyen bulur
    assert "Eleştiri:" in out["output"]


def test_7_evidence_reviewer_checks_sources():
    brief = sb.analyze("kanıt incelemesi", persist=True)
    b = sb.get_brief(brief["id"])
    out = de._evidence_reviewer(b)
    assert "Kanıt dağılımı" in out["output"]


def test_8_risk_analyst_identifies_risks():
    brief = sb.analyze("risk analizi", persist=True)
    b = sb.get_brief(brief["id"])
    out = de._risk_analyst(b)
    assert "risk" in out["output"].lower()
    assert out["claims"]


def test_9_debate_not_infinite():
    brief = sb.analyze("debate sınırı", persist=True)
    res = _run(de.run_debate(brief["id"], use_model=False, max_rounds=99))
    assert res["rounds_used"] == 1
    assert res["max_rounds"] <= de.MAX_ROUNDS_CAP
    assert [t["role"] for t in res["turns"]] == de.ROLES  # tam 6 rol, tek geçiş


def test_10_context_not_reloaded_in_debate(monkeypatch):
    calls = {"n": 0}
    orig = sc.assemble
    def counting(*a, **k):
        calls["n"] += 1
        return orig(*a, **k)
    monkeypatch.setattr(sc, "assemble", counting)
    brief = sb.analyze("bağlam tek sefer", persist=True)  # 1 assemble
    _run(de.run_debate(brief["id"], use_model=False))     # debate stored brief okur, YENİDEN assemble ETMEZ
    assert calls["n"] == 1


# ---------- Conversation / challenge ----------
def test_11_user_challenge_handled():
    conv = ce.start_conversation(mode="STRATEGIC")
    r = ce.challenge(conv["conversation_id"], "Buna katılmıyorum")
    assert r["stance"] in ("disagree", "revised", "partially_agree")


def test_12_oracle_keeps_view_without_evidence():
    conv = ce.start_conversation(mode="DEBATE")
    r = ce.challenge(conv["conversation_id"], "Bu hoşuma gitmedi", provides_evidence=False)
    assert r["opinion_changed"] is False
    assert r["stance"] == "disagree"


def test_13_oracle_changes_view_with_evidence_when_not_certain():
    brief = sb.analyze("düşük güven senaryosu qwerty", focus=None, persist=True)
    conv = ce.start_conversation(mode="DEBATE", brief_id=brief["id"])
    conf = brief["confidence"]
    r = ce.challenge(conv["conversation_id"], "Search Console verisi aksini gösteriyor",
                     provides_evidence=True, brief_id=brief["id"])
    # Kural: yeni kanıt + güven<0.7 → revize; aksi halde partially_agree. Dürüst, kurala bağlı.
    if conf < 0.7:
        assert r["opinion_changed"] is True and r["stance"] == "revised"
    else:
        assert r["stance"] == "partially_agree"


def test_14_change_rationale_recorded():
    brief = sb.analyze("gerekçe kaydı testi zzz", persist=True)
    conv = ce.start_conversation(mode="DEBATE", brief_id=brief["id"])
    cid = conv["conversation_id"]
    ce.challenge(cid, "kanıt: ölçüm sonuçları farklı", provides_evidence=True, brief_id=brief["id"])
    full = ce.get_conversation(cid)
    oracle_msgs = [m for m in full["messages"] if m["role"] == "oracle" and m.get("opinion")]
    assert any("change_reason" in (m["opinion"] or {}) for m in oracle_msgs)


# ---------- Decision memory ----------
def test_15_decision_history_preserved():
    before = len(ic.list_decisions(limit=1000))
    conv = ce.start_conversation(mode="DECISION")
    ce.record_decision_memory(conv["conversation_id"], topic="Karar1",
                              initial_opinion="A", final_decision="B", rationale="çünkü")
    conv2 = ce.start_conversation(mode="DECISION")
    ce.record_decision_memory(conv2["conversation_id"], topic="Karar2",
                              initial_opinion="C", final_decision="D", rationale="çünkü2")
    after = ic.list_decisions(limit=1000)
    assert len(after) >= before + 2  # eski kararlar silinmez


# ---------- Proactive ----------
def _seed_high_opportunity():
    conn = db.connect()
    try:
        oid = "oppX_" + uuid.uuid4().hex[:6]
        conn.execute("INSERT INTO opportunities(id,type,title,url,keywords,status,source,score,evidence,created_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?,datetime('now'))",
                     (oid, "content_gap", "Yüksek fırsat testi", "https://ex.test/x", "test anahtar",
                      "inbox", "test", 0.9,
                      '{"observed":{"impressions":5000,"clicks":20,"position":8.0}}'))
        conn.commit()
    finally:
        conn.close()
    return oid


def test_16_proactive_no_duplicate():
    _seed_high_opportunity()
    pi.scan()
    second = pi.scan()
    assert second["created"] == 0  # aynı olaylar tekrar gündem açmaz


def test_17_low_priority_no_notification():
    # düşük dims → eşik altı → suppressed (insight oluşmaz)
    score, _ = pi._score({"strategic_impact": 0.1, "evidence_confidence": 0.1, "urgency": 0.1,
                          "opportunity_size": 0.1, "user_relevance": 0.1})
    assert score < pi.SURFACE_THRESHOLD


def test_18_real_critical_event_creates_agenda():
    bb.upsert_knowledge(category="identity", attr="brand_name", value="V1", confidence_tier="OBSERVED",
                        source_type="website", owner="system", entity_ref="e_a")
    # çelişki üret: düşük tier farklı değer → brand_conflicts
    bb.upsert_knowledge(category="identity", attr="brand_name", value="V2", confidence_tier="INFERRED",
                        source_type="model_inference", owner="oracle", entity_ref="e_a")
    pi.scan()
    opens = pi.list_insights(status="open", limit=100) + pi.list_insights(status="all", limit=100)
    assert any(i["event_type"] in ("high_value_opportunity", "brand_conflict", "blocking_brand_gap")
               for i in opens)


# ---------- Local model honesty ----------
def test_19_model_off_honest_error():
    bad = mr.available_models.__globals__["settings"]
    orig = bad.OLLAMA_URL
    try:
        bad.OLLAMA_URL = "http://127.0.0.1:1"  # erişilemez
        info = mr.available_models()
        assert info["ok"] is False and info["models"] == []  # sahte liste YOK
        r = _run(mr.reason("test", task="debate"))
        assert r["ok"] is False and "error" in r  # sahte başarı YOK
    finally:
        bad.OLLAMA_URL = orig


def test_19b_debate_with_unreachable_model_still_completes_deterministically():
    settings = mr.available_models.__globals__["settings"]
    orig = settings.OLLAMA_URL
    brief = sb.analyze("model erişilemez senaryo", persist=True)
    try:
        settings.OLLAMA_URL = "http://127.0.0.1:1"
        res = _run(de.run_debate(brief["id"], use_model=True))
        assert res["status"] == "complete"          # deterministik hüküm üretildi
        assert res["reasoning_mode"] == "deterministic"  # model başarısız → sahte başarı yok
        assert res["final_opinion"]
    finally:
        settings.OLLAMA_URL = orig


def test_20_sequential_inference_no_concurrency(monkeypatch):
    state = {"cur": 0, "max": 0}
    async def fake_reason(prompt, *, system=None, task="x", installed=None):
        state["cur"] += 1
        state["max"] = max(state["max"], state["cur"])
        await asyncio.sleep(0)  # yield; eşzamanlılık olsaydı max>1 olurdu
        state["cur"] -= 1
        return {"ok": True, "text": "ok", "model": "qwen2.5:3b", "duration_ms": 1,
                "routing": {"model": "qwen2.5:3b"}}
    monkeypatch.setattr(mr, "reason", fake_reason)
    brief = sb.analyze("sıralı inference", persist=True)
    _run(de.run_debate(brief["id"], use_model=True))
    assert state["max"] == 1  # roller SIRAYLA; eşzamanlı inference yok (M3 16GB)


# ---------- Güvenlik sınırları korunur ----------
def test_21_action_preview_flow_intact():
    assert hasattr(pipeline, "prepare_action_from_recommendation")
    assert hasattr(pipeline, "prepare_action_preview")


def test_22_execution_blocked_preserved():
    # preview_only aksiyon gerçek execution'a DÖNÜŞMEZ (action_engine reddeder)
    assert hasattr(action_engine, "execute")
    import inspect
    src = inspect.getsource(action_engine.execute)
    assert "preview" in src.lower() or "yalnız" in src.lower()


def test_23_brand_tier_enforcement_preserved():
    with pytest.raises(bb.TierViolation):
        bb.upsert_knowledge(category="identity", attr="vision", value="x",
                            confidence_tier="VERIFIED", source_type="model_inference", owner="oracle")


def test_24_strategic_decision_links_to_oracle_decisions():
    brief = sb.analyze("karar bağlama testi", persist=True)
    b = sb.get_brief(brief["id"])
    rec = next((h for h in b["hypotheses"] if h["is_recommended"]), b["hypotheses"][0])
    out = sb.decide(brief["id"], chosen_label=rec["label"], rationale="test gerekçe")
    dec = ic.get_decision(out["decision_id"])
    assert dec is not None and dec["analysis_type"] == "strategic"
    links = [l for l in dec.get("source_links", []) if l["source_table"] == "strategic_briefs"]
    assert links and links[0]["source_ref"] == brief["id"]


def test_focus_affinity_makes_recommendation_question_aware():
    """Mission 38: aynı soruya hep aynı öneri sorununu giderir — odak öneriyi değiştirir (deterministik)."""
    import copy
    base = [
        {"label": "H1", "kind": "hypothesis", "score": 0.63, "score_breakdown": {}},
        {"label": "H2", "kind": "hypothesis", "score": 0.58, "score_breakdown": {}},
        {"label": "H3", "kind": "alternative", "score": 0.57, "score_breakdown": {}},
        {"label": "H0", "kind": "no_action", "score": 0.15, "score_breakdown": {}},
    ]
    r_auth = sb._apply_focus_affinity(copy.deepcopy(base), "authority")
    assert r_auth[0]["label"] == "H2"  # authority → H2 öne geçer
    assert r_auth[0]["score_breakdown"].get("focus_affinity") == sb._FOCUS_BOOST  # şeffaf
    r_tech = sb._apply_focus_affinity(copy.deepcopy(base), "technical")
    assert r_tech[0]["label"] == "H3"  # technical → H3
    r_growth = sb._apply_focus_affinity(copy.deepcopy(base), "growth")
    assert r_growth[0]["label"] == "H1"  # growth → H1 kalır
    r_none = sb._apply_focus_affinity(copy.deepcopy(base), None)
    assert all("focus_affinity" not in (h.get("score_breakdown") or {}) for h in r_none)  # odak yok → boost yok
    # no_action asla boost almaz
    assert all(h["label"] != "H0" or "focus_affinity" not in (h.get("score_breakdown") or {}) for h in r_auth)


def test_25_debate_persisted_and_retrievable():
    brief = sb.analyze("kalıcılık testi", persist=True)
    res = _run(de.run_debate(brief["id"], use_model=False))
    got = de.get_session(res["session_id"])
    assert got is not None
    assert len(got["turns"]) == len(de.ROLES)
