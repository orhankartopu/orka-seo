"""AI SEO Analyzer - bagimsiz FastAPI servisi.

Ilk veri altyapisi: CSV ice aktarma (Search Console + Analytics), SEO Dashboard,
top sorgular, hizli kazanim firsatlari ve yerel modelle icgoru.

Gercek SEO verisi yalnizca yerel SQLite'ta tutulur; disari/Claude Code'a gonderilmez.
Analizler yerel Ollama modeliyle yapilir. Servis yalnizca 127.0.0.1.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import crawler, importer
from . import repositories as repo
from .config import settings
from . import db
from .db import init_db
from .modules import competitor as competitor_mod
from .modules import content as content_mod
from .modules import topic_intel as topic_mod
from .modules import content_quality as cq_mod
from .modules import pipeline as pipeline_mod
from .modules import strategic_planner as planner_mod
from .modules import integration_metrics as imetrics_mod
from .modules import opportunity_v2 as oppv2_mod
from .modules import graph_signals as gsignals_mod
from .modules import brand_brain as brand_mod
from .modules import strategic_brain as sbrain_mod
from .modules import debate_engine as debate_mod
from .modules import conversation_engine as conv_mod
from .modules import proactive_intel as proactive_mod
from .modules import model_router as router_mod
from .modules import scheduler as scheduler_mod
from .modules import event_bus as event_mod
from .modules import notification_policy as notifpolicy_mod
from .modules import geo_benchmark as geo_mod
from .modules import kpi as kpi_mod
from .modules import experiments as experiments_mod
from .modules import activity as activity_mod
from .modules import agents as agents_mod
from .modules import automation as automation_mod
from .modules import bridge as bridge_mod
from .modules import content_performance as cperf_mod
from .modules import content_studio as cs_mod
from .modules import data_quality as dq_mod
from .modules import opportunities as opp_mod
from .modules import rule_engine as rule_mod
from .modules import unified_search as search_mod
from .modules import monitoring as monitoring_mod
from .modules import notifications as notifications_mod
from .modules import orchestration as orchestration_mod
from .modules import recovery as recovery_mod
from .modules import review as review_mod
from .modules import strategy_learning as learning_mod
from .modules import intelligence_core as icore_mod
from .modules import keyword_intent as kintent_mod
from .modules import knowledge_graph as kg_mod
from .modules import opportunity_intel as oppintel_mod
from .modules import recommendation_lifecycle as reclc_mod
from .modules import experience_outcome as expout_mod
from .modules import experiment_intel as expintel_mod
from .modules import execution as execution_mod
from .modules import experiments as experiments_mod
from .modules import growth as growth_mod
from .modules import keywords2 as keywords2_mod
from .modules import operations as operations_mod
from .modules import sitecrawl as sitecrawl_mod
from .modules import siteintel as siteintel_mod
from .modules import strategy as strategy_mod
from .modules import technical as technical_mod
from .modules import urlintel as urlintel_mod
from .modules import workflow_engine as wf_mod
from .modules import backup as backup_mod
from .modules import audit as audit_mod
from .modules import bridge_auth as bridge_auth_mod
from .modules import experiment_lab as explab_mod
from .modules import attribution as attribution_mod
from .modules import opportunity_outcomes as oo_mod
from .modules import ai_quality as aiq_mod
from .modules import model_eval as modeleval_mod
from .modules import growth_validation as gv_mod
from .modules import growth_cycle as cycle_mod
from .modules import learning as learning_mod
from .modules import net_security as netsec_mod
from .modules import bridge_auth as bridge_auth_guard
from .modules import mobile_command as mobile_mod
from .modules import diagnostics as diag_mod
from .modules import incidents as incidents_mod
from .modules import notify as notify_mod
from .modules import ai_crawler_audit as aicrawl_mod
from .modules import ai_referral as aireferral_mod
from .modules import geo_content_score as geoscore_mod
from .modules import action_engine as action_mod
from .modules import oracle as oracle_mod
from .modules import oracle_radar as radar_mod
from .modules import oracle_sim as sim_mod
from .modules import oracle_missions as missions_mod
from .modules import cognitive as cognitive_mod
from .modules import self_model as self_model_mod
from .modules import autonomy as autonomy_mod
from .modules import experience as experience_mod
from .modules import behavioral_learning as behavioral_mod
from .modules import weakness_opportunity as weakness_mod
from .modules import improvement_lab as lab_mod
from .modules import validation_engine as validation_mod
from .modules import evolution_controller as evolution_mod
from .modules import version_manager as version_mod
from .modules import rollback_engine as rollback_mod
from .ollama_client import OllamaError, summarize
from .schemas import (
    AgentRunRequest,
    CompetitorRequest,
    ContentAssist,
    ContentCreate,
    ContentUpdate,
    CrawlRequest,
    CrawlStart,
    ExperimentCreate2,
    ExperimentRequest,
    BridgeAccept,
    BridgeSend,
    ImportRequest,
    ImportResult,
    OppAction,
    ReviewAction,
    RuleCreate,
    RuleRun,
    RuleToggle,
    SearchQuery,
    SiteDiscover,
    SnapshotImport,
    TaskCreate,
    TaskStatus,
    WorkflowRun,
    WorkflowCreate,
    WorkflowAction,
    WorkflowTransition,
    BackupCreate,
    BackupRestore,
    ExperimentPlan,
    ExperimentImplement,
    ExperimentLessons,
    AiRecord,
    AiFeedback,
    GrowthStart,
    LearningReview,
)

app = FastAPI(title="AI SEO Analyzer", version="0.1.0")

# CORS yalnizca yerel kaynaklar icin (mobil/web komuta merkezi loopback'ten erisir).
app.add_middleware(
    CORSMiddleware,
    allow_origins=netsec_mod.CORS_ORIGINS,
    allow_methods=netsec_mod.CORS_METHODS,
    allow_headers=netsec_mod.CORS_HEADERS,
    allow_credentials=False,
)

# LAN erişim kapısı: loopback her zaman serbest; LAN istemcileri yalnız LAN mode açıkken,
# özel ağdan ve geçerli cihaz token'ı ile. Aksi halde 403/401 + audit.
_PUBLIC_LAN_PATHS = {"/net/status", "/net/pair", "/health", "/"}


_BRIDGE_PATHS = {"/bridge/accept"}


async def _local_guard(request: Request, call_next):
    """Mac'ten gelen istek de kimlik gosterir (yerel anahtar, kopru anahtari ya da cihaz token'i)."""
    path = request.url.path
    if path == "/local/login" and request.method == "POST":
        form = parse_qs((await request.body())[:4096].decode("utf-8", "replace"))
        cookie = netsec_mod.login_ok(form.get("token", [""])[0])
        if not cookie:
            netsec_mod.net_audit("local_login_failed", path)
            return HTMLResponse(netsec_mod.login_page(failed=True), status_code=401)
        response = RedirectResponse("/ui", status_code=303)
        response.set_cookie(netsec_mod.LOCAL_COOKIE, cookie, httponly=True, samesite="strict", path="/",
                            secure=request.url.scheme == "https")
        return response
    if path in _PUBLIC_LAN_PATHS or path.startswith("/static"):
        return await call_next(request)
    if netsec_mod.local_authorized(request.headers, request.cookies, request.method):
        return await call_next(request)
    if path in _BRIDGE_PATHS and bridge_auth_guard.is_valid(request.headers.get("X-Bridge-Token")):
        return await call_next(request)
    device = netsec_mod.verify_token(request.headers.get("X-Device-Token"))
    if device:
        if netsec_mod.mac_only(request.method, path, device.get("id", "")):
            return JSONResponse({"detail": "Bu işlem yalnız Mac üzerinden yapılabilir."}, status_code=403)
        return await call_next(request)
    if request.method == "GET" and (path == "/ui" or path.startswith("/ui/")):
        return HTMLResponse(netsec_mod.login_page(), status_code=401)
    netsec_mod.net_audit("local_auth_failed", path)
    return JSONResponse({"detail": "Yerel anahtar gerekli (X-Local-Token)."}, status_code=401)


@app.middleware("http")
async def _lan_guard(request: Request, call_next):
    ip = request.client.host if request.client else None
    problem = netsec_mod.browser_guard(request.method, request.headers.get("host"), request.headers.get("origin"),
                                  request.headers.get("referer"), request.headers.get("sec-fetch-site"))
    if problem:
        netsec_mod.net_audit("blocked_" + problem, f"{ip} {request.url.path}")
        return JSONResponse({"detail": "İstek kaynağı reddedildi."}, status_code=403)
    if netsec_mod.is_loopback(ip):
        return await _local_guard(request, call_next)
    if not netsec_mod.lan_mode_active():
        netsec_mod.net_audit("blocked_lan_disabled", str(ip))
        return JSONResponse({"detail": "LAN erişimi kapalı (yalnız 127.0.0.1)."}, status_code=403)
    if not netsec_mod.is_private(ip):
        netsec_mod.net_audit("blocked_public_ip", str(ip))
        return JSONResponse({"detail": "Yalnız özel ağdan erişilebilir."}, status_code=403)
    path = request.url.path
    if path in _PUBLIC_LAN_PATHS or path.startswith("/static"):
        return await call_next(request)
    device = netsec_mod.verify_token(request.headers.get("X-Device-Token"))
    if device:
        if netsec_mod.mac_only(request.method, path, device.get("id", "")):
            netsec_mod.net_audit("forbidden_for_device", f"{ip} {path}")
            return JSONResponse({"detail": "Bu işlem yalnız Mac üzerinden yapılabilir."}, status_code=403)
        return await call_next(request)
    netsec_mod.net_audit("auth_failed", f"{ip} {path}")
    return JSONResponse({"detail": "Cihaz doğrulanmadı; önce eşleştirin."}, status_code=401)


@app.middleware("http")
async def _http_hardening(request: Request, call_next):
    status = netsec_mod.body_problem(request.method, request.headers)
    if status:
        response = JSONResponse({"detail": "İstek gövdesi reddedildi."}, status_code=status)
    else:
        response = await call_next(request)
    for key, value in netsec_mod.SECURITY_HEADERS.items():
        response.headers.setdefault(key, value)
    return response


@app.exception_handler(sqlite3.Error)
async def _db_error_handler(request: Request, exc: sqlite3.Error) -> JSONResponse:
    # ayrinti (sorgu, yol) istemciye ya da loga yazilmaz; yalniz hata turu
    netsec_mod.net_audit("db_error", f"{type(exc).__name__} {request.url.path}")
    return JSONResponse({"detail": "Veritabanı hatası."}, status_code=500)


# Phase 23 (F4): bozuk JSON gövdesi → temiz 400 (500 yerine). Stack trace sızdırmaz.
from json import JSONDecodeError as _JSONDecodeError  # noqa: E402


@app.exception_handler(_JSONDecodeError)
async def _bad_json_handler(request: Request, exc: _JSONDecodeError) -> JSONResponse:
    return JSONResponse({"detail": "Geçersiz JSON gövdesi."}, status_code=400)


@app.on_event("startup")
def _startup() -> None:
    settings.ensure_dirs()
    init_db()
    agents_mod.seed()
    automation_mod.seed()
    recovery_mod.recover_on_startup()  # restart sonrasi yarim is toparlama
    wf_mod.recover_on_startup()  # workflow durumlari kalici; yarim kalanlari isaretle
    scheduler_mod.recover_on_startup()  # ORACLE ONE: scheduler job'lari kayitli; bayat 'running' isleri toparla


@app.on_event("startup")
async def _scheduler_loop_startup() -> None:
    """Kontrollü pilot: arka plan scheduler döngüsü. Varsayılan KAPALI. ORACLE_SCHEDULER_LOOP=1 ile açılır.
    TEK worker (dosya kilidi), allowlist, güvenlik kapıları, kill-switch farkında. M3 16GB — uzun aralık."""
    import os
    import asyncio
    if os.getenv("ORACLE_SCHEDULER_LOOP") != "1":
        app.state.scheduler_loop = {"enabled": False, "reason": "ORACLE_SCHEDULER_LOOP!=1"}
        return
    interval = int(os.getenv("ORACLE_SCHEDULER_INTERVAL", "300"))
    # Tek-worker garantisi: yalnız kilidi alan süreç tick eder (çok-worker uvicorn'da bile tek loop).
    if not scheduler_mod.acquire_worker_lock():
        app.state.scheduler_loop = {"enabled": False, "reason": "worker_lock_held_by_other"}
        return
    # Güvenlik kapıları: hepsi PASS değilse loop AÇILMAZ.
    gates = scheduler_mod.safety_gates()
    if not gates["all_pass"]:
        app.state.scheduler_loop = {"enabled": False, "reason": "safety_gates_failed", "gates": gates["gates"]}
        audit_mod.log("system", "scheduler_loop_blocked", "scheduler", None, "system",
                      "güvenlik kapıları PASS değil")
        return
    app.state.scheduler_loop = {"enabled": True, "pid": os.getpid(), "interval": interval,
                                "worker_id": "bg-loop", "allowlist": sorted(scheduler_mod.ALLOWLIST),
                                "started_at": __import__("datetime").datetime.now().isoformat()}
    audit_mod.log("system", "scheduler_loop_started", "scheduler", None, "system",
                  f"pid={os.getpid()} interval={interval}s allowlist")

    async def _loop():
        while True:
            try:
                await asyncio.to_thread(scheduler_mod.tick, "bg-loop", allowlist=scheduler_mod.ALLOWLIST)
            except Exception:
                pass  # scheduler asla servisi çökertmesin
            await asyncio.sleep(interval)
    asyncio.create_task(_loop())


_STATIC = Path(__file__).resolve().parent / "static"
_STATIC.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=_STATIC), name="static")


def _safe_csv(filename: str) -> Path:
    """data/raw icinde, disari cikmayan bir CSV yolu dondurur."""
    name = Path(filename).name  # dizin kacisini engelle
    path = (settings.DATA_DIR / name)
    if path.suffix.lower() != ".csv":
        raise HTTPException(400, "Yalnizca .csv dosyalari.")
    return path


def _anonymous_lan(request: Request) -> bool:
    ip = request.client.host if request.client else None
    if netsec_mod.is_loopback(ip) and netsec_mod.local_authorized(request.headers, request.cookies, request.method):
        return False
    return not netsec_mod.verify_token(request.headers.get("X-Device-Token"))


@app.get("/")
async def root(request: Request) -> dict:
    if _anonymous_lan(request):
        return {"service": "ai-seo-analyzer"}
    return {"service": "ai-seo-analyzer", "target": settings.TARGET_SITE,
            "data_dir": str(settings.DATA_DIR), "ui": "/ui",
            "endpoints": ["/health", "/import/search-console", "/import/analytics",
                          "/dashboard", "/queries/top", "/queries/opportunities", "/insights"]}


@app.get("/health")
async def health(request: Request) -> dict:
    if _anonymous_lan(request):
        return {"status": "ok"}
    return {"status": "ok", "target": settings.TARGET_SITE,
            "search_console_rows": repo.search_console.summary()["rows"],
            "analytics_rows": repo.analytics.summary()["rows"],
            "data_freshness": repo.search_console.freshness()}


@app.post("/import/search-console", response_model=ImportResult)
async def import_sc(req: ImportRequest) -> ImportResult:
    path = _safe_csv(req.filename)
    try:
        n = importer.import_search_console(path)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    return ImportResult(kind="search_console", filename=path.name, rows=n)


@app.post("/import/analytics", response_model=ImportResult)
async def import_ga(req: ImportRequest) -> ImportResult:
    path = _safe_csv(req.filename)
    try:
        n = importer.import_analytics(path)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    return ImportResult(kind="analytics", filename=path.name, rows=n)


@app.get("/dashboard")
async def dashboard() -> dict:
    return {
        "target": settings.TARGET_SITE,
        "search_console": repo.search_console.summary(),
        "analytics": repo.analytics.summary(),
        "channels": repo.analytics.by_channel(),
        "imports": repo.imports.list(),
    }


@app.get("/queries/top")
async def top_queries(order: str = "clicks", limit: int = 20) -> list[dict]:
    return repo.search_console.top_queries(limit=limit, order=order)


@app.get("/queries/opportunities")
async def opportunities(limit: int = 20) -> list[dict]:
    return repo.search_console.opportunities(limit=limit)


@app.get("/insights")
async def insights() -> dict:
    """Yerel modelle kisa SEO degerlendirmesi. Yalnizca ozet veri modele sunulur."""
    top = repo.search_console.top_queries(limit=10)
    opp = repo.search_console.opportunities(limit=10)
    if not top and not opp:
        raise HTTPException(400, "Once CSV ice aktar (Search Console).")
    lines = [f"Hedef site: {settings.TARGET_SITE}", "En iyi sorgular (sorgu | tiklama | gosterim | konum):"]
    lines += [f"- {r['query']} | {r['clicks']} | {r['impressions']} | {r['position']}" for r in top]
    lines.append("Hizli kazanim firsatlari (8-30 konum, yuksek gosterim):")
    lines += [f"- {r['query']} | gosterim {r['impressions']} | konum {r['position']}" for r in opp]
    prompt = "\n".join(lines) + "\n\nBu verilere dayanarak 5 maddelik kisa, somut SEO onerisi ver."
    system = "Sen deneyimli bir SEO danismanisin. Kisa, uygulanabilir, Turkce oneriler ver."
    try:
        text = await summarize(prompt, system=system)
    except OllamaError as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"target": settings.TARGET_SITE, "insight": text,
            "based_on": {"top_queries": len(top), "opportunities": len(opp)}}


# ---------------- Search Performance ----------------
@app.get("/search-performance")
async def search_performance() -> dict:
    return {
        "summary": repo.search_console.summary(),
        "provenance": repo.search_console.provenance(),
        "top_by_clicks": repo.search_console.top_queries(limit=15, order="clicks"),
        "top_by_impressions": repo.search_console.top_queries(limit=15, order="impressions"),
        "opportunities": repo.search_console.opportunities(limit=15),
    }


# ---------------- Technical SEO ----------------
@app.post("/crawl")
async def crawl(req: CrawlRequest) -> dict:
    url = req.url or settings.TARGET_SITE
    try:
        return await crawler.crawl_site(url, max_pages=req.max_pages, site="self")
    except Exception as exc:
        raise HTTPException(502, f"Tarama basarisiz: {exc}") from exc


@app.get("/technical")
async def technical() -> dict:
    return {
        "summary": repo.pages.technical_summary(site="self"),
        "broken_links": repo.pages.broken_links(),
        "duplicates": repo.pages.duplicates(),
    }


@app.get("/pages")
async def list_pages(site: str = "self", issues: bool = False) -> list[dict]:
    return repo.pages.list(site=site, with_issues=issues)


@app.get("/pages/detail")
async def page_detail(url: str) -> dict:
    page = repo.pages.get(url)
    if not page:
        raise HTTPException(404, "Sayfa bulunamadi (once tara).")
    analysis = next((c for c in repo.content.list() if c["url"] == url), None)
    return {"page": page, "content": analysis}


# ---------------- Content Intelligence ----------------
@app.post("/content/analyze")
async def content_analyze() -> dict:
    return content_mod.analyze_all()


@app.get("/content")
async def content_list() -> list[dict]:
    return repo.content.list()


@app.get("/content/missing")
async def content_missing() -> list[dict]:
    return content_mod.missing_topics()


# ---- Phase 30 Stage 1 — Search Console evidence intelligence (read-only, additive) ----
@app.get("/search-console/coverage")
async def sc_coverage() -> dict:
    """SC veri kapsamı: hangi boyutlar GERÇEKTEN var (page/date). Eksik ≠ sıfır."""
    return repo.search_console.dimension_coverage()


@app.get("/search-console/pages")
async def sc_pages(limit: int = 50) -> list[dict]:
    """Sayfa bazlı SC performansı (page boyutu OLAN kayıtlar; eksik page hariç)."""
    return repo.search_console.page_performance(limit=max(1, min(limit, 200)))


@app.get("/search-console/query-evidence")
async def sc_query_evidence(query: str) -> dict:
    """Bir sorgunun fırsatını üreten GERÇEK SC kayıtlarının provenance'ı (izlenebilirlik)."""
    if not query:
        raise HTTPException(422, "query zorunlu")
    return repo.search_console.query_evidence(query)


# ---- Phase 29 Stage 7.1 — Content Inventory (additive) ----
@app.get("/content/inventory")
async def content_inventory(site: str = "self", limit: int = 50, offset: int = 0) -> dict:
    """Sayfa envanteri + profil + eksik-alan bayrağı (sayfalı). Gerçek crawl verisi."""
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    return content_mod.inventory(site=site, limit=limit, offset=offset)


@app.get("/content/profile")
async def content_profile(url: str) -> dict:
    """Tek sayfa Content Profile (envanter + intent + SC). Topic/quality Stage 7.2."""
    if not url:
        raise HTTPException(422, "url zorunlu")
    prof = content_mod.build_profile(url, persist=False)
    if not prof.get("found", True):
        raise HTTPException(404, prof.get("note", "Sayfa bulunamadı."))
    return prof


@app.post("/content/profiles/build")
async def content_profiles_build(site: str = "self") -> dict:
    """Tüm (self) sayfalar için profil üret (idempotent upsert). Deterministik; LLM yok."""
    res = content_mod.build_all_profiles(site=site)
    audit_mod.log("system", "content_profiles_built", "content_profile", site, "system",
                  f"built={res['profiles_built']}")
    return res


# ---- Phase 29 Stage 7.2 — Topic & Content Intelligence (additive) ----
@app.post("/content/topics/extract")
async def content_topics_extract(site: str = "self") -> dict:
    """Tüm (self) sayfalardan deterministik konu çıkarımı (idempotent). bge-m3 yalnız kümelemede."""
    res = topic_mod.extract_all(site=site)
    audit_mod.log("learning", "topics_extracted", "page_topic", site, "system",
                  f"pages={res['pages']} insufficient={res['insufficient']}")
    return res


@app.get("/content/topics")
async def content_topics_list() -> list[dict]:
    """page_topics'ten türetilmiş taksonomi (konu + sayfa sayısı + güven)."""
    return topic_mod.topic_list()


@app.get("/content/topics/coverage")
async def content_topics_coverage(site: str = "self") -> dict:
    """Konu dağılımı (coverage). Otorite iddiası DEĞİL."""
    return topic_mod.coverage(site=site)


@app.get("/content/topics/clusters")
async def content_topics_clusters(semantic: bool = True) -> dict:
    """Benzer konu kümeleri (lexical + opsiyonel bge-m3)."""
    return topic_mod.cluster_topics(use_semantic=semantic)


@app.get("/content/topic")
async def content_topic_profile(topic: str) -> dict:
    """Tek konu profili: sayfalar, keyword, intent dağılımı."""
    if not topic:
        raise HTTPException(422, "topic zorunlu")
    return topic_mod.topic_profile(topic)


@app.get("/content/topic/extract")
async def content_topic_extract_one(url: str) -> dict:
    """Tek sayfa konu çıkarımı (önizleme; kalıcı yazmaz)."""
    if not url:
        raise HTTPException(422, "url zorunlu")
    r = topic_mod.extract_topics(url, persist=False)
    if not r.get("found", True):
        raise HTTPException(404, r.get("note", "Sayfa bulunamadı."))
    return r


@app.post("/content/topics/rename")
async def content_topics_rename(payload: dict = Body(...)) -> dict:
    """Konu adını düzenle (mevcut şema; yeni tablo yok)."""
    old, new = (payload.get("old") or "").strip(), (payload.get("new") or "").strip()
    if not old or not new:
        raise HTTPException(422, "old ve new zorunlu")
    res = topic_mod.rename_topic(old, new)
    audit_mod.log("system", "topic_renamed", "page_topic", new, "user", f"{old}->{new}")
    return res


@app.post("/content/topics/merge")
async def content_topics_merge(payload: dict = Body(...)) -> dict:
    """Konuları birleştir (mevcut şema)."""
    sources = payload.get("sources") or []
    into = (payload.get("into") or "").strip()
    if not sources or not into:
        raise HTTPException(422, "sources (liste) ve into zorunlu")
    res = topic_mod.merge_topics(sources, into)
    audit_mod.log("system", "topics_merged", "page_topic", into, "user", f"{sources}->{into}")
    return res


@app.get("/content/quality")
async def content_quality(url: str) -> dict:
    """10 boyutlu içerik kalitesi (kanıtlı; eksik veride sahte puan yok)."""
    if not url:
        raise HTTPException(422, "url zorunlu")
    r = cq_mod.assess(url)
    if not r.get("found", True):
        raise HTTPException(404, r.get("note", "Sayfa bulunamadı."))
    return r


@app.get("/content/semantic-coverage")
async def content_semantic_coverage(url: str) -> dict:
    """Semantik kapsam (heading + keyword + alt-konu + intent). Doğrulanmış entity yoksa eksik işaretlenir."""
    if not url:
        raise HTTPException(422, "url zorunlu")
    r = cq_mod.semantic_coverage(url)
    if not r.get("found", True):
        raise HTTPException(404, "Sayfa bulunamadı.")
    return r


@app.get("/content/overlap")
async def content_overlap(url_a: str, url_b: str) -> dict:
    """İki sayfa örtüşmesi (LOW/MODERATE/HIGH/INSUFFICIENT_DATA). Cannibalization endpoint'i ayrıdır."""
    if not url_a or not url_b:
        raise HTTPException(422, "url_a ve url_b zorunlu")
    return cq_mod.content_overlap(url_a, url_b)


@app.get("/content/overlap/scan")
async def content_overlap_scan(site: str = "self") -> dict:
    """Self sayfalar arası örtüşme taraması (MODERATE/HIGH çiftleri)."""
    return cq_mod.overlap_scan(site=site)


# ---------------- Competitor Analysis ----------------
@app.get("/competitors")
async def competitors_list() -> list[dict]:
    return repo.competitors.list()


@app.post("/competitors")
async def competitors_add(req: CompetitorRequest) -> dict:
    try:
        return await competitor_mod.crawl(req.domain, max_pages=req.max_pages)
    except Exception as exc:
        raise HTTPException(502, f"Rakip taramasi basarisiz: {exc}") from exc


@app.delete("/competitors/{domain}")
async def competitors_delete(domain: str) -> dict:
    repo.competitors.delete(domain)
    return {"ok": True, "domain": domain}


@app.get("/competitors/compare")
async def competitors_compare() -> dict:
    return competitor_mod.compare()


# ---------------- SEO Strategy Engine ----------------
@app.post("/strategy/build")
async def strategy_build() -> list[dict]:
    return strategy_mod.build()


@app.get("/strategy")
async def strategy_list() -> list[dict]:
    return repo.strategy.list()


@app.get("/strategy/insight")
async def strategy_insight() -> dict:
    if not repo.strategy.list():
        raise HTTPException(400, "Once strateji olustur (/strategy/build).")
    system = "Sen bir SEO stratejistisin. Kisa, uygulanabilir, Turkce yanit ver."
    try:
        text = await summarize(strategy_mod.summary_prompt(), system=system)
    except OllamaError as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"insight": text}


# ---------------- Experiment Manager ----------------
@app.get("/experiments")
async def experiments_list() -> list[dict]:
    return repo.experiments.list()


@app.post("/experiments")
async def experiments_create(req: ExperimentRequest) -> dict:
    return experiments_mod.create(req.url, req.area, req.hypothesis, req.change_date)


@app.post("/experiments/{eid}/evaluate")
async def experiments_evaluate(eid: str) -> dict:
    try:
        return experiments_mod.evaluate(eid)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


# ---------------- Overview (dashboard birlesik veri) ----------------
@app.get("/overview")
async def overview() -> dict:
    sc = repo.search_console.summary()
    health = technical_mod.health_score()
    content_list = repo.content.list()
    top_pages = sorted(content_list, key=lambda c: -c["score"])[:6]
    return {
        "target": settings.TARGET_SITE,
        "health": health,
        "kpis": {
            "clicks": sc["clicks"], "impressions": sc["impressions"],
            "avg_ctr": sc["avg_ctr"], "avg_position": sc["avg_position"],
            "crawled_pages": health.get("pages", 0),
            "critical_issues": health.get("errors", 0),
        },
        "top_queries": repo.search_console.top_queries(limit=8, order="clicks"),
        "opportunities": repo.search_console.opportunities(limit=6),
        "top_pages": [{"url": p["url"], "score": p["score"], "intent": p["intent"],
                       "matched": len(p["matched_queries"])} for p in top_pages],
        "technical": technical_mod.severity_counts(),
        "content_opportunities": content_mod.missing_topics(limit=6),
        "recommendations": repo.strategy.list()[:5],
    }


# ---------------- Technical SEO (yapilandirilmis) ----------------
@app.get("/technical/health")
async def technical_health() -> dict:
    return technical_mod.health_score()


@app.get("/technical/categories")
async def technical_categories() -> dict:
    return technical_mod.category_summary()


@app.get("/technical/issues")
async def technical_issues(category: str | None = None, severity: str | None = None,
                           q: str | None = None) -> list[dict]:
    issues = technical_mod.build_issues()
    if category:
        issues = [i for i in issues if i["category"] == category]
    if severity:
        issues = [i for i in issues if i["severity"] == severity]
    if q:
        ql = q.lower()
        issues = [i for i in issues if ql in i["url"].lower() or ql in i["issue"].lower()]
    return issues


# ---------------- URL Intelligence ----------------
@app.get("/urls")
async def urls_list() -> list[dict]:
    return urlintel_mod.list_urls()


@app.get("/urls/detail")
async def url_detail(url: str) -> dict:
    p = urlintel_mod.profile(url)
    if not p:
        raise HTTPException(404, "URL profili yok (önce tara).")
    return p


# ---------------- SEO Execution Center ----------------
@app.get("/execution/board")
async def execution_board() -> dict:
    return repo.seo_tasks.board()


@app.get("/execution/tasks")
async def execution_tasks(status: str | None = None) -> list[dict]:
    return repo.seo_tasks.list(status)


@app.get("/execution/tasks/{tid}")
async def execution_task(tid: str) -> dict:
    t = repo.seo_tasks.get(tid)
    if not t:
        raise HTTPException(404, "Görev bulunamadı.")
    return t


@app.post("/execution/tasks")
async def execution_create(req: TaskCreate) -> dict:
    return repo.seo_tasks.create({
        "title": req.title, "description": req.description, "url": req.url, "keyword": req.keyword,
        "impact": req.impact, "effort": req.effort, "priority": req.impact * 2 - req.effort,
        "source": "manual", "status": "backlog",
    })


@app.post("/execution/tasks/{tid}/status")
async def execution_status(tid: str, req: TaskStatus) -> dict:
    try:
        ok = repo.seo_tasks.set_status(tid, req.status)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not ok:
        raise HTTPException(404, "Görev bulunamadı.")
    return {"ok": True, "id": tid, "status": req.status}


@app.post("/execution/from-strategy")
async def execution_from_strategy() -> dict:
    return execution_mod.from_strategy()


# ---------------- AI Agent Workforce ----------------
@app.get("/agents")
async def agents_list() -> list[dict]:
    return repo.agents.list_defs()


@app.get("/agents/runs")
async def agents_runs() -> list[dict]:
    return repo.agents.runs()


@app.post("/agents/master/run")
async def agents_master(req: AgentRunRequest) -> dict:
    try:
        return await agents_mod.master_run(req.task)
    except OllamaError as exc:
        raise HTTPException(503, str(exc)) from exc


@app.post("/agents/{key}/run")
async def agents_run(key: str, req: AgentRunRequest) -> dict:
    if key == "master":
        return await agents_master(req)
    try:
        return await agents_mod.run_agent(key, req.task)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    except OllamaError as exc:
        raise HTTPException(503, str(exc)) from exc


# ---------------- Site Intelligence ----------------
@app.post("/site/discover")
async def site_discover(req: SiteDiscover) -> dict:
    dom = req.domain or settings.TARGET_SITE
    try:
        return await siteintel_mod.discover(dom)
    except Exception as exc:
        raise HTTPException(502, f"Keşif başarısız: {exc}") from exc


@app.get("/site/overview")
async def site_overview() -> dict:
    return siteintel_mod.site_overview()


@app.get("/site/architecture")
async def site_architecture() -> dict:
    return siteintel_mod.architecture()


@app.get("/site/crawl-history")
async def site_crawl_history() -> list[dict]:
    return siteintel_mod.crawl_history()


# ---------------- Keyword Intelligence 2.0 ----------------
@app.post("/keywords/build")
async def keywords_build() -> dict:
    return keywords2_mod.build()


@app.get("/keywords/clusters")
async def keywords_clusters() -> list[dict]:
    return keywords2_mod.clusters()


@app.get("/keywords/mapping")
async def keywords_mapping() -> list[dict]:
    return keywords2_mod.mapping()


@app.get("/keywords/cannibalization")
async def keywords_cannibalization() -> list[dict]:
    return keywords2_mod.cannibalization()


# ---- Phase 29 Stage 3: Keyword & Intent Intelligence 2.0 (read-only, additive) ----
@app.get("/keywords/intent")
async def keywords_intent2(query: str) -> dict:
    """5-sınıf + mixed niyet, kanıt + güven + belirsizlik (deterministik)."""
    return kintent_mod.classify_intent(query)


@app.post("/keywords/intent/cluster")
async def keywords_cluster2(payload: dict = Body(...)) -> dict:
    """Çok-sinyalli (intent-uyumlu + lexical + opsiyonel bge-m3 semantic) kümeleme."""
    queries = payload.get("queries") or []
    if not isinstance(queries, list) or not queries:
        raise HTTPException(status_code=400, detail="queries listesi gerekli")
    items = [{"query": q} for q in queries]
    cl = kintent_mod.cluster_queries(items, use_semantic=bool(payload.get("use_semantic", True)))
    return {"assignments": [{"query": q, "cluster": c} for q, c in zip(queries, cl)],
            "cluster_count": len(set(cl))}


@app.post("/keywords/intent/cannibalization")
async def keywords_cannibal2(payload: dict = Body(...)) -> dict:
    """Risk-seviyeli cannibalization (LOW/MEDIUM/HIGH/INSUFFICIENT_DATA), kanıtlı."""
    q = payload.get("query"); urls = payload.get("urls")
    if not q or not isinstance(urls, list):
        raise HTTPException(status_code=400, detail="query ve urls gerekli")
    return kintent_mod.cannibalization_risk(q, urls)


# ---------------- Growth Intelligence 2.0 ----------------
@app.post("/growth/import")
async def growth_import(req: SnapshotImport) -> dict:
    path = _safe_csv(req.filename)
    try:
        n = growth_mod.import_snapshot(path, req.date_start, req.date_end)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"rows": n, "date_start": req.date_start, "date_end": req.date_end}


@app.get("/growth/ranges")
async def growth_ranges() -> list[dict]:
    return growth_mod.ranges()


@app.get("/growth/trend")
async def growth_trend() -> dict:
    return growth_mod.trend()


@app.get("/growth/compare")
async def growth_compare(before: str, after: str) -> dict:
    return growth_mod.compare(before, after)


# ---------------- Content Studio 2.0 ----------------
@app.get("/content-studio/docs")
async def cs_list(status: str | None = None) -> list[dict]:
    return repo.content_docs.list(status)


@app.post("/content-studio/docs")
async def cs_create(req: ContentCreate) -> dict:
    return repo.content_docs.create(req.title, req.keyword, req.cluster_id, req.url, req.body)


@app.get("/content-studio/docs/{did}")
async def cs_get(did: str) -> dict:
    doc = repo.content_docs.get(did)
    if not doc:
        raise HTTPException(404, "Doküman bulunamadı.")
    doc["seo"] = cs_mod.seo_score(doc["title"], doc["body"], doc["keyword"])
    doc["internal_links"] = cs_mod.internal_link_suggestions(doc)
    doc["missing_topics"] = cs_mod.missing_topics_for(doc)
    return doc


@app.patch("/content-studio/docs/{did}")
async def cs_update(did: str, req: ContentUpdate) -> dict:
    fields = {k: v for k, v in req.model_dump().items() if v is not None and k != "note"}
    if "body" in fields or "title" in fields:
        doc = repo.content_docs.get(did)
        if doc:
            fields["seo_score"] = cs_mod.seo_score(fields.get("title", doc["title"]),
                                                   fields.get("body", doc["body"]),
                                                   fields.get("keyword", doc["keyword"]))["score"]
    doc = repo.content_docs.update(did, fields, snapshot_note=req.note)
    if not doc:
        raise HTTPException(404, "Doküman bulunamadı.")
    return doc


@app.delete("/content-studio/docs/{did}")
async def cs_delete(did: str) -> dict:
    if not repo.content_docs.delete(did):
        raise HTTPException(404, "Doküman bulunamadı.")
    return {"ok": True}


@app.post("/content-studio/docs/{did}/duplicate")
async def cs_duplicate(did: str) -> dict:
    doc = repo.content_docs.get(did)
    if not doc:
        raise HTTPException(404, "Doküman bulunamadı.")
    return repo.content_docs.create(doc["title"] + " (kopya)", doc["keyword"], doc["cluster_id"],
                                    doc["url"], doc["body"])


@app.get("/content-studio/docs/{did}/versions")
async def cs_versions(did: str) -> list[dict]:
    return repo.content_docs.versions(did)


@app.post("/content-studio/docs/{did}/revert/{version}")
async def cs_revert(did: str, version: int) -> dict:
    v = repo.content_docs.version_body(did, version)
    if not v:
        raise HTTPException(404, "Versiyon bulunamadı.")
    return repo.content_docs.update(did, {"title": v["title"], "body": v["body"]},
                                    snapshot_note=f"v{version}'e geri dönüldü")


@app.post("/content-studio/docs/{did}/assist")
async def cs_assist(did: str, req: ContentAssist) -> dict:
    doc = repo.content_docs.get(did)
    if not doc:
        raise HTTPException(404, "Doküman bulunamadı.")
    try:
        return await cs_mod.assist(doc, req.action)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except OllamaError as exc:
        raise HTTPException(503, str(exc)) from exc


# ---------------- Experiment Manager 2.0 ----------------
@app.post("/experiments2")
async def exp2_create(req: ExperimentCreate2) -> dict:
    return experiments_mod.create(req.url, req.change_type, req.hypothesis, req.change_date,
                                  name=req.name, keyword=req.keyword, change_type=req.change_type)


@app.get("/experiments2/analytics")
async def exp2_analytics() -> dict:
    return experiments_mod.analytics()


# ---------------- Site-wide Crawl Engine ----------------
@app.post("/crawl-manager/start")
async def crawl_start(req: CrawlStart) -> dict:
    dom = req.domain or settings.TARGET_SITE
    return await sitecrawl_mod.start(dom, limit=req.limit)


@app.get("/crawl-manager/jobs")
async def crawl_jobs_list() -> list[dict]:
    return repo.crawl_jobs.list()


@app.get("/crawl-manager/jobs/{jid}")
async def crawl_job(jid: str) -> dict:
    j = repo.crawl_jobs.get(jid)
    if not j:
        raise HTTPException(404, "İş bulunamadı.")
    return j


@app.post("/crawl-manager/jobs/{jid}/pause")
async def crawl_pause(jid: str) -> dict:
    return sitecrawl_mod.control(jid, "pause")


@app.post("/crawl-manager/jobs/{jid}/cancel")
async def crawl_cancel(jid: str) -> dict:
    return sitecrawl_mod.control(jid, "cancel")


@app.post("/crawl-manager/jobs/{jid}/resume")
async def crawl_resume(jid: str) -> dict:
    return await sitecrawl_mod.resume(jid)


@app.get("/crawl-manager/compare")
async def crawl_compare(run_a: str, run_b: str) -> dict:
    return sitecrawl_mod.compare(run_a, run_b)


@app.get("/crawl-manager/report")
async def crawl_report() -> dict:
    return sitecrawl_mod.sitewide_report()


# ---------------- SEO Operations Center ----------------
@app.get("/operations")
async def operations() -> dict:
    return operations_mod.overview()


# ---------------- Multi-Agent Orchestration ----------------
@app.post("/orchestration/run")
async def orchestration_run(req: WorkflowRun) -> dict:
    # Uzun calisan is: arka planda baslatilir, hemen workflow_id doner; durum sorgulanir.
    return orchestration_mod.start_workflow(req.goal)


@app.get("/orchestration/workflows")
async def orchestration_list() -> list[dict]:
    return orchestration_mod.list_workflows()


@app.get("/orchestration/workflows/{wid}")
async def orchestration_get(wid: str) -> dict:
    w = orchestration_mod.get_workflow(wid)
    if not w:
        raise HTTPException(404, "İş akışı bulunamadı.")
    return w


# ---------------- Cross-Project Automation ----------------
@app.get("/automation/rules")
async def automation_rules() -> list[dict]:
    return automation_mod.list_rules()


@app.post("/automation/rules/{rid}/toggle")
async def automation_toggle(rid: str, req: RuleToggle) -> dict:
    automation_mod.toggle(rid, req.enabled)
    return {"ok": True, "id": rid, "enabled": req.enabled}


@app.post("/automation/rules/{rid}/run")
async def automation_run(rid: str) -> dict:
    rule = next((r for r in automation_mod.list_rules() if r["id"] == rid), None)
    if not rule:
        raise HTTPException(404, "Kural bulunamadı.")
    return automation_mod.run_rule(rule)


@app.post("/automation/run-enabled")
async def automation_run_enabled() -> list[dict]:
    return automation_mod.run_enabled()


@app.get("/automation/runs")
async def automation_runs_list() -> list[dict]:
    return automation_mod.runs()


# ---------------- Unified Monitoring ----------------
@app.get("/monitoring")
async def monitoring() -> dict:
    return await monitoring_mod.overview()


# ---------------- Cross-Project Bridge ----------------
@app.post("/bridge/send")
async def bridge_send(req: BridgeSend) -> dict:
    return await bridge_mod.send(req.summary, task_type=req.task_type)


@app.get("/bridge/tasks")
async def bridge_tasks() -> list[dict]:
    return bridge_mod.list_tasks()


# ---------------- Review & Approval Center ----------------
@app.get("/review/queue")
async def review_queue() -> dict:
    return {"counts": review_mod.counts(), "items": review_mod.queue()}


@app.post("/review/act")
async def review_act(req: ReviewAction) -> dict:
    try:
        return await review_mod.act(req.type, req.ref_id, req.action)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# ---------------- Notifications ----------------
@app.get("/notifications")
async def notifications_list(unread: bool = False) -> dict:
    return {"unread": notifications_mod.unread_count(), "items": notifications_mod.list(unread_only=unread)}


@app.post("/notifications/{nid}/read")
async def notifications_read(nid: int) -> dict:
    notifications_mod.mark_read(nid)
    return {"ok": True}


@app.post("/notifications/read-all")
async def notifications_read_all() -> dict:
    return {"marked": notifications_mod.mark_all_read()}


# ---------------- SEO Strategy Learning ----------------
@app.post("/learning/analyze")
async def learning_analyze() -> dict:
    return learning_mod.analyze()


@app.get("/learning")
async def learning_list() -> list[dict]:
    return learning_mod.list_learnings()


# ---------------- Unified Ecosystem Dashboard 2.0 ----------------
@app.get("/ecosystem")
async def ecosystem() -> dict:
    mon = await monitoring_mod.overview()
    return {
        "monitoring": mon,
        "review": review_mod.counts(),
        "notifications_unread": notifications_mod.unread_count(),
        "opportunities": opp_mod.counts(),
        "activity": activity_mod.feed(limit=30),
    }


# ---------------- Cross-Project Bridge (incoming) ----------------
@app.post("/bridge/accept", dependencies=[Depends(bridge_auth_mod.require_bridge_token)])
async def bridge_accept(req: BridgeAccept) -> dict:
    return await bridge_mod.accept(req.summary, req.source_project, req.task_type)


# ---------------- SEO Opportunity Queue ----------------
@app.post("/opportunities/scan")
async def opp_scan() -> dict:
    return opp_mod.scan()


@app.get("/opportunities")
async def opp_list(status: str = "inbox") -> list[dict]:
    return opp_mod.list_opportunities(status)


@app.get("/opportunities/counts")
async def opp_counts() -> dict:
    return opp_mod.counts()


@app.post("/opportunities/{oid}/act")
async def opp_act(oid: str, req: OppAction) -> dict:
    try:
        return opp_mod.act(oid, req.action)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# ---------------- Content Performance Loop ----------------
@app.get("/content-performance")
async def content_performance() -> list[dict]:
    return cperf_mod.content_table()


@app.get("/content-performance/refresh")
async def content_refresh() -> list[dict]:
    return cperf_mod.refresh_opportunities()


@app.get("/content-performance/brief")
async def content_refresh_brief(url: str) -> dict:
    try:
        return cperf_mod.refresh_brief(url)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


# ---------------- Automation Rule Builder ----------------
@app.get("/rules")
async def rules_list() -> dict:
    return {"rules": rule_mod.list_rules(), "triggers": rule_mod.TRIGGERS, "actions": rule_mod.ACTIONS,
            "operators": list(rule_mod.OPS.keys())}


@app.post("/rules")
async def rules_create(req: RuleCreate) -> dict:
    return rule_mod.create(req.name, req.trigger, req.conditions, req.action, req.logic,
                           req.requires_approval, req.cooldown_sec, req.max_exec)


@app.post("/rules/{rid}/toggle")
async def rules_toggle(rid: str, req: RuleToggle) -> dict:
    r = rule_mod.update(rid, {"enabled": 1 if req.enabled else 0})
    if not r:
        raise HTTPException(404, "Kural bulunamadı.")
    return r


@app.delete("/rules/{rid}")
async def rules_delete(rid: str) -> dict:
    if not rule_mod.delete(rid):
        raise HTTPException(404, "Kural bulunamadı.")
    return {"ok": True}


@app.post("/rules/{rid}/run")
async def rules_run(rid: str, req: RuleRun) -> dict:
    try:
        return rule_mod.run(rid, req.ctx, simulate=req.simulate)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/rules/runs")
async def rules_runs() -> list[dict]:
    return rule_mod.runs()


# ---------------- Unified Search ----------------
@app.post("/search")
async def unified_search(req: SearchQuery) -> dict:
    return await search_mod.search_all(req.query)


@app.get("/search/history")
async def search_history() -> list[dict]:
    return search_mod.history()


# ---------------- Data Quality ----------------
@app.get("/data-quality")
async def data_quality() -> dict:
    return dq_mod.report()


# ---------------- Workflow State Machine Engine ----------------
@app.get("/workflows")
async def workflows_list(type: str | None = None, state: str | None = None, q: str | None = None) -> dict:
    return {"workflows": wf_mod.list_workflows(type, state, q), "counts": wf_mod.counts(),
            "definitions": {k: {"states": v["states"], "approvals": v["approvals"],
                                "terminal": v["terminal"]} for k, v in wf_mod.WORKFLOWS.items()}}


@app.post("/workflows")
async def workflows_create(req: WorkflowCreate) -> dict:
    try:
        return wf_mod.create(req.type, req.input, req.approval_required)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/workflows/{wid}")
async def workflows_get(wid: str) -> dict:
    wf = wf_mod.get(wid)
    if not wf:
        raise HTTPException(404, "Workflow bulunamadı.")
    wf["timeline"] = wf_mod.timeline(wid)
    return wf


def _wf_op(fn, *args):
    try:
        return fn(*args)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/workflows/{wid}/advance")
async def workflows_advance(wid: str) -> dict:
    return _wf_op(wf_mod.advance, wid)


@app.post("/workflows/{wid}/transition")
async def workflows_transition(wid: str, req: WorkflowTransition) -> dict:
    return _wf_op(wf_mod.transition, wid, req.to_state, req.note, req.actor)


@app.post("/workflows/{wid}/approve")
async def workflows_approve(wid: str, req: WorkflowAction) -> dict:
    return _wf_op(wf_mod.approve, wid, req.actor)


@app.post("/workflows/{wid}/reject")
async def workflows_reject(wid: str, req: WorkflowAction) -> dict:
    return _wf_op(wf_mod.reject, wid, req.actor)


@app.post("/workflows/{wid}/pause")
async def workflows_pause(wid: str) -> dict:
    return _wf_op(wf_mod.pause, wid)


@app.post("/workflows/{wid}/resume")
async def workflows_resume(wid: str) -> dict:
    return _wf_op(wf_mod.resume, wid)


@app.post("/workflows/{wid}/cancel")
async def workflows_cancel(wid: str, req: WorkflowAction) -> dict:
    return _wf_op(wf_mod.cancel, wid, req.actor)


@app.post("/workflows/{wid}/retry")
async def workflows_retry(wid: str) -> dict:
    wf = wf_mod.get(wid)
    if not wf:
        raise HTTPException(404, "Workflow bulunamadı.")
    # hata isaretini temizle ve duraklatmayi kaldir (manuel ilerlemeye hazir)
    wf_mod.resume(wid)
    conn = db.connect()
    try:
        conn.execute("UPDATE workflows SET failure=NULL, retry_count=retry_count+1 WHERE id=?", (wid,))
        conn.commit()
    finally:
        conn.close()
    audit_mod.log("execution", "workflow_retry", "workflow", wid, "user", "")
    return wf_mod.get(wid)


# ---------------- Backup & Recovery ----------------
@app.get("/backups")
async def backups_list() -> dict:
    return {"backups": backup_mod.list_backups()}


@app.post("/backups")
async def backups_create(req: BackupCreate) -> dict:
    return backup_mod.create(req.note)


@app.get("/backups/{bid}/verify")
async def backups_verify(bid: str) -> dict:
    return backup_mod.verify(bid)


@app.post("/backups/{bid}/restore")
async def backups_restore(bid: str, req: BackupRestore) -> dict:
    res = backup_mod.restore(bid, req.label)
    if not res.get("ok"):
        raise HTTPException(400, res.get("error", "Geri yükleme başarısız."))
    return res


# ---------------- Audit Trail ----------------
@app.get("/audit")
async def audit_list(category: str | None = None, ref_type: str | None = None,
                     ref_id: str | None = None, limit: int = 200) -> dict:
    return {"entries": audit_mod.recent(category, ref_type, ref_id, limit),
            "summary": audit_mod.summary(), "categories": list(audit_mod.CATEGORIES)}


# ---------------- Phase 8: Growth Experiment Lab ----------------
@app.get("/experiment-lab")
async def explab_list(status: str | None = None) -> dict:
    return {"experiments": explab_mod.list_experiments(status), "summary": explab_mod.summary(),
            "change_types": explab_mod.CHANGE_TYPES, "statuses": explab_mod.STATUSES}


@app.post("/experiment-lab")
async def explab_create(req: ExperimentPlan) -> dict:
    try:
        return explab_mod.plan(req.name, req.url, req.hypothesis, req.change_type,
                               req.change_description, req.keyword, req.opportunity_id, req.task_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/experiment-lab/{eid}")
async def explab_get(eid: str) -> dict:
    e = explab_mod.get(eid)
    if not e:
        raise HTTPException(404, "Deney bulunamadı.")
    return e


def _explab_op(fn, *args):
    try:
        return fn(*args)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/experiment-lab/{eid}/approve")
async def explab_approve(eid: str) -> dict:
    return _explab_op(explab_mod.approve, eid)


@app.post("/experiment-lab/{eid}/implement")
async def explab_implement(eid: str, req: ExperimentImplement) -> dict:
    return _explab_op(explab_mod.implement, eid, req.implemented_date)


@app.post("/experiment-lab/{eid}/measure")
async def explab_measure(eid: str) -> dict:
    return _explab_op(explab_mod.measure, eid)


@app.post("/experiment-lab/{eid}/lessons")
async def explab_lessons(eid: str, req: ExperimentLessons) -> dict:
    return _explab_op(explab_mod.record_lessons, eid, req.lessons, req.decision)


@app.post("/experiment-lab/{eid}/revert")
async def explab_revert(eid: str) -> dict:
    return _explab_op(explab_mod.revert, eid)


@app.post("/experiment-lab/{eid}/cancel")
async def explab_cancel(eid: str) -> dict:
    return _explab_op(explab_mod.cancel, eid)


# ---------------- SEO Outcome Attribution ----------------
@app.get("/attribution/url")
async def attribution_url(url: str, change_date: str | None = None) -> dict:
    return attribution_mod.for_url(url, change_date)


@app.get("/attribution/chain/{opportunity_id}")
async def attribution_chain(opportunity_id: str) -> dict:
    return attribution_mod.chain(opportunity_id)


# ---------------- Opportunity Outcomes & Calibration ----------------
@app.get("/opportunity-outcomes")
async def oo_list() -> dict:
    oo_mod.sync()
    return {"outcomes": oo_mod.list_outcomes(), "calibration": oo_mod.calibration()}


@app.post("/opportunity-outcomes/sync")
async def oo_sync() -> dict:
    return oo_mod.sync()


# ---------------- AI Decision Quality ----------------
@app.get("/ai-quality")
async def aiq_summary() -> dict:
    return {"summary": aiq_mod.summary(), "recommendations": aiq_mod.list_recommendations()}


@app.post("/ai-quality/record")
async def aiq_record(req: AiRecord) -> dict:
    return aiq_mod.record(req.agent, req.task_type, req.recommendation, req.model,
                          req.input_summary, req.ref_type, req.ref_id)


@app.post("/ai-quality/{rid}/feedback")
async def aiq_feedback(rid: str, req: AiFeedback) -> dict:
    try:
        return aiq_mod.feedback(rid, req.feedback, req.user_action, req.outcome, req.executed)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# ---------------- Local Model Evaluation ----------------
@app.get("/model-eval")
async def modeleval_history() -> dict:
    return modeleval_mod.history()


@app.post("/model-eval/run")
async def modeleval_run(suite: str | None = None) -> dict:
    return await modeleval_mod.run_suite(suite)


# ---------------- Content Performance Intelligence ----------------
@app.get("/content-intelligence")
async def content_intelligence() -> dict:
    return cperf_mod.intelligence()


# ---------------- Controlled Growth Cycle ----------------
@app.get("/growth-cycle")
async def growth_cycle_history() -> dict:
    return cycle_mod.history()


@app.post("/growth-cycle/run")
async def growth_cycle_run() -> dict:
    return cycle_mod.run("manual")


# ---------------- 30-Day Validation + Dashboard ----------------
@app.get("/growth-validation")
async def growth_validation_dashboard() -> dict:
    return {"dashboard": gv_mod.dashboard(), "active_run": gv_mod.active()}


@app.post("/growth-validation/start")
async def growth_validation_start(req: GrowthStart) -> dict:
    return gv_mod.start(req.days, req.note)


@app.post("/growth-validation/{gid}/extend")
async def growth_validation_extend(gid: str, days: int = 30) -> dict:
    return _explab_op(gv_mod.extend, gid, days)


@app.get("/growth-validation/weekly")
async def growth_validation_weekly(gid: str | None = None) -> dict:
    return gv_mod.weekly_report(gid)


# ---------------- Evidence-First Learning ----------------
@app.get("/learning-v2")
async def learning_v2() -> dict:
    return {"summary": learning_mod.summary(), "records": learning_mod.list_records()}


@app.post("/learning-v2/generate")
async def learning_v2_generate() -> dict:
    return learning_mod.generate()


@app.post("/learning-v2/{rid}/review")
async def learning_v2_review(rid: str, req: LearningReview) -> dict:
    return learning_mod.review(rid, req.actionable)


# ---------------- Phase 12: Project Oracle (Intelligence Layer) ----------------
@app.get("/oracle/overview")
async def oracle_overview() -> dict:
    return oracle_mod.overview()


@app.post("/oracle/intelligence/run")
async def oracle_run() -> dict:
    return oracle_mod.run_intelligence()


@app.get("/oracle/changes")
async def oracle_changes() -> dict:
    return oracle_mod.detect_changes()


@app.get("/oracle/brief")
async def oracle_brief() -> dict:
    return oracle_mod.daily_brief(store=False)


@app.get("/oracle/brief/history")
async def oracle_brief_history() -> dict:
    return {"briefs": oracle_mod.brief_history()}


@app.get("/oracle/memory")
async def oracle_memory(type: str | None = None) -> dict:
    return {"nodes": oracle_mod.list_memory(type), "summary": oracle_mod.memory_summary()}


@app.post("/oracle/memory/sync")
async def oracle_memory_sync() -> dict:
    return oracle_mod.sync_memory()


@app.get("/oracle/memory/{node_id}/relationships")
async def oracle_memory_rel(node_id: str) -> dict:
    return oracle_mod.relationships(node_id)


# ---- Phase 29 Stage 1: Intelligence Core (birleşik Decision Object, additive) ----
@app.post("/oracle/decisions")
async def icore_create(payload: dict = Body(...)) -> dict:
    try:
        return icore_mod.create_decision(**payload)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/oracle/decisions")
async def icore_list(site_id: str | None = None, task_id: str | None = None,
                     analysis_type: str | None = None, status: str | None = None,
                     limit: int = 50) -> dict:
    return {"decisions": icore_mod.list_decisions(site_id, task_id, analysis_type, status, limit)}


@app.get("/oracle/decisions/{decision_id}")
async def icore_get(decision_id: str) -> dict:
    d = icore_mod.get_decision(decision_id)
    if not d:
        raise HTTPException(status_code=404, detail="decision bulunamadı")
    return d


@app.patch("/oracle/decisions/{decision_id}")
async def icore_update(decision_id: str, payload: dict = Body(...)) -> dict:
    try:
        d = icore_mod.update_decision(decision_id, **payload)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not d:
        raise HTTPException(status_code=404, detail="decision bulunamadı")
    return d


@app.post("/oracle/decisions/{decision_id}/evidence")
async def icore_add_evidence(decision_id: str, payload: dict = Body(...)) -> dict:
    try:
        return icore_mod.add_evidence(decision_id, **payload)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/oracle/decisions/{decision_id}/link")
async def icore_link(decision_id: str, payload: dict = Body(...)) -> dict:
    try:
        return icore_mod.link_source(decision_id, payload["source_table"], payload["source_ref"],
                                     payload.get("relation", "derived_from"))
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/oracle/decisions/from-behavioral/{bid}")
async def icore_from_behavioral(bid: str) -> dict:
    d = icore_mod.from_behavioral(bid)
    if not d:
        raise HTTPException(status_code=404, detail="behavioral_decisions kaydı bulunamadı")
    return d


@app.post("/oracle/decisions/from-recommendation/{rid}")
async def icore_from_recommendation(rid: str) -> dict:
    d = icore_mod.from_recommendation(rid)
    if not d:
        raise HTTPException(status_code=404, detail="ai_recommendations kaydı bulunamadı")
    return d


# ---- Phase 29 Stage 2: Knowledge Graph (SEO) — mevcut memory_nodes/edges üzerinde, read-only ----
@app.get("/oracle/graph/overview")
async def kg_overview() -> dict:
    return kg_mod.overview()


@app.get("/oracle/graph/entity")
async def kg_entity(node_id: str, limit: int = 50) -> dict:
    return kg_mod.entity_relationships(node_id, limit)


@app.get("/oracle/graph/page")
async def kg_page(url: str, limit: int = 50) -> dict:
    return kg_mod.page_knowledge(url, limit)


@app.get("/oracle/graph/keyword")
async def kg_keyword(keyword: str, limit: int = 50) -> dict:
    return kg_mod.keyword_knowledge(keyword, limit)


@app.post("/oracle/graph/ingest")
async def kg_ingest(payload: dict = Body(default={})) -> dict:
    """GERÇEK veriden SEO grafiği kurar (idempotent, audit'li; yalnız türev graph yazar, kaynak
    kullanıcı verisine dokunmaz). WordPress/dış sistem değişikliği YOK."""
    return kg_mod.ingest_seo_graph(max_queries=int(payload.get("max_queries", 200)),
                                   max_pages=int(payload.get("max_pages", 200)))


# ---- Phase 29 Stage 2: Opportunity Intelligence 2.0 (çok-faktörlü, açıklanabilir, read-only) ----
@app.get("/oracle/opportunities/analysis")
async def opp_analysis(limit: int = 50) -> dict:
    return oppintel_mod.analyze(limit)


# ---------------- ORACLE ONE — Brand Brain (additive) ----------------
@app.get("/oracle/brand/summary")
async def brand_summary() -> dict:
    return brand_mod.summary()


@app.get("/oracle/brand/knowledge")
async def brand_knowledge_list(category: str | None = None) -> dict:
    return {"knowledge": brand_mod.list_knowledge(category)}


@app.post("/oracle/brand/knowledge")
async def brand_knowledge_upsert(payload: dict = Body(...)) -> dict:
    """Marka bilgisi ekle/güncelle. API'den gelen owner=user; sistem kendiliğinden VERIFIED üretemez."""
    required = ("category", "attr", "value", "confidence_tier")
    if not all(payload.get(k) for k in required):
        raise HTTPException(422, "category, attr, value, confidence_tier zorunlu")
    try:
        return brand_mod.upsert_knowledge(
            category=payload["category"], attr=payload["attr"], value=str(payload["value"]),
            confidence_tier=payload["confidence_tier"], source_type=payload.get("source_type", "user_input"),
            source_reference=payload.get("source_reference"), owner=payload.get("owner", "user"),
            entity_ref=payload.get("entity_ref"), impact=payload.get("impact"),
            limitations=payload.get("limitations"), actor="user", reason=payload.get("reason", "api"))
    except brand_mod.TierViolation as exc:
        raise HTTPException(422, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/oracle/brand/gaps")
async def brand_gaps() -> dict:
    return brand_mod.knowledge_gaps()


@app.get("/oracle/brand/conflicts")
async def brand_conflicts(status: str = "open") -> dict:
    return {"conflicts": brand_mod.list_conflicts(status)}


@app.post("/oracle/brand/conflicts/{cid}/resolve")
async def brand_conflict_resolve(cid: str, payload: dict = Body(...)) -> dict:
    keep = payload.get("keep")
    if keep not in ("a", "b"):
        raise HTTPException(422, "keep 'a' veya 'b' olmalı")
    try:
        return brand_mod.resolve_conflict(cid, keep=keep, actor="user")
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/oracle/brand/discover")
async def brand_discover() -> dict:
    """Mevcut site/içerikten marka bilgisi ÖNERİR (VERIFIED yapmaz) + eksikler için soru üretir."""
    res = brand_mod.discover()
    audit_mod.log("learning", "brand_discover", "brand_knowledge", None, "user",
                  f"proposed={res['proposed_knowledge']} questions={res['questions_created']}")
    return res


@app.get("/oracle/brand/questions")
async def brand_questions(status: str = "open", limit: int = 20) -> dict:
    return {"questions": brand_mod.list_questions(status, max(1, min(limit, 100)))}


@app.post("/oracle/brand/questions/{qid}/answer")
async def brand_answer(qid: str, payload: dict = Body(...)) -> dict:
    ans = (payload.get("answer") or "").strip()
    if not ans:
        raise HTTPException(422, "answer zorunlu")
    try:
        return brand_mod.answer_question(qid, ans, actor="user")
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/oracle/brand/goals")
async def brand_goals(include_superseded: bool = False) -> dict:
    return {"goals": brand_mod.list_goals(include_superseded)}


@app.post("/oracle/brand/goals")
async def brand_goal_create(payload: dict = Body(...)) -> dict:
    gt, st = payload.get("goal_type"), (payload.get("statement") or "").strip()
    if not gt or not st:
        raise HTTPException(422, "goal_type ve statement zorunlu")
    try:
        return brand_mod.create_goal(gt, st, rationale=payload.get("rationale"), actor="user")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


# ===================== ORACLE ONE — Strategic Brain & Collaborative Intelligence =====================
# Additive. Gerçek kararlar MEVCUT oracle_decisions üstünde; execution BLOCKED korunur; canlı mutasyon yok.

@app.post("/oracle/strategy/analyze")
async def strategy_analyze(payload: dict = Body(...)) -> dict:
    """Stratejik analiz başlat: context→framing→hipotezler→alternatif karşılaştırma→öneri (brief kaydeder)."""
    q = (payload.get("strategic_question") or "").strip()
    if not q:
        raise HTTPException(422, "strategic_question zorunlu")
    try:
        return sbrain_mod.analyze(q, focus=payload.get("focus"), weights=payload.get("weights"))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/oracle/strategy/briefs")
async def strategy_briefs(status: str | None = None, limit: int = 50) -> dict:
    return {"briefs": sbrain_mod.list_briefs(status, max(1, min(limit, 200)))}


@app.get("/oracle/strategy/briefs/{brief_id}")
async def strategy_brief_get(brief_id: str) -> dict:
    b = sbrain_mod.get_brief(brief_id)
    if not b:
        raise HTTPException(404, "brief bulunamadı")
    return b


@app.post("/oracle/strategy/briefs/{brief_id}/decide")
async def strategy_decide(brief_id: str, payload: dict = Body(...)) -> dict:
    """Kullanıcı kararını MEVCUT oracle_decisions'a yazar (Oracle tek başına karar vermez)."""
    label = (payload.get("chosen_label") or "").strip()
    if not label:
        raise HTTPException(422, "chosen_label zorunlu")
    try:
        return sbrain_mod.decide(brief_id, chosen_label=label,
                                 rationale=payload.get("rationale", ""), actor="user",
                                 site_id=payload.get("site_id"))
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/oracle/debate/{brief_id}")
async def debate_run(brief_id: str, payload: dict = Body(default={})) -> dict:
    """Altı rollü tartışma (deterministik varsayılan; use_model=true yerel modeli dener)."""
    try:
        return await debate_mod.run_debate(brief_id, use_model=bool(payload.get("use_model", False)),
                                           max_rounds=int(payload.get("max_rounds", 1)))
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/oracle/debate/session/{session_id}")
async def debate_get(session_id: str) -> dict:
    s = debate_mod.get_session(session_id)
    if not s:
        raise HTTPException(404, "oturum bulunamadı")
    return s


@app.post("/oracle/conversation")
async def conversation_start(payload: dict = Body(...)) -> dict:
    try:
        return conv_mod.start_conversation(mode=payload.get("mode", "GENERAL"),
                                           title=payload.get("title"), brief_id=payload.get("brief_id"))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/oracle/conversation")
async def conversation_list(limit: int = 50) -> dict:
    return {"conversations": conv_mod.list_conversations(max(1, min(limit, 200)))}


@app.get("/oracle/conversation/{cid}")
async def conversation_get(cid: str) -> dict:
    try:
        return conv_mod.get_conversation(cid)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/oracle/conversation/{cid}/message")
async def conversation_message(cid: str, payload: dict = Body(...)) -> dict:
    content = (payload.get("content") or "").strip()
    if not content:
        raise HTTPException(422, "content zorunlu")
    try:
        return conv_mod.post_message(cid, content, brief_id=payload.get("brief_id"))
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/oracle/conversation/{cid}/challenge")
async def conversation_challenge(cid: str, payload: dict = Body(...)) -> dict:
    """Kullanıcı itirazı: Oracle yeniden değerlendirir, görüşünü korur veya GEREKÇELİ değiştirir."""
    arg = (payload.get("argument") or "").strip()
    if not arg:
        raise HTTPException(422, "argument zorunlu")
    try:
        return conv_mod.challenge(cid, arg, provides_evidence=payload.get("provides_evidence"),
                                  brief_id=payload.get("brief_id"))
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/oracle/conversation/{cid}/decision")
async def conversation_decision(cid: str, payload: dict = Body(...)) -> dict:
    for k in ("topic", "final_decision"):
        if not (payload.get(k) or "").strip():
            raise HTTPException(422, f"{k} zorunlu")
    try:
        return conv_mod.record_decision_memory(
            cid, topic=payload["topic"], initial_opinion=payload.get("initial_opinion", ""),
            final_decision=payload["final_decision"], decided_by=payload.get("decided_by", "user"),
            rationale=payload.get("rationale", ""), brief_id=payload.get("brief_id"),
            site_id=payload.get("site_id"))
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/oracle/proactive/scan")
async def proactive_scan() -> dict:
    """Tetikleri değerlendir, önem skorla, eşiği geçenleri (dedup) gündem olarak üret."""
    return proactive_mod.scan()


@app.get("/oracle/proactive/insights")
async def proactive_insights(status: str = "open", limit: int = 50) -> dict:
    return {"insights": proactive_mod.list_insights(status, max(1, min(limit, 200)))}


@app.post("/oracle/proactive/insights/{iid}/dismiss")
async def proactive_dismiss(iid: str) -> dict:
    try:
        return proactive_mod.dismiss(iid)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/oracle/proactive/insights/{iid}/defer")
async def proactive_defer(iid: str, payload: dict = Body(...)) -> dict:
    until = (payload.get("until") or "").strip()
    if not until:
        raise HTTPException(422, "until (ISO tarih) zorunlu")
    try:
        return proactive_mod.defer(iid, until)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/oracle/proactive/insights/{iid}/discuss")
async def proactive_discuss(iid: str) -> dict:
    try:
        return proactive_mod.open_conversation(iid)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/oracle/models/status")
async def models_status() -> dict:
    """Yerel model durumu + yükseltme önerisi (otomatik indirme YOK)."""
    info = router_mod.available_models()
    info["upgrade"] = router_mod.recommend_upgrade(info.get("models"))
    return info


# ===================== ORACLE ONE — Proactive Scheduler & Event-Driven Intelligence =====================
# Additive. Yalnız read-only/güvenli dahili görevler; canlı WP/SC/SEO mutasyonu YOK; execution BLOCKED korunur.

@app.get("/oracle/scheduler/jobs")
async def scheduler_jobs() -> dict:
    return {"jobs": scheduler_mod.list_jobs()}


@app.get("/oracle/scheduler/health")
async def scheduler_health() -> dict:
    return scheduler_mod.health()


@app.get("/oracle/scheduler/loop-status")
async def scheduler_loop_status() -> dict:
    """Arka plan loop durumu (pilot doğrulaması): etkin mi, hangi PID, worker_id, allowlist."""
    state = getattr(app.state, "scheduler_loop", {"enabled": False, "reason": "not_initialized"})
    return state


@app.get("/oracle/scheduler/safety-gates")
async def scheduler_safety_gates() -> dict:
    return scheduler_mod.safety_gates()


@app.post("/oracle/scheduler/tick")
async def scheduler_tick() -> dict:
    """Vadesi gelen işleri bir kez çalıştırır (tek worker). Arka plan döngüsü kapalıyken manuel tetik."""
    import asyncio
    return await asyncio.to_thread(scheduler_mod.tick)


@app.post("/oracle/scheduler/jobs/{job_type}/run")
async def scheduler_run(job_type: str) -> dict:
    import asyncio
    res = await asyncio.to_thread(lambda: scheduler_mod.run_job(job_type, force=True))
    if res.get("status") == "not_found":
        raise HTTPException(404, "job bulunamadı")
    return res


@app.post("/oracle/scheduler/jobs/{job_type}/enable")
async def scheduler_enable(job_type: str, payload: dict = Body(...)) -> dict:
    return scheduler_mod.set_enabled(job_type, bool(payload.get("enabled", True)))


@app.post("/oracle/scheduler/jobs/{job_type}/reset-circuit")
async def scheduler_reset_circuit(job_type: str) -> dict:
    return scheduler_mod.reset_circuit(job_type)


@app.get("/oracle/scheduler/runs")
async def scheduler_runs(job_type: str | None = None, limit: int = 50) -> dict:
    return {"runs": scheduler_mod.run_history(job_type, max(1, min(limit, 200)))}


@app.get("/oracle/events")
async def oracle_events(state: str | None = None, limit: int = 100) -> dict:
    return {"events": event_mod.list_events(state, max(1, min(limit, 500)))}


@app.get("/oracle/notifications/settings")
async def notif_settings_get() -> dict:
    return notifpolicy_mod.get_settings()


@app.post("/oracle/notifications/settings")
async def notif_settings_set(payload: dict = Body(...)) -> dict:
    mp = payload.get("min_priority")
    if mp is not None and str(mp).upper() not in ("CRITICAL", "HIGH", "NORMAL", "LOW"):
        raise HTTPException(422, "min_priority: CRITICAL|HIGH|NORMAL|LOW")
    return notifpolicy_mod.update_settings(
        min_priority=str(mp).upper() if mp else None,
        quiet_hours_start=payload.get("quiet_hours_start"), quiet_hours_end=payload.get("quiet_hours_end"),
        daily_cap=payload.get("daily_cap"),
        night_notifications=(1 if payload.get("night_notifications") else 0) if "night_notifications" in payload else None)


@app.post("/oracle/notifications/deliver")
async def notif_deliver() -> dict:
    """Bildirilmemiş açık gündemleri politikaya göre iletir (öncelik/sessiz saat/günlük sınır)."""
    return notifpolicy_mod.deliver_pending()


@app.get("/oracle/notifications/digest")
async def notif_digest() -> dict:
    return notifpolicy_mod.daily_digest()


# ===================== ORACLE ONE — Mission 36: GEO Measurement + KPI =====================
# GEO: local-first; local_simulation ≠ dış AI-search görünürlüğü. KPI: veri yoksa BASELINE_UNAVAILABLE.

@app.post("/oracle/geo/seed")
async def geo_seed() -> dict:
    return geo_mod.seed_questions()


@app.get("/oracle/geo/questions")
async def geo_questions(limit: int = 50) -> dict:
    return {"questions": geo_mod.list_questions(max(1, min(limit, 100)))}


@app.post("/oracle/geo/simulate")
async def geo_simulate(payload: dict = Body(default={})) -> dict:
    """Yerel modelle GEO simülasyonu (DIŞ görünürlük DEĞİL). Ollama kapalıysa dürüst hata."""
    return await geo_mod.run_local_simulation(limit=int(payload.get("limit", 25)),
                                              question_id=payload.get("question_id"))


@app.get("/oracle/geo/summary")
async def geo_summary() -> dict:
    return geo_mod.summary()


@app.get("/oracle/geo/metrics")
async def geo_metrics() -> dict:
    """GEO ölçüm modeli — metrikler ölçüm sınıfına göre AYRI; local-sim dış görünürlük DEĞİL."""
    return geo_mod.metrics()


@app.get("/oracle/kpi/baseline")
async def kpi_baseline() -> dict:
    return kpi_mod.baseline()


# ---- WS2/WS3 — Growth Intelligence V2 (SHADOW; V1 production default korunur) ----
@app.get("/oracle/opportunities/compare")
async def opp_compare(limit: int = 50) -> dict:
    """V1 skoru + V2 dört boyutu + sıralama değişimi (shadow). V1 değişmedi."""
    return oppv2_mod.compare(limit=max(1, min(limit, 200)))


@app.get("/oracle/graph/related")
async def graph_related(url: str, limit: int = 10) -> dict:
    """Paylaşılan topic'lerle bağlı sayfalar (deterministik graph sinyali)."""
    if not url:
        raise HTTPException(422, "url zorunlu")
    return gsignals_mod.GraphReadModel().related_pages(url, limit=max(1, min(limit, 50)))


@app.get("/oracle/graph/topic-authority")
async def graph_topic_authority(topic: str) -> dict:
    """Topic coverage (coverage ≠ authority)."""
    if not topic:
        raise HTTPException(422, "topic zorunlu")
    return gsignals_mod.GraphReadModel().topic_authority(topic)


@app.get("/oracle/graph/internal-links")
async def graph_internal_links(url: str, limit: int = 10) -> dict:
    """İç link fırsatları (aynı topic ama linksiz sayfalar)."""
    if not url:
        raise HTTPException(422, "url zorunlu")
    return gsignals_mod.GraphReadModel().internal_link_potential(url, limit=max(1, min(limit, 50)))


@app.get("/oracle/graph/keyword-map")
async def graph_keyword_map(query: str) -> dict:
    """Keyword→sayfa haritası + Stage 3 cannibalization (naive değil)."""
    if not query:
        raise HTTPException(422, "query zorunlu")
    return gsignals_mod.GraphReadModel().keyword_page_map(query)


# ---- Oracle Integrated Pipeline (Opportunity → Recommendation → Decision) ----
@app.post("/oracle/pipeline/run")
async def oracle_pipeline_run(payload: dict = Body(default={})) -> dict:
    """SC→Opportunity→(skor)→Recommendation→Decision zincirini çalıştırır (idempotent).
    GERÇEK SEO aksiyonu ÇALIŞTIRMAZ — yalnız öneri+karar üretir (onay ayrı)."""
    limit = int(payload.get("limit", 50) or 50)
    min_priority = payload.get("min_priority")
    auto_link = payload.get("auto_link_decision", True)
    res = pipeline_mod.run_pipeline(limit=limit, min_priority=min_priority, auto_link_decision=bool(auto_link))
    audit_mod.log("system", "pipeline_run", "ai_recommendation", None, "user",
                  f"created={res['recommendations_created_or_reused']}")
    return res


@app.get("/oracle/pipeline/chain/{opportunity_id}")
async def oracle_pipeline_chain(opportunity_id: str) -> dict:
    """Fırsatın uçtan uca zinciri (Opportunity→Recommendation→Decision→feedback→Experience)."""
    return pipeline_mod.chain(opportunity_id)


@app.post("/oracle/recommendations/{rid}/prepare-action")
async def oracle_prepare_action(rid: str) -> dict:
    """WS B — Recommendation'dan preview_only aksiyon HAZIRLAR + plan + preview (gerçek önizleme döner).
    İki kapı AYRI: aksiyon ONAYLANMAZ/YÜRÜTÜLMEZ; SEO aksiyonları preview_only → gerçek WordPress/SC
    mutasyonu YOKTUR (execution BLOCKED). Idempotent."""
    try:
        return await pipeline_mod.prepare_action_preview(rid)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/oracle/recommendations/{rid}/actions")
async def oracle_recommendation_actions(rid: str) -> dict:
    """Bir recommendation'dan hazırlanmış aksiyonların geçmişi (Action History). Salt okuma."""
    return {"recommendation_id": rid, "actions": pipeline_mod.actions_for_recommendation(rid)}


@app.get("/oracle/plan/30-day")
async def oracle_plan_30day(limit: int = 50) -> dict:
    """30 günlük stratejik SEO planı (mevcut Opportunity+Recommendation üstünde read-model)."""
    return planner_mod.thirty_day_plan(limit=limit)


@app.get("/oracle/plan/v2")
async def oracle_plan_v2(limit: int = 50) -> dict:
    """WS2/WS3 — V2 dört-boyutlu + graph bağlamıyla görev planı (shadow; INSUFFICIENT→araştırma)."""
    return planner_mod.plan_v2(limit=max(1, min(limit, 200)))


@app.get("/oracle/metrics/pipeline")
async def oracle_metrics_pipeline() -> dict:
    """Pipeline bağlanırlığı ve kanıt kapsamı (gerçek tablo sayımları)."""
    return imetrics_mod.pipeline_connectivity()


@app.get("/oracle/metrics/quality")
async def oracle_metrics_quality() -> dict:
    """Kanıt/güven kalite anlık görüntüsü + NOT_MEASURED alanlar (dürüst)."""
    return imetrics_mod.quality_snapshot()


# ---- Phase 29 Stage 4: Recommendation Lifecycle (ai_recommendations üzerinde, additive) ----
@app.get("/oracle/recommendations")
async def rec_list(status: str | None = None, limit: int = 100) -> dict:
    return {"recommendations": reclc_mod.list_recommendations(status, limit)}


@app.post("/oracle/recommendations")
async def rec_create(payload: dict = Body(...)) -> dict:
    try:
        return reclc_mod.create_recommendation(**payload)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/oracle/recommendations/{rid}")
async def rec_get(rid: str) -> dict:
    d = reclc_mod.get(rid)
    if not d:
        raise HTTPException(status_code=404, detail="recommendation bulunamadı")
    return d


@app.get("/oracle/recommendations/{rid}/history")
async def rec_history(rid: str) -> dict:
    return {"history": reclc_mod.history(rid)}


@app.post("/oracle/recommendations/{rid}/transition")
async def rec_transition(rid: str, payload: dict = Body(...)) -> dict:
    try:
        return reclc_mod.transition(rid, payload["new_status"], actor_type=payload.get("actor_type", "user"),
                                    actor_id=payload.get("actor_id"), reason=payload.get("reason", ""),
                                    correlation_id=payload.get("correlation_id"),
                                    metadata=payload.get("metadata"), expected_status=payload.get("expected_status"))
    except reclc_mod.ConcurrencyConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except (reclc_mod.InvalidTransition, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/oracle/recommendations/{rid}/feedback")
async def rec_feedback_add(rid: str, payload: dict = Body(...)) -> dict:
    try:
        return reclc_mod.add_feedback(rid, payload["feedback_type"], reason=payload.get("reason"),
                                      comment=payload.get("comment"), actor_type=payload.get("actor_type", "user"),
                                      actor_id=payload.get("actor_id"), related_evidence=payload.get("related_evidence"),
                                      metadata=payload.get("metadata"))
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/oracle/recommendations/{rid}/feedback")
async def rec_feedback_list(rid: str) -> dict:
    return {"feedback": reclc_mod.feedback_list(rid)}


@app.get("/oracle/recommendations/{rid}/latest-feedback")
async def rec_feedback_latest(rid: str) -> dict:
    return {"latest": reclc_mod.latest_feedback(rid)}


@app.post("/oracle/recommendations/{rid}/approve")
async def rec_approve(rid: str, payload: dict = Body(default={})) -> dict:
    """RECOMMENDATION onayı — gerçek SEO aksiyonu ÇALIŞTIRMAZ (action execution ayrı akış)."""
    try:
        return reclc_mod.approve(rid, actor_id=payload.get("actor_id"), reason=payload.get("reason", "onay"))
    except (reclc_mod.InvalidTransition, reclc_mod.ConcurrencyConflict, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/oracle/recommendations/{rid}/reject")
async def rec_reject(rid: str, payload: dict = Body(default={})) -> dict:
    try:
        return reclc_mod.reject(rid, actor_id=payload.get("actor_id"), reason=payload.get("reason", "red"))
    except (reclc_mod.InvalidTransition, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/oracle/recommendations/{rid}/defer")
async def rec_defer(rid: str, payload: dict = Body(default={})) -> dict:
    try:
        return reclc_mod.defer(rid, actor_id=payload.get("actor_id"), reason=payload.get("reason", "ertele"))
    except (reclc_mod.InvalidTransition, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/oracle/recommendations/{rid}/request-revision")
async def rec_revision(rid: str, payload: dict = Body(default={})) -> dict:
    try:
        return reclc_mod.request_revision(rid, actor_id=payload.get("actor_id"), reason=payload.get("reason", "revizyon"))
    except (reclc_mod.InvalidTransition, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/oracle/recommendations/{rid}/link-decision")
async def rec_link_decision(rid: str) -> dict:
    try:
        return reclc_mod.link_decision(rid)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ---- Phase 29 Stage 5: Experience & Outcome Learning (oracle_episodes/lessons üzerinde) ----
@app.get("/oracle/experience/records")
async def exp_list(experience_type: str | None = None, include_seeded: bool = True, limit: int = 100) -> dict:
    return {"episodes": expout_mod.list_episodes(experience_type, include_seeded, limit)}


@app.post("/oracle/experience/records")
async def exp_create(payload: dict = Body(...)) -> dict:
    try:
        eid = expout_mod.record_episode(**payload)
        return expout_mod.get_episode(eid)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/oracle/experience/records/{eid}")
async def exp_get(eid: str) -> dict:
    d = expout_mod.get_episode(eid)
    if not d:
        raise HTTPException(status_code=404, detail="episode bulunamadı")
    return d


@app.post("/oracle/experience/retrieve")
async def exp_retrieve(payload: dict = Body(...)) -> dict:
    return {"experiences": expout_mod.retrieve_experiences(payload.get("context", {}), payload.get("k", 5))}


@app.get("/oracle/lessons")
async def lesson_list(status: str | None = None) -> dict:
    return {"lessons": expout_mod.list_lessons(status)}


@app.post("/oracle/lessons/extract")
async def lesson_extract() -> dict:
    return expout_mod.extract_lessons()


@app.post("/oracle/outcomes/measure")
async def outcome_measure(payload: dict = Body(...)) -> dict:
    try:
        return expout_mod.measure_outcome(**payload)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/oracle/outcomes/{oid}")
async def outcome_get(oid: str) -> dict:
    d = expout_mod.get_outcome(oid)
    if not d:
        raise HTTPException(status_code=404, detail="outcome bulunamadı")
    return d


@app.get("/oracle/learning/status")
async def learning_status() -> dict:
    return expout_mod.learning_status()


@app.post("/oracle/learning/adapt")
async def learning_adapt(payload: dict = Body(...)) -> dict:
    try:
        return expout_mod.propose_adaptation(**payload)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/oracle/learning/adaptations")
async def learning_adaptations() -> dict:
    return {"adaptations": expout_mod.list_adaptations()}


# ---- Phase 29 Stage 6: Experimentation Intelligence (/oracle/experiments; read-only + design) ----
@app.get("/oracle/experiments")
async def exp6_list(status: str | None = None, limit: int = 100) -> dict:
    return {"experiments": expintel_mod.list_experiments(status, limit)}


@app.post("/oracle/experiments")
async def exp6_create(payload: dict = Body(...)) -> dict:
    try:
        return expintel_mod.create_experiment(**payload)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/oracle/experiments/{eid}")
async def exp6_get(eid: str) -> dict:
    d = expintel_mod.get(eid)
    if not d:
        raise HTTPException(status_code=404, detail="experiment bulunamadı")
    return d


@app.get("/oracle/experiments/{eid}/history")
async def exp6_history(eid: str) -> dict:
    return {"history": expintel_mod.history(eid)}


@app.post("/oracle/experiments/{eid}/transition")
async def exp6_transition(eid: str, payload: dict = Body(...)) -> dict:
    try:
        return expintel_mod.transition(eid, payload["new_status"], actor_type=payload.get("actor_type", "user"),
                                       actor_id=payload.get("actor_id"), reason=payload.get("reason", ""),
                                       correlation_id=payload.get("correlation_id"))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/oracle/experiments/{eid}/groups")
async def exp6_assign(eid: str, payload: dict = Body(...)) -> dict:
    try:
        return expintel_mod.assign_group(eid, payload["group_role"], payload["unit_type"], payload["unit_ref"],
                                         payload.get("baseline_metrics"))
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/oracle/experiments/{eid}/balance")
async def exp6_balance(eid: str) -> dict:
    return expintel_mod.group_balance(eid)


@app.post("/oracle/experiments/{eid}/measure")
async def exp6_measure(eid: str, payload: dict = Body(...)) -> dict:
    try:
        return expintel_mod.measure(eid, phase=payload["phase"], window_start=payload["window_start"],
                                    window_end=payload["window_end"], group_role=payload.get("group_role"),
                                    is_seeded=payload.get("is_seeded", False))
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/oracle/experiments/{eid}/evaluate")
async def exp6_evaluate(eid: str, payload: dict = Body(default={})) -> dict:
    try:
        return expintel_mod.evaluate(eid, is_seeded=payload.get("is_seeded", False))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/oracle/experiments/{eid}/complete-learn")
async def exp6_complete_learn(eid: str, payload: dict = Body(default={})) -> dict:
    try:
        return expintel_mod.complete_and_learn(eid, is_seeded=payload.get("is_seeded", False))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ---- Phase 12.1: Future Radar / Simulator / Missions / Priorities / Learning ----
@app.get("/oracle/radar")
async def oracle_radar_get() -> dict:
    return {"summary": radar_mod.summary(), "predictions": radar_mod.list_predictions()}


@app.post("/oracle/radar/refresh")
async def oracle_radar_refresh() -> dict:
    return {"generated": radar_mod.generate(), "validated": radar_mod.validate_due()}


@app.post("/oracle/predictions/validate")
async def oracle_predictions_validate() -> dict:
    return radar_mod.validate_due()


@app.get("/oracle/simulator")
async def oracle_simulator_get() -> dict:
    return sim_mod.simulate(None)


@app.post("/oracle/simulator")
async def oracle_simulator_run(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:
        body = {}
    return sim_mod.simulate(body if isinstance(body, dict) else {})


@app.get("/oracle/missions")
async def oracle_missions_list(status: str | None = None) -> dict:
    return {"missions": missions_mod.list_missions(status), "summary": missions_mod.summary()}


@app.post("/oracle/missions/propose")
async def oracle_missions_propose(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:
        body = {}
    return missions_mod.propose_seo_mission(body.get("goal", "Organik görünürlüğü iyileştir") if isinstance(body, dict) else "Organik görünürlüğü iyileştir")


@app.get("/oracle/missions/{mid}")
async def oracle_mission_get(mid: str) -> dict:
    m = missions_mod.get(mid)
    if not m:
        raise HTTPException(404, "Mission bulunamadı.")
    return m


@app.post("/oracle/missions/{mid}/transition")
async def oracle_mission_transition(mid: str, request: Request) -> dict:
    body = await request.json()
    try:
        return missions_mod.transition(mid, str(body.get("to", "")))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/oracle/missions/{mid}/tasks/{task_id}/complete")
async def oracle_mission_task_complete(mid: str, task_id: str) -> dict:
    try:
        return missions_mod.complete_task(mid, task_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/oracle/priorities")
async def oracle_priorities() -> dict:
    return oracle_mod.prioritize()


@app.get("/oracle/learning/calibration")
async def oracle_calibration() -> dict:
    return oracle_mod.calibration()


# ---- Phase 13: Cognitive Engine ----
@app.post("/oracle/cognitive/analyze")
async def cognitive_analyze(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:
        body = {}
    problem = str(body.get("problem", "")).strip() if isinstance(body, dict) else ""
    if len(problem) < 3:
        raise HTTPException(400, "Problem tanımı gerekli.")
    if len(problem) > 2000:
        problem = problem[:2000]
    return await cognitive_mod.analyze(problem, body.get("context") if isinstance(body, dict) else None,
                                       body.get("tier") if isinstance(body, dict) else None)


@app.get("/oracle/cognitive/decisions")
async def cognitive_decisions() -> dict:
    return {"sessions": cognitive_mod.history()}


@app.get("/oracle/cognitive/decisions/{sid}")
async def cognitive_decision_get(sid: str) -> dict:
    s = cognitive_mod.get_session(sid)
    if not s:
        raise HTTPException(404, "Oturum bulunamadı.")
    return s


@app.get("/oracle/cognitive/metrics")
async def cognitive_metrics() -> dict:
    return cognitive_mod.metrics()


# ---------------- Phase 14: Self-Model (Capability Registry + Maturity) ----------------
@app.get("/oracle/self-model")
async def oracle_self_model() -> dict:
    return self_model_mod.self_model()


@app.get("/oracle/capabilities")
async def oracle_capabilities() -> dict:
    return {"capabilities": self_model_mod.capabilities()}


@app.get("/oracle/capabilities/{cid}")
async def oracle_capability(cid: str) -> dict:
    c = self_model_mod.capability(cid)
    if not c:
        raise HTTPException(404, "Yetenek bulunamadı.")
    return c


@app.post("/oracle/self-model/evaluate")
async def oracle_self_model_evaluate() -> dict:
    return self_model_mod.evaluate()


@app.get("/oracle/self-model/weaknesses")
async def oracle_self_model_weaknesses() -> dict:
    return self_model_mod.weaknesses()


@app.get("/oracle/self-model/history")
async def oracle_self_model_history() -> dict:
    return {"evaluations": self_model_mod.history()}


# ---------------- Phase 17: Autonomy Manager (policy + kill-switch) ----------------
@app.get("/oracle/autonomy/overview")
async def autonomy_overview() -> dict:
    return autonomy_mod.overview()


@app.get("/oracle/autonomy/status")
async def autonomy_status() -> dict:
    return autonomy_mod.status()


@app.get("/oracle/autonomy/settings")
async def autonomy_settings_get() -> dict:
    return autonomy_mod.get_state()


@app.put("/oracle/autonomy/settings")
async def autonomy_settings_put(request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "Geçersiz gövde.")
    try:
        return autonomy_mod.update_settings(body, actor="user")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/oracle/autonomy/permissions")
async def autonomy_permissions() -> dict:
    return {"permissions": autonomy_mod.permissions(), "levels": autonomy_mod.LEVELS}


@app.put("/oracle/autonomy/permissions/{capability_id}")
async def autonomy_permission_put(capability_id: str, request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "Geçersiz gövde.")
    try:
        return autonomy_mod.set_permission(capability_id, body, actor="user")
    except ValueError as e:
        raise HTTPException(404 if "bulunamadı" in str(e) else 400, str(e))


@app.post("/oracle/autonomy/evaluate")
async def autonomy_evaluate(request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict) or not body.get("capability_id"):
        raise HTTPException(400, "capability_id gerekli.")
    return autonomy_mod.evaluate(
        body["capability_id"], action=body.get("action", "execute"), risk=body.get("risk"),
        environment=body.get("environment", "local"), has_approval=bool(body.get("has_approval")),
        in_sandbox=bool(body.get("in_sandbox")), initiator=body.get("initiator", "autonomous"), actor="user")


@app.get("/oracle/autonomy/audit")
async def autonomy_audit_get(limit: int = 100) -> dict:
    return {"audit": autonomy_mod.audit_log(limit)}


@app.post("/oracle/autonomy/pause")
async def autonomy_pause() -> dict:
    return autonomy_mod.pause(actor="user")


@app.post("/oracle/autonomy/resume")
async def autonomy_resume() -> dict:
    return autonomy_mod.resume(actor="user")


@app.post("/oracle/autonomy/emergency-stop")
async def autonomy_emergency_stop() -> dict:
    return autonomy_mod.emergency_stop(actor="user")


# ---------------- Phase 15: Experience Engine ----------------
@app.get("/oracle/experience/overview")
async def experience_overview() -> dict:
    return experience_mod.overview()


@app.get("/oracle/experience/episodes")
async def experience_episodes(limit: int = 100) -> dict:
    return {"episodes": experience_mod.episodes(limit)}


@app.get("/oracle/experience/episodes/{eid}")
async def experience_episode_get(eid: str) -> dict:
    e = experience_mod.get_episode(eid)
    if not e:
        raise HTTPException(404, "Episode bulunamadı.")
    return e


@app.post("/oracle/experience/sync")
async def experience_sync() -> dict:
    return experience_mod.sync_episodes()


@app.post("/oracle/experience/extract")
async def experience_extract() -> dict:
    experience_mod.sync_episodes()
    return experience_mod.extract()


@app.get("/oracle/experience/lessons")
async def experience_lessons(status: str | None = None) -> dict:
    return {"lessons": experience_mod.lessons(status)}


@app.get("/oracle/experience/lessons/{lid}")
async def experience_lesson_get(lid: str) -> dict:
    les = experience_mod.get_lesson(lid)
    if not les:
        raise HTTPException(404, "Ders bulunamadı.")
    return les


@app.post("/oracle/experience/lessons/{lid}/validate")
async def experience_lesson_validate(lid: str) -> dict:
    try:
        return experience_mod.validate_lesson(lid, actor="user")
    except ValueError as e:
        raise HTTPException(404 if "bulunamadı" in str(e) else 400, str(e))


@app.get("/oracle/experience/analytics")
async def experience_analytics() -> dict:
    return experience_mod.analytics()


# ---------------- Phase 16: Behavioral Learning ----------------
@app.get("/oracle/behavioral/overview")
async def behavioral_overview() -> dict:
    return behavioral_mod.overview()


@app.get("/oracle/behavioral/strategies")
async def behavioral_strategies() -> dict:
    return {"strategies": behavioral_mod.strategies()}


@app.get("/oracle/behavioral/strategies/{sid}")
async def behavioral_strategy_get(sid: str) -> dict:
    s = behavioral_mod.get_strategy(sid)
    if not s:
        raise HTTPException(404, "Strateji bulunamadı.")
    return s


@app.post("/oracle/behavioral/classify")
async def behavioral_classify(request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict) or not (body.get("problem") or "").strip():
        raise HTTPException(400, "problem gerekli.")
    return behavioral_mod.classify(body["problem"])


@app.post("/oracle/behavioral/select")
async def behavioral_select(request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict) or len((body.get("problem") or "").strip()) < 3:
        raise HTTPException(400, "Geçerli bir problem gerekli.")
    return behavioral_mod.select(body["problem"], body.get("context"), body.get("resource_budget", "medium"))


@app.get("/oracle/behavioral/decisions")
async def behavioral_decisions() -> dict:
    return {"decisions": behavioral_mod.decisions()}


@app.get("/oracle/behavioral/decisions/{did}")
async def behavioral_decision_get(did: str) -> dict:
    d = behavioral_mod.get_decision(did)
    if not d:
        raise HTTPException(404, "Karar bulunamadı.")
    return d


@app.post("/oracle/behavioral/outcomes/sync")
async def behavioral_outcomes_sync() -> dict:
    return behavioral_mod.sync_outcomes()


@app.get("/oracle/behavioral/performance")
async def behavioral_performance(category: str | None = None) -> dict:
    return behavioral_mod.performance(category)


@app.get("/oracle/behavioral/performance/{sid}")
async def behavioral_performance_strategy(sid: str) -> dict:
    if not behavioral_mod.get_strategy(sid):
        raise HTTPException(404, "Strateji bulunamadı.")
    return {"strategy": sid, "overall": behavioral_mod._performance(sid)}


@app.post("/oracle/behavioral/adapt")
async def behavioral_adapt() -> dict:
    return behavioral_mod.adapt()


@app.get("/oracle/behavioral/adaptations")
async def behavioral_adaptations() -> dict:
    return {"adaptations": behavioral_mod.adaptations()}


@app.get("/oracle/behavioral/analytics")
async def behavioral_analytics() -> dict:
    return behavioral_mod.analytics()


# ---------------- Phase 18: Weakness & Opportunity Engine ----------------
@app.get("/oracle/weakness/overview")
async def weakness_overview() -> dict:
    return weakness_mod.overview()


@app.post("/oracle/weakness/scan")
async def weakness_scan() -> dict:
    return weakness_mod.detect()


@app.get("/oracle/weakness/list")
async def weakness_list(category: str | None = None, status: str | None = None) -> dict:
    return {"weaknesses": weakness_mod.weaknesses(category, status)}


@app.get("/oracle/weakness/{wid}")
async def weakness_get(wid: str) -> dict:
    w = weakness_mod.get_weakness(wid)
    if not w:
        raise HTTPException(404, "Zayıflık bulunamadı.")
    return w


@app.post("/oracle/weakness/{wid}/status")
async def weakness_status(wid: str, request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict) or not body.get("status"):
        raise HTTPException(400, "status gerekli.")
    try:
        return weakness_mod.set_weakness_status(wid, body["status"], actor="user")
    except ValueError as e:
        raise HTTPException(404 if "bulunamadı" in str(e) else 400, str(e))


@app.get("/oracle/opportunity/overview")
async def opportunity_overview() -> dict:
    return weakness_mod.overview()


@app.get("/oracle/opportunity/list")
async def opportunity_list(status: str | None = None) -> dict:
    return {"opportunities": weakness_mod.opportunities(status)}


@app.get("/oracle/opportunity/{oid}")
async def opportunity_get(oid: str) -> dict:
    o = weakness_mod.get_opportunity(oid)
    if not o:
        raise HTTPException(404, "Fırsat bulunamadı.")
    return o


@app.post("/oracle/opportunity/{oid}/status")
async def opportunity_status(oid: str, request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict) or not body.get("status"):
        raise HTTPException(400, "status gerekli.")
    try:
        return weakness_mod.set_opportunity_status(oid, body["status"], actor="user")
    except ValueError as e:
        raise HTTPException(404 if "bulunamadı" in str(e) else 400, str(e))


@app.post("/oracle/opportunity/{oid}/investigate")
async def opportunity_investigate(oid: str) -> dict:
    try:
        return weakness_mod.create_investigation(oid, actor="user")
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.get("/oracle/weakness/scans/history")
async def weakness_scans_history() -> dict:
    return {"scans": weakness_mod.scans()}


# ================= PHASE 19 — IMPROVEMENT LAB =================
def _lab_err(e: Exception):
    msg = str(e)
    if isinstance(e, PermissionError):
        return HTTPException(403, msg)
    if isinstance(e, ValueError):
        return HTTPException(404 if "bulunamadı" in msg else 400, msg)
    return HTTPException(500, msg)


@app.get("/oracle/lab/overview")
async def lab_overview() -> dict:
    return lab_mod.overview()


@app.get("/oracle/lab/accepted-opportunities")
async def lab_accepted_opportunities() -> dict:
    return {"opportunities": lab_mod.accepted_opportunities()}


@app.get("/oracle/lab/sessions")
async def lab_sessions(status: str | None = None) -> dict:
    return {"sessions": lab_mod.list_sessions(status)}


@app.post("/oracle/lab/sessions")
async def lab_create_session(request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict) or not body.get("opportunity_id"):
        raise HTTPException(400, "opportunity_id gerekli.")
    try:
        return lab_mod.create_session(body["opportunity_id"], actor="user")
    except (ValueError, PermissionError) as e:
        raise _lab_err(e)


@app.get("/oracle/lab/sessions/{sid}")
async def lab_get_session(sid: str) -> dict:
    s = lab_mod.get_session(sid)
    if not s:
        raise HTTPException(404, "Oturum bulunamadı.")
    return s


@app.get("/oracle/lab/sessions/{sid}/events")
async def lab_events(sid: str) -> dict:
    if not lab_mod.get_session(sid):
        raise HTTPException(404, "Oturum bulunamadı.")
    return {"events": lab_mod.events(sid)}


@app.post("/oracle/lab/sessions/{sid}/analyze")
async def lab_analyze(sid: str) -> dict:
    try:
        return lab_mod.analyze(sid, actor="user")
    except (ValueError, PermissionError) as e:
        raise _lab_err(e)


@app.post("/oracle/lab/sessions/{sid}/plan")
async def lab_plan(sid: str) -> dict:
    try:
        return lab_mod.plan(sid, actor="user")
    except (ValueError, PermissionError) as e:
        raise _lab_err(e)


@app.post("/oracle/lab/sessions/{sid}/generate")
async def lab_generate(sid: str) -> dict:
    try:
        return await lab_mod.generate_code(sid, actor="user")
    except (ValueError, PermissionError) as e:
        raise _lab_err(e)


@app.post("/oracle/lab/sessions/{sid}/static-review")
async def lab_static_review(sid: str) -> dict:
    try:
        return lab_mod.static_review(sid, actor="user")
    except (ValueError, PermissionError) as e:
        raise _lab_err(e)


@app.get("/oracle/lab/sessions/{sid}/files/{fid}/diff")
async def lab_file_diff(sid: str, fid: str) -> dict:
    try:
        return lab_mod.file_diff(sid, fid)
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.post("/oracle/lab/sessions/{sid}/accept")
async def lab_accept(sid: str) -> dict:
    try:
        return lab_mod.accept_for_validation(sid, actor="user")
    except ValueError as e:
        raise _lab_err(e)


@app.post("/oracle/lab/sessions/{sid}/reject")
async def lab_reject(sid: str) -> dict:
    try:
        return lab_mod.reject(sid, actor="user")
    except ValueError as e:
        raise _lab_err(e)


@app.post("/oracle/lab/sessions/{sid}/cancel")
async def lab_cancel(sid: str) -> dict:
    try:
        return lab_mod.cancel(sid, actor="user")
    except ValueError as e:
        raise _lab_err(e)


@app.post("/oracle/lab/sessions/{sid}/delete-workspace")
async def lab_delete_workspace(sid: str, request: Request) -> dict:
    body = await request.json() if request.headers.get("content-length") else {}
    confirm = bool((body or {}).get("confirm"))
    try:
        return lab_mod.delete_workspace(sid, confirm=confirm, actor="user")
    except ValueError as e:
        raise _lab_err(e)


# ================= PHASE 20 — VALIDATION & BENCHMARK =================
@app.get("/oracle/validation/overview")
async def validation_overview() -> dict:
    return validation_mod.overview()


@app.get("/oracle/validation/sandbox-assessment")
async def validation_sandbox() -> dict:
    return validation_mod.assess_sandbox()


@app.get("/oracle/validation/runs")
async def validation_runs(status: str | None = None, session_id: str | None = None) -> dict:
    return {"validations": validation_mod.list_validations(status, session_id)}


@app.post("/oracle/validation/runs")
async def validation_create(request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict) or not body.get("session_id"):
        raise HTTPException(400, "session_id gerekli.")
    try:
        return validation_mod.create_validation(body["session_id"], actor="user")
    except ValueError as e:
        raise HTTPException(404 if "bulunamadı" in str(e) else 400, str(e))


@app.get("/oracle/validation/runs/{vid}")
async def validation_get(vid: str) -> dict:
    v = validation_mod.get_validation(vid)
    if not v:
        raise HTTPException(404, "Doğrulama bulunamadı.")
    return v


@app.post("/oracle/validation/runs/{vid}/run")
async def validation_run(vid: str) -> dict:
    try:
        return validation_mod.run_validation(vid, actor="user")
    except ValueError as e:
        raise HTTPException(404 if "bulunamadı" in str(e) else 400, str(e))


@app.get("/oracle/validation/runs/{vid}/events")
async def validation_events(vid: str) -> dict:
    if not validation_mod.get_validation(vid):
        raise HTTPException(404, "Doğrulama bulunamadı.")
    return {"events": validation_mod.events(vid)}


@app.post("/oracle/validation/runs/{vid}/cancel")
async def validation_cancel(vid: str) -> dict:
    try:
        return validation_mod.cancel(vid, actor="user")
    except ValueError as e:
        raise HTTPException(404 if "bulunamadı" in str(e) else 400, str(e))


@app.post("/oracle/validation/runs/{vid}/findings/{fid}/waive")
async def validation_waive(vid: str, fid: str) -> dict:
    try:
        return validation_mod.waive_finding(vid, fid, actor="user")
    except ValueError as e:
        raise HTTPException(404, str(e))


# ================= PHASE 21 — EVOLUTION CONTROLLER =================
def _evo_err(e: Exception):
    msg = str(e)
    if isinstance(e, PermissionError):
        return HTTPException(403, msg)
    if isinstance(e, ValueError):
        return HTTPException(404 if "bulunamadı" in msg else 400, msg)
    return HTTPException(500, msg)


@app.get("/oracle/evolution/overview")
async def evolution_overview() -> dict:
    return evolution_mod.overview()


@app.get("/oracle/evolution/cycles")
async def evolution_cycles(status: str | None = None) -> dict:
    return {"cycles": evolution_mod.list_cycles(status)}


@app.post("/oracle/evolution/cycles")
async def evolution_create(request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict) or not body.get("opportunity_id"):
        raise HTTPException(400, "opportunity_id gerekli.")
    try:
        return evolution_mod.create_cycle(body["opportunity_id"], body.get("improvement_session_id"), actor="user")
    except ValueError as e:
        raise _evo_err(e)


@app.get("/oracle/evolution/cycles/{cid}")
async def evolution_get(cid: str) -> dict:
    c = evolution_mod.get_cycle_full(cid)
    if not c:
        raise HTTPException(404, "Döngü bulunamadı.")
    return c


@app.post("/oracle/evolution/cycles/{cid}/step")
async def evolution_step(cid: str) -> dict:
    try:
        return evolution_mod.step(cid, actor="user")
    except (ValueError, PermissionError) as e:
        raise _evo_err(e)


@app.get("/oracle/evolution/cycles/{cid}/next-action")
async def evolution_next_action(cid: str) -> dict:
    try:
        return evolution_mod.next_best_action(cid)
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.get("/oracle/evolution/cycles/{cid}/transitions")
async def evolution_transitions(cid: str) -> dict:
    if not evolution_mod.get_cycle(cid):
        raise HTTPException(404, "Döngü bulunamadı.")
    return {"transitions": evolution_mod.transitions(cid)}


@app.get("/oracle/evolution/cycles/{cid}/blockers")
async def evolution_blockers(cid: str) -> dict:
    if not evolution_mod.get_cycle(cid):
        raise HTTPException(404, "Döngü bulunamadı.")
    return {"blockers": evolution_mod.blockers(cid)}


@app.get("/oracle/evolution/cycles/{cid}/approvals")
async def evolution_approvals(cid: str) -> dict:
    if not evolution_mod.get_cycle(cid):
        raise HTTPException(404, "Döngü bulunamadı.")
    return {"approvals": evolution_mod.approvals(cid)}


@app.post("/oracle/evolution/cycles/{cid}/accept-opportunity")
async def evolution_accept_opp(cid: str) -> dict:
    try:
        return evolution_mod.accept_opportunity(cid, actor="user")
    except (ValueError, PermissionError) as e:
        raise _evo_err(e)


@app.post("/oracle/evolution/cycles/{cid}/approve")
async def evolution_approve(cid: str, request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict) or not body.get("decision_type") or not body.get("payload_hash"):
        raise HTTPException(400, "decision_type ve payload_hash gerekli.")
    try:
        return evolution_mod.approve(cid, body["decision_type"], body["payload_hash"],
                                     body.get("reason", ""), actor="user",
                                     risk_category=body.get("risk_category", "normal"))
    except (ValueError, PermissionError) as e:
        raise _evo_err(e)


@app.post("/oracle/evolution/cycles/{cid}/reject")
async def evolution_reject(cid: str, request: Request) -> dict:
    body = await request.json() if request.headers.get("content-length") else {}
    try:
        return evolution_mod.reject(cid, (body or {}).get("reason", ""), actor="user")
    except ValueError as e:
        raise _evo_err(e)


@app.post("/oracle/evolution/cycles/{cid}/defer")
async def evolution_defer(cid: str, request: Request) -> dict:
    body = await request.json() if request.headers.get("content-length") else {}
    try:
        return evolution_mod.defer(cid, (body or {}).get("reason", ""), actor="user")
    except ValueError as e:
        raise _evo_err(e)


@app.post("/oracle/evolution/cycles/{cid}/pause")
async def evolution_pause(cid: str) -> dict:
    if not evolution_mod.get_cycle(cid):
        raise HTTPException(404, "Döngü bulunamadı.")
    return evolution_mod.pause(cid, actor="user")


@app.post("/oracle/evolution/cycles/{cid}/resume")
async def evolution_resume(cid: str) -> dict:
    if not evolution_mod.get_cycle(cid):
        raise HTTPException(404, "Döngü bulunamadı.")
    try:
        return evolution_mod.resume(cid, actor="user")
    except PermissionError as e:
        raise HTTPException(403, str(e))


@app.post("/oracle/evolution/cycles/{cid}/cancel")
async def evolution_cancel(cid: str) -> dict:
    try:
        return evolution_mod.cancel(cid, actor="user")
    except ValueError as e:
        raise _evo_err(e)


@app.post("/oracle/evolution/cycles/{cid}/release-candidate")
async def evolution_release_candidate(cid: str) -> dict:
    try:
        return evolution_mod.create_release_candidate(cid, actor="user")
    except (ValueError, PermissionError) as e:
        raise _evo_err(e)


# ================= PHASE 22 — VERSION / RELEASE / ROLLBACK =================
def _rel_err(e: Exception):
    msg = str(e)
    if isinstance(e, PermissionError):
        return HTTPException(403, msg)
    if isinstance(e, ValueError):
        return HTTPException(404 if "bulunamadı" in msg else 400, msg)
    return HTTPException(500, msg)


@app.get("/oracle/versions/overview")
async def versions_overview() -> dict:
    return version_mod.overview()


@app.get("/oracle/versions")
async def versions_list() -> dict:
    return {"versions": version_mod.list_versions()}


@app.get("/oracle/versions/compare")
async def versions_compare(a: str, b: str) -> dict:
    try:
        return version_mod.compare_versions(a, b)
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.get("/oracle/versions/{vid}")
async def versions_get(vid: str) -> dict:
    v = version_mod.get_version(vid)
    if not v:
        raise HTTPException(404, "Sürüm bulunamadı.")
    return v


@app.get("/oracle/releases/overview")
async def releases_overview() -> dict:
    return version_mod.overview()


@app.get("/oracle/releases/candidates")
async def releases_candidates(status: str | None = None) -> dict:
    return {"candidates": version_mod.list_candidates(status)}


@app.get("/oracle/releases/candidates/{cid}")
async def releases_candidate(cid: str) -> dict:
    c = version_mod.candidate(cid)
    if not c:
        raise HTTPException(404, "Aday bulunamadı.")
    return c


@app.post("/oracle/releases/candidates")
async def releases_prepare(request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict) or not body.get("cycle_id"):
        raise HTTPException(400, "cycle_id gerekli.")
    try:
        return version_mod.create_candidate(body["cycle_id"], body.get("release_type", "patch"), actor="user")
    except (ValueError, PermissionError) as e:
        raise _rel_err(e)


@app.get("/oracle/releases/candidates/{cid}/eligibility")
async def releases_eligibility(cid: str) -> dict:
    c = version_mod.candidate(cid)
    if not c:
        raise HTTPException(404, "Aday bulunamadı.")
    return version_mod.eligibility(c["cycle_id"])


@app.get("/oracle/releases/candidates/{cid}/verify")
async def releases_verify(cid: str) -> dict:
    return {"artifact": version_mod.verify_artifact(cid),
            "manifest": version_mod.verify_manifest(version_mod.candidate(cid)["manifest_id"])
            if version_mod.candidate(cid) else {"ok": False}}


@app.post("/oracle/releases/candidates/{cid}/approve")
async def releases_approve(cid: str, request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict) or not body.get("payload_hash") or not body.get("manifest_hash"):
        raise HTTPException(400, "payload_hash ve manifest_hash gerekli.")
    try:
        return version_mod.approve_release(cid, body["payload_hash"], body["manifest_hash"],
                                           body.get("reason", ""), actor="user")
    except (ValueError, PermissionError) as e:
        raise _rel_err(e)


@app.post("/oracle/releases/candidates/{cid}/reject")
async def releases_reject(cid: str, request: Request) -> dict:
    body = await request.json() if request.headers.get("content-length") else {}
    try:
        return version_mod.reject_release(cid, (body or {}).get("reason", ""), actor="user")
    except ValueError as e:
        raise _rel_err(e)


@app.post("/oracle/releases/candidates/{cid}/execute")
async def releases_execute(cid: str) -> dict:
    try:
        return version_mod.execute_release(cid, actor="user")
    except (ValueError, PermissionError) as e:
        raise _rel_err(e)


@app.get("/oracle/releases/candidates/{cid}/changelog")
async def releases_changelog(cid: str) -> dict:
    return version_mod.changelog(cid)


@app.get("/oracle/releases/history")
async def releases_history() -> dict:
    return {"runs": version_mod.release_history()}


@app.get("/oracle/releases/health")
async def releases_health() -> dict:
    return version_mod.health_check()


@app.get("/oracle/releases/backups")
async def releases_backups() -> dict:
    return {"backups": version_mod.backups_list()}


@app.get("/oracle/releases/backups/{bid}/verify")
async def releases_backup_verify(bid: str) -> dict:
    return version_mod.verify_backup(bid)


@app.post("/oracle/releases/backups")
async def releases_backup_create(request: Request) -> dict:
    body = await request.json() if request.headers.get("content-length") else {}
    return version_mod.create_backup((body or {}).get("note", "manual"))


@app.get("/oracle/rollback/overview")
async def rollback_overview() -> dict:
    return rollback_mod.overview()


@app.get("/oracle/rollback/plan")
async def rollback_plan(backup_id: str, label: str = "seo") -> dict:
    return rollback_mod.plan(backup_id, label)


@app.post("/oracle/rollback/verify-isolated")
async def rollback_verify_isolated(request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict) or not body.get("backup_id"):
        raise HTTPException(400, "backup_id gerekli.")
    return rollback_mod.verify_restore_isolated(body["backup_id"], body.get("label", "seo"))


@app.post("/oracle/rollback/execute")
async def rollback_execute(request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict) or not body.get("backup_id"):
        raise HTTPException(400, "backup_id gerekli.")
    try:
        return rollback_mod.execute(body["backup_id"], body.get("label", "seo"),
                                    bool(body.get("confirm")), actor="user")
    except (ValueError, PermissionError) as e:
        raise _rel_err(e)


@app.get("/oracle/rollback/history")
async def rollback_history() -> dict:
    return {"runs": rollback_mod.history()}


@app.get("/oracle/rollback/{rid}")
async def rollback_get(rid: str) -> dict:
    r = rollback_mod.get_rollback(rid)
    if not r:
        raise HTTPException(404, "Rollback bulunamadı.")
    return r


# ---------------- Phase 11: Unified AI Action Engine ----------------
@app.get("/actions")
async def actions_list(status: str | None = None, source: str | None = None, priority: str | None = None) -> dict:
    return {"actions": action_mod.list_actions(status, source, priority), "summary": action_mod.summary()}


@app.get("/actions/summary")
async def actions_summary() -> dict:
    return action_mod.summary()


@app.get("/actions/registry")
async def actions_registry() -> dict:
    return action_mod.registry()


@app.post("/actions/discover")
async def actions_discover() -> dict:
    return action_mod.discover()


@app.get("/actions/{aid}")
async def actions_get(aid: str) -> dict:
    a = action_mod.get(aid)
    if not a:
        raise HTTPException(404, "Aksiyon bulunamadı.")
    a["timeline"] = action_mod.timeline(aid)
    return a


@app.get("/actions/{aid}/timeline")
async def actions_timeline(aid: str) -> dict:
    return {"timeline": action_mod.timeline(aid)}


def _act_op(fn, *args):
    try:
        return fn(*args)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/actions/{aid}/plan")
async def actions_plan(aid: str) -> dict:
    try:
        return await action_mod.plan(aid)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/actions/{aid}/preview")
async def actions_preview(aid: str) -> dict:
    return _act_op(action_mod.preview, aid)


@app.post("/actions/{aid}/approve")
async def actions_approve(aid: str) -> dict:
    return _act_op(action_mod.approve, aid)


@app.post("/actions/{aid}/reject")
async def actions_reject(aid: str) -> dict:
    return _act_op(action_mod.reject, aid)


@app.post("/actions/{aid}/defer")
async def actions_defer(aid: str) -> dict:
    return _act_op(action_mod.defer, aid)


@app.post("/actions/{aid}/cancel")
async def actions_cancel(aid: str) -> dict:
    return _act_op(action_mod.cancel, aid)


@app.post("/actions/{aid}/execute")
async def actions_execute(aid: str) -> dict:
    try:
        return await action_mod.execute(aid)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/actions/{aid}/verify")
async def actions_verify(aid: str) -> dict:
    try:
        return await action_mod.verify(aid)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# ---------------- Phase 10: Diagnostics / Health / Incidents ----------------
@app.get("/diagnostics")
async def diagnostics() -> dict:
    result = await diag_mod.run()
    inc = incidents_mod.sync_from_diagnosis(result["checks"])  # gözleme dayalı olay kaydı
    result["incident_sync"] = inc
    return result


@app.get("/health/full")
async def health_full() -> dict:
    diag = await diag_mod.run()
    incidents_mod.sync_from_diagnosis(diag["checks"])
    return {"diagnosis": diag["diagnosis"], "checks": diag["checks"],
            "incidents": incidents_mod.summary(), "generated_at": diag["generated_at"]}


@app.get("/incidents")
async def incidents_list(status: str | None = None) -> dict:
    return {"incidents": incidents_mod.list_incidents(status), "summary": incidents_mod.summary()}


# ---------------- Dalga 2: Bildirim (Mac'ten ntfy/Telegram) ----------------
@app.get("/notify/status")
async def notify_status() -> dict:
    """Hangi bildirim kanallari yapilandirildi (SECRET DONMEZ)."""
    return notify_mod.channels()


@app.post("/notify/test")
async def notify_test() -> dict:
    """Test bildirimi gonderir (yalniz yapilandirilmis kanala)."""
    return notify_mod.send_test()


@app.post("/notify/digest")
async def notify_digest() -> dict:
    """Gunluk ozeti olusturup gonderir (gercek veriden)."""
    return notify_mod.send_digest()


# ---------------- Dalga 2: GSC API otomatik cekme ----------------
@app.get("/gsc/status")
async def gsc_status() -> dict:
    """GSC API kurulum durumu (SECRET DONMEZ)."""
    from . import gsc_api
    return gsc_api.status()


@app.post("/gsc/sync")
async def gsc_sync(request: Request, days: int = 7) -> dict:
    """GSC'den son ~gun veriyi ceker (GSC_API, idempotent). Yalniz Mac (loopback) tetikleyebilir."""
    ip = request.client.host if request.client else None
    if not netsec_mod.is_loopback(ip):
        raise HTTPException(403, "GSC sync yalniz Mac uzerinden tetiklenebilir.")
    from . import google_oauth, gsc_api
    try:
        return gsc_api.sync(days=max(1, min(days, 90)))
    except FileNotFoundError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (gsc_api.GSCError, google_oauth.OAuthError) as exc:
        raise HTTPException(502, str(exc)) from exc


@app.get("/geo/ai-crawler-audit")
def geo_ai_crawler_audit(site: str | None = None) -> dict:
    """AI-crawler/GEO hazirlik denetimi: robots.txt + llms.txt'den AI bot erisimi (gercek, ucretsiz sinyal)."""
    return aicrawl_mod.audit(site)


@app.get("/geo/ai-referral")
def geo_ai_referral(filename: str | None = None) -> dict:
    """AI-referral + AI-bot crawl log analizi (gercek erisim-logu; log yoksa guvenli no-op)."""
    return aireferral_mod.analyze(filename)


@app.get("/geo/ga4-status")
def geo_ga4_status() -> dict:
    """GA4 referral baglayici kurulum durumu (SECRET DONMEZ)."""
    from . import ga4_api
    return ga4_api.status()


@app.get("/geo/ga4-referral")
def geo_ga4_referral(days: int = 28) -> dict:
    """GA4'ten AI-referral trafigi (ChatGPT/Perplexity/Gemini…). Kurulum eksikse guvenli no-op."""
    from . import ga4_api
    return ga4_api.fetch_ai_referrals(days=max(1, min(days, 365)))


@app.get("/geo/content-score")
def geo_content_score(url: str) -> dict:
    """GEO-SFE icerik skoru: bir URL'nin AI-alinti hazirligi (makro/mezo/mikro yapi). Gercek, yerel, ucretsiz."""
    if not url:
        raise HTTPException(422, "url zorunlu")
    return geoscore_mod.score_url(url)


@app.get("/geo/content-audit")
def geo_content_audit(request: Request, limit: int = 15, write: bool = False, threshold: int = 70) -> dict:
    """Sitenin kendi sayfalarini toplu GEO-SFE skorlar. write=true firsat yazar → yalniz Mac (loopback)."""
    if write:
        ip = request.client.host if request.client else None
        if not netsec_mod.is_loopback(ip):
            raise HTTPException(403, "Firsat yazimi yalniz Mac uzerinden tetiklenebilir.")
    return geoscore_mod.audit_site(limit=max(1, min(limit, 60)), write=write, threshold=max(0, min(threshold, 100)))


@app.get("/geo/visibility")
def geo_visibility(filename: str | None = None) -> dict:
    """Birlesik GEO gorunurluk tablosu — UC dürüst katman:
    (1) crawl-access (robots.txt: AI botu erisebilir mi), (2) gercek log (crawl+referral: gercekte eristi/trafik),
    (3) local simulation (yerel LLM; DIS motor goruntulenme DEGIL — acikca etiketli)."""
    access = aicrawl_mod.audit()
    logs = aireferral_mod.analyze(filename)
    try:
        from .modules import geo_benchmark as _geo
        sim = _geo.summary()
    except Exception:
        sim = {"note": "yerel simulasyon verisi yok"}
    # Durust birlesik durum
    layers = {
        "1_crawl_access": {"source": "robots.txt (gercek, ucretsiz)",
                           "ai_readiness_score": access.get("ai_readiness_score"),
                           "critical_bots_allowed": access.get("critical_bots_allowed"),
                           "llms_txt": access.get("llms_txt")},
        "2_real_activity": {"source": "erisim logu (gercek, ucretsiz)",
                            "status": logs.get("status"),
                            "ai_bot_crawl_total": logs.get("ai_bot_crawl_total"),
                            "ai_referral_total": logs.get("ai_referral_total"),
                            "ai_referrals": logs.get("ai_referrals")},
        "3_local_simulation": {"source": "yerel LLM (SIMULASYON — dis gorunurluk DEGIL)",
                               "status": sim.get("geo_visibility_status") if isinstance(sim, dict) else None,
                               "summary": sim},
    }
    return {"site": access.get("site"), "layers": layers,
            "honest_note": "Gercek DIS-motor (ChatGPT/Perplexity/Gemini) goruntulenme olcumu bu katmanlarda YOK; "
                           "o paid API ister. Burada olculen: erisilebilirlik + gercek crawl/referral + yerel simulasyon."}


# ---------------- Phase 9: Mobile Command Dashboard ----------------
@app.get("/mobile/command")
async def mobile_command() -> dict:
    return await mobile_mod.command()


# ---------------- Phase 9: Secure Mobile Connectivity ----------------
@app.get("/net/status")
async def net_status() -> dict:
    return netsec_mod.status()


@app.post("/net/pairing-code")
async def net_pairing_code(request: Request) -> dict:
    # Yalnız Mac'in kendisi (loopback) eşleştirme kodu üretebilir.
    ip = request.client.host if request.client else None
    if not netsec_mod.is_loopback(ip):
        raise HTTPException(403, "Eşleştirme kodu yalnız Mac üzerinden üretilebilir.")
    return netsec_mod.create_pairing_code()


@app.post("/net/pair")
async def net_pair(request: Request) -> dict:
    body = await request.json()
    ip = request.client.host if request.client else "?"
    try:
        return netsec_mod.pair(str(body.get("code", "")), str(body.get("device_name", "iPhone")), ip)
    except PermissionError as exc:
        raise HTTPException(401, str(exc)) from exc


@app.get("/net/devices")
async def net_devices() -> dict:
    return {"devices": netsec_mod.list_devices()}


@app.post("/net/devices/{device_id}/revoke")
async def net_revoke(device_id: str) -> dict:
    if not netsec_mod.revoke_device(device_id):
        raise HTTPException(404, "Cihaz bulunamadı.")
    return {"ok": True, "revoked": device_id}


@app.get("/ui", response_class=HTMLResponse)
async def ui() -> str:
    return (Path(__file__).resolve().parent / "ui.html").read_text(encoding="utf-8")
