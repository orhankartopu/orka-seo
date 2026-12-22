"""Connection Diagnostics Engine — deterministik kontroller + kural tabanlı teşhis.

Her kontrol: id, category, status (pass/warning/fail/unknown), observed result,
timestamp, açıklama, önerilen aksiyon. Kural motoru jenerik "Wi-Fi hatası" yerine
gerçek durumu ayırt eder (LAN kapalı, eşleşme yok, LACC kapalı, Ollama kapalı, DB
bütünlük, yanlış IP vb.). Süreç var diye 'sağlıklı' denmez; gerçek yanıt ölçülür.
"""

from __future__ import annotations

import shutil
import socket
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from .. import config
from ..config import settings
from . import net_security, monitoring

LACC_URL = "http://127.0.0.1:8000"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _chk(cid, category, status, result, explanation, action="") -> dict:
    return {"id": cid, "category": category, "status": status, "result": result,
            "timestamp": _now(), "explanation": explanation, "suggested_action": action}


def _primary_ipv4() -> str | None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))  # paket göndermez; sadece route kaynağı
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def _db_check() -> dict:
    path = Path(settings.DB_PATH)
    if not path.exists():
        return _chk("database", "infra", "fail", "DB dosyası yok",
                    "Veritabanı bulunamadı.", "Servisi bir kez başlatın (init_db).")
    try:
        conn = sqlite3.connect(str(path))
        try:
            ok = conn.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            conn.close()
        size = path.stat().st_size
        if ok == "ok":
            return _chk("database", "infra", "pass", f"bütünlük ok · {round(size/1024)} KB", "Veritabanı sağlıklı.")
        return _chk("database", "infra", "fail", f"integrity_check: {ok}",
                    "Veritabanı bütünlük sorunu.", "Yedekten geri yükleyin (Backup & Recovery).")
    except sqlite3.Error as e:
        return _chk("database", "infra", "fail", type(e).__name__, "Veritabanı açılamadı.", "Yedekten geri yükleyin.")


def _disk_check() -> dict:
    try:
        u = shutil.disk_usage(str(Path(settings.DB_PATH).parent))
        free_gb = u.free / 1e9
        pct = u.free / u.total * 100
        status = "pass" if free_gb > 2 else ("warning" if free_gb > 0.5 else "fail")
        return _chk("disk", "infra", status, f"{free_gb:.1f} GB boş (%{pct:.0f})",
                    "Disk alanı." if status == "pass" else "Disk alanı düşük.",
                    "" if status == "pass" else "Disk alanı açın.")
    except OSError:
        return _chk("disk", "infra", "unknown", "ölçülemedi", "Disk durumu okunamadı.")


async def run() -> dict:
    checks: list[dict] = []

    # --- Ağ ---
    ip = _primary_ipv4()
    checks.append(_chk("ipv4", "network", "pass" if ip else "unknown", ip or "yok",
                       "Mac birincil IPv4 adresi." + (f" Telefonda bu adresi girin: {ip}" if ip else ""),
                       "" if ip else "Wi-Fi bağlantısını kontrol edin."))
    priv = net_security.is_private(ip) if ip else False
    checks.append(_chk("private_network", "network", "pass" if priv else "warning",
                       "özel ağ" if priv else "özel ağ değil",
                       "Mac özel bir ağda (telefonla aynı ağ olmalı)." if priv else "Mac özel ağda görünmüyor.",
                       "" if priv else "Telefon ve Mac'in aynı Wi-Fi'da olduğundan emin olun."))

    # --- LAN mode + auth ---
    lan = net_security.lan_mode_active()
    checks.append(_chk("lan_mode", "security", "pass" if lan else "warning",
                       "açık" if lan else "kapalı (yalnız 127.0.0.1)",
                       "LAN modu açık; telefon erişebilir." if lan else "LAN modu kapalı; telefon erişemez.",
                       "" if lan else "Mac'te ./run-lan.sh ile servisleri LAN modunda başlatın."))
    devices = net_security.list_devices()
    active_dev = [d for d in devices if not d.get("revoked")]
    checks.append(_chk("device_pairing", "security", "pass" if active_dev else ("warning" if lan else "unknown"),
                       f"{len(active_dev)} eşleşmiş cihaz",
                       "Eşleşmiş cihaz var." if active_dev else "Eşleşmiş cihaz yok.",
                       "" if active_dev else "Telefonu eşleştirin (Bağlantı & Güvenlik → kod gir)."))

    # --- Servisler ---
    checks.append(_chk("seo_health", "service", "pass", "aktif (bu servis)", "SEO Analyzer çalışıyor."))
    db = _db_check(); checks.append(db)
    checks.append(_disk_check())
    # Dalga 1: veri tazeligi (son import'tan). fresh→pass, aging→warning, stale/unknown→warning.
    try:
        from .. import repositories as _repo
        fr = _repo.search_console.freshness()
        fstatus = "pass" if fr["status"] == "fresh" else "warning"
        checks.append(_chk("data_freshness", "data", fstatus, fr["label"],
                           "Search Console verisinin guncelligi (son import).",
                           "" if fr["status"] == "fresh" else "Yeni GSC export'u import et (veya otomatik cekmeyi kur)."))
    except Exception:
        pass

    try:
        async with httpx.AsyncClient(timeout=4) as c:
            t0 = time.time()
            r = await c.get(f"{LACC_URL}/health")
            ms = int((time.time() - t0) * 1000)
            up = r.status_code < 500
            checks.append(_chk("lacc_health", "service", "pass" if up else "fail",
                               f"HTTP {r.status_code} · {ms} ms" if up else f"HTTP {r.status_code}",
                               "Control Center çalışıyor." if up else "Control Center hata döndürdü.",
                               "" if up else "LACC loglarını kontrol edin."))
            checks.append(_chk("api_latency", "service", "pass" if ms < 500 else "warning", f"{ms} ms",
                               "LACC yanıt süresi.", "" if ms < 500 else "Ağ/sistem yükünü kontrol edin."))
    except httpx.HTTPError:
        checks.append(_chk("lacc_health", "service", "fail", "erişilemiyor (connection refused/timeout)",
                           "Control Center kapalı veya erişilemiyor.",
                           "LACC'yi başlatın: cd local-ai-control-center && ./run.sh"))

    mon_ollama = await _ollama()
    checks.append(mon_ollama["check"])
    checks.append(_chk("ollama_model", "service", "pass" if mon_ollama["model"] else "unknown",
                       mon_ollama["model"] or "bilinmiyor", "Aktif yerel model.",
                       "" if mon_ollama["model"] else "Ollama'yı başlatın / model indirin."))

    return {"checks": checks, "diagnosis": _diagnose(checks), "generated_at": _now()}


async def _ollama() -> dict:
    try:
        async with httpx.AsyncClient(timeout=4) as c:
            r = await c.get(f"{settings.OLLAMA_URL}/api/version")
            up = r.status_code == 200
            ver = r.json().get("version") if up else None
            return {"check": _chk("ollama", "service", "pass" if up else "fail",
                                  f"aktif · v{ver}" if up else "erişilemiyor",
                                  "Ollama çalışıyor." if up else "Ollama kapalı.",
                                  "" if up else "brew services start ollama"),
                    "model": settings.MODEL if up else None}
    except httpx.HTTPError:
        return {"check": _chk("ollama", "service", "fail", "erişilemiyor", "Ollama kapalı.",
                              "brew services start ollama"), "model": None}


def _diagnose(checks: list[dict]) -> dict:
    """Deterministik kurallar — jenerik hata yerine gerçek durumu söyler."""
    by = {c["id"]: c for c in checks}
    fails = [c for c in checks if c["status"] == "fail"]

    def failed(cid):
        return by.get(cid, {}).get("status") == "fail"

    if by.get("lan_mode", {}).get("status") == "warning":
        primary = "Servisler yalnız loopback'te (127.0.0.1); telefon LAN üzerinden erişemez."
        action = "Mac'te ./run-lan.sh ile her iki servisi LAN modunda başlatın."
        severity = "critical"
    elif failed("lacc_health") and not failed("seo_health"):
        primary = "SEO Analyzer çalışıyor ancak Control Center (LACC) erişilemiyor."
        action = "LACC'yi başlatın: cd local-ai-control-center && ./run.sh (Ollama gerekir)."
        severity = "warning"
    elif failed("ollama"):
        primary = "Ollama kapalı; AI işlemleri (sohbet, analiz) çalışmaz."
        action = "brew services start ollama"
        severity = "warning"
    elif by.get("device_pairing", {}).get("status") == "warning":
        primary = "LAN açık fakat eşleşmiş cihaz yok; telefon token'sız erişemez."
        action = "Telefonu eşleştirin: Mac'te kod üretip telefona girin."
        severity = "warning"
    elif failed("database"):
        primary = "Veritabanı bütünlük sorunu tespit edildi."
        action = "Backup & Recovery'den son sağlam yedeği geri yükleyin."
        severity = "critical"
    elif fails:
        primary = f"{len(fails)} kontrol başarısız: {', '.join(c['id'] for c in fails)}."
        action = "İlgili kontrollerin önerilen aksiyonlarına bakın."
        severity = "warning"
    else:
        primary = "Tüm kontroller geçti; ekosistem sağlıklı görünüyor."
        action = ""
        severity = "ok"
    return {"severity": severity, "summary": primary, "suggested_action": action,
            "passed": sum(1 for c in checks if c["status"] == "pass"),
            "failed": len(fails), "warnings": sum(1 for c in checks if c["status"] == "warning")}
