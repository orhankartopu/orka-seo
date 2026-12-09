"""Phase 29 Stage 3 — Keyword & Intent benchmark (MANUEL etiketli ground truth).

Etiketler bu oturumun uzman/kriter-tabanlı MANUEL etiketleridir (otomatik üretilmedi). Örneklem
küçük → istatistiksel genelleme yapılmaz, n raporlanır. Konu-ailesi bazlı ayrım ile sızıntı azaltıldı.
Baseline ÖNCE ölçülür; yeni sistem aynı sette karşılaştırılır. TR ve EN ayrı raporlanır.

Çalıştırma:
  SEO_DB=/tmp/claude-501/p29_kw.db .venv/bin/python tests/benchmarks/phase29/kw_intent_bench.py [new]
"""
from __future__ import annotations
import json, pathlib, sys, collections
HERE = pathlib.Path(__file__).resolve().parent

# 5 sınıf: informational, navigational, commercial_investigation, transactional, local (+mixed)
# Her kayıt: (query, lang, gold_intent, gold_cluster). gold_cluster = konu+niyet ailesi.
DATA = [
    # --- informational TR ---
    ("seo nedir", "tr", "informational", "seo_info"),
    ("seo nasil yapilir", "tr", "informational", "seo_info"),
    ("backlink ne demek", "tr", "informational", "backlink_info"),
    ("backlink nasil alinir", "tr", "informational", "backlink_info"),
    ("wordpress seo nasil yapilir", "tr", "informational", "wpseo_info"),
    ("wordpress seo rehberi", "tr", "informational", "wpseo_info"),
    ("wordpress seo ayarlari", "tr", "informational", "wpseo_info"),
    ("site hizi nasil artirilir", "tr", "informational", "speed_info"),
    ("meta aciklama nedir", "tr", "informational", "meta_info"),
    # --- informational EN ---
    ("what is seo", "en", "informational", "seo_info_en"),
    ("how to improve page speed", "en", "informational", "speed_info_en"),
    ("what is a backlink", "en", "informational", "backlink_info_en"),
    ("how to do keyword research", "en", "informational", "kwresearch_info_en"),
    # --- commercial investigation TR ---
    ("en iyi seo araclari", "tr", "commercial_investigation", "seotools_commercial"),
    ("seo eklentisi karsilastirma", "tr", "commercial_investigation", "seotools_commercial"),
    ("ahrefs mi semrush mu", "tr", "commercial_investigation", "seotools_commercial"),
    ("ahrefs fiyatlari", "tr", "commercial_investigation", "ahrefs_commercial"),
    ("wordpress seo fiyatlari", "tr", "commercial_investigation", "wpseo_commercial"),
    ("seo danismanligi fiyatlari", "tr", "commercial_investigation", "seoconsult_commercial"),
    # --- commercial investigation EN ---
    ("best seo tools", "en", "commercial_investigation", "seotools_commercial_en"),
    ("ahrefs vs semrush", "en", "commercial_investigation", "seotools_commercial_en"),
    ("ahrefs pricing", "en", "commercial_investigation", "ahrefs_commercial_en"),
    # --- transactional TR ---
    ("ahrefs satin al", "tr", "transactional", "ahrefs_trans"),
    ("seo paketi satin al", "tr", "transactional", "seopkg_trans"),
    ("semrush abonelik", "tr", "transactional", "semrush_trans"),
    ("seo hizmeti siparis", "tr", "transactional", "seosvc_trans"),
    # --- transactional EN ---
    ("buy ahrefs subscription", "en", "transactional", "ahrefs_trans_en"),
    ("order seo service", "en", "transactional", "seosvc_trans_en"),
    # --- navigational TR ---
    ("google search console giris", "tr", "navigational", "gsc_nav"),
    ("ahrefs login", "tr", "navigational", "ahrefs_nav"),
    ("semrush panel giris", "tr", "navigational", "semrush_nav"),
    ("orhan kartopu", "tr", "navigational", "brand_nav"),
    # --- navigational EN ---
    ("google analytics login", "en", "navigational", "ga_nav_en"),
    ("search console sign in", "en", "navigational", "gsc_nav_en"),
    # --- local TR ---
    ("istanbul seo ajansi", "tr", "local", "istanbul_local"),
    ("ankara wordpress uzmani", "tr", "local", "ankara_local"),
    ("izmir seo danismani", "tr", "local", "izmir_local"),
    ("yakinimdaki seo ajansi", "tr", "local", "near_local"),
    # --- local EN ---
    ("seo agency new york", "en", "local", "ny_local_en"),
    ("seo consultant near me", "en", "local", "nearme_local_en"),
    # --- mixed TR (birden fazla baskın niyet) ---
    ("wordpress seo", "tr", "mixed", "wpseo_mixed"),
    ("seo danismanligi", "tr", "mixed", "seoconsult_mixed"),
]

# HELD-OUT intent seti: kurallar BU sete göre yazılmadı (farklı kelime/ifade) → dürüst genelleme ölçümü.
# Bazılarını kurallar KAÇIRACAK (bilinçli); gerçek genelleme sınırını gösterir.
HELDOUT = [
    ("backlink satin almak", "tr", "transactional"),
    ("hosting fiyat karsilastirma", "tr", "commercial_investigation"),
    ("wix mi wordpress mi", "tr", "commercial_investigation"),
    ("gmail giris", "tr", "navigational"),
    ("bursa web tasarim", "tr", "local"),
    ("keyword planner nedir", "tr", "informational"),
    ("en ucuz vpn", "tr", "commercial_investigation"),     # "ucuz" sinyali yok → muhtemel MISS
    ("sitemap olusturma", "tr", "informational"),           # sinyal yok → muhtemel MISS
    ("ahrefs indir", "tr", "transactional"),                # "indir" sinyali yok → muhtemel MISS
    ("what is schema markup", "en", "informational"),
    ("cheap seo services", "en", "commercial_investigation"),  # "cheap" sinyali yok → muhtemel MISS
    ("semrush free trial", "en", "transactional"),          # "free trial" sinyali yok → muhtemel MISS
    ("digital marketing agency london", "en", "local"),
    ("google ads nasil calisir", "tr", "informational"),
]

# Cannibalization etiketli durumlar: (query, [urls], gold_risk). Küçük, manuel.
CANNIBAL = [
    {"query": "wordpress seo", "urls": [
        {"url": "/wordpress-seo-rehberi/", "intent": "informational", "clicks": 40, "impressions": 3000, "position": 8.0},
        {"url": "/wordpress-seo-nasil-yapilir/", "intent": "informational", "clicks": 35, "impressions": 2800, "position": 9.0}],
     "gold_risk": "HIGH"},   # aynı sorgu + aynı intent + iki URL ciddi görünürlük
    {"query": "seo danismanligi", "urls": [
        {"url": "/seo-danismanligi/", "intent": "commercial_investigation", "clicks": 16, "impressions": 3800, "position": 19.5},
        {"url": "/paketler/", "intent": "transactional", "clicks": 5, "impressions": 400, "position": 30.0}],
     "gold_risk": "MEDIUM"}, # aynı sorgu ama FARKLI intent → düşük-orta
    {"query": "orhan kartopu", "urls": [
        {"url": "/", "intent": "navigational", "clicks": 280, "impressions": 3600, "position": 2.1}],
     "gold_risk": "LOW"},    # tek URL → risk yok
    {"query": "nadir sorgu", "urls": [
        {"url": "/a/", "intent": "informational", "clicks": 0, "impressions": 3, "position": 55.0},
        {"url": "/b/", "intent": "informational", "clicks": 0, "impressions": 2, "position": 60.0}],
     "gold_risk": "INSUFFICIENT_DATA"},  # veri çok az → kesin karar yok
]


# ---------- metrikler ----------
def intent_metrics(preds, golds, labels):
    # macro P/R/F1 + accuracy + confusion
    conf = collections.defaultdict(lambda: collections.defaultdict(int))
    for p, g in zip(preds, golds):
        conf[g][p] += 1
    acc = sum(1 for p, g in zip(preds, golds) if p == g) / max(1, len(golds))
    per = {}
    for lab in labels:
        tp = conf[lab][lab]
        fp = sum(conf[o][lab] for o in labels if o != lab)
        fn = sum(conf[lab][o] for o in labels if o != lab)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
        per[lab] = {"p": round(prec, 3), "r": round(rec, 3), "f1": round(f1, 3), "n": tp + fn}
    present = [lab for lab in labels if per[lab]["n"] > 0]
    macro_f1 = round(sum(per[l]["f1"] for l in present) / max(1, len(present)), 3)
    return {"accuracy": round(acc, 3), "macro_f1": macro_f1, "per_label": per,
            "confusion": {g: dict(conf[g]) for g in conf}}


def pairwise_prf(pred_clusters, gold_labels):
    # pred_clusters: list aynı index -> pred cluster id; gold_labels: gold cluster id
    n = len(gold_labels)
    tp = fp = fn = tn = 0
    for i in range(n):
        for j in range(i + 1, n):
            same_pred = pred_clusters[i] == pred_clusters[j]
            same_gold = gold_labels[i] == gold_labels[j]
            if same_pred and same_gold: tp += 1
            elif same_pred and not same_gold: fp += 1
            elif not same_pred and same_gold: fn += 1
            else: tn += 1
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return {"pairwise_precision": round(prec, 3), "pairwise_recall": round(rec, 3),
            "pairwise_f1": round(f1, 3)}


def purity(pred_clusters, gold_labels):
    groups = collections.defaultdict(list)
    for p, g in zip(pred_clusters, gold_labels):
        groups[p].append(g)
    correct = sum(collections.Counter(gs).most_common(1)[0][1] for gs in groups.values())
    return round(correct / max(1, len(gold_labels)), 3)


LABELS = ["informational", "navigational", "commercial_investigation", "transactional", "local", "mixed"]


def run(mode: str):
    from app.modules import keywords2
    use_new = mode == "new"
    if use_new:
        from app.modules import keyword_intent as ki

    def classify(q):
        if use_new:
            r = ki.classify_intent(q)
            return r["dominant_intent"]
        # baseline: 3-sınıf TR → 5-sınıf uzaya en iyimser eşleme
        m = {"bilgilendirici": "informational", "ticari": "commercial_investigation", "karma": "mixed"}
        return m.get(keywords2.classify_intent(q), "mixed")

    def cluster_ids(queries):
        if use_new:
            return ki.cluster_queries([{"query": q} for q in queries])
        # baseline greedy token-jaccard + intent (keywords2 mantığının izole kopyası)
        from app.modules import text as T
        bm = {"bilgilendirici": "informational", "ticari": "commercial_investigation", "karma": "mixed"}
        items = [{"query": q, "intent": bm.get(keywords2.classify_intent(q), "mixed")} for q in queries]
        used, cid, out = {}, 0, {}
        for i, seed in enumerate(items):
            if seed["query"] in used: continue
            cid += 1; used[seed["query"]] = cid; out[seed["query"]] = cid
            st = T.tokens(seed["query"])
            for cand in items:
                if cand["query"] in used: continue
                ov = len(st & T.tokens(cand["query"])) / max(1, len(st | T.tokens(cand["query"])))
                if ov >= 0.3 and cand["intent"] == seed["intent"]:
                    used[cand["query"]] = cid; out[cand["query"]] = cid
        return [out[q] for q in queries]

    res = {"mode": mode, "n_intent": len(DATA)}
    # INTENT (genel + dil bazında)
    for lang in ("all", "tr", "en"):
        subset = [d for d in DATA if lang == "all" or d[1] == lang]
        preds = [classify(d[0]) for d in subset]
        golds = [d[2] for d in subset]
        res[f"intent_{lang}"] = intent_metrics(preds, golds, LABELS)
        res[f"intent_{lang}"]["n"] = len(subset)
    # HELD-OUT intent (dürüst genelleme — kurallar bu sete göre yazılmadı)
    hpreds = [classify(d[0]) for d in HELDOUT]
    hgolds = [d[2] for d in HELDOUT]
    res["intent_heldout"] = intent_metrics(hpreds, hgolds, LABELS)
    res["intent_heldout"]["n"] = len(HELDOUT)
    res["intent_heldout_misses"] = [{"q": d[0], "gold": g, "pred": p}
                                    for d, g, p in zip(HELDOUT, hgolds, hpreds) if g != p]
    # CLUSTERING (pairwise + purity)
    qs = [d[0] for d in DATA]
    gold_cl = [d[3] for d in DATA]
    pred_cl = cluster_ids(qs)
    res["clustering"] = {**pairwise_prf(pred_cl, gold_cl), "purity": purity(pred_cl, gold_cl),
                         "n": len(qs), "pred_cluster_count": len(set(pred_cl)), "gold_cluster_count": len(set(gold_cl))}
    # CANNIBALIZATION
    if use_new:
        from app.modules import keyword_intent as ki
        cpreds = [ki.cannibalization_risk(c["query"], c["urls"])["risk_level"] for c in CANNIBAL]
    else:
        # baseline: >1 URL → "var" (risk seviyesi yok) → HIGH say (anti-pattern); tek URL → LOW
        cpreds = ["HIGH" if len(c["urls"]) > 1 else "LOW" for c in CANNIBAL]
    cgold = [c["gold_risk"] for c in CANNIBAL]
    cann_correct = sum(1 for p, g in zip(cpreds, cgold) if p == g)
    # precision/recall: "gerçek cannibalization" = MEDIUM|HIGH
    def is_cannibal(x): return x in ("MEDIUM", "HIGH")
    tp = sum(1 for p, g in zip(cpreds, cgold) if is_cannibal(p) and is_cannibal(g))
    fp = sum(1 for p, g in zip(cpreds, cgold) if is_cannibal(p) and not is_cannibal(g))
    fn = sum(1 for p, g in zip(cpreds, cgold) if not is_cannibal(p) and is_cannibal(g))
    insuf_ok = sum(1 for p, g in zip(cpreds, cgold) if g == "INSUFFICIENT_DATA" and p == "INSUFFICIENT_DATA")
    insuf_tot = sum(1 for g in cgold if g == "INSUFFICIENT_DATA")
    res["cannibalization"] = {
        "exact_accuracy": round(cann_correct / len(CANNIBAL), 3), "n": len(CANNIBAL),
        "precision": round(tp / (tp + fp), 3) if (tp + fp) else None,
        "recall": round(tp / (tp + fn), 3) if (tp + fn) else None,
        "false_positive_rate": round(fp / len(CANNIBAL), 3),
        "insufficient_data_detection": f"{insuf_ok}/{insuf_tot}",
        "preds": cpreds, "gold": cgold}
    return res


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "baseline"
    r = run(mode)
    (HERE / f"results_kw_intent_{mode}.json").write_text(json.dumps(r, ensure_ascii=False, indent=2))
    print(f"=== KEYWORD/INTENT BENCHMARK ({mode}) n_intent={r['n_intent']} ===")
    for lang in ("all", "tr", "en"):
        m = r[f"intent_{lang}"]
        print(f"  intent[{lang:3s}] n={m['n']:2d} acc={m['accuracy']} macro_f1={m['macro_f1']}")
    hm = r["intent_heldout"]; print(f"  intent[HELD-OUT] n={hm['n']} acc={hm['accuracy']} macro_f1={hm['macro_f1']} "
                                    f"(misses={len(r['intent_heldout_misses'])})")
    c = r["clustering"]; print(f"  clustering pairwiseF1={c['pairwise_f1']} purity={c['purity']} "
                               f"pred_clusters={c['pred_cluster_count']} gold={c['gold_cluster_count']}")
    cn = r["cannibalization"]; print(f"  cannibal exact={cn['exact_accuracy']} P={cn['precision']} R={cn['recall']} "
                                     f"FPR={cn['false_positive_rate']} insuf={cn['insufficient_data_detection']}")
