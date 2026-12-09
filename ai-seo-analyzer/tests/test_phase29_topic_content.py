"""Phase 29 Stage 7.2 — Topic & Content Intelligence testleri (izole SEO_DB).

Deterministik; ağ/LLM kullanmaz (bge-m3 kümeleme testte use_semantic=False ile kapatılır).
Gerçek kullanıcı verisi değiştirilmez. Sentetik test başarısı gerçek SEO başarısı DEĞİLDİR.
"""
import os
import uuid
import json

os.environ.setdefault("SEO_DB", f"/tmp/claude-501/p29_topic_{uuid.uuid4().hex[:8]}.db")

from app import db
from app import repositories as repo
from app.modules import topic_intel as ti
from app.modules import content_quality as cq
from app.modules import content as content_mod

db.init_db()
_TS = "2026-11-21T00:00:00+00:00"


def _page(url, title="", h1="", h2=None, h3=None, excerpt="", wc=500, il=5, h1c=1, canonical=None):
    base = dict(site="self", domain="x.com", url=url, status=200, title=title, meta_description="m",
                h1=h1, h1_count=h1c, canonical=canonical or url, word_count=wc, internal_links=il,
                issues="[]", headings=json.dumps({"h2": h2 or [], "h3": h3 or []}),
                content_excerpt=excerpt, indexable=1, data_source="crawler")
    conn = db.connect()
    try:
        cols = ",".join(base.keys())
        ph = ",".join("?" for _ in base)
        conn.execute(f"INSERT INTO pages({cols},crawled_at) VALUES ({ph},?) "
                     f"ON CONFLICT(url) DO UPDATE SET title=excluded.title,headings=excluded.headings,"
                     f"content_excerpt=excluded.content_excerpt,word_count=excluded.word_count,"
                     f"internal_links=excluded.internal_links,h1=excluded.h1,h1_count=excluded.h1_count",
                     (*base.values(), _TS))
        conn.commit()
    finally:
        conn.close()


def _sc(page, query, clicks, impressions, position):
    conn = db.connect()
    try:
        conn.execute("INSERT INTO search_console(date,query,page,clicks,impressions,ctr,position,imported_at) "
                     "VALUES (?,?,?,?,?,?,?,?)",
                     ("2026-11-20", query, page, clicks, impressions,
                      clicks / impressions if impressions else 0, position, _TS))
        conn.commit()
    finally:
        conn.close()


# ---------------- Topic extraction ----------------
def test_1_topic_extract_turkish():
    _page("https://x.com/wp-seo", title="WordPress SEO Rehberi ve Teknik SEO",
          h1="WordPress SEO", h2=["Teknik SEO", "Site Hızı", "Schema Markup"], excerpt="wordpress seo teknik")
    content_mod.build_profile("https://x.com/wp-seo", persist=True)
    r = ti.extract_topics("https://x.com/wp-seo", persist=False)
    keys = {t["key"] for t in r["topics"]}
    assert "wordpress" in keys or "seo" in keys
    assert r["primary_topic"] and r["topic_confidence"] > 0


def test_2_topic_extract_english():
    _page("https://x.com/wp-en", title="WordPress Security Hardening Guide",
          h1="WordPress Security", h2=["Firewall", "Backups", "Malware Scan"])
    r = ti.extract_topics("https://x.com/wp-en", persist=False)
    keys = {t["key"] for t in r["topics"]}
    assert "wordpress" in keys or "security" in keys


def test_3_missing_headings_still_works_from_title():
    _page("https://x.com/nohead", title="Google Ads Yönetimi", h1="", h2=[], excerpt="")
    r = ti.extract_topics("https://x.com/nohead", persist=False)
    assert r["found"] and ("google" in {t["key"] for t in r["topics"]} or "ads" in {t["key"] for t in r["topics"]})


def test_4_missing_excerpt_ok():
    _page("https://x.com/noexc", title="Meta Reklam Yönetimi", h2=["Kampanya", "Bütçe"], excerpt="")
    r = ti.extract_topics("https://x.com/noexc", persist=False)
    assert r["found"] and r["topics"]


def test_5_empty_content_insufficient():
    _page("https://x.com/empty", title="", h1="", h2=[], h3=[], excerpt="")
    r = ti.extract_topics("https://x.com/empty", persist=False)
    assert r["insufficient"] is True and r["primary_topic"] is None


def test_6_multiple_topics_secondary():
    _page("https://x.com/multi", title="WordPress SEO ve Google Ads ve Meta Reklam",
          h1="Dijital Pazarlama", h2=["WordPress", "SEO", "Google Ads", "Meta Reklam"],
          excerpt="wordpress seo google ads meta reklam dijital")
    r = ti.extract_topics("https://x.com/multi", persist=False)
    assert len(r["secondary_topics"]) >= 1


def test_7_low_confidence_flagged():
    # tek zayıf sinyal (yalnız excerpt'te bir kez geçen)
    _page("https://x.com/weak", title="Sayfa", h1="", h2=[], excerpt="xkelimeyyz")
    r = ti.extract_topics("https://x.com/weak", persist=False)
    assert r["insufficient"] is True or r["topic_confidence"] < 0.5


def test_8_topic_persist_and_profile_update():
    _page("https://x.com/persist", title="SEO Danışmanlığı", h1="SEO", h2=["Teknik SEO"])
    content_mod.build_profile("https://x.com/persist", persist=True)
    ti.extract_topics("https://x.com/persist", persist=True)
    rows = repo.page_topics.for_url("https://x.com/persist")
    prof = repo.content_profiles.get("https://x.com/persist")
    assert rows and prof.get("primary_topic")
    assert isinstance(prof.get("semantic_entities"), dict)
    assert prof["semantic_entities"]["verified_entities"] is None  # NER uydurulmadı


def test_9_idempotent_extraction():
    _page("https://x.com/idem", title="WordPress Bakım", h1="Bakım", h2=["Güncelleme"])
    ti.extract_topics("https://x.com/idem", persist=True)
    ti.extract_topics("https://x.com/idem", persist=True)
    rows = repo.page_topics.for_url("https://x.com/idem")
    topics = [r["topic"] for r in rows]
    assert len(topics) == len(set(topics))  # dup yok


def test_10_duplicate_topic_unique():
    repo.page_topics.replace_for_url("https://x.com/d", [{"topic": "seo", "weight": 1.0},
                                                         {"topic": "seo", "weight": 0.5}])
    rows = repo.page_topics.for_url("https://x.com/d")
    assert len([r for r in rows if r["topic"] == "seo"]) == 1


# ---------------- Topic taxonomy ----------------
def test_11_topic_list_counts():
    lst = ti.topic_list()
    assert isinstance(lst, list) and all("pages" in t for t in lst)


def test_12_rename_topic():
    repo.page_topics.replace_for_url("https://x.com/rn", [{"topic": "eskikonu", "weight": 1.0}])
    ti.rename_topic("eskikonu", "yenikonu")
    rows = repo.page_topics.for_url("https://x.com/rn")
    assert any(r["topic"] == "yenikonu" for r in rows) and not any(r["topic"] == "eskikonu" for r in rows)


def test_13_merge_topics():
    repo.page_topics.replace_for_url("https://x.com/m1", [{"topic": "konu_a", "weight": 1.0}])
    repo.page_topics.replace_for_url("https://x.com/m2", [{"topic": "konu_b", "weight": 1.0}])
    ti.merge_topics(["konu_a", "konu_b"], "konu_c")
    assert ti.topic_profile("konu_c")["page_count"] >= 2


def test_14_topic_profile_authority_note():
    repo.page_topics.replace_for_url("https://x.com/ap", [{"topic": "otoritekonu", "weight": 1.0}])
    tp = ti.topic_profile("otoritekonu")
    assert tp["found"] and "authority" in tp["authority_note"].lower()


# ---------------- Topic coverage ----------------
def test_15_coverage_structure():
    cov = ti.coverage(site="self")
    assert "topics" in cov and "otorite" in cov["note"].lower()


def test_16_coverage_missing_sc_flag():
    _page("https://x.com/nosccov", title="Bakım Konusu", h2=["Konu"])
    content_mod.build_profile("https://x.com/nosccov", persist=True)
    ti.extract_topics("https://x.com/nosccov", persist=True)
    cov = ti.coverage(site="self")
    assert any(t["missing_sc"] for t in cov["topics"])


# ---------------- Content Quality ----------------
def test_17_quality_dimensions_present():
    _page("https://x.com/q", title="SEO Rehberi", h1="SEO", h2=["A", "B"], h3=["c"],
          excerpt="Kısa cümle. Başka cümle. Üçüncü cümle.", wc=800, il=6)
    content_mod.build_profile("https://x.com/q", persist=True)
    r = cq.assess("https://x.com/q")
    assert set(r["dimensions"].keys()) == set(cq.QUALITY_WEIGHTS.keys())
    assert r["measured_dimensions"] >= 1


def test_18_quality_missing_data_no_fake_score():
    _page("https://x.com/qmiss", title="", h1="", h2=[], excerpt="", wc=0, il=0, h1c=0)
    r = cq.assess("https://x.com/qmiss")
    # SC yok + içerik yok → bazı boyutlar None (sahte puan yok)
    assert r["dimensions"]["search_performance"]["missing_data"] is True
    assert r["dimensions"]["search_performance"]["score"] is None


def test_19_quality_total_excludes_missing():
    _page("https://x.com/qpartial", title="Konu", h1="Konu", h2=["X"], excerpt="Cümle bir.", wc=400, il=3)
    content_mod.build_profile("https://x.com/qpartial", persist=True)
    r = cq.assess("https://x.com/qpartial")
    assert r["data_coverage"] < 1.0  # en az freshness/SC eksik
    assert r["total_confidence"] <= 1.0


def test_20_word_count_not_sole_quality():
    # uzun ama yapısız içerik otomatik yüksek olmamalı: structure düşük kalır
    _page("https://x.com/long", title="Başlık", h1="Başlık", h2=[], excerpt="söz " * 100, wc=5000, il=1, h1c=3)
    r = cq.assess("https://x.com/long")
    assert r["dimensions"]["content_structure"]["score"] < 60


def test_21_missing_freshness_unknown():
    _page("https://x.com/fresh", title="Konu", h1="Konu")
    content_mod.build_profile("https://x.com/fresh", persist=True)  # tarih yok
    r = cq.assess("https://x.com/fresh")
    assert r["dimensions"]["freshness"]["missing_data"] is True


def test_22_originality_not_measured():
    _page("https://x.com/orig", title="Özgün Başlık", h1="x")
    r = cq.assess("https://x.com/orig")
    assert r["dimensions"]["originality_signals"]["missing_data"] is True


def test_23_quality_not_found():
    r = cq.assess("https://x.com/yok404")
    assert r["found"] is False


# ---------------- Semantic coverage ----------------
def test_24_semantic_coverage_signals():
    _page("https://x.com/sem", title="SEO", h1="SEO", h2=["A", "B"], h3=["c"])
    content_mod.build_profile("https://x.com/sem", persist=True)
    ti.extract_topics("https://x.com/sem", persist=True)
    r = cq.semantic_coverage("https://x.com/sem")
    assert r["signals"]["verified_entities"] is None  # uydurma yok
    assert r["score"] is not None


def test_25_semantic_coverage_empty_missing():
    _page("https://x.com/semempty", title="", h1="", h2=[], excerpt="")
    r = cq.semantic_coverage("https://x.com/semempty")
    assert r["missing_data"] is True


# ---------------- Content overlap ----------------
def test_26_high_overlap_same_topic_intent():
    _page("https://x.com/o1", title="WordPress SEO Hizmeti", h1="WordPress SEO", h2=["Teknik SEO"])
    _page("https://x.com/o2", title="WordPress SEO Danışmanlığı", h1="WordPress SEO", h2=["Teknik SEO"])
    for u in ("https://x.com/o1", "https://x.com/o2"):
        content_mod.build_profile(u, persist=True)
        ti.extract_topics(u, persist=True)
    r = cq.content_overlap("https://x.com/o1", "https://x.com/o2")
    assert r["classification"] in ("HIGH_OVERLAP", "MODERATE_OVERLAP")


def test_27_low_overlap_different():
    _page("https://x.com/l1", title="WordPress Kurulumu", h1="Kurulum", h2=["Sunucu"])
    _page("https://x.com/l2", title="Meta Reklam Bütçesi", h1="Reklam", h2=["Kampanya"])
    for u in ("https://x.com/l1", "https://x.com/l2"):
        content_mod.build_profile(u, persist=True)
        ti.extract_topics(u, persist=True)
    r = cq.content_overlap("https://x.com/l1", "https://x.com/l2")
    assert r["classification"] in ("LOW_OVERLAP", "MODERATE_OVERLAP")


def test_28_overlap_insufficient():
    _page("https://x.com/empty1", title="", h1="", h2=[], excerpt="")
    _page("https://x.com/empty2", title="", h1="", h2=[], excerpt="")
    r = cq.content_overlap("https://x.com/empty1", "https://x.com/empty2")
    assert r["classification"] == "INSUFFICIENT_DATA"


def test_29_same_keyword_not_auto_cannibalization():
    # iki sayfa aynı kelimeyi hedefler ama farklı niyet → otomatik HIGH değil (note vurgular)
    r = cq.content_overlap("https://x.com/l1", "https://x.com/l2")
    assert "cannibalization" in r["note"].lower()


def test_30_overlap_scan_runs():
    res = cq.overlap_scan(site="self")
    assert "flagged" in res and res["pairs_checked"] >= 0


# ---------------- KG integration ----------------
def test_31_kg_topic_nodes():
    from app.modules import knowledge_graph as kg
    _page("https://x.com/kg", title="SEO Konusu", h1="SEO", h2=["Teknik"])
    content_mod.build_profile("https://x.com/kg", persist=True)
    ti.extract_topics("https://x.com/kg", persist=True)
    stats = kg.ingest_seo_graph()
    assert "topics" in stats and stats["topics"] >= 1


def test_32_topic_clusters_lexical():
    res = ti.cluster_topics(use_semantic=False)
    assert res["method"] == "lexical" and "clusters" in res
