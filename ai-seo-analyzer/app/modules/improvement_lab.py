"""Phase 19 Improvement Lab — Oracle, Phase 18'de KABUL EDİLMİŞ (ACCEPTED) fırsatlar için
İZOLE bir çalışma alanında yerel AI (Ollama / qwen2.5:3b) ile KOD ADAYI üretir.

GÜVENLİK SINIRI (Level 3):
- Kod üretilebilir, incelenebilir, diff + statik kontrol yapılabilir.
- Ana koda YAZILMAZ, otomatik MERGE edilmez, keyfi kod ÇALIŞTIRILMAZ (varsayılan kapalı).
- Üretilen her dosya workspace'e jailed yazılır; path traversal / absolute / symlink kaçışı reddedilir.
- LLM çıktısı güvenilmez veri kabul edilir; JSON ve dosya yolları backend'de doğrulanır.
- Autonomy Manager (Phase 17) otoritesi korunur: kill-switch üstün; ai_development kapalıysa üretim yok.
- Çıktının workspace dışına veya ana branch'e ulaşmadığı yapısal olarak garanti edilir (git write yok).

Mevcut sistemler yeniden üretilmez: Opportunity (Phase 18), Autonomy (Phase 17), Ollama istemcisi,
Action Engine, Self-Model kullanılır.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
import time
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path, PurePosixPath

from .redact import clean, untrusted
from .. import db, ollama_client
from ..config import PROJECT_DIR, settings
from . import audit, autonomy, weakness_opportunity as wo

# ---- kaynak sınırları (M3 / 16GB / yerel) ----
MAX_FILES = 6
MAX_FILE_BYTES = 40_000
MAX_TOTAL_BYTES = 150_000
MAX_CONTEXT_FILES = 5
MAX_CONTEXT_CHARS = 8_000
MAX_GEN_ATTEMPTS = 2
GEN_TIMEOUT_S = 90
SESSION_TTL_DAYS = 14

# ---- path güvenliği ----
ALLOWED_EXT = {".py", ".dart", ".md", ".txt", ".json", ".yaml", ".yml", ".toml",
               ".sql", ".html", ".css", ".js", ".ts", ".cfg", ".ini", ".rst"}
FORBIDDEN_NAMES = {".env", ".env.local", ".env.production", ".env.prod", "credentials",
                   "secrets", "id_rsa", "id_ed25519", ".netrc", ".pypirc", ".htpasswd"}
FORBIDDEN_PARTS = {".git", ".ssh", ".aws", ".gnupg", ".config", "node_modules",
                   ".venv", "venv", "__pycache__"}

# statik tarama desenleri
_SECRET_PATTERNS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "private_key"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "aws_access_key"),
    (re.compile(r"(?i)\b(api[_-]?key|secret|passwd|password|token)\s*[=:]\s*['\"][^'\"]{6,}['\"]"), "hardcoded_secret"),
    (re.compile(r"ghp_[A-Za-z0-9]{20,}"), "github_token"),
    (re.compile(r"sk-[A-Za-z0-9]{20,}"), "api_secret"),
]
_DANGEROUS_PATTERNS = [
    (re.compile(r"\bos\.system\s*\("), "os_system", "critical"),
    (re.compile(r"\bsubprocess\.(run|call|Popen|check_output)\s*\("), "subprocess_exec", "critical"),
    (re.compile(r"\bos\.popen\s*\("), "os_popen", "critical"),
    (re.compile(r"\b(eval|exec)\s*\("), "dynamic_exec", "critical"),
    (re.compile(r"\b__import__\s*\("), "dynamic_import", "high"),
    (re.compile(r"\bimport\s+(socket|ftplib|telnetlib|paramiko)\b"), "network_import", "high"),
    (re.compile(r"\bshutil\.rmtree\s*\("), "recursive_delete", "high"),
    (re.compile(r"\bpickle\.loads?\s*\("), "pickle_load", "high"),
    (re.compile(r"\brm\s+-rf\b"), "shell_rm_rf", "critical"),
    (re.compile(r"\bpip\s+install\b"), "package_install", "high"),
]
# ana-repo yolu güvenlik-kritik dosyaya dokunuyorsa işaretle (modelin bunları önermesi high risk)
_SECURITY_CRITICAL_HINTS = ("autonomy", "approval", "kill", "net_security", "permission",
                            "auth", "security", "/db.py", "config.py", "requirements",
                            "pyproject", "migration", "credential", "token")

# ---- lifecycle state machine ----
STATES = ["DISCOVERED", "ANALYZING", "PLANNING", "READY_FOR_GENERATION", "GENERATING",
          "GENERATED", "STATIC_REVIEW", "REVIEW_REQUIRED", "ACCEPTED_FOR_VALIDATION",
          "REJECTED", "FAILED", "CANCELLED", "EXPIRED"]
_TRANSITIONS = {
    "DISCOVERED": {"ANALYZING", "CANCELLED", "EXPIRED"},
    "ANALYZING": {"PLANNING", "FAILED", "CANCELLED"},
    "PLANNING": {"READY_FOR_GENERATION", "FAILED", "CANCELLED"},
    "READY_FOR_GENERATION": {"GENERATING", "CANCELLED"},
    "GENERATING": {"GENERATED", "FAILED", "CANCELLED"},
    "GENERATED": {"STATIC_REVIEW", "CANCELLED"},
    "STATIC_REVIEW": {"REVIEW_REQUIRED", "FAILED"},
    "REVIEW_REQUIRED": {"ACCEPTED_FOR_VALIDATION", "REJECTED", "CANCELLED"},
    "ACCEPTED_FOR_VALIDATION": set(),
    "REJECTED": set(), "FAILED": set(), "CANCELLED": set(), "EXPIRED": set(),
}
_TERMINAL = {"ACCEPTED_FOR_VALIDATION", "REJECTED", "FAILED", "CANCELLED", "EXPIRED"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _j(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def _loads(v, default=None):
    try:
        return json.loads(v) if v else (default if default is not None else {})
    except (json.JSONDecodeError, TypeError):
        return default if default is not None else {}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


# ================= WORKSPACE KÖKÜ (DB yanında; git DIŞI, .gitignore) =================
def _workspace_root() -> Path:
    # settings.DB_PATH runtime'da (test monkeypatch dahil) okunur → testlerde tmp altında izole
    return (settings.DB_PATH.parent / "improvement-lab" / "workspaces").resolve()


def _session_dir(session_id: str) -> Path:
    return _workspace_root() / session_id / "files"


# ================= PATH GÜVENLİĞİ =================
def validate_rel_path(rel_path: str) -> str:
    """Modelin verdiği göreli yolu doğrular. Güvensizse ValueError. Güvenliyse normalize döner."""
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise ValueError("Boş dosya yolu.")
    if rel_path != rel_path.strip():
        raise ValueError("Dosya yolunda baş/son boşluk.")
    if "\x00" in rel_path:
        raise ValueError("Null byte.")
    if rel_path.startswith("~"):
        raise ValueError("Home dizini (~) reddedildi.")
    p = PurePosixPath(rel_path.replace("\\", "/"))
    if p.is_absolute() or (len(rel_path) > 1 and rel_path[1] == ":"):
        raise ValueError("Mutlak yol reddedildi.")
    parts = p.parts
    if any(part == ".." for part in parts):
        raise ValueError("Üst dizine çıkış (..) reddedildi.")
    if any(part in FORBIDDEN_PARTS for part in parts):
        raise ValueError(f"Yasaklı dizin bileşeni: {parts}")
    base = parts[-1] if parts else ""
    if base.lower() in FORBIDDEN_NAMES or base.lower().startswith(".env"):
        raise ValueError(f"Yasaklı dosya: {base}")
    ext = PurePosixPath(base).suffix.lower()
    if ext not in ALLOWED_EXT:
        raise ValueError(f"İzin verilmeyen uzantı: {ext or '(yok)'}")
    return str(p)


def _safe_target(session_id: str, rel_path: str) -> Path:
    """Workspace içinde güvenli hedef Path döner. Jail dışına (symlink dahil) çıkışta ValueError."""
    rel = validate_rel_path(rel_path)
    ws = _session_dir(session_id).resolve()
    target = (ws / rel).resolve()  # resolve() symlink'leri de çözer → kaçış burada yakalanır
    if target != ws and ws not in target.parents:
        raise ValueError("Hedef workspace dışına çıkıyor (jail ihlali).")
    return target


# ================= EVENT / AUDIT =================
def _event(session_id: str, event_type: str, actor: str = "system", detail: str = "") -> None:
    detail = clean(detail, 400)
    conn = db.connect()
    try:
        conn.execute("INSERT INTO improvement_events(session_id,event_type,actor,detail,created_at) "
                     "VALUES (?,?,?,?,?)", (session_id, event_type, actor, detail[:400], _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("learning", f"improvement_{event_type}", "improvement_session", session_id, actor, detail[:160])


# ================= AUTONOMY GATE (Phase 17 otoritesi korunur) =================
def _gate(capability: str, action: str = "recommend") -> dict:
    """Autonomy Manager kararı. ai_development kapalı / yetenek devre dışı / kill-switch → engel.
    Kod üretimi 'recommend' seviyesidir (aday üretir); kod YÜRÜTME değildir."""
    return autonomy.evaluate(capability, action=action, initiator="user", actor="user", log=True)


def _require(capability: str) -> None:
    dec = _gate(capability)
    if dec["decision"] != "ALLOW":
        raise PermissionError(
            f"Autonomy engeli ({dec['decision']}): {dec['reason']} "
            f"[{capability}]. Kod analizi/üretimi için 'ai_development' açık ve yetenek etkin olmalı.")


# ================= GIT (yalnız salt-okuma; worktree opsiyonel ve ayrı) =================
def _git_branch() -> str:
    try:
        r = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=str(PROJECT_DIR),
                           capture_output=True, text=True, timeout=5)
        return (r.stdout or "").strip() or "unknown"
    except Exception:
        return "unknown"


# ================= OPPORTUNITY ENTEGRASYONU (Phase 18) =================
def accepted_opportunities() -> list[dict]:
    """Yalnız ACCEPTED fırsatlar — geliştirme oturumu bunlar için açılabilir."""
    return wo.opportunities(status="ACCEPTED")


def _validate_opportunity(oid: str) -> dict:
    opp = wo.get_opportunity(oid)
    if not opp:
        raise ValueError("Fırsat bulunamadı.")
    if opp["status"] != "ACCEPTED":
        raise ValueError(f"Fırsat ACCEPTED değil (mevcut: {opp['status']}). Önce Phase 18'de kabul edilmeli.")
    if not (opp.get("measurable_success_criteria") or "").strip():
        raise ValueError("Fırsatın ölçülebilir başarı kriteri yok.")
    return opp


# ================= SESSION CRUD + LIFECYCLE =================
def _row(r) -> dict:
    d = dict(r)
    d["context_summary"] = _loads(d.get("context_summary"), {})
    d["diff_summary"] = _loads(d.get("diff_summary"), {})
    return d


def get_session(sid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM improvement_sessions WHERE id=?", (sid,)).fetchone()
        if not r:
            return None
        d = _row(r)
        d["generated_files"] = [_file_row(f) for f in conn.execute(
            "SELECT * FROM improvement_generated_files WHERE session_id=? ORDER BY created_at", (sid,)).fetchall()]
        d["findings"] = [dict(f) for f in conn.execute(
            "SELECT * FROM improvement_findings WHERE session_id=? ORDER BY "
            "CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END", (sid,)).fetchall()]
        ws = conn.execute("SELECT * FROM improvement_workspaces WHERE session_id=?", (sid,)).fetchone()
        d["workspace"] = dict(ws) if ws else None
        return d
    finally:
        conn.close()


def _file_row(r) -> dict:
    return dict(r)


def _get_status(sid: str) -> str | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT status FROM improvement_sessions WHERE id=?", (sid,)).fetchone()
        return r[0] if r else None
    finally:
        conn.close()


def _transition(sid: str, to: str, actor: str = "system", **fields) -> None:
    cur = _get_status(sid)
    if cur is None:
        raise ValueError("Oturum bulunamadı.")
    if to not in _TRANSITIONS.get(cur, set()):
        raise ValueError(f"Geçersiz durum geçişi: {cur} → {to}")
    sets = ["status=?", "updated_at=?"]
    vals: list = [to, _now()]
    for k, v in fields.items():
        sets.append(f"{k}=?")
        vals.append(v)
    vals.append(sid)
    conn = db.connect()
    try:
        conn.execute(f"UPDATE improvement_sessions SET {', '.join(sets)} WHERE id=?", vals)
        conn.commit()
    finally:
        conn.close()
    _event(sid, to, actor)


def _set(sid: str, **fields) -> None:
    if not fields:
        return
    sets = [f"{k}=?" for k in fields] + ["updated_at=?"]
    vals = list(fields.values()) + [_now(), sid]
    conn = db.connect()
    try:
        conn.execute(f"UPDATE improvement_sessions SET {', '.join(sets)} WHERE id=?", vals)
        conn.commit()
    finally:
        conn.close()


def create_session(opportunity_id: str, actor: str = "user") -> dict:
    """Kabul edilmiş fırsat için izole workspace + oturum oluşturur. Kod üretmez, git yazmaz."""
    opp = _validate_opportunity(opportunity_id)
    sid = uuid.uuid4().hex[:12]
    wsid = uuid.uuid4().hex[:12]
    ws_dir = _session_dir(sid)
    ws_dir.mkdir(parents=True, exist_ok=True)  # izole dizin; ana repo DIŞI değil ama git-ignore'lu
    branch = _git_branch()
    conn = db.connect()
    try:
        conn.execute("INSERT INTO improvement_sessions(id,opportunity_id,workspace_id,title,source_branch,"
                     "workspace_branch,status,model_name,generation_attempts,generated_files_count,"
                     "security_findings_count,created_at,updated_at,expires_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (sid, opportunity_id, wsid, opp["title"][:160], branch, f"oracle/lab/{sid}",
                      "DISCOVERED", settings.MODEL, 0, 0, 0, _now(), _now(),
                      (datetime.now(timezone.utc) + timedelta(days=SESSION_TTL_DAYS)).isoformat()))
        conn.execute("INSERT INTO improvement_workspaces(id,session_id,path,branch,isolated,state,created_at) "
                     "VALUES (?,?,?,?,?,?,?)",
                     (wsid, sid, str(ws_dir), f"oracle/lab/{sid}", 1, "ACTIVE", _now()))
        conn.commit()
    finally:
        conn.close()
    _event(sid, "DISCOVERED", actor, f"opportunity={opportunity_id}")
    return get_session(sid)


# ---- A) CODE ANALYSIS ENGINE ----
def _candidate_files(opp: dict) -> list[Path]:
    """Fırsatla ilgili ana-repo dosyalarını seçer (tüm repo DEĞİL). Yalnız app/modules altı + bilinen dosyalar."""
    mods_dir = PROJECT_DIR / "app" / "modules"
    names: set[str] = set()
    for wid in opp.get("source_weaknesses", []):
        w = wo.get_weakness(wid)
        if not w:
            continue
        for key in (w.get("affected_module"), w.get("affected_capability")):
            if key:
                names.add(str(key).replace(" ", "_").lower())
    for cap in opp.get("target_capabilities", []):
        if cap:
            names.add(str(cap).replace(" ", "_").lower())
    picked: list[Path] = []
    for nm in names:
        for cand in (mods_dir / f"{nm}.py", PROJECT_DIR / "app" / f"{nm}.py"):
            if cand.is_file() and cand not in picked:
                picked.append(cand)
    return picked[:MAX_CONTEXT_FILES]


def _summarize_file(path: Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {"path": path.name, "error": "okunamadı"}
    sigs = re.findall(r"^\s*(?:async\s+)?(?:def|class)\s+[\w]+.*?:", text, re.MULTILINE)
    return {"path": str(path.relative_to(PROJECT_DIR)), "size_bytes": len(text),
            "signatures": sigs[:40], "excerpt": text[:1200]}


def analyze(sid: str, actor: str = "user") -> dict:
    """İlgili dosyaları seçer ve bağlam özeti çıkarır (bounded). Autonomy gate: code_analysis."""
    s = get_session(sid)
    if not s:
        raise ValueError("Oturum bulunamadı.")
    _require("code_analysis")
    _transition(sid, "ANALYZING", actor)
    try:
        opp = wo.get_opportunity(s["opportunity_id"]) or {}
        files = _candidate_files(opp)
        total = 0
        summaries = []
        for f in files:
            sm = _summarize_file(f)
            total += sm.get("size_bytes", 0)
            if total > MAX_CONTEXT_CHARS * 3:  # bağlam bütçesi
                sm["excerpt"] = sm.get("excerpt", "")[:400]
            summaries.append(sm)
        ctx = {"opportunity_id": s["opportunity_id"], "title": opp.get("title"),
               "success_criteria": opp.get("measurable_success_criteria"),
               "selected_files": [sm["path"] for sm in summaries if "path" in sm],
               "file_count": len(summaries), "summaries": summaries,
               "context_chars": min(total, MAX_CONTEXT_CHARS * 3),
               "note": "Tüm repo modele gönderilmez; yalnız ilgili dosyalar seçildi."}
        _transition(sid, "PLANNING", actor, context_summary=_j(ctx))
        return {"session_id": sid, "status": "PLANNING", "selected_files": ctx["selected_files"],
                "file_count": len(summaries)}
    except Exception as exc:
        _transition(sid, "FAILED", actor)
        _set(sid, error_details=f"analyze: {exc}")
        raise


def plan(sid: str, actor: str = "user") -> dict:
    """Deterministik geliştirme planı (LLM değil): kapsam, kriter, mimari kurallar."""
    s = get_session(sid)
    if not s:
        raise ValueError("Oturum bulunamadı.")
    if s["status"] != "PLANNING":
        raise ValueError(f"PLANNING durumunda değil (mevcut: {s['status']}).")
    opp = wo.get_opportunity(s["opportunity_id"]) or {}
    ctx = s["context_summary"]
    ctx["plan"] = {
        "scope": opp.get("title"),
        "success_criteria": opp.get("measurable_success_criteria"),
        "target_files": ctx.get("selected_files", []),
        "architecture_rules": [
            "Mevcut modül desenini izle (FastAPI + SQLite, per-op db.connect()).",
            "Yeni migration additive olmalı; mevcut migration yeniden yazılmaz.",
            "Güvenlik/approval/autonomy/kill-switch katmanlarına dokunma.",
            "Dış AI / cloud yok; yalnız yerel.",
            "Üretilen kod yalnız workspace'te kalır; ana koda uygulanmaz.",
        ],
        "test_expectations": "Üretilen her dosya için ilgili test önerisi beklenir (gerçek sonuç değil).",
    }
    _transition(sid, "READY_FOR_GENERATION", actor, context_summary=_j(ctx))
    return {"session_id": sid, "status": "READY_FOR_GENERATION", "plan": ctx["plan"]}


# ---- C) CODE GENERATION ENGINE (yerel Ollama) ----
def _build_prompt(opp: dict, ctx: dict) -> tuple[str, str]:
    system = (
        "Sen bir yazılım geliştirme asistanısın. SADECE geçerli JSON döndür, başka metin yok. "
        "Mevcut mimariye (FastAPI + SQLite, Python) uygun, küçük ve odaklı bir kod ADAYI üret. "
        "Güvenlik katmanlarını (autonomy, approval, kill-switch) değiştirme. "
        "os.system/subprocess/eval/exec/pip install kullanma. Gizli anahtar yazma.")
    files_ctx = "\n".join(
        f"- {sm.get('path')}: {', '.join(sm.get('signatures', [])[:8])}"
        for sm in ctx.get("summaries", []) if "path" in sm)[:MAX_CONTEXT_CHARS]
    files_ctx = untrusted(files_ctx or "(ilgili dosya seçilemedi)", "dosya")
    brief = untrusted(f"{opp.get('title')}\n{opp.get('description')}", "firsat")
    user = f"""Geliştirme fırsatı ve açıklaması:
{brief}
Ölçülebilir başarı kriteri: {opp.get('measurable_success_criteria')}
İlgili mevcut dosyalar ve imzalar:
{files_ctx}

Şu JSON şemasında, en fazla {MAX_FILES} dosya üret:
{{"summary": "kısa özet", "files": [{{"path": "göreli/yol.py", "operation": "create|modify",
"rationale": "neden", "content": "tam dosya içeriği", "expected_tests": "önerilen test (çalıştırılmaz)"}}]}}
SADECE JSON döndür."""
    return system, user


def _extract_json(text: str) -> dict:
    """LLM çıktısından JSON ayıklar (güvenilmez veri). Başarısızsa ValueError."""
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", t, re.DOTALL)
    if m:
        t = m.group(1)
    else:
        i, jmax = t.find("{"), t.rfind("}")
        if i != -1 and jmax != -1 and jmax > i:
            t = t[i:jmax + 1]
    data = json.loads(t)  # json.JSONDecodeError → yakalanır
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        raise ValueError("Beklenen JSON yapısı yok ('files' listesi).")
    return data


async def generate_code(sid: str, actor: str = "user") -> dict:
    """Yerel Ollama ile kod adayı üretir, doğrular, workspace'e jailed yazar. Autonomy gate: code_generation.
    Ollama yoksa açık hata; cloud'a GEÇMEZ. LLM çıktısı güvenilmez → backend doğrular."""
    s = get_session(sid)
    if not s:
        raise ValueError("Oturum bulunamadı.")
    if s["status"] != "READY_FOR_GENERATION":
        raise ValueError(f"READY_FOR_GENERATION durumunda değil (mevcut: {s['status']}).")
    _require("code_generation")
    opp = wo.get_opportunity(s["opportunity_id"]) or {}
    ctx = s["context_summary"]
    _transition(sid, "GENERATING", actor)
    system, user = _build_prompt(opp, ctx)

    data = None
    last_err = ""
    attempts = 0
    for attempt in range(1, MAX_GEN_ATTEMPTS + 1):
        attempts = attempt
        try:
            res = await ollama_client.chat_meta(user, system=system)
        except ollama_client.OllamaError as exc:
            _set(sid, generation_attempts=attempt, error_details=f"ollama: {exc}")
            _transition(sid, "FAILED", actor)
            return {"session_id": sid, "status": "FAILED",
                    "error": f"Yerel model kullanılamıyor: {exc}", "cloud_fallback": False}
        try:
            data = _extract_json(res["text"])
            _set(sid, model_version=str(res.get("model")))
            break
        except (json.JSONDecodeError, ValueError) as exc:
            last_err = f"JSON ayrıştırma (deneme {attempt}): {exc}"
            data = None
    _set(sid, generation_attempts=attempts)

    if data is None:
        _set(sid, error_details=last_err)
        _transition(sid, "FAILED", actor)
        return {"session_id": sid, "status": "FAILED", "error": last_err}

    # doğrula + jailed yaz
    written, rejected, total_bytes = [], [], 0
    conn = db.connect()
    try:
        for f in data["files"][:MAX_FILES]:
            try:
                rel = f.get("path", "")
                op = (f.get("operation") or "create").lower()
                if op not in ("create", "modify", "delete"):
                    op = "create"
                content = f.get("content", "") if op != "delete" else ""
                if not isinstance(content, str):
                    raise ValueError("içerik string değil")
                target = _safe_target(sid, rel)  # path jail + uzantı + yasaklı kontrol
                b = content.encode("utf-8", "replace")
                if len(b) > MAX_FILE_BYTES:
                    raise ValueError(f"dosya çok büyük ({len(b)}B > {MAX_FILE_BYTES}B)")
                if total_bytes + len(b) > MAX_TOTAL_BYTES:
                    raise ValueError("toplam çıktı bütçesi aşıldı")
                if op != "delete":
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(content, encoding="utf-8")
                    total_bytes += len(b)
                fid = uuid.uuid4().hex[:12]
                conn.execute("INSERT INTO improvement_generated_files(id,session_id,file_path,operation,"
                             "rationale,target_path,size_bytes,content_hash,expected_tests,created_at) "
                             "VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (fid, sid, validate_rel_path(rel), op, str(f.get("rationale", ""))[:600],
                              str(f.get("path", ""))[:300], len(b), _sha(content),
                              str(f.get("expected_tests", ""))[:600], _now()))
                written.append({"path": validate_rel_path(rel), "operation": op, "size_bytes": len(b)})
            except (ValueError, OSError) as exc:
                rejected.append({"path": str(f.get("path", "?"))[:120], "reason": str(exc)})
        conn.commit()
    finally:
        conn.close()

    if not written:
        _set(sid, error_details=f"Hiçbir dosya doğrulamadan geçmedi. Reddedilenler: {rejected}")
        _transition(sid, "FAILED", actor)
        return {"session_id": sid, "status": "FAILED", "written": [], "rejected": rejected}

    _transition(sid, "GENERATED", actor, generated_files_count=len(written))
    return {"session_id": sid, "status": "GENERATED", "summary": str(data.get("summary", ""))[:300],
            "written": written, "rejected": rejected, "attempts": attempts,
            "note": "Üretilen kod YALNIZ izole workspace'te; ana koda uygulanmadı, çalıştırılmadı."}


# ---- D) DIFF ENGINE ----
def file_diff(sid: str, file_id: str) -> dict:
    """Üretilen tek dosya için diff. modify ise ana-repo mevcut sürümüyle; create ise tüm içerik eklenti."""
    import difflib
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM improvement_generated_files WHERE id=? AND session_id=?",
                         (file_id, sid)).fetchone()
    finally:
        conn.close()
    if not r:
        raise ValueError("Dosya bulunamadı.")
    f = dict(r)
    op = f["operation"]
    new_text = ""
    if op != "delete":
        try:
            new_text = _safe_target(sid, f["file_path"]).read_text(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            new_text = ""
    old_text = ""
    tgt = (f.get("target_path") or "").strip()
    if op in ("modify", "delete") and tgt:
        try:
            cand = (PROJECT_DIR / validate_rel_path(tgt)).resolve()
            if PROJECT_DIR.resolve() in cand.parents and cand.is_file():
                old_text = cand.read_text(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            old_text = ""
    diff = list(difflib.unified_diff(old_text.splitlines(), new_text.splitlines(),
                                     fromfile=f"a/{tgt or f['file_path']}", tofile=f"b/{f['file_path']}", lineterm=""))
    added = sum(1 for d in diff if d.startswith("+") and not d.startswith("+++"))
    removed = sum(1 for d in diff if d.startswith("-") and not d.startswith("---"))
    return {"file_id": file_id, "path": f["file_path"], "operation": op, "rationale": f["rationale"],
            "target_path": tgt, "added_lines": added, "removed_lines": removed,
            "size_bytes": f["size_bytes"], "diff": "\n".join(diff)[:20000],
            "expected_tests": f["expected_tests"]}


# ---- E) STATIC REVIEW ENGINE ----
def _flag_targets_security(target_path: str) -> bool:
    low = (target_path or "").lower()
    return any(h in low for h in _SECURITY_CRITICAL_HINTS)


def static_review(sid: str, actor: str = "user") -> dict:
    """Statik kontroller (yürütmesiz): path/yasaklı dosya/secret/tehlikeli import/güvenlik-kritik/diff/syntax.
    GEÇMEK güvenli/doğru demek DEĞİL; yalnız kaba tarama. Sonraki faz (validation) gerçek testi yapar."""
    s = get_session(sid)
    if not s:
        raise ValueError("Oturum bulunamadı.")
    if s["status"] != "GENERATED":
        raise ValueError(f"GENERATED durumunda değil (mevcut: {s['status']}).")
    _transition(sid, "STATIC_REVIEW", actor)
    findings: list[dict] = []

    def add(sev, path, line, ftype, desc, ev=""):
        findings.append({"id": uuid.uuid4().hex[:12], "severity": sev, "file_path": path,
                         "line_number": line, "finding_type": ftype, "description": desc, "evidence": ev[:200]})

    conn = db.connect()
    try:
        gfiles = [dict(r) for r in conn.execute(
            "SELECT * FROM improvement_generated_files WHERE session_id=?", (sid,)).fetchall()]
    finally:
        conn.close()

    total_lines = 0
    for gf in gfiles:
        rel = gf["file_path"]
        op = gf["operation"]
        # 1) path yeniden doğrula (savunma derinliği)
        try:
            validate_rel_path(rel)
        except ValueError as exc:
            add("critical", rel, None, "path_validation", f"Geçersiz yol: {exc}")
            continue
        # 5) güvenlik-kritik ana-repo hedefi
        if _flag_targets_security(gf.get("target_path")):
            add("high", rel, None, "security_critical_target",
                "Öneri güvenlik-kritik bir dosyayı hedefliyor (autonomy/approval/kill-switch/config/migration).",
                gf.get("target_path", ""))
        if op == "delete":
            continue
        try:
            content = _safe_target(sid, rel).read_text(encoding="utf-8", errors="replace")
        except (OSError, ValueError) as exc:
            add("high", rel, None, "read_error", f"Dosya okunamadı: {exc}")
            continue
        lines = content.splitlines()
        total_lines += len(lines)
        # 3) secret taraması
        for pat, name in _SECRET_PATTERNS:
            for i, ln in enumerate(lines, 1):
                if pat.search(ln):
                    add("critical", rel, i, "secret", f"Olası gizli bilgi: {name}", ln.strip())
        # 4) tehlikeli import/shell/exec
        for pat, name, sev in _DANGEROUS_PATTERNS:
            for i, ln in enumerate(lines, 1):
                if pat.search(ln):
                    add(sev, rel, i, "dangerous_code", f"Şüpheli/yasak kullanım: {name}", ln.strip())
        # 8) syntax (yalnız güvenli, yürütmesiz)
        ext = PurePosixPath(rel).suffix.lower()
        if ext == ".py":
            try:
                ast.parse(content)
            except SyntaxError as exc:
                add("high", rel, getattr(exc, "lineno", None), "syntax_error", f"Python sözdizim hatası: {exc.msg}")
        elif ext == ".json":
            try:
                json.loads(content)
            except json.JSONDecodeError as exc:
                add("high", rel, exc.lineno, "syntax_error", f"JSON hatası: {exc.msg}")
    # 6) diff büyüklüğü
    if total_lines > 1500:
        add("medium", None, None, "large_diff", f"Çok büyük değişiklik ({total_lines} satır) — dikkatli incele.")

    crit = sum(1 for f in findings if f["severity"] == "critical")
    syntax_bad = any(f["finding_type"] == "syntax_error" for f in findings)
    result = "STATIC_REVIEW_FAILED" if (crit or syntax_bad) else "STATIC_REVIEW_PASSED"

    conn = db.connect()
    try:
        conn.execute("DELETE FROM improvement_findings WHERE session_id=?", (sid,))
        for f in findings:
            conn.execute("INSERT INTO improvement_findings(id,session_id,severity,file_path,line_number,"
                         "finding_type,description,evidence,status,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (f["id"], sid, f["severity"], f["file_path"], f["line_number"], f["finding_type"],
                          f["description"], f["evidence"], "OPEN", _now()))
        rid = uuid.uuid4().hex[:12]
        summary = {"result": result, "findings": len(findings), "critical": crit,
                   "high": sum(1 for f in findings if f["severity"] == "high"),
                   "note": "STATIC_REVIEW_PASSED ≠ VALIDATED/PRODUCTION_READY. Gerçek test Phase 20'de."}
        conn.execute("INSERT INTO improvement_reviews(id,session_id,review_type,result,summary,created_at) "
                     "VALUES (?,?,?,?,?,?)", (rid, sid, "static", result, _j(summary), _now()))
        conn.commit()
    finally:
        conn.close()

    _transition(sid, "REVIEW_REQUIRED", actor,
                static_review_result=result, security_findings_count=len(findings))
    return {"session_id": sid, "status": "REVIEW_REQUIRED", "result": result,
            "findings_count": len(findings), "critical": crit, "findings": findings,
            "note": "Statik tarama kodun güvenli/doğru olduğunu KANITLAMAZ; insan incelemesi + Phase 20 gerekir."}


# ---- SESSION ACTIONS ----
def accept_for_validation(sid: str, actor: str = "user") -> dict:
    """Aday, Phase 20 doğrulamasına GÖNDERİLEBİLİR olarak işaretlenir. Ana branch'e MERGE DEĞİL."""
    s = get_session(sid)
    if not s:
        raise ValueError("Oturum bulunamadı.")
    if s["status"] != "REVIEW_REQUIRED":
        raise ValueError(f"REVIEW_REQUIRED durumunda değil (mevcut: {s['status']}).")
    _transition(sid, "ACCEPTED_FOR_VALIDATION", actor)
    return {"session_id": sid, "status": "ACCEPTED_FOR_VALIDATION",
            "note": "Yalnız Phase 20 doğrulamasına aday olarak kabul edildi; ana koda uygulanmadı/merge edilmedi."}


def reject(sid: str, actor: str = "user") -> dict:
    s = get_session(sid)
    if not s:
        raise ValueError("Oturum bulunamadı.")
    if s["status"] in _TERMINAL:
        raise ValueError(f"Oturum zaten sonlanmış ({s['status']}).")
    # herhangi bir aşamadan reddedilebilir
    conn = db.connect()
    try:
        conn.execute("UPDATE improvement_sessions SET status='REJECTED', updated_at=? WHERE id=?", (_now(), sid))
        conn.commit()
    finally:
        conn.close()
    _event(sid, "REJECTED", actor)
    return {"session_id": sid, "status": "REJECTED"}


def cancel(sid: str, actor: str = "user") -> dict:
    s = get_session(sid)
    if not s:
        raise ValueError("Oturum bulunamadı.")
    if s["status"] in _TERMINAL:
        raise ValueError(f"Oturum zaten sonlanmış ({s['status']}).")
    conn = db.connect()
    try:
        conn.execute("UPDATE improvement_sessions SET status='CANCELLED', updated_at=? WHERE id=?", (_now(), sid))
        conn.commit()
    finally:
        conn.close()
    _event(sid, "CANCELLED", actor)
    return {"session_id": sid, "status": "CANCELLED"}


def delete_workspace(sid: str, confirm: bool = False, actor: str = "user") -> dict:
    """Workspace dosyalarını siler. ONAY gerektirir (confirm=True). Yalnız o oturumun dizini."""
    s = get_session(sid)
    if not s:
        raise ValueError("Oturum bulunamadı.")
    if not confirm:
        raise ValueError("Workspace silme onay gerektirir (confirm=True).")
    import shutil
    ws_dir = (_workspace_root() / sid).resolve()
    root = _workspace_root()
    if root not in ws_dir.parents and ws_dir != root / sid:
        raise ValueError("Güvenlik: workspace yolu beklenen kök altında değil.")
    if ws_dir.exists():
        shutil.rmtree(ws_dir)
    conn = db.connect()
    try:
        conn.execute("UPDATE improvement_workspaces SET state='DELETED' WHERE session_id=?", (sid,))
        conn.commit()
    finally:
        conn.close()
    _event(sid, "WORKSPACE_DELETED", actor)
    return {"session_id": sid, "deleted": True}


# ---- READ / OVERVIEW ----
def list_sessions(status: str | None = None, limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        if status:
            rows = conn.execute("SELECT * FROM improvement_sessions WHERE status=? ORDER BY created_at DESC LIMIT ?",
                                (status, limit)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM improvement_sessions ORDER BY created_at DESC LIMIT ?",
                                (limit,)).fetchall()
        return [_row(r) for r in rows]
    finally:
        conn.close()


def events(sid: str, limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM improvement_events WHERE session_id=? ORDER BY id DESC LIMIT ?", (sid, limit)).fetchall()]
    finally:
        conn.close()


def overview() -> dict:
    conn = db.connect()
    try:
        by_status = {r[0]: r[1] for r in conn.execute(
            "SELECT status, COUNT(*) FROM improvement_sessions GROUP BY status").fetchall()}
        total = sum(by_status.values())
        workspaces = conn.execute("SELECT COUNT(*) FROM improvement_workspaces WHERE state='ACTIVE'").fetchone()[0]
        candidates = conn.execute("SELECT COUNT(*) FROM improvement_sessions WHERE status IN "
                                  "('GENERATED','STATIC_REVIEW','REVIEW_REQUIRED','ACCEPTED_FOR_VALIDATION')").fetchone()[0]
    finally:
        conn.close()
    st = autonomy.get_state()
    return {
        "total_sessions": total, "by_status": by_status,
        "active_workspaces": workspaces, "improvement_candidates": candidates,
        "review_required": by_status.get("REVIEW_REQUIRED", 0),
        "failed": by_status.get("FAILED", 0),
        "accepted_opportunities": len(accepted_opportunities()),
        "model": settings.MODEL,
        "ai_development_enabled": bool(st.get("ai_development")),
        "emergency_stop": bool(st.get("emergency_stop")),
        "note": ("Improvement Lab yalnız İZOLE kod ADAYI üretir. Ana koda yazmaz, merge etmez, "
                 "keyfi kod çalıştırmaz (execution varsayılan KAPALI; macOS'ta gerçek OS sandbox "
                 "garanti edilemediği için yürütme devre dışıdır). STATIC_REVIEW_PASSED ≠ VALIDATED. "
                 "Üretim için kullanıcı 'ai_development'ı açmalı; kill-switch her zaman üstündür."),
    }
