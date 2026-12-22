"""Local AI Control Center - FastAPI uygulamasi.

Katmanlar:
  routers/  -> JSON API (system, chat, conversations, agent, tools, models, tasks, memory, history)
  engine/   -> Agent/Model/Prompt/Memory/Task yoneticileri
  tools/    -> merkezi arac kayit
  web/      -> /ui yonetim arayuzu

Servis yalnizca 127.0.0.1 uzerinde calisir (config.py).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .db import init_db
from . import net_security as netsec
from . import bridge_auth as bridge_auth_guard
from .routers import (
    agents,
    chat,
    conversations,
    history,
    memory,
    bridge,
    models,
    rag,
    system,
    tasks,
    tools,
)
from .web import router as ui_router

app = FastAPI(title="Local AI Control Center", version="0.3.0")

# CORS yalnizca yerel kaynaklar icin (mobil/web komuta merkezi loopback'ten erisir).
app.add_middleware(
    CORSMiddleware,
    allow_origins=netsec.CORS_ORIGINS,
    allow_methods=netsec.CORS_METHODS,
    allow_headers=netsec.CORS_HEADERS,
    allow_credentials=False,
)

_PUBLIC_LAN_PATHS = {"/net/status", "/net/pair", "/health", "/"}


_BRIDGE_PATHS = {"/bridge/task", "/rag/search"}


async def _local_guard(request: Request, call_next):
    """Mac'ten gelen istek de kimlik gosterir (yerel anahtar, kopru anahtari ya da cihaz token'i)."""
    path = request.url.path
    if path == "/local/login" and request.method == "POST":
        form = parse_qs((await request.body())[:4096].decode("utf-8", "replace"))
        cookie = netsec.login_ok(form.get("token", [""])[0])
        if not cookie:
            netsec.net_audit("local_login_failed", path)
            return HTMLResponse(netsec.login_page(failed=True), status_code=401)
        response = RedirectResponse("/ui", status_code=303)
        response.set_cookie(netsec.LOCAL_COOKIE, cookie, httponly=True, samesite="strict", path="/",
                            secure=request.url.scheme == "https")
        return response
    if path in _PUBLIC_LAN_PATHS or path.startswith("/static"):
        return await call_next(request)
    if netsec.local_authorized(request.headers, request.cookies, request.method):
        return await call_next(request)
    if path in _BRIDGE_PATHS and bridge_auth_guard.is_valid(request.headers.get("X-Bridge-Token")):
        return await call_next(request)
    device = netsec.verify_token(request.headers.get("X-Device-Token"))
    if device:
        if netsec.mac_only(request.method, path, device.get("id", "")):
            return JSONResponse({"detail": "Bu işlem yalnız Mac üzerinden yapılabilir."}, status_code=403)
        return await call_next(request)
    if request.method == "GET" and (path == "/ui" or path.startswith("/ui/")):
        return HTMLResponse(netsec.login_page(), status_code=401)
    netsec.net_audit("local_auth_failed", path)
    return JSONResponse({"detail": "Yerel anahtar gerekli (X-Local-Token)."}, status_code=401)


@app.middleware("http")
async def _lan_guard(request: Request, call_next):
    ip = request.client.host if request.client else None
    problem = netsec.browser_guard(request.method, request.headers.get("host"), request.headers.get("origin"),
                                  request.headers.get("referer"), request.headers.get("sec-fetch-site"))
    if problem:
        netsec.net_audit("blocked_" + problem, f"{ip} {request.url.path}")
        return JSONResponse({"detail": "İstek kaynağı reddedildi."}, status_code=403)
    if netsec.is_loopback(ip):
        return await _local_guard(request, call_next)
    if not netsec.lan_mode_active():
        netsec.net_audit("blocked_lan_disabled", str(ip))
        return JSONResponse({"detail": "LAN erişimi kapalı (yalnız 127.0.0.1)."}, status_code=403)
    if not netsec.is_private(ip):
        netsec.net_audit("blocked_public_ip", str(ip))
        return JSONResponse({"detail": "Yalnız özel ağdan erişilebilir."}, status_code=403)
    path = request.url.path
    if path in _PUBLIC_LAN_PATHS or path.startswith("/static"):
        return await call_next(request)
    device = netsec.verify_token(request.headers.get("X-Device-Token"))
    if device:
        if netsec.mac_only(request.method, path, device.get("id", "")):
            netsec.net_audit("forbidden_for_device", f"{ip} {path}")
            return JSONResponse({"detail": "Bu işlem yalnız Mac üzerinden yapılabilir."}, status_code=403)
        return await call_next(request)
    netsec.net_audit("auth_failed", f"{ip} {path}")
    return JSONResponse({"detail": "Cihaz doğrulanmadı; önce eşleştirin."}, status_code=401)


@app.middleware("http")
async def _http_hardening(request: Request, call_next):
    status = netsec.body_problem(request.method, request.headers)
    if status:
        response = JSONResponse({"detail": "İstek gövdesi reddedildi."}, status_code=status)
    else:
        response = await call_next(request)
    for key, value in netsec.SECURITY_HEADERS.items():
        response.headers.setdefault(key, value)
    return response


@app.exception_handler(sqlite3.Error)
async def _db_error_handler(request: Request, exc: sqlite3.Error) -> JSONResponse:
    # ayrinti (sorgu, yol) istemciye ya da loga yazilmaz; yalniz hata turu
    netsec.net_audit("db_error", f"{type(exc).__name__} {request.url.path}")
    return JSONResponse({"detail": "Veritabanı hatası."}, status_code=500)


@app.get("/net/status")
async def net_status() -> dict:
    return netsec.status()


@app.post("/net/pairing-code")
async def net_pairing_code(request: Request) -> dict:
    ip = request.client.host if request.client else None
    if not netsec.is_loopback(ip):
        raise HTTPException(403, "Eşleştirme kodu yalnız Mac üzerinden üretilebilir.")
    return netsec.create_pairing_code()


@app.post("/net/pair")
async def net_pair(request: Request) -> dict:
    body = await request.json()
    ip = request.client.host if request.client else "?"
    try:
        return netsec.pair(str(body.get("code", "")), str(body.get("device_name", "iPhone")), ip)
    except PermissionError as exc:
        raise HTTPException(401, str(exc)) from exc


@app.get("/net/devices")
async def net_devices() -> dict:
    return {"devices": netsec.list_devices()}


@app.post("/net/devices/{device_id}/revoke")
async def net_revoke(device_id: str) -> dict:
    if not netsec.revoke_device(device_id):
        raise HTTPException(404, "Cihaz bulunamadı.")
    return {"ok": True, "revoked": device_id}


@app.on_event("startup")
def _startup() -> None:
    settings.ensure_dirs()
    init_db()


_STATIC = Path(__file__).resolve().parent / "web" / "static"
app.mount("/static", StaticFiles(directory=_STATIC), name="static")

for r in (system.router, chat.router, agents.router, conversations.router,
          tools.router, models.router, tasks.router, memory.router, history.router,
          rag.router, bridge.router, ui_router):
    app.include_router(r)
