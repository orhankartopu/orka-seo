"""Yedekleme ve kurtarma — her iki SQLite veritabani (SEO + LACC).

- Zaman damgali yedekler (data/backups/<ts>/)
- Tutarli kopya: SQLite online backup API (acikken bile guvenli)
- Butunluk kontrolu: PRAGMA integrity_check yedek dosyasi uzerinde
- Geri yukleme dogrulamasi: once gecici kopyada acip integrity_check, sonra degistir
- ASLA otomatik geri yukleme; geri yukleme yalnizca acik istekle ve mevcut DB onceden yedeklenir
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .. import config, db
from . import audit

PROJECT_DIR = config.PROJECT_DIR
BACKUP_ROOT = PROJECT_DIR / "data" / "backups"
LACC_DB = PROJECT_DIR.parent / "local-ai-control-center" / "app" / "data" / "lacc.db"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _targets() -> list[tuple[str, Path]]:
    """(etiket, kaynak_yol) — var olan DB dosyalari."""
    out = [("seo", Path(config.settings.DB_PATH))]
    if LACC_DB.exists():
        out.append(("lacc", LACC_DB))
    return out


def _safe_copy(src: Path, dst: Path) -> None:
    """SQLite online backup API ile tutarli kopya."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    src_conn = sqlite3.connect(str(src))
    dst_conn = sqlite3.connect(str(dst))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()


def _integrity_ok(path: Path) -> bool:
    try:
        conn = sqlite3.connect(str(path))
        try:
            r = conn.execute("PRAGMA integrity_check").fetchone()
            return bool(r) and r[0] == "ok"
        finally:
            conn.close()
    except sqlite3.Error:
        return False


def create(note: str = "") -> dict:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest_dir = BACKUP_ROOT / ts
    files, total = [], 0
    status = "ok"
    for label, src in _targets():
        if not src.exists():
            continue
        dst = dest_dir / f"{label}.db"
        try:
            _safe_copy(src, dst)
            ok = _integrity_ok(dst)
            size = dst.stat().st_size
            total += size
            files.append({"label": label, "path": str(dst), "bytes": size,
                          "integrity": "ok" if ok else "failed"})
            if not ok:
                status = "integrity_failed"
        except sqlite3.Error as e:
            files.append({"label": label, "path": str(dst), "error": str(e)})
            status = "error"
    bid = uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        conn.execute("INSERT INTO backups(id,created_at,files,total_bytes,status,note) VALUES (?,?,?,?,?,?)",
                     (bid, _now(), json.dumps(files, ensure_ascii=False), total, status, note))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "backup_created", "backup", bid, "user", f"{len(files)} dosya, {total} bayt, {status}")
    return {"id": bid, "ts": ts, "dir": str(dest_dir), "files": files, "total_bytes": total, "status": status}


def list_backups() -> list[dict]:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT id,created_at,files,total_bytes,status,note FROM backups ORDER BY id DESC LIMIT 100").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["files"] = json.loads(d["files"] or "[]")
            except (json.JSONDecodeError, TypeError):
                d["files"] = []
            out.append(d)
        return out
    finally:
        conn.close()


def verify(backup_id: str) -> dict:
    """Yedek dosyalarini (hala diskte ise) yeniden butunluk kontrolunden gecirir."""
    conn = db.connect()
    try:
        r = conn.execute("SELECT files FROM backups WHERE id=?", (backup_id,)).fetchone()
    finally:
        conn.close()
    if not r:
        return {"ok": False, "error": "Yedek bulunamadı."}
    try:
        files = json.loads(r[0] or "[]")
    except (json.JSONDecodeError, TypeError):
        files = []
    results = []
    for f in files:
        p = Path(f.get("path", ""))
        exists = p.exists()
        results.append({"label": f.get("label"), "exists": exists,
                        "integrity": "ok" if exists and _integrity_ok(p) else ("missing" if not exists else "failed")})
    ok = all(x["integrity"] == "ok" for x in results) and bool(results)
    return {"ok": ok, "files": results}


def restore(backup_id: str, label: str) -> dict:
    """Belirli bir DB'yi yedekten geri yukler. ACIK istek gerekir; otomatik degil.
    Once yedek butunlugu dogrulanir, sonra mevcut DB guvenlik kopyasi alinir,
    gecici kopyada acilip dogrulandiktan sonra yerine konur."""
    conn = db.connect()
    try:
        r = conn.execute("SELECT files FROM backups WHERE id=?", (backup_id,)).fetchone()
    finally:
        conn.close()
    if not r:
        return {"ok": False, "error": "Yedek bulunamadı."}
    files = json.loads(r[0] or "[]")
    match = next((f for f in files if f.get("label") == label), None)
    if not match:
        return {"ok": False, "error": f"Yedekte '{label}' yok."}
    src = Path(match["path"])
    if not src.exists():
        return {"ok": False, "error": "Yedek dosyası diskte bulunamadı."}
    if not _integrity_ok(src):
        return {"ok": False, "error": "Yedek bütünlük kontrolünden geçemedi; geri yükleme iptal."}
    # hedef DB
    if label == "seo":
        target = Path(config.settings.DB_PATH)
    elif label == "lacc":
        target = LACC_DB
    else:
        return {"ok": False, "error": "Bilinmeyen etiket."}
    # mevcut DB'nin guvenlik kopyasi (asla sessiz veri kaybi olmasin)
    pre = None
    if target.exists():
        pre = target.with_suffix(target.suffix + f".pre-restore-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}")
        shutil.copy2(target, pre)
    # gecici kopyaya al, dogrula, sonra yerine koy
    tmp = target.with_suffix(target.suffix + ".restoring")
    try:
        _safe_copy(src, tmp)
        if not _integrity_ok(tmp):
            tmp.unlink(missing_ok=True)
            return {"ok": False, "error": "Geri yüklenen kopya doğrulanamadı; mevcut DB korundu."}
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.replace(target)
    except (sqlite3.Error, OSError) as e:
        tmp.unlink(missing_ok=True)
        return {"ok": False, "error": f"Geri yükleme hatası: {e}"}
    audit.log("system", "backup_restored", "backup", backup_id, "user", f"{label} geri yüklendi; önceki: {pre}")
    return {"ok": True, "label": label, "target": str(target),
            "previous_saved_to": str(pre) if pre else None,
            "note": "Servisi yeniden başlatın. Otomatik geri yükleme yapılmaz."}
