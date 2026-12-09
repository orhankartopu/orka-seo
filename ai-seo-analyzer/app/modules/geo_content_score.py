"""Dalga 3+: GEO-SFE icerik skorlayici — AI-alinti (citation) hazirlik skoru.

GEO suite'in eksik halkasi: "bot erisebilir mi" (robots) + "erisi/trafik" (log) VAR; bu modul
"icerik AI tarafindan ALINTILANMAYA hazir mi" sorusunu olcer. Temel: GEO-SFE arastirmasi (arXiv),
yapisal optimizasyonun AI gorunurlugunu ~+%17 artirdigini, kazancin dagiliminin MAKRO ~%45 /
MEZO ~%40 / MIKRO ~%15 oldugunu gosteriyor. Deterministik, yerel, ucretsiz (LLM yok, dis API yok).

Hedef araliklar (GEO-SFE): 3-5 baslik seviyesi, liste/tablo icerigin ~%25-35'i, vurgu ~%5-10,
100 kelimede ~2-4 ic link, soru-basligi/FAQ yapisi, kilit bilgi birimin bas/sonunda.
"""
from __future__ import annotations

from html.parser import HTMLParser

from .. import net_guard

_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_EMPH = {"strong", "b", "em", "i", "mark"}
_SKIP = {"script", "style", "noscript"}


class _Struct(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.h = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 0}
        self.p = 0
        self.lists = 0           # ul+ol
        self.li = 0
        self.tables = 0
        self.links = 0
        self.q_headings = 0      # '?' iceren basliklar (FAQ sinyali)
        self.text_len = 0
        self.list_text = 0
        self.emph_text = 0
        self.first_block_len = 0  # ilk p/baslik sonrasi ilk metin (answer-up-front)
        self._depth_emph = 0
        self._depth_li = 0
        self._cur_head = 0
        self._head_buf: list[str] = []
        self._skip = 0
        self._seen_first_text = False

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self._skip += 1
            return
        if tag in _HEADINGS:
            self.h[int(tag[1])] += 1
            self._cur_head = int(tag[1])
            self._head_buf = []
        elif tag == "p":
            self.p += 1
        elif tag in ("ul", "ol"):
            self.lists += 1
        elif tag == "li":
            self.li += 1
            self._depth_li += 1
        elif tag == "table":
            self.tables += 1
        elif tag in _EMPH:
            self._depth_emph += 1
        elif tag == "a":
            if any(k == "href" for k, _ in attrs):
                self.links += 1

    def handle_endtag(self, tag):
        if tag in _SKIP and self._skip:
            self._skip -= 1
            return
        if tag in _HEADINGS and self._cur_head:
            if "?" in "".join(self._head_buf):
                self.q_headings += 1
            self._cur_head = 0
        elif tag == "li" and self._depth_li:
            self._depth_li -= 1
        elif tag in _EMPH and self._depth_emph:
            self._depth_emph -= 1

    def handle_data(self, data):
        if self._skip:
            return
        n = len(data.strip())
        if n == 0:
            return
        self.text_len += n
        if not self._seen_first_text:
            self.first_block_len = n
            self._seen_first_text = True
        if self._cur_head:
            self._head_buf.append(data)
        if self._depth_li:
            self.list_text += n
        if self._depth_emph:
            self.emph_text += n


def _clamp(x: float) -> int:
    return max(0, min(100, round(x)))


def score_html(html: str) -> dict:
    """HTML'den deterministik GEO-SFE skoru + bilesenler + oneriler."""
    s = _Struct()
    try:
        s.feed(html or "")
    except Exception:
        pass
    total = max(1, s.text_len)
    words = max(1, total // 6)   # kaba kelime tahmini
    levels_used = sum(1 for v in s.h.values() if v > 0)
    list_ratio = s.list_text / total
    emph_ratio = s.emph_text / total
    links_per_100w = s.links / words * 100
    has_h1 = s.h[1] >= 1

    # --- MAKRO (45): baslik hiyerarsisi + ic yapi/navigasyon ---
    hier = 100 if 3 <= levels_used <= 5 else (65 if levels_used == 2 else (30 if levels_used == 1 else 0))
    if not has_h1:
        hier = min(hier, 55)
    nav = 100 if 2 <= links_per_100w <= 8 else (60 if links_per_100w > 0 else 0)
    macro = 0.6 * hier + 0.4 * nav

    # --- MEZO (40): liste/tablo orani + paragraf yapisi ---
    lt = 100 if 0.25 <= list_ratio <= 0.45 else (70 if list_ratio >= 0.12 else (35 if list_ratio > 0 else 0))
    if s.tables:
        lt = min(100, lt + 8)
    avg_p = total / s.p if s.p else 0
    para = 100 if 120 <= avg_p <= 900 else (60 if s.p else 20)
    meso = 0.6 * lt + 0.4 * para

    # --- MIKRO (15): vurgu + FAQ/soru-basligi + answer-up-front ---
    emp = 100 if 0.04 <= emph_ratio <= 0.12 else (55 if emph_ratio > 0 else 0)
    faq = 100 if s.q_headings >= 1 else 0
    answer = 100 if 40 <= s.first_block_len <= 320 else (60 if s.first_block_len else 0)
    micro = 0.4 * emp + 0.3 * faq + 0.3 * answer

    total_score = _clamp(0.45 * macro + 0.40 * meso + 0.15 * micro)

    recs = []
    if hier < 100:
        recs.append("Baslik hiyerarsisini 3-5 seviyeye getir (H1 tek, H2/H3 ile bol) — AI icin en yuksek kazanc (makro).")
    if nav < 100:
        if links_per_100w < 2:
            recs.append("Daha fazla ilgili ic link ekle (100 kelimede ~2-4) — AI icerik iliskisini buradan cozer.")
        else:
            recs.append("Ic link yogunlugu yuksek (100 kelimede ~2-4 ideal); en ilgili olanlara indir.")
    if lt < 100:
        recs.append("Icerigin ~%25-35'ini liste/tabloya tasi (adimlar, karsilastirma) — AI alintilamaya cok uygun.")
    if emp < 100:
        recs.append("Kilit terimleri kalin yap (metnin ~%5-10'u) — asiri degil.")
    if not s.q_headings:
        recs.append("Soru bicimli basliklar / FAQ blogu ekle ('... nedir?', '... nasil?') — answer-engine dostu.")
    if answer < 100:
        recs.append("Her bolumun BASINA net, kisa bir cevap koy (kilit bilgi basta/sonda).")

    return {
        "geo_content_score": total_score,
        "components": {"macro": _clamp(macro), "meso": _clamp(meso), "micro": _clamp(micro)},
        "weights": {"macro": 0.45, "meso": 0.40, "micro": 0.15},
        "metrics": {
            "heading_levels_used": levels_used, "has_h1": has_h1,
            "headings": {f"h{k}": v for k, v in s.h.items() if v},
            "paragraphs": s.p, "avg_paragraph_chars": round(total / s.p) if s.p else 0,
            "lists": s.lists, "list_items": s.li, "tables": s.tables,
            "list_text_ratio": round(list_ratio, 3), "emphasis_ratio": round(emph_ratio, 3),
            "links": s.links, "links_per_100w": round(links_per_100w, 1),
            "question_headings": s.q_headings, "text_chars": s.text_len, "approx_words": words,
        },
        "recommendations": recs,
        "method": "GEO-SFE yapisal analiz (deterministik, yerel). Makro %45 / Mezo %40 / Mikro %15. "
                  "Dis-motor goruntulenme GARANTISI degil; AI-alinti HAZIRLIGI tahminidir.",
    }


def score_url(url: str) -> dict:
    """Bir URL'yi guvenle cekip (SSRF kontrollu) GEO-SFE skorunu dondurur."""
    import httpx
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    try:
        net_guard.assert_url_safe(url)
    except net_guard.SSRFBlocked as exc:
        return {"error": f"URL guvenli degil: {exc}"}
    try:
        with httpx.Client(timeout=10.0, headers={"User-Agent": "OracleONE-GEOContentScore/1.0"}) as c:
            r = c.get(url, follow_redirects=True)
    except httpx.HTTPError as exc:
        return {"error": f"Cekilemedi: {type(exc).__name__}"}
    if r.status_code != 200:
        return {"error": f"HTTP {r.status_code}", "url": url}
    out = score_html(r.text)
    out["url"] = url
    out["http_status"] = r.status_code
    return out


def audit_site(limit: int = 15, write: bool = False, threshold: int = 70) -> dict:
    """Sitenin kendi sayfalarini toplu GEO-SFE skorlar; en dusuk skorlulari siralar.
    write=True ise esigin altindakiler icin opportunity inbox'a 'content_update' firsati yazar (idempotent)."""
    from .. import repositories as repo
    from . import opportunities as opp
    pages = [p for p in repo.pages.list(site="self")
             if p.get("url") and p.get("status") and p["status"] < 400][:max(1, min(limit, 60))]
    results: list[dict] = []
    for p in pages:
        r = score_url(p["url"])
        if "error" in r:
            results.append({"url": p["url"], "error": r["error"]})
            continue
        results.append({"url": p["url"], "score": r["geo_content_score"],
                        "components": r["components"], "top_recommendations": r["recommendations"][:2]})
    scored = sorted([r for r in results if "score" in r], key=lambda x: x["score"])

    written = 0
    if write and scored:
        import json
        from .. import db
        conn = db.connect()
        try:
            existing = {row[0] for row in conn.execute(
                "SELECT dedup_key FROM opportunities WHERE status IN ('inbox','task_created','brief_created')").fetchall()}
            for r in scored:
                if r["score"] >= threshold:
                    continue
                dk = opp._dedup("geo_content", r["url"])
                if dk in existing:
                    continue
                import uuid
                prio = max(0, min(100, 100 - r["score"]))  # dusuk skor = yuksek oncelik
                conn.execute(
                    "INSERT INTO opportunities(id,type,title,url,keywords,score,impact,effort,data_confidence,"
                    "evidence,source,status,dedup_key,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (uuid.uuid4().hex[:12], "content_update",
                     f"GEO içerik: {r['url'].replace('https://','').replace('http://','')[:48]} alıntı hazırlığı düşük (skor {r['score']})",
                     r["url"], None, float(prio), 3, 3, "high",
                     json.dumps({"observed": {"geo_content_score": r["score"], "components": r["components"]},
                                 "recommendations": r["top_recommendations"]}, ensure_ascii=False),
                     "GEO / Content", "inbox", dk, opp._now()))
                existing.add(dk)
                written += 1
            conn.commit()
        finally:
            conn.close()

    avg = round(sum(r["score"] for r in scored) / len(scored), 1) if scored else None
    return {"pages_scored": len(scored), "errors": len(results) - len(scored),
            "avg_score": avg, "threshold": threshold, "opportunities_written": written,
            "lowest": scored[:10],
            "note": "Toplu GEO-SFE icerik denetimi (gercek fetch, yerel skor). En dusuk skor = en buyuk AI-alinti firsati."}
