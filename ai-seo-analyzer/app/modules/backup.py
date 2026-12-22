"""Yedekleme ve kurtarma — her iki SQLite veritabani (SEO + LACC).

- Zaman damgali yedekler (data/backups/<ts>/)
- Tutarli kopya: SQLite online backup API (acikken bile guvenli)
- Butunluk kontrolu: SQLite basligi + PRAGMA integrity_check + beklenen tablo + SHA-256
- Geri yukleme dogrulamasi: once gecici kopyada dogrula, mevcut DB'yi yedekle, sonra SQLite
  backup API ile TEK ISLEMDE uygula (WAL ile tutarli; hata olursa mevcut veri aynen kalir)
- ASLA otomatik geri yukleme; geri yukleme yalnizca acik istekle ve mevcut DB onceden yedeklenir
- Klasorler 0700, dosyalar 0600. Yedekler sifrelenir (ad .db kalir; ORACLE_BACKUP_ENCRYPT=0 kapatir).
  Eski duz yedekler aynen kalir ve geri yuklenebilir. Hicbir yedek otomatik silinmez.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import threading
import tempfile
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .. import config, db, secretbox
from . import audit

PROJECT_DIR = config.PROJECT_DIR
BACKUP_ROOT = PROJECT_DIR / "data" / "backups"
LACC_DB = PROJECT_DIR.parent / "local-ai-control-center" / "app" / "data" / "lacc.db"


MAX_NOTE = 500
_REQUIRED_TABLE = {"seo": "schema_migrations", "lacc": "conversations"}
_LOCK = threading.RLock()
_BUSY_SECONDS = 30


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _targets() -> list[tuple[str, Path]]:
    """(etiket, kaynak_yol) — var olan DB dosyalari."""
    out = [("seo", Path(config.settings.DB_PATH))]
    if LACC_DB.exists():
        out.append(("lacc", LACC_DB))
    return out


def _private_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path, 0o700)


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _backup_api(src: sqlite3.Connection, dst: sqlite3.Connection) -> None:
    """src -> dst. Kilitli DB'de sonsuza dek beklemez."""
    end = time.monotonic() + _BUSY_SECONDS

    def progress(status: int, remaining: int, total: int) -> None:
        if status != 101 and time.monotonic() > end:  # 101 = SQLITE_DONE
            raise TimeoutError("veritabani kilitli")

    src.backup(dst, progress=progress)


def _safe_copy(src: Path, dst: Path) -> None:
    """SQLite online backup API ile tutarli kopya. Var olan dosyanin uzerine ASLA yazmaz."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.close(os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    src_conn = sqlite3.connect(str(src))
    try:
        dst_conn = sqlite3.connect(str(dst))
        try:
            _backup_api(src_conn, dst_conn)
        finally:
            dst_conn.close()
    finally:
        src_conn.close()


def _integrity_ok(path: Path, label: str | None = None) -> bool:
    """Bos/kirpik dosya integrity_check'ten 'ok' alabildigi icin baslik ve tablo da dogrulanir."""
    try:
        with open(path, "rb") as fh:
            if fh.read(16) != b"SQLite format 3\x00":
                return False
        conn = sqlite3.connect(str(path))
        try:
            r = conn.execute("PRAGMA integrity_check").fetchone()
            if not r or r[0] != "ok":
                return False
            table = _REQUIRED_TABLE.get(label or "")
            return not table or conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None
        finally:
            conn.close()
    except (sqlite3.Error, OSError):
        return False


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _encrypt_enabled() -> bool:
    return os.getenv("ORACLE_BACKUP_ENCRYPT", "1") != "0"


def _seal(plain: Path) -> Path:
    """Yedegi YERINDE sifreler (ad degismez); sifreli kopya dogrulanmadan duz dosyanin yerine gecmez."""
    data = plain.read_bytes()
    sealed = Path(f"{plain}.sealing")
    fd = os.open(sealed, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(secretbox.encrypt(data))
        if secretbox.decrypt(sealed.read_bytes()) != data:
            raise OSError("sifreli yedek dogrulanamadi")
        os.replace(sealed, plain)
    finally:
        sealed.unlink(missing_ok=True)
    return plain


@contextmanager
def opened(path: Path):
    """Duz yedek aynen; sifreli yedek 0700 gecici klasore acilir ve sonra silinir."""
    with open(path, "rb") as fh:
        head = fh.read(len(secretbox.MAGIC))
    if not secretbox.is_encrypted(head):
        yield path
        return
    with tempfile.TemporaryDirectory(prefix="orka-restore-") as folder:
        plain = Path(folder) / path.name
        fd = os.open(plain, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(secretbox.decrypt(path.read_bytes()))
        yield plain


def _inside_root(path: Path) -> bool:
    """Kayittaki yol yedek klasorunde kalmali; sembolik baglanti kabul edilmez."""
    return not path.is_symlink() and BACKUP_ROOT.resolve() in path.resolve().parents


def _file_state(entry: dict) -> str:
    """ok | missing | failed"""
    p = Path(entry.get("path") or "")
    if not p.is_file():
        return "missing"
    if not _inside_root(p):
        return "failed"
    if entry.get("sha256") and _sha256(p) != entry["sha256"]:
        return "failed"
    try:
        with opened(p) as plain:
            return "ok" if _integrity_ok(plain, entry.get("label")) else "failed"
    except (secretbox.KeyError_, OSError):
        return "failed"


def create(note: str = "") -> dict:
    with _LOCK:
        _private_dir(BACKUP_ROOT)
        ts = _stamp()
        dest_dir, n = BACKUP_ROOT / ts, 0
        while True:  # ayni saniyedeki ikinci yedek oncekinin uzerine yazmasin
            try:
                dest_dir.mkdir(mode=0o700)
                break
            except FileExistsError:
                n += 1
                dest_dir = BACKUP_ROOT / f"{ts}-{n}"
        files, total = [], 0
        status = "ok"
        for label, src in _targets():
            if not src.exists():
                continue
            dst = dest_dir / f"{label}.db"
            try:
                _safe_copy(src, dst)
                ok = _integrity_ok(dst, label)
                if ok and _encrypt_enabled():
                    dst = _seal(dst)
                size = dst.stat().st_size
                total += size
                files.append({"label": label, "path": str(dst), "bytes": size,
                              "sha256": _sha256(dst), "integrity": "ok" if ok else "failed"})
                if not ok:
                    status = "integrity_failed"
            except (sqlite3.Error, OSError, secretbox.KeyError_) as e:
                dst.unlink(missing_ok=True)  # yarim/duz kopya birakma
                files.append({"label": label, "path": str(dst), "error": type(e).__name__})
                status = "error"
        if not files:
            status = "error"
        bid = uuid.uuid4().hex[:12]
        note = (note or "")[:MAX_NOTE]
        conn = db.connect()
        try:
            conn.execute("INSERT INTO backups(id,created_at,files,total_bytes,status,note) VALUES (?,?,?,?,?,?)",
                         (bid, _now(), json.dumps(files, ensure_ascii=False), total, status, note))
            conn.commit()
        finally:
            conn.close()
    audit.log("system", "backup_created", "backup", bid, "user", f"{len(files)} dosya, {total} bayt, {status}")
    return {"id": bid, "ts": dest_dir.name, "dir": str(dest_dir), "files": files, "total_bytes": total,
            "status": status}


def _row(r) -> dict:
    d = dict(r)
    try:
        d["files"] = json.loads(d["files"] or "[]")
    except (json.JSONDecodeError, TypeError):
        d["files"] = []
    return d


def list_backups() -> list[dict]:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT id,created_at,files,total_bytes,status,note FROM backups "
                            "ORDER BY created_at DESC LIMIT 100").fetchall()
        return [_row(r) for r in rows]
    finally:
        conn.close()


def get(backup_id: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT id,created_at,files,total_bytes,status,note FROM backups WHERE id=?",
                         (backup_id,)).fetchone()
        return _row(r) if r else None
    finally:
        conn.close()


def verify(backup_id: str) -> dict:
    """Yedek dosyalarini (hala diskte ise) yeniden butunluk kontrolunden gecirir."""
    b = get(backup_id)
    if not b:
        return {"ok": False, "error": "Yedek bulunamadı."}
    results = []
    for f in b["files"]:
        state = _file_state(f)
        results.append({"label": f.get("label"), "exists": state != "missing", "integrity": state})
    ok = all(x["integrity"] == "ok" for x in results) and bool(results)
    return {"ok": ok, "files": results}


def _preserve(target: Path, label: str) -> tuple[Path | None, bool]:
    """Mevcut DB'yi geri yuklemeden once sakla (WAL dahil). Donus: (yol, hedef_bozuk_mu).
    Kilit gibi gecici hatalar yukari firlar ve geri yukleme iptal olur."""
    sidecars = [Path(f"{target}{s}") for s in ("", "-wal", "-shm")]
    if not any(p.exists() for p in sidecars):
        return None, False
    _private_dir(BACKUP_ROOT)
    _private_dir(BACKUP_ROOT / "pre-restore")
    folder = BACKUP_ROOT / "pre-restore" / f"{_stamp()}-{uuid.uuid4().hex[:6]}"
    _private_dir(folder)
    dst = folder / f"{label}.db"
    if target.exists():
        try:
            _safe_copy(target, dst)
            if _integrity_ok(dst):
                return dst, False
        except sqlite3.OperationalError:
            raise
        except sqlite3.DatabaseError:
            pass
    # Hedef bozuk: dosyalari oldugu gibi (ham) sakla.
    dst.unlink(missing_ok=True)
    for p, suffix in zip(sidecars, ("", "-wal", "-shm")):
        if p.exists():
            copy = Path(f"{dst}{suffix}")
            shutil.copyfile(p, copy)
            os.chmod(copy, 0o600)
    return dst, True


def _apply(staging: Path, target: Path, replace_file: bool) -> None:
    if replace_file or not target.exists():
        # Bozuk/eksik hedef: atomik dosya degisimi; eski WAL yeni DB'ye uygulanmasin.
        os.replace(staging, target)
        for suffix in ("-wal", "-shm"):
            Path(f"{target}{suffix}").unlink(missing_ok=True)
        return
    src = sqlite3.connect(str(staging))
    try:
        dst = sqlite3.connect(str(target), timeout=10)
        try:
            _backup_api(src, dst)  # tek islem: ya tamami ya hicbiri
        finally:
            dst.close()
    finally:
        src.close()


def _carry_over_backup_records(target: Path, pre: Path) -> None:
    """Geri yukleme, yedek kayitlarini unutturmasin (dosyalar diskte duruyor)."""
    conn = db.connect(target)
    try:
        conn.execute("ATTACH DATABASE ? AS pre", (str(pre),))
        for sql in (
            "INSERT OR IGNORE INTO backups(id,created_at,files,total_bytes,status,note) "
            "SELECT id,created_at,files,total_bytes,status,note FROM pre.backups",
            "INSERT OR IGNORE INTO release_backups(id,backup_id,source_version,purpose,verification_status,created_at) "
            "SELECT id,backup_id,source_version,purpose,verification_status,created_at FROM pre.release_backups",
        ):
            try:
                conn.execute(sql)
            except sqlite3.Error:
                pass  # eski semada tablo olmayabilir
        conn.commit()
    finally:
        conn.close()


def _journal(line: str) -> None:
    """Geri yukleme denetim izi: DB geri sarilsa bile kaybolmayan yalniz-ekleme dosyasi."""
    try:
        _private_dir(BACKUP_ROOT)
        fd = os.open(BACKUP_ROOT / "restore.log", os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(f"{_now()} {line}\n")
    except OSError:
        pass


def restore(backup_id: str, label: str) -> dict:
    """Belirli bir DB'yi yedekten geri yukler. ACIK istek gerekir; otomatik degil.
    Once yedek dogrulanir, gecici kopyada tekrar dogrulanir, mevcut DB yedeklenir, sonra uygulanir."""
    with _LOCK:
        res = _restore(backup_id, label)
    outcome = "ok" if res["ok"] else "failed"
    detail = f"label={label[:20]!r} " + (f"önceki: {res.get('previous_saved_to')}" if res["ok"] else res["error"])
    _journal(f"restore {outcome} backup={backup_id[:32]!r} {detail}")
    audit.log("system", "backup_restored" if res["ok"] else "backup_restore_failed",
              "backup", backup_id[:32], "user", detail)
    return res


def _restore(backup_id: str, label: str) -> dict:
    b = get(backup_id)
    if not b:
        return {"ok": False, "error": "Yedek bulunamadı."}
    match = next((f for f in b["files"] if f.get("label") == label), None)
    if not match:
        return {"ok": False, "error": f"Yedekte '{label[:20]}' yok."}
    if label == "seo":
        target = Path(config.settings.DB_PATH)
    elif label == "lacc":
        target = LACC_DB
    else:
        return {"ok": False, "error": "Bilinmeyen etiket."}
    state = _file_state(match)
    if state == "missing":
        return {"ok": False, "error": "Yedek dosyası diskte bulunamadı."}
    if state != "ok":
        return {"ok": False, "error": "Yedek bütünlük kontrolünden geçemedi; geri yükleme iptal."}
    staging = target.parent / f"{target.stem}.restoring-{uuid.uuid4().hex[:8]}.db"
    pre = None
    try:
        with opened(Path(match["path"])) as plain:
            _safe_copy(plain, staging)
        if not _integrity_ok(staging, label):
            return {"ok": False, "error": "Geri yüklenen kopya doğrulanamadı; mevcut DB korundu."}
        pre, broken = _preserve(target, label)
        try:
            _apply(staging, target, replace_file=broken)
        except sqlite3.DatabaseError as e:
            if isinstance(e, sqlite3.OperationalError):
                raise
            _apply(staging, target, replace_file=True)  # hedef bozuk; kopyasi 'pre' icinde
        os.chmod(target, 0o600)
    except (sqlite3.Error, OSError, secretbox.KeyError_) as e:
        return {"ok": False, "error": f"Geri yükleme hatası ({type(e).__name__}); mevcut DB korundu."}
    finally:
        for suffix in ("", "-wal", "-shm"):
            Path(f"{staging}{suffix}").unlink(missing_ok=True)
    if label == "seo" and pre and not broken:
        try:
            _carry_over_backup_records(target, pre)
        except sqlite3.Error:
            pass
    if pre and not broken and _encrypt_enabled():
        try:
            pre = _seal(pre)
        except (OSError, secretbox.KeyError_):
            pass  # geri yukleme basarili; duz kopya 0600 olarak kalir
    return {"ok": True, "label": label, "target": str(target),
            "previous_saved_to": str(pre) if pre else None,
            "note": "Servisi yeniden başlatın. Otomatik geri yükleme yapılmaz."}
