"""Oracle Productization Sprint — uçtan uca kabul testleri (izole SEO_DB).

Zincir: Opportunity→Recommendation→Decision→(feedback)→Experience, ve WS B güvenli action seam
(prepare_action→plan→preview→approve→execute[preview_only]→verify). GERÇEK WordPress/SC mutasyonu YOK.
Sentetik veri; gerçek SEO sonucu DEĞİLDİR. Canlı DB'ye yazılmaz.
"""
import os
import uuid
import json
import asyncio

os.environ.setdefault("SEO_DB", f"/tmp/claude-501/prod_e2e_{uuid.uuid4().hex[:8]}.db")

from app import db
from app.modules import pipeline as pl
from app.modules import recommendation_lifecycle as rl
from app.modules import action_engine as ae
from app.modules import experience_outcome as eo
from app.modules import opportunity_intel as oi
from app.modules import opportunity_v2 as v2
from app.modules import graph_signals as gs

db.init_db()
_TS = "2026-11-21T00:00:00+00:00"


def _opp(oid, otype="content_update", url=None, kw="wordpress seo", impr=800, clicks=20, pos=12.0, empty=False):
    ev = {"observed": {} if empty else {"impressions": impr, "clicks": clicks, "position": pos}}
    conn = db.connect()
    try:
        conn.execute("INSERT INTO opportunities(id,type,title,url,keywords,score,impact,effort,data_confidence,"
                     "evidence,source,status,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (oid, otype, f"{otype}", url, kw, 50, 3, 2, "high", json.dumps(ev), "sc", "inbox", _TS))
        conn.commit()
    finally:
        conn.close()


def _page(url, title="Başlık"):
    conn = db.connect()
    try:
        conn.execute("INSERT OR IGNORE INTO pages(site,domain,url,status,title,meta_description,word_count,"
                     "internal_links,issues,crawled_at) VALUES('self','x.com',?,200,?,'m',500,3,'[]',?)", (url, title, _TS))
        conn.commit()
    finally:
        conn.close()


# ---------- Senaryo 1: Opportunity → Recommendation ----------
def test_scenario_1_opportunity_to_recommendation():
    _opp("opp_s1")
    res = pl.run_pipeline()
    r = [x for x in res["results"] if x["opportunity_id"] == "opp_s1"][0]
    assert r["created"] and r["recommendation_id"].startswith("rec_")
    assert rl.get(r["recommendation_id"])["opportunity_id"] == "opp_s1"


# ---------- Senaryo 2: Recommendation → Decision → Feedback → Experience ----------
def test_scenario_2_rec_decision_feedback_experience():
    _opp("opp_s2")
    pl.run_pipeline()
    rid = [r["id"] for r in rl.list_recommendations() if rl.get(r["id"])["opportunity_id"] == "opp_s2"][0]
    assert rl.get(rid)["decision_id"]                      # Decision bağlı
    fb = rl.add_feedback(rid, "ACCEPTED", actor_type="user")
    assert fb["experience_episode_id"]                     # Experience (gerçek, is_seeded=0)


# ---------- Senaryo 3: Approval → Preview → Action → Verification (izole; MUTASYON YOK) ----------
def test_scenario_3_approval_preview_action_verify_no_mutation():
    _page("https://x.com/s3", title="Orijinal Başlık")
    _opp("opp_s3", otype="ctr_improvement", url="https://x.com/s3", kw="hizmet fiyat")
    pl.run_pipeline()
    rid = [r["id"] for r in rl.list_recommendations() if rl.get(r["id"])["opportunity_id"] == "opp_s3"][0]
    # WS B seam: recommendation → action HAZIRLA (iki kapı AYRI)
    prep = pl.prepare_action_from_recommendation(rid)
    assert prep["action_id"] and prep["execution_mode"] == "preview_only"
    aid = prep["action_id"]
    # aksiyonun KENDİ akışı: plan → preview → approve. (onay payload'a bağlı)
    asyncio.run(ae.plan(aid))
    ae.preview(aid)
    ae.approve(aid, actor="user")
    # GÜVENLİK: preview_only aksiyon YÜRÜTÜLEMEZ — execute() RED eder (gerçek mutasyon imkânsız).
    import pytest
    with pytest.raises(ValueError, match="(?i)önizleme|yürütülemez|preview"):
        asyncio.run(ae.execute(aid, actor="user"))
    # MUTASYON YOK: sayfa başlığı DEĞİŞMEDİ (onaylı olsa bile)
    assert db.connect().execute("SELECT title FROM pages WHERE url='https://x.com/s3'").fetchone()[0] == "Orijinal Başlık"
    assert ae.get(aid)["execution_mode"] == "preview_only"


def test_scenario_3c_prepare_action_preview_real_fields_idempotent():
    _page("https://x.com/s3c", title="Başlık S3C")
    _opp("opp_s3c", otype="ctr_improvement", url="https://x.com/s3c", kw="fiyat")
    pl.run_pipeline()
    rid = [r["id"] for r in rl.list_recommendations() if rl.get(r["id"])["opportunity_id"] == "opp_s3c"][0]
    out = asyncio.run(pl.prepare_action_preview(rid))
    a = out["action"]
    assert a and a["execution_mode"] == "preview_only"
    assert a["status"] in ("PENDING_APPROVAL", "PLANNED", "DISCOVERED")
    assert isinstance(a.get("preview"), dict)                    # GERÇEK preview alanları döndü
    # idempotent: ikinci hazırlık yeni aksiyon ÜRETMEZ (dedup)
    asyncio.run(pl.prepare_action_preview(rid))
    assert len(pl.actions_for_recommendation(rid)) == 1
    # MUTASYON YOK
    assert db.connect().execute("SELECT title FROM pages WHERE url='https://x.com/s3c'").fetchone()[0] == "Başlık S3C"


def test_scenario_3b_prepare_action_is_separate_gate():
    _opp("opp_s3b", otype="content_update", kw="seo")
    pl.run_pipeline()
    rid = [r["id"] for r in rl.list_recommendations() if rl.get(r["id"])["opportunity_id"] == "opp_s3b"][0]
    prep = pl.prepare_action_from_recommendation(rid)
    a = ae.get(prep["action_id"])
    # aksiyon HAZIRLANDI ama ONAYLANMADI/YÜRÜTÜLMEDİ (iki kapı ayrı)
    assert a["status"] == "DISCOVERED" and (a.get("approval") in (None, {}, "{}"))


# ---------- Senaryo 4: SC → Opportunity V2 → Evidence confidence ----------
def test_scenario_4_sc_to_v2_confidence_separated():
    r = v2.score_v2({"impressions": 6200, "clicks": 70, "position": 11.8, "intent": "transactional"},
                    traceable=False, dimension_coverage={"has_page_dimension": False, "has_date_dimension": False})
    assert r["attractiveness"]["score"] > 0
    # çekicilik yüksek olsa da kanıt güveni DÜŞÜK (boyut eksik) — ayrı eksenler
    assert r["evidence_confidence"]["score"] < 0.6
    assert r["sc_data_caveat"] is not None


# ---------- Senaryo 5: Content gap → KG → Internal link ----------
def test_scenario_5_contentgap_kg_internal_link():
    conn = db.connect()
    try:
        for u in ("https://x.com/g1", "https://x.com/g2"):
            conn.execute("INSERT OR IGNORE INTO pages(site,domain,url,status,title,word_count,internal_links,issues,crawled_at) "
                         "VALUES('self','x.com',?,200,'t',500,2,'[]',?)", (u, _TS))
            conn.execute("INSERT OR IGNORE INTO page_topics(url,topic,weight,source,confidence,created_at) "
                         "VALUES(?, 's5topic',0.5,'det',0.8,?)", (u, _TS))
        conn.commit()
    finally:
        conn.close()
    il = gs.GraphReadModel().internal_link_potential("https://x.com/g1")
    assert any(c["source"] == "https://x.com/g2" for c in il["candidates"])


# ---------- Senaryo 6: Negatif deneyim → Experience Prior → Gelecek Recommendation ----------
def test_scenario_6_negative_experience_lowers_future_rec():
    eo.record_episode(experience_type="OUTCOME_NEGATIVE", source="s6", source_ref=uuid.uuid4().hex,
                      context_signals={"intent": "transactional", "opportunity_type": "content_update"}, is_seeded=False)
    item = {"opportunity_id": "opp_s6", "opportunity_type": "content_update", "intent": "transactional",
            "confidence": 0.8, "priority": "HIGH", "evidence": {"observed": {"impressions": 1000, "clicks": 5}},
            "recommended_action": "x", "risks": [], "score": 70}
    r = pl.opportunity_to_recommendation(item, auto_link_decision=False)
    assert r["experience_signal"] == "NEGATIVE" and r["confidence_adjusted"] < r["confidence_base"]


# ---------- Senaryo 7: Ollama KAPALI → deterministik SEO çalışır ----------
def test_scenario_7_deterministic_without_ollama():
    # Bu fonksiyonlar Ollama ÇAĞIRMAZ; LLM olmadan çalışmalı.
    sc = oi.score_opportunity({"impressions": 3100, "clicks": 35, "position": 11.8,
                               "intent": "commercial_investigation", "effort": 2})
    assert sc["score"] > 0 and "scoring_explanation" in sc
    from app.modules import keyword_intent as ki
    assert ki.classify_intent("wordpress fiyat")["dominant_intent"] in ki.INTENTS


# ---------- Senaryo 8: Modüller bağımsız (bir alan patlasa diğerleri çalışır) ----------
def test_scenario_8_modules_independent():
    # metrics bir alandan okuyamazsa diğer sayımlar yine döner (dürüst)
    from app.modules import integration_metrics as im
    m = im.pipeline_connectivity()
    assert "opportunities" in m and "recommendations" in m
