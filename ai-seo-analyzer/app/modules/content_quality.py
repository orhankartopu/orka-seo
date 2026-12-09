"""Phase 29 Stage 7.2 — Content Quality Intelligence (10 boyut, kanıtlı, deterministik).

Her boyut: score (0-100 veya None=ölçülemedi), evidence, confidence, missing_data, explanation.
İlkeler (direktif):
- Kelime sayısı TEK BAŞINA kalite değildir; uzun içerik otomatik iyi değildir; keyword density tek ölçüt değildir.
- Eksik veride sahte yüksek puan YOK (missing_data=True, score=None).
- Publication date yoksa freshness UNKNOWN.
- Rakip karşılaştırması olmadan rakip üstünlüğü iddia EDİLMEZ (bu modülde rakip yok → Stage 7.3/7.4).
- E-E-A-T doğrudan ÖLÇÜLMEZ; yalnız gözlemlenebilir sinyaller.
LLM kullanılmaz. Toplam skor, VERİSİ OLAN boyutların ağırlıklı ortalamasıdır; eksik boyutlar hariç tutulur
ve 'coverage' (ölçülen boyut oranı) ile toplam güven düşürülür.
"""
from __future__ import annotations

import re

from .. import repositories as repo
from . import text
from . import keyword_intent as ki

# Dokümante ağırlıklar (toplam 100). Eksik boyutlar toplamdan ÇIKARILIR (yeniden normalize edilir).
QUALITY_WEIGHTS = {
    "search_intent_alignment": 12,
    "topical_coverage": 12,
    "semantic_coverage": 12,
    "content_depth": 10,
    "content_structure": 10,
    "readability": 8,
    "originality_signals": 8,
    "internal_linking": 8,
    "freshness": 8,
    "search_performance": 12,
}


def _dim(score, evidence, confidence, missing, explanation) -> dict:
    return {"score": score, "evidence": evidence, "confidence": round(confidence, 2),
            "missing_data": missing, "explanation": explanation}


def _d_intent_alignment(page, profile, sc_queries) -> dict:
    intent = (profile or {}).get("search_intent")
    if not intent:
        return _dim(None, {}, 0.2, True, "Sayfa intent'i yok (profil eksik).")
    if not sc_queries:
        return _dim(None, {"page_intent": intent}, 0.3, True,
                    "Eşleşen Search Console sorgusu yok; hizalama ölçülemedi.")
    matches = 0
    for q in sc_queries:
        qi = ki.classify_intent(q["query"])["dominant_intent"]
        qi_tr = {"informational": "bilgilendirici", "transactional": "ticari",
                 "commercial_investigation": "ticari"}.get(qi, "karma")
        if qi_tr == intent or intent == "karma":
            matches += 1
    ratio = matches / len(sc_queries)
    return _dim(round(ratio * 100), {"page_intent": intent, "matched_queries": len(sc_queries),
                "aligned": matches}, 0.6, False,
                f"Eşleşen {len(sc_queries)} sorgunun {matches} tanesi sayfa niyetiyle uyumlu.")


def _d_topical_coverage(page, topics) -> dict:
    headings = page.get("headings") or {}
    nh2 = len(headings.get("h2") or [])
    nh3 = len(headings.get("h3") or [])
    ntopics = len(topics)
    if nh2 == 0 and ntopics == 0:
        return _dim(None, {}, 0.3, True, "Heading ve konu verisi yok.")
    # kapsam: alt başlık çeşitliliği + konu çeşitliliği (kelime sayısı DEĞİL)
    score = min(100, nh2 * 12 + nh3 * 4 + ntopics * 6)
    return _dim(score, {"h2": nh2, "h3": nh3, "topics": ntopics}, 0.55, False,
                "Alt başlık ve konu çeşitliliğine dayalı (kelime sayısı ölçüt değil).")


def _d_semantic_coverage(page, profile, topics) -> dict:
    res = semantic_coverage(page.get("url"), _page=page, _profile=profile, _topics=topics)
    return _dim(res["score"], res["signals"], res["confidence"], res["missing_data"], res["explanation"])


def _d_content_depth(page, topics) -> dict:
    wc = page.get("word_count") or 0
    headings = page.get("headings") or {}
    nsub = len(headings.get("h2") or []) + len(headings.get("h3") or [])
    if wc == 0 and nsub == 0:
        return _dim(None, {}, 0.3, True, "Kelime sayısı ve başlık yok.")
    # derinlik = kelime + yapısal derinlik BİRLİKTE (yalnız kelime değil)
    depth_wc = min(60, wc / 15)
    depth_struct = min(40, nsub * 8)
    return _dim(round(depth_wc + depth_struct), {"word_count": wc, "subheadings": nsub}, 0.5, False,
                "Kelime + yapısal derinlik birlikte; uzunluk tek başına iyi sayılmaz.")


def _d_content_structure(page) -> dict:
    h1c = page.get("h1_count")
    headings = page.get("headings") or {}
    nh2 = len(headings.get("h2") or [])
    if h1c is None:
        return _dim(None, {}, 0.3, True, "H1 verisi yok.")
    score = 0
    ev = {"h1_count": h1c, "h2": nh2}
    score += 40 if h1c == 1 else (10 if h1c > 1 else 0)
    score += min(40, nh2 * 10)
    score += 20 if (headings.get("h3")) else 0
    return _dim(score, ev, 0.7, False, "Tek H1 + H2/H3 hiyerarşisi gözlemlendi.")


_SENT_SPLIT = re.compile(r"[.!?]+")


def _d_readability(page) -> dict:
    excerpt = page.get("content_excerpt") or ""
    if not excerpt:
        return _dim(None, {}, 0.25, True, "Gövde excerpt yok; okunabilirlik ölçülemedi.")
    sents = [s for s in _SENT_SPLIT.split(excerpt) if s.strip()]
    words = excerpt.split()
    if not sents or not words:
        return _dim(None, {}, 0.25, True, "Cümle/kelime ayrıştırılamadı.")
    avg_sent = len(words) / len(sents)
    avg_wordlen = sum(len(w) for w in words) / len(words)
    # kaba yaklaşım (kesin okunabilirlik skoru DEĞİL): kısa cümle + orta kelime uzunluğu daha okunur
    score = 100
    if avg_sent > 25:
        score -= min(40, (avg_sent - 25) * 2)
    if avg_wordlen > 7:
        score -= min(30, (avg_wordlen - 7) * 6)
    return _dim(max(0, round(score)), {"avg_sentence_words": round(avg_sent, 1),
                "avg_word_len": round(avg_wordlen, 1), "sample": "excerpt<=8KB"}, 0.4, False,
                "Kaba yaklaşım (cümle/kelime uzunluğu); kesin okunabilirlik endeksi değildir.")


def _d_originality(page) -> dict:
    """Özgünlük DOĞRUDAN ölçülemez (harici araç gerekir). Yalnız zayıf site-içi sinyal:
    başlık/meta benzersizliği. NOT_MEASURED olarak işaretlenir."""
    url = page.get("url")
    title = (page.get("title") or "").strip()
    dupe = False
    if title:
        conn = repo.db.connect()
        try:
            n = conn.execute("SELECT COUNT(*) FROM pages WHERE site='self' AND title=? AND url<>?",
                             (title, url)).fetchone()[0]
            dupe = n > 0
        finally:
            conn.close()
    return _dim(None, {"title_duplicate_within_site": dupe}, 0.2, True,
                "Özgünlük doğrudan ölçülmedi (NOT_MEASURED); yalnız site-içi başlık benzersizliği sinyali.")


def _d_internal_linking(page) -> dict:
    il = page.get("internal_links")
    if il is None:
        return _dim(None, {}, 0.3, True, "İç link verisi yok.")
    score = min(100, il * 8) if il else 0
    return _dim(score, {"internal_links": il}, 0.6, False,
                "Çıkan iç link sayısına dayalı (gözlemlenen).")


def _d_freshness(profile) -> dict:
    fr = (profile or {}).get("freshness") or {}
    label = fr.get("label", "unknown")
    if label in ("unknown", "unparsed") or fr.get("age_days") is None:
        return _dim(None, {"freshness": label}, 0.2, True,
                    "Yayın/güncelleme tarihi yok → UNKNOWN (freshness ölçülemedi).")
    age = fr["age_days"]
    score = 100 if age < 180 else (60 if age < 540 else 25)
    return _dim(score, {"age_days": age, "label": label}, 0.5, False,
                f"Son güncelleme ~{age} gün önce ({label}).")


def _d_search_performance(sc) -> dict:
    if not sc or not sc.get("measured"):
        return _dim(None, {}, 0.3, True, "Search Console verisi yok; performans ölçülemedi.")
    impr = sc.get("impressions", 0)
    ctr = sc.get("ctr", 0.0)
    pos = sc.get("position", 0)
    score = 0
    if impr:
        score += min(40, impr / 25)
    score += min(30, ctr * 1000)
    if pos:
        score += 30 if pos <= 10 else (15 if pos <= 20 else 5)
    return _dim(round(min(100, score)), {"impressions": impr, "ctr": ctr, "position": pos}, 0.6, False,
                "Gerçek SC: gösterim + CTR + konum (tahmin değil, gözlem).")


def _sc_queries_for(url: str, limit: int = 20) -> list[dict]:
    conn = repo.db.connect()
    try:
        rows = conn.execute(
            "SELECT query, SUM(clicks) clicks, SUM(impressions) impressions, AVG(position) position "
            "FROM search_console WHERE page=? GROUP BY query ORDER BY SUM(impressions) DESC LIMIT ?",
            (url, limit)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def assess(url: str) -> dict:
    """10 boyutlu içerik kalitesi. Toplam = ölçülen boyutların ağırlıklı ortalaması; eksikler hariç."""
    page = repo.pages.get(url)
    if not page:
        return {"url": url, "found": False, "note": "Sayfa crawl edilmemiş."}
    profile = repo.content_profiles.get(url)
    topics = repo.page_topics.for_url(url)
    sc = (profile or {}).get("sc_performance") or {}
    sc_queries = _sc_queries_for(url)
    dims = {
        "search_intent_alignment": _d_intent_alignment(page, profile, sc_queries),
        "topical_coverage": _d_topical_coverage(page, topics),
        "semantic_coverage": _d_semantic_coverage(page, profile, topics),
        "content_depth": _d_content_depth(page, topics),
        "content_structure": _d_content_structure(page),
        "readability": _d_readability(page),
        "originality_signals": _d_originality(page),
        "internal_linking": _d_internal_linking(page),
        "freshness": _d_freshness(profile),
        "search_performance": _d_search_performance(sc),
    }
    measured = {k: v for k, v in dims.items() if not v["missing_data"] and v["score"] is not None}
    total_w = sum(QUALITY_WEIGHTS[k] for k in measured) or 0
    if total_w:
        total_score = round(sum(dims[k]["score"] * QUALITY_WEIGHTS[k] for k in measured) / total_w)
    else:
        total_score = None
    coverage = round(len(measured) / len(dims), 2)
    # toplam güven: ölçülen boyutların ortalama güveni × kapsam
    avg_conf = (sum(dims[k]["confidence"] for k in measured) / len(measured)) if measured else 0.0
    total_conf = round(avg_conf * coverage, 2)
    return {
        "url": url, "found": True, "dimensions": dims,
        "total_score": total_score, "measured_dimensions": len(measured), "dimension_count": len(dims),
        "data_coverage": coverage, "total_confidence": total_conf,
        "weights": QUALITY_WEIGHTS,
        "note": ("Toplam = yalnız VERİSİ OLAN boyutların ağırlıklı ortalaması; eksik boyutlar hariç ve "
                 "toplam güven kapsamla düşürüldü. Eksik veride sahte puan yok. E-E-A-T doğrudan ölçülmez. "
                 "Rakip karşılaştırması yok (Stage 7.3/7.4)."),
    }


def semantic_coverage(url: str, *, _page=None, _profile=None, _topics=None) -> dict:
    """Konuyu ne kadar kapsamlı işlediği: heading + related keyword + subtopic + intent + (entity varsa).
    Doğrulanmış entity YOKSA o sinyal eksik gösterilir — entity/alt-konu UYDURULMAZ."""
    page = _page or repo.pages.get(url)
    if not page:
        return {"url": url, "found": False, "score": None, "missing_data": True,
                "signals": {}, "confidence": 0.0, "explanation": "Sayfa yok."}
    profile = _profile if _profile is not None else repo.content_profiles.get(url)
    topics = _topics if _topics is not None else repo.page_topics.for_url(url)
    headings = page.get("headings") or {}
    nh = len(headings.get("h2") or []) + len(headings.get("h3") or [])
    rel_kw = len((profile or {}).get("secondary_keywords") or []) + \
             (1 if (profile or {}).get("primary_keyword") else 0)
    nsub = nh  # alt-konu vekili = alt başlık sayısı (gerçek; uydurma değil)
    ent = (profile or {}).get("semantic_entities")
    verified_ent = (ent or {}).get("verified_entities") if isinstance(ent, dict) else None
    intent = (profile or {}).get("search_intent")
    present = sum([nh > 0, rel_kw > 0, len(topics) > 0, bool(intent)])
    if present == 0:
        return {"url": url, "found": True, "score": None, "missing_data": True,
                "signals": {"headings": nh, "related_keywords": rel_kw, "topics": len(topics),
                            "verified_entities": None}, "confidence": 0.2,
                "explanation": "Semantik kapsam için sinyal yok."}
    score = min(100, nh * 10 + rel_kw * 8 + len(topics) * 6 + (10 if intent else 0))
    return {"url": url, "found": True, "score": round(score),
            "missing_data": verified_ent is None,  # entity doğrulaması eksik → açıkça işaretli
            "signals": {"headings": nh, "related_keywords": rel_kw, "subtopics": nsub,
                        "topics": len(topics), "search_intent": intent,
                        "verified_entities": verified_ent},
            "confidence": 0.45,
            "explanation": ("Heading + ilgili keyword + alt-konu + intent sinyalleri. "
                            "Doğrulanmış NER entity YOK (eksik işaretlendi); entity/alt-konu uydurulmadı.")}


# ---------- Content Overlap (Stage 3 yeniden kullanılır; cannibalization endpoint'i BOZULMAZ) ----------
def _topic_overlap(url_a: str, url_b: str) -> float:
    ta = {r["topic"] for r in repo.page_topics.for_url(url_a)}
    tb = {r["topic"] for r in repo.page_topics.for_url(url_b)}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _headings_text(page: dict) -> str:
    h = page.get("headings") or {}
    return " ".join((h.get("h2") or []) + (h.get("h3") or []))


def content_overlap(url_a: str, url_b: str) -> dict:
    """İki sayfanın örtüşmesi (çok-sinyalli). Aynı kelimeyi hedeflemek TEK BAŞINA cannibalization değildir.
    Sınıf: LOW_OVERLAP / MODERATE_OVERLAP / HIGH_OVERLAP / INSUFFICIENT_DATA."""
    pa, pb = repo.pages.get(url_a), repo.pages.get(url_b)
    if not pa or not pb:
        return {"pair": [url_a, url_b], "classification": "INSUFFICIENT_DATA",
                "note": "Sayfalardan biri crawl edilmemiş."}
    prof_a, prof_b = repo.content_profiles.get(url_a) or {}, repo.content_profiles.get(url_b) or {}
    # sinyaller
    title_sim = max(ki._token_sim(pa.get("title") or "", pb.get("title") or ""),
                    ki._ngram_sim(pa.get("title") or "", pb.get("title") or ""))
    heading_sim = ki._token_sim(_headings_text(pa), _headings_text(pb))
    excerpt_sim = ki._token_sim(pa.get("content_excerpt") or "", pb.get("content_excerpt") or "")
    topic_sim = _topic_overlap(url_a, url_b)
    intent_a, intent_b = prof_a.get("search_intent"), prof_b.get("search_intent")
    intent_match = bool(intent_a and intent_b and intent_a == intent_b)
    kw_a = set([prof_a.get("primary_keyword")] if prof_a.get("primary_keyword") else []) | \
        set(prof_a.get("secondary_keywords") or [])
    kw_b = set([prof_b.get("primary_keyword")] if prof_b.get("primary_keyword") else []) | \
        set(prof_b.get("secondary_keywords") or [])
    kw_overlap = (len(kw_a & kw_b) / len(kw_a | kw_b)) if (kw_a and kw_b) else 0.0

    signals = {"title_sim": round(title_sim, 2), "heading_sim": round(heading_sim, 2),
               "excerpt_sim": round(excerpt_sim, 2), "topic_overlap": round(topic_sim, 2),
               "keyword_overlap": round(kw_overlap, 2), "intent_match": intent_match}
    # yeterli sinyal yok mu? (başlık yok + heading yok + topic yok)
    have = sum([bool(pa.get("title") and pb.get("title")), bool(_headings_text(pa) and _headings_text(pb)),
                topic_sim > 0 or bool(kw_a and kw_b)])
    if have == 0:
        return {"pair": [url_a, url_b], "classification": "INSUFFICIENT_DATA", "signals": signals,
                "confidence": 0.2, "note": "Karşılaştırma için yeterli sinyal yok."}
    combined = max(title_sim, heading_sim, topic_sim, kw_overlap)
    # intent uyuşması örtüşmeyi güçlendirir ama tek başına belirleyici değildir
    if combined >= 0.5 and (intent_match or topic_sim >= 0.5 or kw_overlap >= 0.5):
        cls = "HIGH_OVERLAP"
    elif combined >= 0.3:
        cls = "MODERATE_OVERLAP"
    else:
        cls = "LOW_OVERLAP"
    return {"pair": [url_a, url_b], "classification": cls, "signals": signals,
            "confidence": 0.5 if cls != "LOW_OVERLAP" else 0.6,
            "note": ("Aynı kelime/örtüşme tek başına cannibalization değildir; niyet+amaç birlikte "
                     "değerlendirilmeli. Birleştirme otomatik yapılmaz.")}


def overlap_scan(site: str = "self", limit_pairs: int = 200) -> dict:
    """Self sayfalar arası örtüşme taraması (MODERATE/HIGH çiftleri döner)."""
    pages = [p["url"] for p in repo.pages.list(site=site)]
    pairs, flagged = 0, []
    for i in range(len(pages)):
        for j in range(i + 1, len(pages)):
            if pairs >= limit_pairs:
                break
            pairs += 1
            r = content_overlap(pages[i], pages[j])
            if r["classification"] in ("MODERATE_OVERLAP", "HIGH_OVERLAP"):
                flagged.append(r)
    flagged.sort(key=lambda r: -max(r["signals"].get("topic_overlap", 0),
                                    r["signals"].get("keyword_overlap", 0)))
    return {"site": site, "pairs_checked": pairs, "flagged": flagged, "flagged_count": len(flagged),
            "note": "Yalnız MODERATE/HIGH örtüşmeler; cannibalization kararı için ek gözlem gerekir."}
