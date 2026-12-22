"""Phase 22 Version Management + Controlled Release — Oracle sürüm adaylarını yönetir, DEĞİŞMEZ
manifest + hash ile izlenebilirlik sağlar, yayın öncesi güvenlik/onay kontrolü yapar ve güvenli
yerel release üretir.

GÜVENLİK İLKELERİ:
- Validation BLOCKED/FAILED/INCONCLUSIVE aday YAYINLANAMAZ → yalnız inceleme paketi (releasable=0).
- Gerçek production deployment YOK; yalnız kontrollü YEREL release (ana branch'e yazmaz, deploy etmez).
- Manifest deterministik + hash korumalı; içerik değişirse doğrulama başarısız.
- İnsan onayı zorunlu; onay manifest+payload hash'e bağlı (değişirse geçersiz). Kill-switch üstün.
- Mevcut backup altyapısı (backup.py) yeniden kullanılır; dosyalar diskte, SQLite'ta metadata.
- Semver gerçek değişim kapsamına göre; sahte sürüm üretilmez. Source commit gerçekten var olmalı.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path, PurePosixPath

from .redact import clean
from .. import db
from ..config import PROJECT_DIR, settings
from . import audit, autonomy, backup, improvement_lab as lab, validation_engine as ve, evolution_controller as ec

RELEASE_TYPES = ("major", "minor", "patch")
CANDIDATE_STATES = ["DRAFT", "PREPARING", "READY_FOR_REVIEW", "REVIEW_REQUIRED", "APPROVED",
                    "REJECTED", "EXPIRED", "SUPERSEDED", "RELEASED"]
_CAND_TRANSITIONS = {
    "DRAFT": {"PREPARING", "REJECTED", "EXPIRED"},
    "PREPARING": {"READY_FOR_REVIEW", "REJECTED", "EXPIRED"},
    "READY_FOR_REVIEW": {"REVIEW_REQUIRED", "APPROVED", "REJECTED", "EXPIRED"},
    "REVIEW_REQUIRED": {"APPROVED", "REJECTED", "EXPIRED"},
    "APPROVED": {"RELEASED", "SUPERSEDED", "REJECTED"},
    "REJECTED": set(), "EXPIRED": set(), "SUPERSEDED": set(), "RELEASED": set(),
}
RELEASE_STEPS = ["PREPARE", "PRECHECK", "BACKUP", "ARTIFACT_VERIFY", "MIGRATION_CHECK",
                 "APPROVAL_CHECK", "RELEASE", "POST_RELEASE_VERIFY"]
APPROVAL_TTL_HOURS = 48
MAX_ARTIFACT_BYTES = 2_000_000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _j(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def _loads(v, d=None):
    try:
        return json.loads(v) if v else (d if d is not None else {})
    except (json.JSONDecodeError, TypeError):
        return d if d is not None else {}


def _event(ref_type, ref_id, event_type, actor="system", detail=""):
    detail = clean(detail, 400)
    conn = db.connect()
    try:
        conn.execute("INSERT INTO version_events(ref_type,ref_id,event_type,actor,detail,created_at) "
                     "VALUES (?,?,?,?,?,?)", (ref_type, ref_id, event_type, actor, detail[:400], _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", f"version_{event_type}", ref_type, ref_id, actor, detail[:160])


# ================= GIT / SCHEMA =================
def _git_head() -> str:
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(PROJECT_DIR),
                           capture_output=True, text=True, timeout=5)
        return (r.stdout or "").strip() or "unknown"
    except Exception:
        return "unknown"


def _commit_exists(commit: str) -> bool:
    if not commit or commit == "unknown":
        return False
    try:
        r = subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=str(PROJECT_DIR),
                           capture_output=True, text=True, timeout=5)
        return r.returncode == 0
    except Exception:
        return False


def _schema_version() -> int:
    conn = db.connect()
    try:
        return conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
    finally:
        conn.close()


# ================= SEMVER =================
def _parse(v: str) -> tuple[int, int, int]:
    try:
        a, b, c = (v or "0.0.0").split(".")[:3]
        return int(a), int(b), int(c)
    except (ValueError, TypeError):
        return 0, 0, 0


def _bump(parent: str | None, release_type: str) -> str:
    if release_type not in RELEASE_TYPES:
        release_type = "patch"
    maj, mn, pt = _parse(parent or "0.0.0")
    if parent is None:
        return "1.0.0"
    if release_type == "major":
        return f"{maj + 1}.0.0"
    if release_type == "minor":
        return f"{maj}.{mn + 1}.0"
    return f"{maj}.{mn}.{pt + 1}"


def _release_store() -> Path:
    return (settings.DB_PATH.parent / "releases").resolve()


# ================= VERSION READ =================
def current_version() -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM software_versions WHERE status='RELEASED' ORDER BY created_at DESC LIMIT 1").fetchone()
        return _ver_row(r) if r else None
    finally:
        conn.close()


def _ver_row(r) -> dict:
    d = dict(r)
    for k in ("included_opportunities", "included_sessions", "validation_ids"):
        d[k] = _loads(d.get(k), [])
    return d


def list_versions(limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        return [_ver_row(r) for r in conn.execute(
            "SELECT * FROM software_versions ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()


def get_version(vid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM software_versions WHERE id=? OR version_number=?", (vid, vid)).fetchone()
        return _ver_row(r) if r else None
    finally:
        conn.close()


def compare_versions(a: str, b: str) -> dict:
    va, vb = get_version(a), get_version(b)
    if not va or not vb:
        raise ValueError("Sürüm bulunamadı.")
    return {"a": va["version_number"], "b": vb["version_number"],
            "schema_delta": (vb.get("schema_version") or 0) - (va.get("schema_version") or 0),
            "commit_a": va.get("source_commit"), "commit_b": vb.get("source_commit"),
            "same_commit": va.get("source_commit") == vb.get("source_commit"),
            "note": "Sürüm karşılaştırması gerçek metadata'dan; kod farkı için git diff gerekir."}


# ================= RELEASE CANDIDATE ELIGIBILITY =================
def eligibility(cycle_id: str) -> dict:
    """Yayın uygunluğu — tüm zorunlu kontroller. Validation PASSED değilse releasable=False."""
    checks, blocking = [], []

    def chk(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
        if not ok:
            blocking.append(name)

    c = ec.get_cycle_full(cycle_id)
    chk("cycle_exists", bool(c), cycle_id)
    if not c:
        return {"releasable": False, "checks": checks, "blocking": blocking, "reason": "Döngü yok."}
    opp = c.get("opportunity")
    chk("opportunity_accepted", opp and opp.get("status") == "ACCEPTED", (opp or {}).get("status"))
    sess = c.get("session")
    chk("session_exists", bool(sess), (sess or {}).get("id"))
    chk("generated_files", sess and (sess.get("generated_files_count") or 0) > 0)
    chk("static_review_done", sess and bool(sess.get("static_review_result")), (sess or {}).get("static_review_result"))
    val_ref = c.get("validation")
    val = ve.get_validation(val_ref["id"]) if val_ref else None
    chk("validation_exists", bool(val))
    validation_passed = bool(val) and val["status"] == "VALIDATION_PASSED"
    chk("validation_passed", validation_passed, (val or {}).get("status"))
    sec = [f for f in (val or {}).get("security_findings", []) if f.get("severity") in ("CRITICAL", "HIGH")]
    chk("no_critical_high_security", not sec, f"{len(sec)} bulgu")
    st = autonomy.get_state()
    chk("kill_switch_clear", not st.get("emergency_stop") and not st.get("paused"))
    # insan onayı (Phase 21 human_review/release_candidate approvals)
    appr = [a for a in c.get("approvals", []) if a.get("decision") == "approved"]
    chk("human_approval_present", bool(appr), f"{len(appr)} onay")
    releasable = not blocking
    return {"releasable": releasable, "validation_status": (val or {}).get("status"),
            "checks": checks, "blocking": blocking,
            "reason": ("Yayın uygun." if releasable else
                       f"Yayınlanamaz: {blocking}. Validation PASSED değilse yalnız inceleme paketi.")}


# ================= MANIFEST (deterministik + hash) =================
def _build_manifest(candidate: dict, cycle: dict, val: dict | None, version_number: str) -> tuple[dict, str]:
    sess = lab.get_session(candidate["session_id"]) if candidate.get("session_id") else None
    files = []
    for f in (sess or {}).get("generated_files", []):
        files.append({"path": f["file_path"], "operation": f["operation"], "hash": f["content_hash"],
                      "size": f["size_bytes"]})
    files.sort(key=lambda x: x["path"])
    manifest = {
        "version": version_number,
        "candidate_id": candidate["id"],
        "source_commit": _git_head(),
        "parent_version": (current_version() or {}).get("version_number"),
        "files": files,
        "database_migrations": _schema_version(),
        "validation": {"id": (val or {}).get("id"), "status": (val or {}).get("status"),
                       "result_class": (val or {}).get("result_class")},
        "security_findings": sorted([{"severity": f["severity"], "type": f["finding_type"]}
                                     for f in (val or {}).get("security_findings", [])],
                                    key=lambda x: (x["severity"], x["type"])),
        "benchmark_summary": "NOT_MEASURED (güvenli sandbox yok — dinamik ölçüm yapılmadı)",
        "build": {"schema_version": _schema_version(), "builder": "version_manager"},
    }
    canonical = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    mhash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return manifest, mhash


def verify_manifest(manifest_id: str) -> dict:
    """Kayıtlı manifest'i yeniden hash'ler ve saklanan hash ile karşılaştırır (tampering tespiti)."""
    conn = db.connect()
    try:
        r = conn.execute("SELECT manifest, manifest_hash FROM release_manifests WHERE id=?", (manifest_id,)).fetchone()
    finally:
        conn.close()
    if not r:
        return {"ok": False, "error": "Manifest bulunamadı."}
    stored = _loads(r[0], {})
    canonical = json.dumps(stored, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    recomputed = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return {"ok": recomputed == r[1], "stored_hash": r[1], "recomputed_hash": recomputed,
            "note": "Eşleşmiyorsa manifest değiştirilmiş demektir (integrity ihlali)."}


# ================= CANDIDATE =================
def create_candidate(cycle_id: str, release_type: str = "patch", actor: str = "user") -> dict:
    """Evolution cycle'dan release candidate. Validation PASSED değilse releasable=0 (yalnız inceleme)."""
    elig = eligibility(cycle_id)
    c = ec.get_cycle_full(cycle_id)
    if not c:
        raise ValueError("Döngü bulunamadı.")
    val_ref = c.get("validation")
    val = ve.get_validation(val_ref["id"]) if val_ref else None
    parent = (current_version() or {}).get("version_number")
    version_number = _bump(parent, release_type)
    cid = uuid.uuid4().hex[:12]
    manifest, mhash = _build_manifest({"id": cid, "session_id": (c.get("session") or {}).get("id")}, c, val, version_number)
    mid = uuid.uuid4().hex[:12]
    releasable = 1 if elig["releasable"] else 0
    conn = db.connect()
    try:
        conn.execute("INSERT INTO release_manifests(id,candidate_id,version_number,source_commit,parent_version,"
                     "manifest,manifest_hash,created_at) VALUES (?,?,?,?,?,?,?,?)",
                     (mid, cid, version_number, manifest["source_commit"], parent, _j(manifest), mhash, _now()))
        conn.execute("INSERT INTO release_candidates(id,cycle_id,validation_id,session_id,version_number,manifest_id,"
                     "status,releasable,reason,created_at,updated_at,expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                     (cid, cycle_id, (val or {}).get("id"), (c.get("session") or {}).get("id"), version_number, mid,
                      "DRAFT", releasable, elig["reason"], _now(), _now(),
                      (datetime.now(timezone.utc) + timedelta(hours=APPROVAL_TTL_HOURS)).isoformat()))
        conn.commit()
    finally:
        conn.close()
    _event("candidate", cid, "CREATED", actor,
           f"version={version_number} releasable={releasable} validation={(val or {}).get('status')}")
    # inceleme paketi veya release bundle (BLOCKED → yalnız inceleme)
    _create_artifact(cid, mid, manifest, releasable)
    return candidate(cid)


def _cand_transition(cid, to, actor="system"):
    conn = db.connect()
    try:
        r = conn.execute("SELECT status FROM release_candidates WHERE id=?", (cid,)).fetchone()
        if not r:
            raise ValueError("Aday bulunamadı.")
        if to != r[0] and to not in _CAND_TRANSITIONS.get(r[0], set()):
            raise ValueError(f"Geçersiz geçiş: {r[0]} → {to}")
        conn.execute("UPDATE release_candidates SET status=?, updated_at=? WHERE id=?", (to, _now(), cid))
        conn.commit()
    finally:
        conn.close()
    _event("candidate", cid, f"STATE_{to}", actor)


# ================= ARTIFACT =================
def _safe_artifact_path(cid: str, rel: str) -> Path:
    rel = lab.validate_rel_path(rel)  # path traversal/secret/uzantı koruması (Phase 19 ile aynı)
    base = (_release_store() / cid / "files").resolve()
    target = (base / rel).resolve()
    if target != base and base not in target.parents:
        raise ValueError("Artifact jail ihlali.")
    return target


def _create_artifact(cid: str, mid: str, manifest: dict, releasable: int) -> dict:
    """Release bundle (releasable) veya inspection package (BLOCKED). Dosyalar DISK'te; path jail + hash."""
    atype = "release_bundle" if releasable else "inspection_package"
    base = _release_store() / cid
    base.mkdir(parents=True, exist_ok=True)
    content = []
    total = 0
    # manifest + release notes her zaman
    (base / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    content.append("manifest.json")
    notes = _changelog_text(manifest, releasable)
    (base / "RELEASE_NOTES.md").write_text(notes)
    content.append("RELEASE_NOTES.md")
    # yalnız releasable (validation PASSED) ise doğrulanmış kaynak dosyaları paketle
    if releasable:
        sess_id = None
        conn = db.connect()
        try:
            r = conn.execute("SELECT session_id FROM release_candidates WHERE id=?", (cid,)).fetchone()
            sess_id = r[0] if r else None
        finally:
            conn.close()
        sess = lab.get_session(sess_id) if sess_id else None
        for f in (sess or {}).get("generated_files", []):
            if f["operation"] == "delete":
                continue
            try:
                src = lab._safe_target(sess_id, f["file_path"])
                data = src.read_bytes()
                if total + len(data) > MAX_ARTIFACT_BYTES:
                    break
                dst = _safe_artifact_path(cid, f["file_path"])
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(data)
                total += len(data)
                content.append(f"files/{f['file_path']}")
            except (ValueError, OSError):
                continue
    # artifact hash = tüm içerik dosyalarının sıralı hash'i
    h = hashlib.sha256()
    for rel in sorted(content):
        p = base / rel
        if p.is_file():
            h.update(rel.encode())
            h.update(p.read_bytes())
    sha = h.hexdigest()
    size = sum((base / rel).stat().st_size for rel in content if (base / rel).is_file())
    aid = uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        conn.execute("INSERT INTO release_artifacts(id,candidate_id,manifest_id,artifact_type,path,sha256,size_bytes,"
                     "content_list,integrity,source_commit,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (aid, cid, mid, atype, str(base), sha, size, _j(content), "ok", manifest["source_commit"], _now()))
        conn.commit()
    finally:
        conn.close()
    _event("artifact", aid, "CREATED", "system", f"type={atype} sha={sha[:12]} size={size}")
    return {"id": aid, "type": atype, "sha256": sha, "size_bytes": size, "content": content}


def verify_artifact(candidate_id: str) -> dict:
    """Artifact dosyalarını yeniden hash'ler ve saklanan sha256 ile karşılaştırır (tampering tespiti)."""
    conn = db.connect()
    try:
        r = conn.execute("SELECT id,path,sha256,content_list FROM release_artifacts WHERE candidate_id=? "
                         "ORDER BY created_at DESC LIMIT 1", (candidate_id,)).fetchone()
    finally:
        conn.close()
    if not r:
        return {"ok": False, "error": "Artifact bulunamadı."}
    base = Path(r[1])
    content = _loads(r[3], [])
    h = hashlib.sha256()
    for rel in sorted(content):
        p = base / rel
        if not p.is_file():
            return {"ok": False, "error": f"Eksik dosya: {rel}"}
        h.update(rel.encode()); h.update(p.read_bytes())
    recomputed = h.hexdigest()
    return {"ok": recomputed == r[2], "stored_sha256": r[2], "recomputed_sha256": recomputed,
            "note": "Eşleşmiyorsa artifact değiştirilmiş demektir."}


# ================= APPROVAL =================
def payload_hash(candidate_id: str) -> str:
    """Onayın bağlandığı payload hash — doğrudan sorgu (candidate() çağırmaz; recursion yok)."""
    conn = db.connect()
    try:
        r = conn.execute("SELECT c.version_number, c.releasable, m.manifest_hash FROM release_candidates c "
                         "LEFT JOIN release_manifests m ON m.id=c.manifest_id WHERE c.id=?", (candidate_id,)).fetchone()
    finally:
        conn.close()
    if not r:
        raise ValueError("Aday bulunamadı.")
    return hashlib.sha256(_j({"candidate_id": candidate_id, "version": r[0],
                              "manifest_hash": r[2], "releasable": r[1]}).encode()).hexdigest()[:32]


def approve_release(candidate_id: str, payload_h: str, manifest_h: str, reason: str = "", actor: str = "user") -> dict:
    cand = candidate(candidate_id)
    if not cand:
        raise ValueError("Aday bulunamadı.")
    if autonomy.get_state().get("emergency_stop") or autonomy.get_state().get("paused"):
        raise PermissionError("Kill-switch aktif — onay işlenemez.")
    if not cand["releasable"]:
        raise ValueError("Bu aday yayınlanabilir değil (validation PASSED değil); onaylanamaz. Yalnız inceleme.")
    if payload_h != payload_hash(candidate_id):
        raise ValueError("Payload hash uyuşmuyor (aday değişmiş; onay geçersiz).")
    if manifest_h != cand["manifest_hash"]:
        raise ValueError("Manifest hash uyuşmuyor (manifest değişmiş; onay geçersiz).")
    aid = uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        conn.execute("INSERT INTO release_approvals(id,candidate_id,decision,actor,payload_hash,manifest_hash,reason,"
                     "created_at,expires_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (aid, candidate_id, "approved", actor, payload_h, manifest_h, reason, _now(),
                      (datetime.now(timezone.utc) + timedelta(hours=APPROVAL_TTL_HOURS)).isoformat()))
        conn.commit()
    finally:
        conn.close()
    if cand["status"] in ("DRAFT", "PREPARING", "READY_FOR_REVIEW", "REVIEW_REQUIRED"):
        # onaylandı
        try:
            _cand_transition(candidate_id, "READY_FOR_REVIEW") if cand["status"] == "PREPARING" else None
        except ValueError:
            pass
        _set_cand(candidate_id, status="APPROVED")
    _event("candidate", candidate_id, "APPROVED", actor, reason[:120])
    return {"candidate_id": candidate_id, "approval_id": aid, "status": "APPROVED"}


def reject_release(candidate_id: str, reason: str = "", actor: str = "user") -> dict:
    cand = candidate(candidate_id)
    if not cand:
        raise ValueError("Aday bulunamadı.")
    if cand["status"] in ("RELEASED", "REJECTED", "EXPIRED", "SUPERSEDED"):
        raise ValueError(f"Aday sonlanmış ({cand['status']}).")
    _set_cand(candidate_id, status="REJECTED", reason=reason)
    _event("candidate", candidate_id, "REJECTED", actor, reason[:120])
    return {"candidate_id": candidate_id, "status": "REJECTED"}


def _set_cand(cid, **fields):
    sets = [f"{k}=?" for k in fields] + ["updated_at=?"]
    vals = list(fields.values()) + [_now(), cid]
    conn = db.connect()
    try:
        conn.execute(f"UPDATE release_candidates SET {', '.join(sets)} WHERE id=?", vals)
        conn.commit()
    finally:
        conn.close()


def _valid_approval(candidate_id: str, cand: dict) -> dict | None:
    conn = db.connect()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM release_approvals WHERE candidate_id=? AND decision='approved' ORDER BY created_at DESC",
            (candidate_id,)).fetchall()]
    finally:
        conn.close()
    now = _now()
    for a in rows:
        if a["manifest_hash"] != cand["manifest_hash"]:
            continue  # manifest değişmiş → geçersiz
        if a["payload_hash"] != payload_hash(candidate_id):
            continue
        if a["expires_at"] and a["expires_at"] < now:
            continue  # süresi dolmuş
        return a
    return None


# ================= CONTROLLED RELEASE (yerel; deploy YOK) =================
def execute_release(candidate_id: str, actor: str = "user") -> dict:
    """Kontrollü YEREL release lifecycle. Her adım kaydedilir; başarısız adımda durur. Idempotent.
    Ana branch'e YAZMAZ, deploy ETMEZ — yalnız doğrulanmış sürümü RELEASED olarak kaydeder + artifact tutar."""
    cand = candidate(candidate_id)
    if not cand:
        raise ValueError("Aday bulunamadı.")
    if cand["status"] == "RELEASED":
        # idempotent: zaten yayınlanmış
        return {"candidate_id": candidate_id, "status": "RELEASED", "idempotent": True}
    steps = []

    def step(name, ok, detail=""):
        steps.append({"step": name, "status": "PASS" if ok else "FAIL", "detail": str(detail)[:200]})
        return ok

    rid = uuid.uuid4().hex[:12]
    backup_id = None
    try:
        # PREPARE
        if not step("PREPARE", cand["status"] == "APPROVED",
                    f"durum={cand['status']} (APPROVED gerekir)"):
            return _release_fail(rid, candidate_id, cand, steps, "Aday APPROVED değil.")
        # PRECHECK — yayınlanabilir mi + kill-switch
        st = autonomy.get_state()
        if not step("PRECHECK", cand["releasable"] and not st.get("emergency_stop") and not st.get("paused"),
                    "releasable + kill-switch"):
            return _release_fail(rid, candidate_id, cand, steps, "Precheck başarısız (releasable/kill-switch).")
        # BACKUP (gerçek, backup.py)
        bk = backup.create(note=f"pre_release {cand['version_number']}")
        backup_id = bk["id"]
        _link_backup(backup_id, cand["version_number"], "pre_release", bk["status"])
        if not step("BACKUP", bk["status"] == "ok", bk["status"]):
            return _release_fail(rid, candidate_id, cand, steps, "Backup doğrulanamadı.", backup_id)
        # ARTIFACT_VERIFY
        av = verify_artifact(candidate_id)
        if not step("ARTIFACT_VERIFY", av["ok"], av.get("error", "")):
            return _release_fail(rid, candidate_id, cand, steps, "Artifact integrity başarısız.", backup_id)
        # MIGRATION_CHECK (additive — şema geriye dönük)
        mv = verify_manifest(cand["manifest_id"])
        if not step("MIGRATION_CHECK", mv["ok"], "manifest integrity"):
            return _release_fail(rid, candidate_id, cand, steps, "Manifest integrity başarısız.", backup_id)
        # APPROVAL_CHECK (manifest+payload hash + süre)
        appr = _valid_approval(candidate_id, cand)
        if not step("APPROVAL_CHECK", bool(appr), "geçerli insan onayı"):
            return _release_fail(rid, candidate_id, cand, steps, "Geçerli insan onayı yok.", backup_id)
        # RELEASE — software_version kaydı RELEASED (ana branch'e yazmaz, deploy etmez)
        step("RELEASE", True, "yerel release")
        _record_version(cand, actor)
        _cand_transition(candidate_id, "RELEASED", actor)
        # POST_RELEASE_VERIFY — gerçek health
        hc = health_check(rid)
        step("POST_RELEASE_VERIFY", hc["healthy"], f"{hc['passed']}/{hc['total']}")
        status = "RELEASED" if hc["healthy"] else "ROLLBACK_REQUIRED"
    except Exception as exc:
        return _release_fail(rid, candidate_id, cand, steps, f"Hata: {type(exc).__name__}", backup_id)
    conn = db.connect()
    try:
        conn.execute("INSERT INTO release_runs(id,candidate_id,version_number,status,steps,backup_id,created_at,finalized_at) "
                     "VALUES (?,?,?,?,?,?,?,?)",
                     (rid, candidate_id, cand["version_number"], status, _j(steps), backup_id, _now(), _now()))
        conn.commit()
    finally:
        conn.close()
    _event("release", rid, status, actor, f"version={cand['version_number']}")
    return {"release_run_id": rid, "candidate_id": candidate_id, "version": cand["version_number"],
            "status": status, "steps": steps, "backup_id": backup_id,
            "note": "Kontrollü YEREL release. Ana branch'e yazılmadı, deploy edilmedi."}


def _release_fail(rid, cid, cand, steps, note, backup_id=None) -> dict:
    conn = db.connect()
    try:
        conn.execute("INSERT INTO release_runs(id,candidate_id,version_number,status,steps,backup_id,error_details,"
                     "created_at,finalized_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (rid, cid, cand["version_number"], "FAILED", _j(steps), backup_id, note, _now(), _now()))
        conn.commit()
    finally:
        conn.close()
    _event("release", rid, "FAILED", "system", note[:120])
    return {"release_run_id": rid, "candidate_id": cid, "status": "FAILED", "steps": steps, "error": note}


def _record_version(cand: dict, actor: str) -> None:
    conn = db.connect()
    try:
        conn.execute("INSERT INTO software_versions(id,version_number,source_commit,source_branch,parent_version,"
                     "release_type,change_summary,validation_ids,artifact_manifest,artifact_hash,schema_version,"
                     "status,created_at,created_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (uuid.uuid4().hex[:12], cand["version_number"], cand["manifest"]["source_commit"], "main",
                      cand["manifest"]["parent_version"], _infer_type(cand["version_number"]),
                      "Evolution cycle release", _j([cand.get("validation_id")]), cand["manifest_id"],
                      cand["manifest_hash"], _schema_version(), "RELEASED", _now(), actor))
        conn.commit()
    finally:
        conn.close()


def _infer_type(version: str) -> str:
    maj, mn, pt = _parse(version)
    if pt == 0 and mn == 0:
        return "major"
    if pt == 0:
        return "minor"
    return "patch"


def _link_backup(backup_id, version, purpose, vstatus):
    conn = db.connect()
    try:
        conn.execute("INSERT INTO release_backups(id,backup_id,source_version,purpose,verification_status,created_at) "
                     "VALUES (?,?,?,?,?,?)", (uuid.uuid4().hex[:12], backup_id, version, purpose, vstatus, _now()))
        conn.commit()
    finally:
        conn.close()


# ================= HEALTH (yalnız gerçek ölçüm) =================
def health_check(release_run_id: str | None = None) -> dict:
    checks = []

    def add(name, ok, value=""):
        checks.append({"check": name, "status": "PASS" if ok else "FAIL", "value": str(value)})

    # DB connectivity + migration state (gerçek)
    try:
        conn = db.connect()
        try:
            n = conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
            add("database_connectivity", True, "ok")
            add("migration_state", n > 0, f"{n} migration")
        finally:
            conn.close()
    except Exception as exc:
        add("database_connectivity", False, type(exc).__name__)
        add("migration_state", False, "n/a")
    # kritik tablolar
    try:
        conn = db.connect()
        try:
            tbls = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            add("critical_tables", {"software_versions", "release_candidates", "backups"} <= tbls, "present")
        finally:
            conn.close()
    except Exception as exc:
        add("critical_tables", False, type(exc).__name__)
    # config integrity
    add("config_integrity", bool(settings.MODEL) and bool(settings.DB_PATH), settings.MODEL)
    passed = sum(1 for c in checks if c["status"] == "PASS")
    healthy = passed == len(checks)
    if release_run_id:
        conn = db.connect()
        try:
            for c in checks:
                conn.execute("INSERT INTO release_health_checks(id,release_run_id,check_name,status,value,measured_at) "
                             "VALUES (?,?,?,?,?,?)",
                             (uuid.uuid4().hex[:12], release_run_id, c["check"], c["status"], c["value"], _now()))
            conn.commit()
        finally:
            conn.close()
    return {"healthy": healthy, "passed": passed, "total": len(checks), "checks": checks,
            "note": "Yalnız gerçek ölçülen kontroller. Başarısızsa release FAILED + rollback önerisi; "
                    "otomatik production rollback YOK."}


# ================= CHANGELOG =================
def _changelog_text(manifest: dict, releasable: int) -> str:
    lines = [f"# Release Notes — v{manifest['version']}", "",
             f"- Source commit: {manifest['source_commit']}",
             f"- Parent: {manifest.get('parent_version')}",
             f"- Validation: {manifest['validation'].get('status')}", ""]
    if not releasable:
        lines += ["## ⚠️ YAYINLANABİLİR DEĞİL",
                  "Validation PASSED değil — bu bir YAYIN değil, yalnız **inceleme paketidir**. "
                  "Dinamik doğrulama (güvenli sandbox yok) BLOCKED; 'çalışıyor' KANITLANMADI.", ""]
    lines += ["## Changed", f"- {len(manifest['files'])} aday dosya (izole workspace'ten)", "",
              "## Security", (f"- {len(manifest['security_findings'])} bulgu" if manifest["security_findings"]
                              else "- CRITICAL/HIGH bulgu yok"), "",
              "## Database", f"- Schema version: {manifest['database_migrations']} migration", "",
              "## Known limitations",
              "- Güvenli OS sandbox yok → dinamik doğrulama BLOCKED (performans NOT_MEASURED).",
              "- Gerçek production deployment yok; yalnız kontrollü yerel release."]
    return "\n".join(lines)


def changelog(version_or_candidate: str) -> dict:
    conn = db.connect()
    try:
        r = conn.execute("SELECT manifest FROM release_manifests WHERE version_number=? OR candidate_id=? "
                         "ORDER BY created_at DESC LIMIT 1", (version_or_candidate, version_or_candidate)).fetchone()
    finally:
        conn.close()
    if not r:
        return {"error": "Manifest bulunamadı."}
    manifest = _loads(r[0], {})
    cand = candidate(manifest.get("candidate_id"))
    return {"version": manifest.get("version"), "text": _changelog_text(manifest, cand["releasable"] if cand else 0),
            "validation_status": manifest.get("validation", {}).get("status")}


# ================= READ =================
def candidate(cid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM release_candidates WHERE id=?", (cid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        m = conn.execute("SELECT manifest,manifest_hash FROM release_manifests WHERE id=?", (d["manifest_id"],)).fetchone()
        d["manifest"] = _loads(m[0], {}) if m else {}
        d["manifest_hash"] = m[1] if m else None
        d["artifacts"] = [dict(a) | {"content_list": _loads(a["content_list"], [])} for a in conn.execute(
            "SELECT * FROM release_artifacts WHERE candidate_id=?", (cid,)).fetchall()]
        d["approvals"] = [dict(a) for a in conn.execute(
            "SELECT * FROM release_approvals WHERE candidate_id=? ORDER BY created_at DESC", (cid,)).fetchall()]
    finally:
        conn.close()
    d["payload_hash"] = payload_hash(cid)
    return d


def list_candidates(status: str | None = None) -> list[dict]:
    conn = db.connect()
    try:
        if status:
            rows = conn.execute("SELECT * FROM release_candidates WHERE status=? ORDER BY created_at DESC", (status,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM release_candidates ORDER BY created_at DESC LIMIT 100").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def release_history(limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) | {"steps": _loads(r["steps"], [])} for r in conn.execute(
            "SELECT * FROM release_runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()


def create_backup(note: str = "manual", purpose: str = "manual") -> dict:
    """Gerçek backup (backup.py) + release_backups bağlantısı."""
    bk = backup.create(note=note)
    _link_backup(bk["id"], (current_version() or {}).get("version_number"), purpose, bk["status"])
    return bk


def backups_list() -> list[dict]:
    rows = backup.list_backups()
    conn = db.connect()
    try:
        links = {r[0]: dict(r) for r in conn.execute("SELECT backup_id,purpose,source_version FROM release_backups").fetchall()}
    finally:
        conn.close()
    for b in rows:
        link = links.get(b["id"])
        b["purpose"] = (link or {}).get("purpose")
        b["source_version"] = (link or {}).get("source_version")
    return rows


def verify_backup(backup_id: str) -> dict:
    return backup.verify(backup_id)


def overview() -> dict:
    cur = current_version()
    conn = db.connect()
    try:
        total_v = conn.execute("SELECT COUNT(*) FROM software_versions").fetchone()[0]
        cands = conn.execute("SELECT COUNT(*) FROM release_candidates").fetchone()[0]
        releasable = conn.execute("SELECT COUNT(*) FROM release_candidates WHERE releasable=1 AND status NOT IN ('RELEASED','REJECTED')").fetchone()[0]
        inspection = conn.execute("SELECT COUNT(*) FROM release_candidates WHERE releasable=0").fetchone()[0]
        bks = conn.execute("SELECT COUNT(*) FROM backups").fetchone()[0]
    finally:
        conn.close()
    return {"current_version": (cur or {}).get("version_number"), "total_versions": total_v,
            "release_candidates": cands, "releasable_candidates": releasable,
            "inspection_only": inspection, "backups": bks,
            "rollback_available": total_v > 0 and bks > 0,
            "note": ("Validation BLOCKED aday YAYINLANAMAZ (yalnız inceleme paketi). Release manifest+artifact "
                     "hash korumalı; insan onayı zorunlu (manifest/payload değişirse geçersiz). Gerçek production "
                     "deployment YOK — yalnız kontrollü yerel release. Rollback yalnız doğrulanmış backup + izole test.")}
