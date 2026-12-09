"""Phase 29 Stage 7.2 — Topic Intelligence (deterministik öncelik; bge-m3 opsiyonel).

Stage 7.1'in content_profiles + page_topics tablolarını KULLANIR (yeni topic sistemi değil).
Konu çıkarımı title/H1/H2/H3/keyword/excerpt sinyallerinden DETERMİNİSTİK üretilir (TR fold + stop-word).
bge-m3 yalnızca konular arası semantik kümeleme/benzerlik için, Ollama varsa; yoksa lexical'e düşer.
Kanıt yetersizse konu UYDURULMAZ: düşük confidence + açık "insufficient" işareti.

Topic coverage ≠ topical authority: çok sayıda sayfada geçmek otorite KANITI değildir (açıkça belirtilir).
"""
from __future__ import annotations

from collections import defaultdict

from .. import repositories as repo
from . import text
from . import keyword_intent as ki

# Sinyal ağırlıkları (dokümante): başlık/H1/keyword en güçlü topic kanıtı; excerpt en zayıf.
_SIGNAL_WEIGHTS = {"title": 3.0, "h1": 3.0, "keyword": 3.0, "h2": 2.0, "h3": 1.0, "excerpt": 1.0}
# TR/EN ek stop-word'ler (text._STOP üstüne) — konu olamayacak genel kelimeler.
_EXTRA_STOP = {"hizmet", "hizmetlerim", "nasil", "nedir", "icin", "daha", "cok", "tum", "yeni",
               "sayfa", "iletisim", "hakkinda", "anasayfa", "home", "page", "blog", "yazilar",
               "son", "detay", "devam", "oku", "bize", "ulasin", "merhaba", "kartopu", "orhan"}


def _surface_map_add(smap: dict, tok_folded: str, surface: str) -> None:
    smap.setdefault(tok_folded, {})
    smap[tok_folded][surface] = smap[tok_folded].get(surface, 0) + 1


def _tokens_with_surface(s: str) -> list[tuple[str, str]]:
    """(folded_token, surface_word) — yüzey biçim korunur (okunabilir etiket için)."""
    import re
    out = []
    for w in re.findall(r"[\wğüşöçıİĞÜŞÖÇ]+", s or "", flags=re.UNICODE):
        f = text.fold(w)
        if len(f) > 2 and f not in text._STOP and f not in _EXTRA_STOP and not f.isdigit():
            out.append((f, w))
    return out


def _weighted_tokens(page: dict, profile: dict | None) -> tuple[dict, dict, set]:
    """Ağırlıklı folded-token frekansı + yüzey-biçim haritası + hangi sinyallerde geçtiği."""
    freq: dict[str, float] = defaultdict(float)
    sources: dict[str, set] = defaultdict(set)
    surfaces: dict[str, dict] = {}
    headings = page.get("headings") or {}
    signals = {
        "title": page.get("title") or "",
        "h1": page.get("h1") or "",
        "h2": " ".join(headings.get("h2") or []),
        "h3": " ".join(headings.get("h3") or []),
        "excerpt": " ".join((page.get("content_excerpt") or "").split()[:200]),
    }
    kws = []
    if profile:
        if profile.get("primary_keyword"):
            kws.append(profile["primary_keyword"])
        kws += profile.get("secondary_keywords") or []
    signals_kw = " ".join(kws)
    for sig, value in signals.items():
        w = _SIGNAL_WEIGHTS[sig]
        for f, surf in _tokens_with_surface(value):
            freq[f] += w
            sources[f].add(sig)
            _surface_map_add(surfaces, f, surf)
    for f, surf in _tokens_with_surface(signals_kw):
        freq[f] += _SIGNAL_WEIGHTS["keyword"]
        sources[f].add("keyword")
        _surface_map_add(surfaces, f, surf)
    all_signals = {s for s in sources}
    return freq, surfaces, all_signals


def _best_surface(surfaces: dict, tok: str) -> str:
    cand = surfaces.get(tok, {})
    return max(cand.items(), key=lambda kv: kv[1])[0] if cand else tok


def extract_topics(url: str, *, persist: bool = True, max_topics: int = 6) -> dict:
    """Tek sayfa için konu çıkarımı (deterministik). primary/secondary topic + confidence + source +
    related keyword/intent. Kanıt yetersizse insufficient=True ve konu uydurulmaz."""
    page = repo.pages.get(url)
    if not page:
        return {"url": url, "found": False, "note": "Sayfa crawl edilmemiş."}
    profile = repo.content_profiles.get(url)
    freq, surfaces, _ = _weighted_tokens(page, profile)
    if not freq:
        return {"url": url, "found": True, "insufficient": True, "primary_topic": None,
                "secondary_topics": [], "topic_confidence": 0.0, "topic_source": "deterministic",
                "related_keywords": [], "related_search_intent": (profile or {}).get("search_intent"),
                "topics": [], "note": "Konu çıkarımı için yeterli sinyal yok (başlık/heading/keyword eksik)."}
    total = sum(freq.values()) or 1.0
    ranked = sorted(freq.items(), key=lambda kv: -kv[1])[:max_topics]
    topics = []
    for tok, w in ranked:
        src = sorted(_sources_for(page, profile, tok))
        weight = round(w / total, 3)
        # güven: sinyal çeşitliliği (kaç farklı sinyalde geçti) + keyword-destekli mi
        n_src = len(src)
        conf = min(0.95, 0.35 + 0.15 * n_src + (0.15 if "keyword" in src else 0.0))
        topics.append({"topic": _best_surface(surfaces, tok), "key": tok, "weight": weight,
                       "signals": src, "confidence": round(conf, 2)})
    primary = topics[0]
    # Birincil konu güveni: düşük güven / düşük ağırlık / YALNIZ gövde (excerpt) sinyali → insufficient.
    # Sadece excerpt'te geçen bir kelime güçlü konu kanıtı sayılmaz (başlık/heading/keyword yok).
    primary_signals = set(primary["signals"])
    insufficient = (primary["confidence"] < 0.4 or primary["weight"] < 0.08
                    or primary_signals <= {"excerpt"})
    related_keywords = []
    if profile:
        if profile.get("primary_keyword"):
            related_keywords.append(profile["primary_keyword"])
        related_keywords += (profile.get("secondary_keywords") or [])[:5]
    result = {
        "url": url, "found": True, "insufficient": insufficient,
        "primary_topic": None if insufficient else primary["topic"],
        "secondary_topics": [t["topic"] for t in topics[1:4]] if not insufficient else [],
        "topic_confidence": primary["confidence"] if not insufficient else round(primary["confidence"], 2),
        "topic_source": "deterministic",
        "related_keywords": related_keywords,
        "related_search_intent": (profile or {}).get("search_intent"),
        "topics": topics,
        "note": ("Düşük güven: konu sinyali zayıf (tek sinyal/düşük ağırlık)." if insufficient
                 else "Deterministik çıkarım; otomatik konular kesin gerçek değildir."),
    }
    if persist:
        repo.page_topics.replace_for_url(url, [
            {"topic": t["topic"], "weight": t["weight"], "source": "deterministic",
             "confidence": t["confidence"]} for t in topics])
        if profile is not None:
            profile["primary_topic"] = result["primary_topic"]
            profile["secondary_topics"] = result["secondary_topics"]
            # semantic_entities: doğrulanmış NER YOK — yalnız lexical salient terms (dürüst etiket).
            profile["semantic_entities"] = {
                "key_terms": [t["topic"] for t in topics],
                "verified_entities": None,
                "note": "Lexical salient terms; doğrulanmış NER değil."}
            repo.content_profiles.upsert(url, profile)
    return result


def _sources_for(page: dict, profile: dict | None, tok: str) -> list:
    """tok hangi sinyallerde geçiyor (kanıt)."""
    headings = page.get("headings") or {}
    checks = {
        "title": page.get("title") or "", "h1": page.get("h1") or "",
        "h2": " ".join(headings.get("h2") or []), "h3": " ".join(headings.get("h3") or []),
        "excerpt": page.get("content_excerpt") or "",
    }
    found = [s for s, v in checks.items() if tok in {f for f, _ in _tokens_with_surface(v)}]
    kws = ([profile.get("primary_keyword")] if profile and profile.get("primary_keyword") else []) + \
          ((profile or {}).get("secondary_keywords") or [])
    if tok in {f for f, _ in _tokens_with_surface(" ".join([k for k in kws if k]))}:
        found.append("keyword")
    return found


def extract_all(site: str = "self") -> dict:
    pages = repo.pages.list(site=site)
    built = 0
    insufficient = 0
    for p in pages:
        r = extract_topics(p["url"], persist=True)
        if r.get("found"):
            built += 1
            if r.get("insufficient"):
                insufficient += 1
    return {"pages": built, "insufficient": insufficient, "site": site,
            "note": "Deterministik konu çıkarımı; düşük güvenli olanlar insufficient sayıldı."}


# ---------- Topic taxonomy (mevcut şema; yeni migration YOK) ----------
def topic_list() -> list[dict]:
    """page_topics'ten türetilmiş taksonomi: konu + sayfa sayısı + ortalama ağırlık."""
    conn = repo.db.connect()
    try:
        rows = conn.execute(
            "SELECT topic, COUNT(DISTINCT url) AS pages, AVG(weight) AS avg_weight, "
            "AVG(confidence) AS avg_conf FROM page_topics GROUP BY topic ORDER BY pages DESC, avg_weight DESC"
        ).fetchall()
        return [{"topic": r["topic"], "pages": r["pages"], "avg_weight": round(r["avg_weight"] or 0, 3),
                 "avg_confidence": round(r["avg_conf"] or 0, 2)} for r in rows]
    finally:
        conn.close()


def rename_topic(old: str, new: str) -> dict:
    """Konu adını düzenle (mevcut şema). page_topics + content_profiles.primary_topic güncellenir."""
    conn = repo.db.connect()
    try:
        # UNIQUE(url,topic) çakışmasını önlemek için önce aynı url'de new varsa eski silinir.
        conn.execute("DELETE FROM page_topics WHERE topic=? AND url IN "
                     "(SELECT url FROM page_topics WHERE topic=?)", (old, new))
        n = conn.execute("UPDATE page_topics SET topic=? WHERE topic=?", (new, old)).rowcount
        conn.execute("UPDATE content_profiles SET primary_topic=? WHERE primary_topic=?", (new, old))
        conn.commit()
        return {"renamed": old, "to": new, "rows": n}
    finally:
        conn.close()


def merge_topics(sources: list[str], into: str) -> dict:
    """Konuları birleştir (mevcut şema). Tüm source konular 'into' olur."""
    merged = 0
    for s in sources:
        if s == into:
            continue
        merged += rename_topic(s, into)["rows"]
    return {"merged_sources": sources, "into": into, "rows": merged}


def topic_profile(topic: str) -> dict:
    """Bir konunun sayfaları, keyword'leri, intent dağılımı (coverage ≠ authority)."""
    rows = repo.page_topics.by_topic(topic)
    if not rows:
        return {"topic": topic, "found": False, "pages": [], "note": "Bu konuya bağlı sayfa yok."}
    urls = [r["url"] for r in rows]
    profiles = {p["url"]: p for p in repo.content_profiles.list()}
    pages, intents, keywords = [], defaultdict(int), []
    for r in rows:
        prof = profiles.get(r["url"]) or {}
        is_primary = (prof.get("primary_topic") == topic)
        intent = prof.get("search_intent")
        if intent:
            intents[intent] += 1
        if prof.get("primary_keyword"):
            keywords.append(prof["primary_keyword"])
        pages.append({"url": r["url"], "weight": r["weight"], "confidence": r["confidence"],
                      "role": "primary" if is_primary else "secondary", "search_intent": intent})
    return {"topic": topic, "found": True, "page_count": len(urls),
            "primary_pages": sum(1 for p in pages if p["role"] == "primary"),
            "secondary_pages": sum(1 for p in pages if p["role"] == "secondary"),
            "intent_distribution": dict(intents), "related_keywords": sorted(set(keywords))[:10],
            "pages": pages,
            "authority_note": "Kapsam (coverage) otorite (authority) KANITI değildir."}


def coverage(site: str = "self") -> dict:
    """Konu dağılımı: her konu için sayfa sayısı, primary/secondary, intent, SC performansı, eksik veri."""
    topics = topic_list()
    profiles = {p["url"]: p for p in repo.content_profiles.list()}
    out = []
    for t in topics:
        rows = repo.page_topics.by_topic(t["topic"])
        prim = sum(1 for r in rows if (profiles.get(r["url"]) or {}).get("primary_topic") == t["topic"])
        clicks = impr = 0
        intents = defaultdict(int)
        measured = 0
        for r in rows:
            prof = profiles.get(r["url"]) or {}
            sc = prof.get("sc_performance") or {}
            if sc.get("measured"):
                measured += 1
                clicks += sc.get("clicks", 0)
                impr += sc.get("impressions", 0)
            if prof.get("search_intent"):
                intents[prof["search_intent"]] += 1
        out.append({
            "topic": t["topic"], "pages": t["pages"], "primary_pages": prim,
            "secondary_pages": t["pages"] - prim, "avg_confidence": t["avg_confidence"],
            "intent_distribution": dict(intents),
            "sc_performance": {"pages_measured": measured, "clicks": clicks, "impressions": impr,
                               "measured": measured > 0},
            "missing_sc": measured == 0,
        })
    return {"site": site, "topic_count": len(out), "topics": out,
            "note": "Konu kapsamı; otorite iddiası DEĞİL. SC ölçülmeyen konular missing_sc=True."}


def cluster_topics(*, use_semantic: bool = True, sim_threshold: float = 0.72) -> dict:
    """Benzer konuları grupla (lexical + opsiyonel bge-m3). Embedding yoksa lexical'e düşer."""
    topics = [t["topic"] for t in topic_list()]
    if len(topics) < 2:
        return {"clusters": [], "method": "none", "note": "Kümeleme için yeterli konu yok."}
    emb = ki._embed_batch(topics) if use_semantic else None
    method = "lexical+bge-m3" if emb is not None else "lexical"
    assigned = [None] * len(topics)
    cid = 0
    for i in range(len(topics)):
        if assigned[i] is not None:
            continue
        cid += 1
        assigned[i] = cid
        for j in range(i + 1, len(topics)):
            if assigned[j] is not None:
                continue
            sim = max(ki._token_sim(topics[i], topics[j]), ki._ngram_sim(topics[i], topics[j]))
            if emb is not None:
                sim = max(sim, ki._cosine(emb[i], emb[j]))
            if sim >= sim_threshold:
                assigned[j] = cid
    groups = defaultdict(list)
    for t, c in zip(topics, assigned):
        groups[c].append(t)
    clusters = [{"id": c, "topics": ts} for c, ts in groups.items() if len(ts) > 1]
    return {"clusters": clusters, "method": method, "topic_count": len(topics),
            "note": "Semantik yoksa lexical benzerlik; kesin eşanlamlılık iddiası değildir."}
