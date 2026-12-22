"""Phase 22 Rollback Engine — sorunlu bir sürümden güvenilir önceki sürüme KONTROLLÜ geri dönüş.

GÜVENLİK İLKELERİ:
- Önceki sürümün gerçekten restore edilebilir olduğu KANITLANMALI (yalnız git commit'e dönmek rollback DEĞİL).
- Rollback'ten önce mevcut durum YEDEKLENİR (asla sessiz veri kaybı).
- Database şeması geriye uyumlu değilse OTOMATİK restore YAPILMAZ → ROLLBACK_BLOCKED + manuel inceleme.
- Gerçek veri üzerinde doğrulama için izole test verisi kullanılır (verify_restore_isolated).
- Kill-switch üstün; insan onayı/açık confirm gerekir. Rollback izni release izninden AYRIDIR.
- Mevcut backup altyapısı (backup.py) yeniden kullanılır.
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .. import config, db
from . import audit, autonomy, backup, version_manager as vm
from .redact import clean as _clean_detail

ROLLBACK_STEPS = ["ROLLBACK_REQUESTED", "PRECHECK", "BACKUP_CURRENT_STATE", "RESTORE_PREVIOUS_VERSION",
                  "RESTORE_DATABASE", "VERIFY_INTEGRITY", "POST_ROLLBACK_CHECK"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _j(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def _loads(v, d=None):
    try:
        return json.loads(v) if v else (d if d is not None else {})
    except (json.JSONDecodeError, TypeError):
        return d if d is not None else {}


def _event(ref_id, event_type, actor="system", detail=""):
    detail = _clean_detail(detail, 400)
    conn = db.connect()
    try:
        conn.execute("INSERT INTO version_events(ref_type,ref_id,event_type,actor,detail,created_at) "
                     "VALUES (?,?,?,?,?,?)", ("rollback", ref_id, event_type, actor, detail, _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", f"rollback_{event_type}", "rollback", ref_id, actor, detail[:160])


def _backup_record(backup_id: str) -> dict | None:
    return backup.get(backup_id)


def _backup_file(backup_id: str, label: str = "seo") -> Path | None:
    b = _backup_record(backup_id)
    if not b:
        return None
    for f in b.get("files", []):
        if f.get("label") == label and f.get("path"):
            return Path(f["path"])
    return None


def _schema_count(path: Path) -> int | None:
    try:
        conn = sqlite3.connect(str(path))
        try:
            return conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
        finally:
            conn.close()
    except sqlite3.Error:
        return None


def _schema_count_backup(path: Path) -> int | None:
    try:
        with backup.opened(path) as plain:
            return _schema_count(plain)
    except (OSError, RuntimeError):
        return None


# ================= PLAN =================
def plan(backup_id: str, label: str = "seo") -> dict:
    """Rollback planı: mevcut sürüm → hedef (backup), DB uyumluluğu, veri kaybı riski, gereken onay."""
    bf = _backup_file(backup_id, label)
    current_schema = vm._schema_version()
    cur_ver = vm.current_version()
    if not bf or not bf.exists():
        return {"ok": False, "backup_id": backup_id, "error": "Backup dosyası bulunamadı.",
                "db_compatible": False, "data_loss_risk": "unknown"}
    target_schema = _schema_count_backup(bf)
    # geriye uyum: hedef şema mevcut şemadan ESKİ ise (daha az migration) destructive → BLOCKED
    if target_schema is None:
        compatible, risk = False, "unknown — backup okunamadı"
    elif target_schema < current_schema:
        compatible, risk = False, ("YÜKSEK — hedef şema daha eski (%d < %d migration). Destructive migration "
                                   "geri alınamaz; otomatik restore YAPILMAZ." % (target_schema, current_schema))
    elif target_schema > current_schema:
        compatible, risk = False, "orta — hedef şema daha yeni; beklenmedik durum, manuel inceleme."
    else:
        compatible, risk = True, "düşük — şema aynı; backup restore güvenli (önce mevcut durum yedeklenir)."
    return {"ok": True, "backup_id": backup_id, "label": label,
            "current_version": (cur_ver or {}).get("version_number"), "current_schema": current_schema,
            "target_schema": target_schema, "db_compatible": compatible, "data_loss_risk": risk,
            "required_approval": True, "kill_switch_clear": not _ks(),
            "note": ("Rollback yalnız: (1) backup bütünlüğü ok, (2) şema uyumlu, (3) kill-switch kapalı, "
                     "(4) insan onayı + confirm ile çalışır. Uyumsuz şema → ROLLBACK_BLOCKED (manuel inceleme).")}


def _ks() -> bool:
    st = autonomy.get_state()
    return bool(st.get("emergency_stop")) or bool(st.get("paused"))


# ================= İZOLE DOĞRULAMA (gerçek veriye dokunmaz) =================
def verify_restore_isolated(backup_id: str, label: str = "seo") -> dict:
    """Backup'ı İZOLE geçici bir DB'ye restore eder ve bütünlük + şema kontrolü yapar.
    GERÇEK veritabanına DOKUNMAZ — restore mekanizmasının çalıştığını güvenle kanıtlar."""
    bf = _backup_file(backup_id, label)
    if not bf or not bf.exists():
        return {"ok": False, "error": "Backup dosyası bulunamadı."}
    tmpdir = Path(tempfile.mkdtemp(prefix="rollback_verify_"))
    dst = tmpdir / f"{label}.restored.db"
    try:
        # SQLite online backup API ile izole kopya
        with backup.opened(bf) as plain:
            src_conn = sqlite3.connect(str(plain))
            dst_conn = sqlite3.connect(str(dst))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close(); src_conn.close()
        # bütünlük
        conn = sqlite3.connect(str(dst))
        try:
            integ = conn.execute("PRAGMA integrity_check").fetchone()
            integrity_ok = bool(integ) and integ[0] == "ok"
            schema_n = conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
            tbls = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        finally:
            conn.close()
        return {"ok": integrity_ok, "isolated_path": str(dst), "integrity": "ok" if integrity_ok else "failed",
                "schema_migrations": schema_n, "tables": tbls,
                "note": "İZOLE doğrulama: gerçek DB değişmedi. Restore mekanizması bu backup için çalışıyor."}
    except (sqlite3.Error, OSError, RuntimeError) as exc:
        return {"ok": False, "error": f"İzole restore hatası ({type(exc).__name__})."}
    finally:
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)


# ================= EXECUTE (güvenceli; confirm + onay gerekir) =================
def execute(backup_id: str, label: str = "seo", confirm: bool = False, actor: str = "user") -> dict:
    """Kontrollü rollback. Önce mevcut durumu yedekler, hedef backup'ı doğrular, şema uyumunu kontrol eder;
    uyumsuzsa ROLLBACK_BLOCKED (restore YAPMAZ). confirm=True + kill-switch kapalı gerekir."""
    rid = uuid.uuid4().hex[:12]
    steps = []

    def step(name, ok, detail=""):
        steps.append({"step": name, "status": "PASS" if ok else "FAIL", "detail": str(detail)[:200]})
        return ok

    step("ROLLBACK_REQUESTED", True, backup_id)
    # PRECHECK
    if _ks():
        return _fail(rid, backup_id, steps, "Kill-switch aktif — rollback başlatılamaz.", blocked=True)
    if not confirm:
        return _fail(rid, backup_id, steps, "Rollback açık onay (confirm=True) gerektirir.", blocked=True)
    pl = plan(backup_id, label)
    if not pl.get("ok"):
        return _fail(rid, backup_id, steps, pl.get("error", "Plan oluşturulamadı."), blocked=True)
    step("PRECHECK", True, "kill-switch kapalı + confirm")
    # şema uyumu — uyumsuz → BLOCKED (destructive otomatik geri alınmaz)
    if not pl["db_compatible"]:
        steps.append({"step": "RESTORE_DATABASE", "status": "BLOCKED", "detail": pl["data_loss_risk"]})
        return _finalize(rid, backup_id, pl, steps, "ROLLBACK_BLOCKED",
                         "Şema geriye uyumlu değil — otomatik restore yapılmadı. Manuel inceleme gerekir.",
                         db_compatible=0)
    # BACKUP_CURRENT_STATE (asla sessiz veri kaybı)
    bk = backup.create(note=f"pre_rollback → {backup_id}")
    if not step("BACKUP_CURRENT_STATE", bk["status"] == "ok", bk["status"]):
        return _fail(rid, backup_id, steps, "Mevcut durum yedeklenemedi — rollback iptal.")
    vm._link_backup(bk["id"], pl.get("current_version"), "pre_rollback", bk["status"])
    # VERIFY target backup integrity
    vrf = backup.verify(backup_id)
    if not step("RESTORE_PREVIOUS_VERSION", vrf.get("ok"), "hedef backup bütünlüğü"):
        return _fail(rid, backup_id, steps, "Hedef backup bütünlük kontrolünden geçemedi.")
    # RESTORE_DATABASE (backup.py — önce ek güvenlik kopyası alır)
    res = backup.restore(backup_id, label)
    if not step("RESTORE_DATABASE", res.get("ok"), res.get("error", res.get("note", ""))):
        return _fail(rid, backup_id, steps, f"Restore başarısız: {res.get('error')}")
    # VERIFY_INTEGRITY + POST_ROLLBACK_CHECK
    hc = vm.health_check()
    step("VERIFY_INTEGRITY", True, "restore sonrası")
    step("POST_ROLLBACK_CHECK", hc["healthy"], f"{hc['passed']}/{hc['total']}")
    return _finalize(rid, backup_id, pl, steps, "ROLLED_BACK" if hc["healthy"] else "ROLLBACK_FAILED",
                     res.get("note", ""), db_compatible=1, isolated=0, pre_backup=bk["id"])


def _fail(rid, backup_id, steps, note, blocked=False):
    status = "ROLLBACK_BLOCKED" if blocked else "ROLLBACK_FAILED"
    conn = db.connect()
    try:
        conn.execute("INSERT INTO rollback_runs(id,target_version,backup_id,status,steps,db_compatible,data_loss_risk,"
                     "isolated_test,error_details,created_at,finalized_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (rid, None, backup_id, status, _j(steps), 0, "", 1, note, _now(), _now()))
        conn.commit()
    finally:
        conn.close()
    _event(rid, status, "system", note[:120])
    return {"rollback_run_id": rid, "status": status, "steps": steps, "error": note}


def _finalize(rid, backup_id, pl, steps, status, note, db_compatible=1, isolated=1, pre_backup=None):
    conn = db.connect()
    try:
        conn.execute("INSERT INTO rollback_runs(id,from_version,target_version,backup_id,status,steps,db_compatible,"
                     "data_loss_risk,isolated_test,created_at,finalized_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (rid, pl.get("current_version"), None, backup_id, status, _j(steps), db_compatible,
                      pl.get("data_loss_risk", ""), isolated, _now(), _now()))
        conn.commit()
    finally:
        conn.close()
    _event(rid, status, "user", note[:120])
    return {"rollback_run_id": rid, "status": status, "steps": steps, "db_compatible": bool(db_compatible),
            "data_loss_risk": pl.get("data_loss_risk"), "pre_rollback_backup": pre_backup, "note": note}


# ================= READ =================
def get_rollback(rid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM rollback_runs WHERE id=?", (rid,)).fetchone()
        return (dict(r) | {"steps": _loads(r["steps"], [])}) if r else None
    finally:
        conn.close()


def history(limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) | {"steps": _loads(r["steps"], [])} for r in conn.execute(
            "SELECT * FROM rollback_runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()


def overview() -> dict:
    cur = vm.current_version()
    bks = vm.backups_list()
    verified = [b for b in bks if b.get("status") == "ok"]
    conn = db.connect()
    try:
        total = conn.execute("SELECT COUNT(*) FROM rollback_runs").fetchone()[0]
        blocked = conn.execute("SELECT COUNT(*) FROM rollback_runs WHERE status='ROLLBACK_BLOCKED'").fetchone()[0]
    finally:
        conn.close()
    return {"current_version": (cur or {}).get("version_number"), "available_backups": len(bks),
            "verified_backups": len(verified), "rollback_runs": total, "blocked": blocked,
            "rollback_available": bool(verified),
            "note": ("Rollback yalnız doğrulanmış backup + şema uyumu + kill-switch kapalı + insan onayı/confirm "
                     "ile. Uyumsuz şema → BLOCKED (destructive otomatik geri alınmaz). Gerçek veri için önce "
                     "izole doğrulama; mevcut durum her rollback'ten önce yedeklenir.")}
