"""SEO Analyzer SQLite sema ve baglanti. Repository deseni PostgreSQL'e gecise hazir."""

from __future__ import annotations

import os
import sqlite3
import stat
from pathlib import Path

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS search_console (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    date        TEXT,
    query       TEXT,
    page        TEXT,
    clicks      INTEGER DEFAULT 0,
    impressions INTEGER DEFAULT 0,
    ctr         REAL DEFAULT 0,
    position    REAL DEFAULT 0,
    imported_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sc_query ON search_console(query);

CREATE TABLE IF NOT EXISTS analytics (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    date          TEXT,
    channel       TEXT,
    sessions      INTEGER DEFAULT 0,
    users         INTEGER DEFAULT 0,
    engagement    REAL DEFAULT 0,
    avg_duration  REAL DEFAULT 0,
    imported_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS import_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT NOT NULL,
    filename    TEXT,
    rows        INTEGER,
    created_at  TEXT NOT NULL
);

-- Taranan sayfalar (kendi site + rakipler).
CREATE TABLE IF NOT EXISTS pages (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    site                TEXT NOT NULL,          -- self | competitor
    domain              TEXT NOT NULL,
    url                 TEXT NOT NULL,
    status              INTEGER,
    redirect_to         TEXT,
    title               TEXT,
    meta_description    TEXT,
    h1                  TEXT,
    h1_count            INTEGER DEFAULT 0,
    canonical           TEXT,
    word_count          INTEGER DEFAULT 0,
    images_total        INTEGER DEFAULT 0,
    images_missing_alt  INTEGER DEFAULT 0,
    internal_links      INTEGER DEFAULT 0,
    issues              TEXT,                   -- JSON dizi
    crawled_at          TEXT NOT NULL,
    UNIQUE(url)
);
CREATE INDEX IF NOT EXISTS idx_pages_site ON pages(site);

-- Taramada bulunan baglantilar (kirik baglanti tespiti icin).
CREATE TABLE IF NOT EXISTS crawl_links (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    domain      TEXT,
    from_url    TEXT NOT NULL,
    to_url      TEXT NOT NULL,
    is_internal INTEGER DEFAULT 1,
    status      INTEGER,
    crawled_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS competitors (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    domain    TEXT NOT NULL UNIQUE,
    label     TEXT,
    added_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS content_analysis (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    url             TEXT NOT NULL,
    intent          TEXT,
    matched_queries TEXT,                       -- JSON
    score           REAL DEFAULT 0,
    suggestions     TEXT,
    analyzed_at     TEXT NOT NULL,
    UNIQUE(url)
);

CREATE TABLE IF NOT EXISTS strategy_tasks (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    category    TEXT,
    rationale   TEXT,
    data_source TEXT,
    impact      INTEGER DEFAULT 0,              -- 1-5
    effort      INTEGER DEFAULT 0,              -- 1-5
    priority    REAL DEFAULT 0,
    status      TEXT DEFAULT 'open',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS experiments (
    id          TEXT PRIMARY KEY,
    url         TEXT NOT NULL,
    area        TEXT,
    hypothesis  TEXT,
    change_date TEXT,
    baseline    TEXT,                           -- JSON (onceki metrikler)
    result      TEXT,                           -- JSON (sonraki metrikler)
    verdict     TEXT DEFAULT 'pending',         -- success | fail | inconclusive | pending
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
"""


# --- Migration altyapisi ---
# Her migration (version, DDL). Uygulananlar schema_migrations'a yazilir; tekrar calismaz.
MIGRATIONS: list[tuple[str, str]] = [
    ("001_execution_center", """
     CREATE TABLE IF NOT EXISTS seo_tasks (
        id           TEXT PRIMARY KEY,
        title        TEXT NOT NULL,
        description  TEXT,
        url          TEXT,
        keyword      TEXT,
        source       TEXT,              -- kaynak analiz (strategy/technical/content...)
        category     TEXT,
        impact       INTEGER DEFAULT 0,
        effort       INTEGER DEFAULT 0,
        priority     REAL DEFAULT 0,
        status       TEXT DEFAULT 'backlog',   -- backlog|planned|in_progress|review|completed|rejected
        agent        TEXT,
        created_at   TEXT NOT NULL,
        completed_at TEXT
     );
     CREATE TABLE IF NOT EXISTS task_evidence (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id    TEXT NOT NULL,
        kind       TEXT,
        detail     TEXT,
        data       TEXT,
        created_at TEXT NOT NULL
     );
    """),
    ("002_agent_workforce", """
     CREATE TABLE IF NOT EXISTS agent_definitions (
        key          TEXT PRIMARY KEY,
        name         TEXT NOT NULL,
        role         TEXT,
        description  TEXT,
        tools        TEXT,              -- JSON
        system_prompt TEXT,
        created_at   TEXT NOT NULL
     );
     CREATE TABLE IF NOT EXISTS agent_runs (
        id          TEXT PRIMARY KEY,
        agent_key   TEXT NOT NULL,
        task        TEXT,
        output      TEXT,
        status      TEXT,              -- running|done|error
        model       TEXT,
        duration_ms REAL,
        tokens      INTEGER,
        error       TEXT,
        created_at  TEXT NOT NULL
     );
    """),
    ("003_analysis_provenance", """
     CREATE TABLE IF NOT EXISTS analysis_log (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        source           TEXT,
        url              TEXT,
        model            TEXT,
        analysis_version TEXT,
        evidence         TEXT,
        created_at       TEXT NOT NULL
     );
    """),
    ("004_site_intelligence", """
     CREATE TABLE IF NOT EXISTS crawl_runs (
        id          TEXT PRIMARY KEY,
        domain      TEXT,
        source      TEXT,              -- crawl | sitemap
        pages       INTEGER DEFAULT 0,
        orphans     INTEGER DEFAULT 0,
        sitemap_urls INTEGER DEFAULT 0,
        note        TEXT,
        started_at  TEXT NOT NULL
     );
     CREATE TABLE IF NOT EXISTS crawl_results (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        crawl_run_id  TEXT NOT NULL,
        url           TEXT,
        status        INTEGER,
        title         TEXT,
        word_count    INTEGER DEFAULT 0,
        issues_count  INTEGER DEFAULT 0,
        depth         INTEGER,
        crawled_at    TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_cr_run ON crawl_results(crawl_run_id);
     CREATE TABLE IF NOT EXISTS sitemap_entries (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        domain        TEXT,
        loc           TEXT,
        crawl_run_id  TEXT,
        discovered_at TEXT NOT NULL
     );
    """),
    ("010_workflow_engine_backup_audit", """
     CREATE TABLE IF NOT EXISTS workflows (
        id              TEXT PRIMARY KEY,
        type            TEXT NOT NULL,       -- content_growth|technical_seo|autonomous_opportunity|cross_project
        state           TEXT NOT NULL,
        paused          INTEGER DEFAULT 0,
        input           TEXT,
        output          TEXT,
        task_ids        TEXT,
        content_ids     TEXT,
        opportunity_ids TEXT,
        agent_run_ids   TEXT,
        cross_task_ids  TEXT,
        bridge_request_id TEXT,
        correlation_id  TEXT,
        approval_required INTEGER DEFAULT 0,
        failure         TEXT,
        retry_count     INTEGER DEFAULT 0,
        created_at      TEXT NOT NULL,
        updated_at      TEXT NOT NULL,
        completed_at    TEXT
     );
     CREATE INDEX IF NOT EXISTS idx_wf_type ON workflows(type);
     CREATE INDEX IF NOT EXISTS idx_wf_state ON workflows(state);
     CREATE TABLE IF NOT EXISTS workflow_transitions (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        workflow_id TEXT NOT NULL,
        from_state  TEXT,
        to_state    TEXT,
        note        TEXT,
        actor       TEXT,
        created_at  TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_wt_wf ON workflow_transitions(workflow_id);
     CREATE TABLE IF NOT EXISTS backups (
        id          TEXT PRIMARY KEY,
        created_at  TEXT NOT NULL,
        files       TEXT,                 -- JSON [{name,size}]
        total_bytes INTEGER DEFAULT 0,
        status      TEXT,                 -- ok|error
        note        TEXT
     );
     CREATE TABLE IF NOT EXISTS audit_log (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        category    TEXT,                 -- observed|deterministic|ai|user_decision|execution|result|learning|system
        action      TEXT,
        ref_type    TEXT,
        ref_id      TEXT,
        actor       TEXT,
        detail      TEXT,
        created_at  TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_audit_ref ON audit_log(ref_type, ref_id);
    """),
    ("009_opportunities_rules_engine", """
     CREATE TABLE IF NOT EXISTS opportunities (
        id              TEXT PRIMARY KEY,
        type            TEXT,            -- quick_win|content_update|new_content|technical_fix|internal_linking|ctr_improvement|keyword_targeting|cannibalization|content_expansion
        title           TEXT NOT NULL,
        url             TEXT,
        keywords        TEXT,
        score           REAL DEFAULT 0,
        impact          INTEGER DEFAULT 0,
        effort          INTEGER DEFAULT 0,
        data_confidence TEXT,            -- low|medium|high
        evidence        TEXT,            -- JSON (skor bilesenleri + gozlemlenen veri)
        source          TEXT,
        status          TEXT DEFAULT 'inbox',  -- inbox|task_created|brief_created|dismissed
        dedup_key       TEXT,
        created_at      TEXT NOT NULL
     );
     CREATE TABLE IF NOT EXISTS automation_rules_v2 (
        id          TEXT PRIMARY KEY,
        name        TEXT NOT NULL,
        trigger     TEXT,
        conditions  TEXT,                -- JSON [{field,op,value}] + logic
        logic       TEXT DEFAULT 'AND',  -- AND|OR
        action      TEXT,
        requires_approval INTEGER DEFAULT 1,
        enabled     INTEGER DEFAULT 1,
        cooldown_sec INTEGER DEFAULT 0,
        max_exec    INTEGER DEFAULT 0,   -- 0 = sinirsiz
        exec_count  INTEGER DEFAULT 0,
        last_run    TEXT,
        created_at  TEXT NOT NULL
     );
     CREATE TABLE IF NOT EXISTS rule_runs (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        rule_id     TEXT,
        rule_name   TEXT,
        trigger     TEXT,
        matched     INTEGER DEFAULT 0,
        created     INTEGER DEFAULT 0,
        status      TEXT,
        detail      TEXT,
        created_at  TEXT NOT NULL
     );
     CREATE TABLE IF NOT EXISTS search_history (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        query       TEXT,
        results     INTEGER,
        created_at  TEXT NOT NULL
     );
    """),
    ("008_bridge_review_notifications", """
     CREATE TABLE IF NOT EXISTS cross_tasks (
        id              TEXT PRIMARY KEY,
        source_project  TEXT,            -- ai-seo-analyzer | local-ai-control-center
        target_agent    TEXT,
        task_type       TEXT,
        priority        INTEGER DEFAULT 3,
        summary         TEXT,
        status          TEXT DEFAULT 'pending',  -- pending|sent|running|done|error|offline
        result          TEXT,
        error           TEXT,
        approval_status TEXT DEFAULT 'none',     -- none|pending|approved|rejected
        dedup_key       TEXT,
        created_at      TEXT NOT NULL,
        updated_at      TEXT NOT NULL
     );
     CREATE TABLE IF NOT EXISTS notifications (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        kind        TEXT,                -- workflow_done|agent_done|agent_fail|opportunity|critical|approval|crawl_done|experiment|service_down|automation_fail
        priority    TEXT DEFAULT 'normal',  -- low|normal|high|critical
        category    TEXT,
        source      TEXT,
        title       TEXT NOT NULL,
        detail      TEXT,
        ref_type    TEXT,
        ref_id      TEXT,
        read        INTEGER DEFAULT 0,
        created_at  TEXT NOT NULL
     );
     CREATE TABLE IF NOT EXISTS strategy_learnings (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        finding     TEXT,
        category    TEXT,
        evidence    TEXT,
        confidence  TEXT,                -- low|medium|high
        created_at  TEXT NOT NULL
     );
     CREATE TABLE IF NOT EXISTS activity_feed (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        system      TEXT,
        event_type  TEXT,
        title       TEXT,
        status      TEXT,
        ref_id      TEXT,
        created_at  TEXT NOT NULL
     );
    """),
    ("007_orchestration_automation", """
     CREATE TABLE IF NOT EXISTS agent_workflows (
        id          TEXT PRIMARY KEY,
        goal        TEXT NOT NULL,
        status      TEXT DEFAULT 'running',  -- running|done|error
        steps       INTEGER DEFAULT 0,
        result      TEXT,
        created_at  TEXT NOT NULL
     );
     CREATE TABLE IF NOT EXISTS agent_workflow_steps (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        workflow_id  TEXT NOT NULL,
        step_index   INTEGER,
        agent_key    TEXT,
        task         TEXT,
        output       TEXT,
        status       TEXT,                   -- done|error|retry
        attempts     INTEGER DEFAULT 1,
        created_at   TEXT NOT NULL
     );
     CREATE TABLE IF NOT EXISTS automation_rules (
        id          TEXT PRIMARY KEY,
        name        TEXT NOT NULL,
        trigger     TEXT,                    -- seo_analysis|content_opportunity|technical_issue
        action      TEXT,                    -- create_task|create_brief
        enabled     INTEGER DEFAULT 1,
        created_at  TEXT NOT NULL
     );
     CREATE TABLE IF NOT EXISTS automation_runs (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        rule_id     TEXT,
        rule_name   TEXT,
        trigger     TEXT,
        created     INTEGER DEFAULT 0,
        detail      TEXT,
        created_at  TEXT NOT NULL
     );
    """),
    ("006_content_crawl_experiment", """
     CREATE TABLE IF NOT EXISTS content_documents (
        id          TEXT PRIMARY KEY,
        title       TEXT NOT NULL,
        keyword     TEXT,
        cluster_id  TEXT,
        url         TEXT,
        status      TEXT DEFAULT 'idea',   -- idea|brief|draft|in_review|approved|published|archived
        body        TEXT,
        seo_score   REAL DEFAULT 0,
        version     INTEGER DEFAULT 1,
        created_at  TEXT NOT NULL,
        updated_at  TEXT NOT NULL
     );
     CREATE TABLE IF NOT EXISTS content_versions (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        document_id TEXT NOT NULL,
        version     INTEGER NOT NULL,
        title       TEXT,
        body        TEXT,
        seo_score   REAL DEFAULT 0,
        note        TEXT,
        created_at  TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_cv_doc ON content_versions(document_id);
     CREATE TABLE IF NOT EXISTS crawl_jobs (
        id          TEXT PRIMARY KEY,
        domain      TEXT,
        total       INTEGER DEFAULT 0,
        done        INTEGER DEFAULT 0,
        failed      INTEGER DEFAULT 0,
        status      TEXT DEFAULT 'queued', -- queued|running|paused|done|canceled|error
        started_at  TEXT,
        finished_at TEXT,
        created_at  TEXT NOT NULL
     );
     ALTER TABLE experiments ADD COLUMN name TEXT;
     ALTER TABLE experiments ADD COLUMN keyword TEXT;
     ALTER TABLE experiments ADD COLUMN change_type TEXT;
    """),
    ("005_growth_keyword", """
     CREATE TABLE IF NOT EXISTS performance_snapshots (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        date_start  TEXT,
        date_end    TEXT,
        url         TEXT,
        query       TEXT,
        clicks      INTEGER DEFAULT 0,
        impressions INTEGER DEFAULT 0,
        ctr         REAL DEFAULT 0,
        position    REAL DEFAULT 0,
        source      TEXT,
        imported_at TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_ps_range ON performance_snapshots(date_start, date_end);
     CREATE TABLE IF NOT EXISTS keyword_clusters (
        id          TEXT PRIMARY KEY,
        label       TEXT,
        intent      TEXT,
        size        INTEGER DEFAULT 0,
        clicks      INTEGER DEFAULT 0,
        impressions INTEGER DEFAULT 0,
        created_at  TEXT NOT NULL
     );
     CREATE TABLE IF NOT EXISTS url_keywords (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        query       TEXT,
        url         TEXT,
        clicks      INTEGER DEFAULT 0,
        impressions INTEGER DEFAULT 0,
        position    REAL DEFAULT 0,
        cluster_id  TEXT,
        created_at  TEXT NOT NULL
     );
    """),
    ("011_growth_validation_calibration", """
     -- Experiment Lab: mevcut experiments tablosunu yasam dongusu + olcumle genislet
     ALTER TABLE experiments ADD COLUMN status TEXT DEFAULT 'planned';
     ALTER TABLE experiments ADD COLUMN implemented_date TEXT;
     ALTER TABLE experiments ADD COLUMN measure_start TEXT;
     ALTER TABLE experiments ADD COLUMN measure_end TEXT;
     ALTER TABLE experiments ADD COLUMN confidence TEXT;
     ALTER TABLE experiments ADD COLUMN data_quality TEXT;
     ALTER TABLE experiments ADD COLUMN decision TEXT;
     ALTER TABLE experiments ADD COLUMN lessons TEXT;
     ALTER TABLE experiments ADD COLUMN opportunity_id TEXT;
     ALTER TABLE experiments ADD COLUMN task_id TEXT;
     -- Firsat sonuc takibi (skor kalibrasyonu icin kanit; skoru otomatik degistirmez)
     CREATE TABLE IF NOT EXISTS opportunity_outcomes (
        id          TEXT PRIMARY KEY,
        opportunity_id TEXT,
        original_score REAL,
        components  TEXT,
        type TEXT, source TEXT, url TEXT, keyword TEXT,
        user_decision TEXT,
        task_id TEXT, task_completed INTEGER DEFAULT 0,
        experiment_id TEXT, implementation_verified INTEGER DEFAULT 0,
        outcome TEXT, outcome_confidence TEXT,
        time_to_outcome_days INTEGER,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_oo_opp ON opportunity_outcomes(opportunity_id);
     -- AI karar kalitesi: oneri + kullanici geri bildirimi + sonuc
     CREATE TABLE IF NOT EXISTS ai_recommendations (
        id          TEXT PRIMARY KEY,
        agent TEXT, model TEXT, task_type TEXT,
        input_summary TEXT, recommendation TEXT,
        ref_type TEXT, ref_id TEXT,
        user_action TEXT, executed INTEGER DEFAULT 0,
        outcome TEXT, feedback TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_air_agent ON ai_recommendations(agent);
     -- Yerel model degerlendirme (deterministik + sentetik senaryolar)
     CREATE TABLE IF NOT EXISTS model_evals (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        suite TEXT, test_case TEXT, expected TEXT, actual TEXT,
        passed INTEGER, error_category TEXT, model TEXT,
        duration_ms INTEGER, created_at TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_me_suite ON model_evals(suite);
     -- 30 gunluk gercek-dunya dogrulama modu
     CREATE TABLE IF NOT EXISTS growth_runs (
        id          TEXT PRIMARY KEY,
        start_date TEXT, end_date TEXT,
        baseline TEXT, status TEXT, note TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
     );
     -- Kanit-oncelikli ogrenme (surumlu, kaynakli)
     CREATE TABLE IF NOT EXISTS learning_records (
        id          TEXT PRIMARY KEY,
        version INTEGER DEFAULT 1,
        category TEXT, statement TEXT, evidence TEXT,
        source_type TEXT, confidence TEXT,
        actionable INTEGER DEFAULT 0, reviewed INTEGER DEFAULT 0,
        created_at TEXT NOT NULL
     );
     -- Kontrollu buyume dongusu calismalari
     CREATE TABLE IF NOT EXISTS cycle_runs (
        id          TEXT PRIMARY KEY,
        mode TEXT, steps TEXT, status TEXT,
        opportunities_created INTEGER DEFAULT 0,
        blocked_reason TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
     );
    """),
    ("012_incident_history", """
     -- Olay/arıza geçmişi (gözlenen gerçek olaylardan; sır/sensitive payload tutulmaz)
     CREATE TABLE IF NOT EXISTS incidents (
        id          TEXT PRIMARY KEY,
        severity    TEXT,              -- info|warning|critical
        source      TEXT,              -- lacc|ollama|database|disk|auth|workflow|agent|backup|network
        event       TEXT,              -- service_unavailable|connection_restored|...
        detail      TEXT,
        status      TEXT,              -- open|resolved
        opened_at   TEXT NOT NULL,
        resolved_at TEXT,
        duration_sec INTEGER
     );
     CREATE INDEX IF NOT EXISTS idx_inc_status ON incidents(status);
     CREATE INDEX IF NOT EXISTS idx_inc_source ON incidents(source);
    """),
    ("013_action_engine", """
     -- Birleşik AI Action Engine: öneri → plan → onay → yürütme → doğrulama → audit
     CREATE TABLE IF NOT EXISTS actions (
        id          TEXT PRIMARY KEY,
        source      TEXT,              -- seo_analyzer|growth|content_intelligence|experiment_lab|diagnostics|...
        source_id   TEXT,
        type        TEXT,              -- seo_title_update|content_draft_create|...
        title       TEXT,
        description TEXT,
        status      TEXT,              -- DISCOVERED|PLANNED|PENDING_APPROVAL|APPROVED|EXECUTING|VERIFYING|COMPLETED|...
        priority    TEXT,              -- critical|high|medium|low
        priority_score REAL DEFAULT 0,
        priority_factors TEXT,         -- JSON (açıklanabilir skor)
        risk_level  TEXT,              -- low|medium|high
        confidence  REAL DEFAULT 0,
        dedup_key   TEXT,
        payload_hash TEXT,
        payload     TEXT,              -- JSON
        context     TEXT,              -- JSON (birleştirilmiş sinyaller; kaynak kayıtları korunur)
        plan        TEXT,              -- JSON (AI planner çıktısı, doğrulanmış)
        preview     TEXT,              -- JSON (before/after/diff)
        approval    TEXT,              -- JSON (onaylayan, payload_hash, zaman)
        execution   TEXT,              -- JSON (sonuç, idempotency)
        verification TEXT,             -- JSON (VERIFIED|FAILED|PARTIAL|UNKNOWN)
        created_at  TEXT NOT NULL,
        updated_at  TEXT NOT NULL,
        expires_at  TEXT
     );
     CREATE INDEX IF NOT EXISTS idx_actions_status ON actions(status);
     CREATE INDEX IF NOT EXISTS idx_actions_dedup ON actions(dedup_key);
     CREATE INDEX IF NOT EXISTS idx_actions_source ON actions(source);
     -- Append-only olay zaman çizelgesi (sessizce değiştirilemez)
     CREATE TABLE IF NOT EXISTS action_events (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        action_id   TEXT,
        event_type  TEXT,
        actor       TEXT,
        detail      TEXT,
        created_at  TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_aevents_action ON action_events(action_id);
    """),
    ("014_project_oracle", """
     -- Project Memory Graph: ilişkisel hafıza (observed fact ≠ AI inference)
     CREATE TABLE IF NOT EXISTS memory_nodes (
        id          TEXT PRIMARY KEY,
        type        TEXT,              -- project|goal|milestone|decision|observation|opportunity|risk|action|experiment|outcome|knowledge|dependency
        title       TEXT,
        detail      TEXT,
        source      TEXT,
        source_type TEXT,              -- observed|calculated|inferred|predicted|ai_generated
        confidence  REAL DEFAULT 0,
        importance  REAL DEFAULT 0,
        tags        TEXT,
        evidence    TEXT,              -- JSON referanslar (ham veri değil)
        created_at  TEXT NOT NULL,
        last_observed TEXT,
        expires_at  TEXT
     );
     CREATE INDEX IF NOT EXISTS idx_mem_type ON memory_nodes(type);
     CREATE TABLE IF NOT EXISTS memory_edges (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        from_id     TEXT,
        rel         TEXT,              -- HAS_GOAL|HAS_RISK|HAS_DECISION|RESULTED_IN|RELATES_TO|...
        to_id       TEXT,
        confidence  REAL DEFAULT 1,
        created_at  TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_edge_from ON memory_edges(from_id);
     -- Zaman serisi metrik anlık görüntüleri (change detection baseline'ı zamanla oluşur)
     CREATE TABLE IF NOT EXISTS oracle_metric_snapshots (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        metric      TEXT,
        value       REAL,
        captured_at TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_oms_metric ON oracle_metric_snapshots(metric, captured_at);
     -- Günlük intelligence brief geçmişi
     CREATE TABLE IF NOT EXISTS oracle_briefs (
        id          TEXT PRIMARY KEY,
        day         TEXT,
        payload     TEXT,              -- JSON (bölümler + kaynak/confidence)
        created_at  TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_briefs_day ON oracle_briefs(day);
    """),
    ("015_oracle_radar_missions", """
     -- L4 Future Radar: tahmin kayıtları (observation ≠ prediction; zamanı gelince validate)
     CREATE TABLE IF NOT EXISTS oracle_predictions (
        id          TEXT PRIMARY KEY,
        type        TEXT,              -- TRAFFIC_TREND|SEO_OPPORTUNITY|CONTENT_DECAY|RANKING_RISK|TECHNICAL_RISK|EXPERIMENT_OUTCOME|GOAL_PROGRESS
        target      TEXT,
        statement   TEXT,
        horizon     TEXT,              -- short|medium|long
        method      TEXT,              -- deterministik yöntem adı
        confidence  REAL DEFAULT 0,
        evidence    TEXT,              -- JSON
        observed_baseline TEXT,        -- JSON (tahmin anındaki gerçek değer)
        assumptions TEXT,              -- JSON
        status      TEXT,              -- CREATED|ACTIVE|DUE|VALIDATING|VALIDATED|INVALIDATED|INSUFFICIENT_DATA|EXPIRED
        due_at      TEXT,
        created_at  TEXT NOT NULL,
        validated_at TEXT,
        validation_result TEXT,        -- confirmed|not_confirmed|insufficient_data
        accuracy_score REAL,
        error       TEXT
     );
     CREATE INDEX IF NOT EXISTS idx_pred_status ON oracle_predictions(status);
     CREATE INDEX IF NOT EXISTS idx_pred_due ON oracle_predictions(due_at);
     -- L6 Mission Control: hedef-odaklı görev zinciri (execution mevcut workflow/action'da)
     CREATE TABLE IF NOT EXISTS oracle_missions (
        id          TEXT PRIMARY KEY,
        title       TEXT,
        goal        TEXT,
        description TEXT,
        source      TEXT,
        success_criteria TEXT,         -- JSON
        baseline    TEXT,              -- JSON
        target      TEXT,              -- JSON
        linked      TEXT,              -- JSON (prediction/decision/scenario/opportunities)
        priority    TEXT,
        confidence  REAL DEFAULT 0,
        progress    REAL DEFAULT 0,
        status      TEXT,              -- DRAFT|READY|ACTIVE|BLOCKED|PAUSED|COMPLETED|FAILED|CANCELLED|NEEDS_REVIEW
        created_at  TEXT NOT NULL,
        updated_at  TEXT NOT NULL,
        completed_at TEXT
     );
     CREATE INDEX IF NOT EXISTS idx_mission_status ON oracle_missions(status);
     CREATE TABLE IF NOT EXISTS oracle_mission_tasks (
        id          TEXT PRIMARY KEY,
        mission_id  TEXT,
        seq         INTEGER,
        title       TEXT,
        kind        TEXT,              -- manual|action|workflow
        ref_id      TEXT,              -- bağlı action/workflow id
        status      TEXT,              -- pending|in_progress|done|blocked|skipped
        depends_on  TEXT,              -- JSON (önce tamamlanması gereken task seq'leri)
        created_at  TEXT NOT NULL,
        updated_at  TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_mtask_mission ON oracle_mission_tasks(mission_id);
    """),
    ("016_cognitive_engine", """
     -- Phase 13 Cognitive Engine: reasoning oturumları (output contract + metrikler)
     CREATE TABLE IF NOT EXISTS cognitive_sessions (
        id          TEXT PRIMARY KEY,
        problem     TEXT,
        category    TEXT,              -- diagnostic|analytical|strategic|causal|decision|predictive|...
        tier        TEXT,              -- fast|standard|deep
        risk        TEXT,
        result      TEXT,              -- JSON (cognitive output contract)
        decision    TEXT,              -- readiness/karar özeti
        confidence  REAL,
        inference_count INTEGER DEFAULT 0,
        duration_ms INTEGER DEFAULT 0,
        fallback    INTEGER DEFAULT 0, -- LLM yerine deterministik fallback kullanıldı mı
        status      TEXT,              -- completed|partial|failed
        created_at  TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_cog_cat ON cognitive_sessions(category);
     CREATE INDEX IF NOT EXISTS idx_cog_created ON cognitive_sessions(created_at);
    """),
    ("017_self_model", """
     -- Phase 14 Self-Model: Oracle'ın kendi yetenek envanteri + maturity + dürüst performans.
     -- maturity yalnız kodun varlığına değil; test + gerçek kullanım/outcome verisine dayanır.
     CREATE TABLE IF NOT EXISTS capabilities (
        id            TEXT PRIMARY KEY,
        name          TEXT,
        category      TEXT,
        description   TEXT,
        module        TEXT,              -- uygulayan modül dosyası (ya da NULL = henüz yok)
        implementation_status TEXT,      -- implemented|declared|missing
        maturity_level INTEGER DEFAULT 0,-- 0 UNKNOWN .. 5 PROVEN
        success_rate  REAL,              -- NULL = örneklem yok (uydurma yapılmaz)
        failure_rate  REAL,
        sample_size   INTEGER DEFAULT 0,
        confidence    TEXT,              -- low|medium|high
        tools         TEXT,              -- JSON
        dependencies  TEXT,              -- JSON
        known_limitations TEXT,          -- JSON
        evidence      TEXT,              -- JSON (hesaplama kanıtı)
        last_evaluated TEXT,
        created_at    TEXT NOT NULL
     );
     CREATE TABLE IF NOT EXISTS capability_evaluations (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        capability_id TEXT NOT NULL,
        maturity_level INTEGER,
        success_rate  REAL,
        failure_rate  REAL,
        sample_size   INTEGER DEFAULT 0,
        confidence    TEXT,
        evidence      TEXT,              -- JSON
        note          TEXT,
        created_at    TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_capeval_cap ON capability_evaluations(capability_id);
     CREATE INDEX IF NOT EXISTS idx_capeval_created ON capability_evaluations(created_at);
    """),
    ("018_autonomy_manager", """
     -- Phase 17 Autonomy Manager: deterministik izin + policy + kill-switch (Action Engine önüne katman).
     -- Tekil durum (global autonomy + kill-switch flag'leri). Restart sonrası korunur (SQLite'ta).
     CREATE TABLE IF NOT EXISTS autonomy_state (
        id            INTEGER PRIMARY KEY CHECK (id = 1),
        global_level  INTEGER DEFAULT 1,   -- 0 A0..4 A4; güvenli varsayılan A1
        autonomous_execution INTEGER DEFAULT 0,
        ai_development INTEGER DEFAULT 0,
        sandbox_enabled INTEGER DEFAULT 0,
        scheduled_enabled INTEGER DEFAULT 0,
        emergency_stop INTEGER DEFAULT 0,  -- global kill-switch
        paused        INTEGER DEFAULT 0,   -- global autonomy pause
        resource_budget INTEGER DEFAULT 20,
        updated_at    TEXT,
        updated_by    TEXT
     );
     -- Yetenek bazında izin matrisi (Phase 14 capability'leri ile eşleşir).
     CREATE TABLE IF NOT EXISTS capability_permissions (
        capability_id    TEXT PRIMARY KEY,
        max_level        INTEGER DEFAULT 1,  -- bu yeteneğin erişebileceği en yüksek autonomy
        execute_policy   TEXT DEFAULT 'none',-- none|allowed|approval|sandbox
        approval_required INTEGER DEFAULT 1,
        risk_level       TEXT DEFAULT 'low',
        environment      TEXT DEFAULT 'local',
        enabled          INTEGER DEFAULT 1,
        last_modified    TEXT,
        modified_by      TEXT
     );
     -- Append-only policy/autonomy denetim kaydı.
     CREATE TABLE IF NOT EXISTS autonomy_audit (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        capability_id  TEXT,
        action_type    TEXT,
        initiator      TEXT,              -- user|autonomous|system
        requested_level INTEGER,
        current_level  INTEGER,
        decision       TEXT,              -- ALLOW|ALLOW_SANDBOX_ONLY|REQUIRE_APPROVAL|DENY|PAUSED|BUDGET_EXCEEDED
        reason         TEXT,
        approval_status TEXT,
        risk_level     TEXT,
        environment    TEXT,
        execution_id   TEXT,
        outcome        TEXT,
        verification_status TEXT,
        actor          TEXT,
        created_at     TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_autaudit_cap ON autonomy_audit(capability_id);
     CREATE INDEX IF NOT EXISTS idx_autaudit_created ON autonomy_audit(created_at);
    """),
    ("019_experience_engine", """
     -- Phase 15 Experience Engine: gerçek görev sonuçlarını episode'a + doğrulanmış derse çevirir.
     -- Memory Graph (memory_nodes) YENİDEN ÜRETİLMEZ; doğrulanan dersler oraya düğüm+kenar olarak bağlanır.
     CREATE TABLE IF NOT EXISTS oracle_episodes (
        id           TEXT PRIMARY KEY,
        source       TEXT,             -- action|cognitive|prediction|experiment|manual
        source_ref   TEXT,             -- kaynak kayıt id (dedup için)
        task         TEXT,
        context      TEXT,
        objective    TEXT,
        strategy     TEXT,             -- kullanılan reasoning/strateji
        decision     TEXT,
        action_taken TEXT,
        execution_result TEXT,
        verification_result TEXT,
        outcome      TEXT,             -- success|failure|partial|unknown|pending
        prediction   TEXT,
        actual_outcome TEXT,
        errors       TEXT,
        user_corrections TEXT,
        duration_ms  INTEGER DEFAULT 0,
        confidence   REAL,
        data         TEXT,             -- JSON (ek alanlar: evidence/missing_evidence/resource)
        created_at   TEXT NOT NULL
     );
     CREATE UNIQUE INDEX IF NOT EXISTS idx_episode_srcref ON oracle_episodes(source, source_ref);
     CREATE INDEX IF NOT EXISTS idx_episode_created ON oracle_episodes(created_at);
     CREATE TABLE IF NOT EXISTS oracle_lessons (
        id            TEXT PRIMARY KEY,
        lesson        TEXT,
        pattern_key   TEXT,            -- strateji/koşul deseni (dedup + biriktirme)
        source_episodes TEXT,         -- JSON episode id listesi
        evidence      TEXT,            -- JSON
        sample_size   INTEGER DEFAULT 0,
        confidence    REAL,
        validation_status TEXT,        -- new|reviewing|validated|insufficient_data|contradictory|archived
        contradicting_evidence TEXT,   -- JSON (korunur)
        memory_node_id TEXT,           -- doğrulanınca Memory Graph düğümü
        created_at    TEXT NOT NULL,
        last_validated TEXT
     );
     CREATE UNIQUE INDEX IF NOT EXISTS idx_lesson_pattern ON oracle_lessons(pattern_key);
     CREATE INDEX IF NOT EXISTS idx_lesson_status ON oracle_lessons(validation_status);
    """),
    ("020_behavioral_learning", """
     -- Phase 16 Behavioral Learning: hangi reasoning stratejisinin hangi koşulda daha iyi
     -- sonuç verdiğini GERÇEK outcome'lardan öğrenir. Model ağırlığı eğitimi DEĞİL; strateji
     -- SEÇİMİNİ doğrulanmış deneyimle uyarlar. Cognitive/Action/Autonomy/Experience yeniden
     -- üretilmez; yalnız koordine edilir. Kararlar immutable; adaptasyon kanıta dayalı.
     CREATE TABLE IF NOT EXISTS behavioral_strategy_registry (
        id            TEXT PRIMARY KEY,
        name          TEXT,
        description   TEXT,
        task_types    TEXT,              -- JSON (uygun kategori listesi)
        risk_compat   TEXT,              -- JSON (low|medium|high)
        compute_cost  TEXT,              -- low|medium|high
        required_evidence TEXT,          -- JSON
        required_capability TEXT,        -- Phase 14 capability id (yoksa strateji düşer)
        limitations   TEXT,              -- JSON
        available     INTEGER DEFAULT 1,
        version       TEXT,
        created_at    TEXT NOT NULL
     );
     CREATE TABLE IF NOT EXISTS behavioral_decisions (
        id            TEXT PRIMARY KEY,
        task_ref      TEXT,
        problem       TEXT,
        category      TEXT,
        risk          TEXT,
        selected_strategy TEXT,
        candidates    TEXT,              -- JSON (değerlendirilen alternatifler + gerekçe)
        reason        TEXT,
        evidence      TEXT,              -- JSON (tarihsel kanıt)
        sample_size   INTEGER DEFAULT 0,
        confidence    REAL,
        uncertainty   TEXT,
        selection_source TEXT,           -- deterministic_baseline|historical_adaptation
        autonomy_decision TEXT,
        created_at    TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_bdecision_cat ON behavioral_decisions(category);
     CREATE INDEX IF NOT EXISTS idx_bdecision_created ON behavioral_decisions(created_at);
     CREATE TABLE IF NOT EXISTS behavioral_outcomes (
        id            TEXT PRIMARY KEY,
        decision_id   TEXT,              -- opsiyonel (ilişkili karar)
        strategy      TEXT,
        category      TEXT,
        outcome       TEXT,              -- SUCCESS|FAILURE|PARTIAL|INCONCLUSIVE|PENDING|UNKNOWN
        verification_status TEXT,        -- verified|unverified|none
        duration_ms   INTEGER DEFAULT 0,
        errors        TEXT,
        user_correction INTEGER DEFAULT 0,
        evidence_quality TEXT,
        source        TEXT,              -- episode|manual
        source_ref    TEXT,
        created_at    TEXT NOT NULL
     );
     CREATE UNIQUE INDEX IF NOT EXISTS idx_boutcome_srcref ON behavioral_outcomes(source, source_ref);
     CREATE INDEX IF NOT EXISTS idx_boutcome_strat ON behavioral_outcomes(strategy, category);
     CREATE TABLE IF NOT EXISTS behavioral_adaptations (
        id            TEXT PRIMARY KEY,
        category      TEXT,
        from_behavior TEXT,
        to_behavior   TEXT,
        reason        TEXT,
        evidence      TEXT,              -- JSON
        sample_size   INTEGER DEFAULT 0,
        status        TEXT,              -- accepted|rejected|pending
        created_at    TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_badapt_cat ON behavioral_adaptations(category);
     CREATE TABLE IF NOT EXISTS behavioral_learning_events (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        event_type    TEXT,
        ref           TEXT,
        detail        TEXT,
        created_at    TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_bevent_created ON behavioral_learning_events(created_at);
    """),
    ("021_weakness_opportunity", """
     -- Phase 18 Weakness & Opportunity Engine: Oracle kendi zayıflıklarını GERÇEK verilerle
     -- (Self-Model, Experience, Behavioral, Cognitive, Action/Incident) keşfeder; kök neden
     -- araştırır; ölçülebilir geliştirme fırsatlarına çevirir. Mevcut sistemler yeniden üretilmez.
     -- Kanıtsız bulgu CONFIRMED sayılmaz; veri yoksa NOT_MEASURED/INSUFFICIENT_EVIDENCE.
     CREATE TABLE IF NOT EXISTS oracle_weaknesses (
        id            TEXT PRIMARY KEY,
        dedup_key     TEXT,              -- kategori+kaynak+hedef (tekrar taramada güncellenir)
        title         TEXT,
        description   TEXT,
        category      TEXT,              -- CAPABILITY_WEAKNESS|VALIDATION_GAP|DATA_GAP|DECISION_QUALITY|
                                         -- STRATEGY_PERFORMANCE|RELIABILITY|PERFORMANCE|SECURITY|ARCHITECTURE|OBSERVABILITY
        affected_capability TEXT,
        affected_module TEXT,
        evidence      TEXT,              -- JSON (kanıt + karşı kanıt)
        evidence_source TEXT,            -- self_model|experience|behavioral|cognitive|action|incident
        sample_size   INTEGER DEFAULT 0,
        confidence    REAL,
        severity      TEXT,              -- low|medium|high
        impact        TEXT,
        frequency     INTEGER DEFAULT 1,
        status        TEXT,              -- DETECTED|INVESTIGATING|CONFIRMED|HYPOTHESIS|INSUFFICIENT_EVIDENCE|RESOLVED|DISMISSED
        suggested_investigation TEXT,
        related_weaknesses TEXT,         -- JSON
        detected_at   TEXT NOT NULL,
        last_evaluated_at TEXT
     );
     CREATE UNIQUE INDEX IF NOT EXISTS idx_weak_dedup ON oracle_weaknesses(dedup_key);
     CREATE INDEX IF NOT EXISTS idx_weak_cat ON oracle_weaknesses(category);
     CREATE TABLE IF NOT EXISTS oracle_root_causes (
        id            TEXT PRIMARY KEY,
        weakness_id   TEXT NOT NULL,
        hypothesis    TEXT,
        explanation   TEXT,
        supporting_evidence TEXT,        -- JSON
        counter_evidence TEXT,           -- JSON
        confidence    REAL,
        additional_data_needed TEXT,
        validation_method TEXT,
        causality     TEXT DEFAULT 'not_established',
        created_at    TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_rootcause_weak ON oracle_root_causes(weakness_id);
     CREATE TABLE IF NOT EXISTS oracle_opportunities (
        id            TEXT PRIMARY KEY,
        dedup_key     TEXT,
        title         TEXT,
        description   TEXT,
        source_weaknesses TEXT,          -- JSON (weakness id listesi)
        target_capabilities TEXT,        -- JSON
        expected_benefit TEXT,
        measurable_success_criteria TEXT,
        estimated_complexity TEXT,       -- low|medium|high
        estimated_risk TEXT,
        estimated_resource_cost TEXT,
        dependencies  TEXT,              -- JSON
        recommended_phase TEXT,
        priority_score REAL,             -- NULL = UNRANKED/INSUFFICIENT_DATA
        priority_factors TEXT,           -- JSON (şeffaf hesaplama)
        confidence    REAL,
        status        TEXT,              -- PROPOSED|UNDER_REVIEW|ACCEPTED|REJECTED|DEFERRED|COMPLETED|SUPERSEDED
        investigation_action_id TEXT,    -- opsiyonel Action Engine inceleme görevi
        created_at    TEXT NOT NULL,
        updated_at    TEXT
     );
     CREATE UNIQUE INDEX IF NOT EXISTS idx_opp_dedup ON oracle_opportunities(dedup_key);
     CREATE INDEX IF NOT EXISTS idx_opp_status ON oracle_opportunities(status);
     CREATE TABLE IF NOT EXISTS oracle_weakness_scans (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        weaknesses_found INTEGER DEFAULT 0,
        opportunities_generated INTEGER DEFAULT 0,
        sources_scanned TEXT,            -- JSON
        duration_ms   INTEGER DEFAULT 0,
        created_at    TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_wscan_created ON oracle_weakness_scans(created_at);
    """),
    ("022_improvement_lab", """
     -- Phase 19 Improvement Lab: Oracle, Phase 18'de KABUL EDİLMİŞ (ACCEPTED) fırsatlar için
     -- İZOLE workspace'te yerel AI (Ollama) ile KOD ADAYI üretir. Ana koda yazmaz, merge etmez.
     -- Dosya içerikleri DISK'te (workspace) saklanır; SQLite yalnız metadata/path/hash/durum tutar.
     -- Güvenlik sınırı: kod üretilebilir; keyfi kod ÇALIŞTIRILAMAZ (varsayılan kapalı). Ana branch değişmez.
     CREATE TABLE IF NOT EXISTS improvement_sessions (
        id              TEXT PRIMARY KEY,
        opportunity_id  TEXT NOT NULL,
        workspace_id    TEXT,
        title           TEXT,
        source_branch   TEXT,              -- oturum açıldığındaki git branch (salt kayıt)
        workspace_branch TEXT,             -- izole aday branch adı (oracle/lab/<sid>); opsiyonel
        status          TEXT NOT NULL,     -- lifecycle state machine
        model_name      TEXT,
        model_version   TEXT,
        context_summary TEXT,              -- JSON (seçilen dosyalar/özet; tüm repo DEĞİL)
        generation_attempts INTEGER DEFAULT 0,
        generated_files_count INTEGER DEFAULT 0,
        diff_summary    TEXT,              -- JSON (eklenen/değişen/silinen satır özetleri)
        static_review_result TEXT,         -- NULL|STATIC_REVIEW_PASSED|STATIC_REVIEW_FAILED (VALIDATED değil)
        security_findings_count INTEGER DEFAULT 0,
        error_details   TEXT,
        created_at      TEXT NOT NULL,
        updated_at      TEXT,
        expires_at      TEXT
     );
     CREATE INDEX IF NOT EXISTS idx_impr_sess_opp ON improvement_sessions(opportunity_id);
     CREATE INDEX IF NOT EXISTS idx_impr_sess_status ON improvement_sessions(status);
     CREATE TABLE IF NOT EXISTS improvement_workspaces (
        id              TEXT PRIMARY KEY,
        session_id      TEXT NOT NULL,
        path            TEXT NOT NULL,     -- izole dosya dizini (mutlak); ana repo DIŞI değil
        branch          TEXT,
        worktree_path   TEXT,              -- git worktree yolu (opsiyonel; varsayılan yok)
        isolated        INTEGER DEFAULT 1,
        state           TEXT DEFAULT 'ACTIVE',  -- ACTIVE|DELETED
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_impr_ws_sess ON improvement_workspaces(session_id);
     CREATE TABLE IF NOT EXISTS improvement_generated_files (
        id              TEXT PRIMARY KEY,
        session_id      TEXT NOT NULL,
        file_path       TEXT NOT NULL,     -- workspace'e GÖRELİ (jailed); mutlak/.. reddedilir
        operation       TEXT,              -- create|modify|delete
        rationale       TEXT,
        target_path     TEXT,              -- modelin önerdiği ana-repo yolu (yalnız referans; YAZILMAZ)
        size_bytes      INTEGER DEFAULT 0,
        content_hash    TEXT,
        expected_tests  TEXT,              -- modelin ÖNERİSİ (gerçek test sonucu DEĞİL)
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_impr_files_sess ON improvement_generated_files(session_id);
     CREATE TABLE IF NOT EXISTS improvement_reviews (
        id              TEXT PRIMARY KEY,
        session_id      TEXT NOT NULL,
        review_type     TEXT,              -- static
        result          TEXT,              -- STATIC_REVIEW_PASSED|STATIC_REVIEW_FAILED
        summary         TEXT,              -- JSON
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_impr_rev_sess ON improvement_reviews(session_id);
     CREATE TABLE IF NOT EXISTS improvement_findings (
        id              TEXT PRIMARY KEY,
        session_id      TEXT NOT NULL,
        severity        TEXT,              -- low|medium|high|critical
        file_path       TEXT,
        line_number     INTEGER,
        finding_type    TEXT,
        description     TEXT,
        evidence        TEXT,
        status          TEXT DEFAULT 'OPEN',
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_impr_find_sess ON improvement_findings(session_id);
     CREATE TABLE IF NOT EXISTS improvement_events (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id      TEXT NOT NULL,
        event_type      TEXT,
        actor           TEXT,
        detail          TEXT,
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_impr_evt_sess ON improvement_events(session_id);
    """),
    ("023_validation_benchmark", """
     -- Phase 20 Validation & Benchmark Engine: Phase 19 kod adaylarını GÜVENLİ biçimde doğrular,
     -- mevcut sistemle karşılaştırır, ölçer. Oracle ürettiği kodun BAŞARILI olduğunu İDDİA ETMEZ;
     -- bağımsız, tekrarlanabilir, güvenli testlerle KANITLAR. Sonuç geçmişi IMMUTABLE: yeni değerlendirme
     -- yeni kayıt. Güvenli yürütme ortamı yoksa dinamik test BLOCKED; mock test gerçek gibi gösterilmez.
     CREATE TABLE IF NOT EXISTS validation_runs (
        id              TEXT PRIMARY KEY,
        session_id      TEXT NOT NULL,          -- improvement_sessions.id
        opportunity_id  TEXT,
        status          TEXT NOT NULL,          -- lifecycle state
        result_class    TEXT,                   -- APPROVE_FOR_HUMAN_REVIEW|REJECT|NEEDS_MORE_WORK|INSUFFICIENT_EVIDENCE|BLOCKED
        files_hash      TEXT,                   -- doğrulama anındaki generated_files hash özeti (değişirse geçersiz)
        source_branch   TEXT,
        source_head     TEXT,                   -- doğrulama anındaki git HEAD (host değişmedi kanıtı)
        execution_mode  TEXT,                   -- static_only|sandboxed (gerçek izolasyon varsa)
        sandbox_mechanism TEXT,                 -- none|sandbox-exec|container... (değerlendirme sonucu)
        confidence      REAL,
        report          TEXT,                   -- JSON tam rapor (immutable)
        error_details   TEXT,
        created_at      TEXT NOT NULL,
        updated_at      TEXT,
        finalized_at    TEXT
     );
     CREATE INDEX IF NOT EXISTS idx_val_sess ON validation_runs(session_id);
     CREATE INDEX IF NOT EXISTS idx_val_status ON validation_runs(status);
     CREATE TABLE IF NOT EXISTS validation_checks (
        id              TEXT PRIMARY KEY,
        validation_id   TEXT NOT NULL,
        phase           TEXT,                   -- PRECHECK|SECURITY|ENVIRONMENT
        check_id        TEXT,
        status          TEXT,                   -- PASS|FAIL|WARN|BLOCKED|SKIP
        evidence        TEXT,
        failure_reason  TEXT,
        checked_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_valchk_run ON validation_checks(validation_id);
     CREATE TABLE IF NOT EXISTS validation_test_plans (
        id              TEXT PRIMARY KEY,
        validation_id   TEXT NOT NULL,
        test_id         TEXT,
        name            TEXT,
        test_type       TEXT,                   -- STATIC|UNIT|INTEGRATION|REGRESSION|SECURITY|PERFORMANCE|RESOURCE|ACCEPTANCE
        description     TEXT,
        target          TEXT,                   -- ilgili dosya/modül
        expected        TEXT,
        success_criteria TEXT,
        risk_level      TEXT,
        requires_execution INTEGER DEFAULT 0,   -- 1 = güvenli sandbox gerektirir
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_valtp_run ON validation_test_plans(validation_id);
     CREATE TABLE IF NOT EXISTS validation_test_results (
        id              TEXT PRIMARY KEY,
        validation_id   TEXT NOT NULL,
        test_id         TEXT,
        test_type       TEXT,
        status          TEXT,                   -- PASSED|FAILED|BLOCKED|SKIPPED|ERROR
        expected        TEXT,
        actual          TEXT,
        duration_ms     INTEGER,
        evidence        TEXT,
        executed_in     TEXT,                   -- static|sandbox|none
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_valtr_run ON validation_test_results(validation_id);
     CREATE TABLE IF NOT EXISTS validation_security_findings (
        id              TEXT PRIMARY KEY,
        validation_id   TEXT NOT NULL,
        severity        TEXT,                   -- CRITICAL|HIGH|MEDIUM|LOW|INFO
        file_path       TEXT,
        line_number     INTEGER,
        finding_type    TEXT,
        description     TEXT,
        evidence        TEXT,
        waived          INTEGER DEFAULT 0,      -- istisna: audit + kullanıcı onayı gerekir
        waived_by       TEXT,
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_valsf_run ON validation_security_findings(validation_id);
     CREATE TABLE IF NOT EXISTS validation_baselines (
        id              TEXT PRIMARY KEY,
        validation_id   TEXT NOT NULL,
        metric          TEXT,
        value           REAL,                   -- NULL = NOT_MEASURED
        unit            TEXT,
        measurement_method TEXT,
        sample_size     INTEGER DEFAULT 0,
        environment     TEXT,
        confidence      REAL,
        measured_at     TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_valbl_run ON validation_baselines(validation_id);
     CREATE TABLE IF NOT EXISTS validation_benchmarks (
        id              TEXT PRIMARY KEY,
        validation_id   TEXT NOT NULL,
        category        TEXT,                   -- functional|performance|resource|reliability|regression
        metric          TEXT,
        baseline_value  REAL,
        candidate_value REAL,
        delta           REAL,
        unit            TEXT,
        sample_size     INTEGER DEFAULT 0,
        verdict         TEXT,                   -- IMPROVED|REGRESSED|UNCHANGED|INSUFFICIENT_SAMPLE|NOT_MEASURED
        measurement_env TEXT,
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_valbm_run ON validation_benchmarks(validation_id);
     CREATE TABLE IF NOT EXISTS validation_events (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        validation_id   TEXT NOT NULL,
        event_type      TEXT,
        actor           TEXT,
        detail          TEXT,
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_valev_run ON validation_events(validation_id);
    """),
    ("024_evolution_controller", """
     -- Phase 21 Evolution Controller: Oracle'ın uçtan uca gelişim döngüsünü (Weakness→Opportunity→
     -- Human Accept→Improvement→Generation→Static Review→Validation→Benchmark→Human Decision→Release
     -- Candidate) KOORDİNE eden orkestrasyon + karar katmanı. YENİ kod üretme/çalıştırma/merge/deploy
     -- yetkisi OLUŞTURMAZ — önceki fazların güvenlik sınırları ve Autonomy (Phase 17) otoritesi korunur.
     -- Geçmiş IMMUTABLE; onaylar payload/evidence hash'e bağlı; Validation BLOCKED → PASSED'a çevrilemez.
     CREATE TABLE IF NOT EXISTS evolution_cycles (
        id              TEXT PRIMARY KEY,
        opportunity_id  TEXT NOT NULL,
        improvement_session_id TEXT,
        validation_id   TEXT,
        status          TEXT NOT NULL,        -- state machine
        title           TEXT,
        source_branch   TEXT,
        paused          INTEGER DEFAULT 0,
        outcome         TEXT,                 -- documented terminal outcome (success|failure|blocked|...)
        note            TEXT,
        created_at      TEXT NOT NULL,
        updated_at      TEXT,
        finalized_at    TEXT
     );
     CREATE INDEX IF NOT EXISTS idx_evo_opp ON evolution_cycles(opportunity_id);
     CREATE INDEX IF NOT EXISTS idx_evo_status ON evolution_cycles(status);
     CREATE TABLE IF NOT EXISTS evolution_transitions (
        id              TEXT PRIMARY KEY,
        cycle_id        TEXT NOT NULL,
        from_state      TEXT,
        to_state        TEXT,
        reason          TEXT,
        evidence        TEXT,
        required_permission TEXT,
        actor           TEXT,
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_evotr_cycle ON evolution_transitions(cycle_id);
     CREATE TABLE IF NOT EXISTS evolution_blockers (
        id              TEXT PRIMARY KEY,
        cycle_id        TEXT NOT NULL,
        blocker_id      TEXT,                 -- stabil slug (dedup per cycle)
        category        TEXT,
        description     TEXT,
        source          TEXT,
        severity        TEXT,
        resolution_requirement TEXT,
        status          TEXT,                 -- OPEN|RESOLVED
        detected_at     TEXT NOT NULL,
        resolved_at     TEXT
     );
     CREATE UNIQUE INDEX IF NOT EXISTS idx_evobl_dedup ON evolution_blockers(cycle_id, blocker_id);
     CREATE TABLE IF NOT EXISTS evolution_approvals (
        id              TEXT PRIMARY KEY,
        cycle_id        TEXT NOT NULL,
        decision_type   TEXT,                 -- opportunity_accept|ai_development|human_review|validation_exception|release_candidate
        decision        TEXT,                 -- approved|rejected
        actor           TEXT,
        evidence_hash   TEXT,
        payload_hash    TEXT,                 -- onay bu hash'e bağlı; payload değişirse geçersiz
        risk_category   TEXT,                 -- normal|exception
        reason          TEXT,
        approved_at     TEXT NOT NULL,
        expires_at      TEXT
     );
     CREATE INDEX IF NOT EXISTS idx_evoap_cycle ON evolution_approvals(cycle_id);
     CREATE TABLE IF NOT EXISTS evolution_events (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        cycle_id        TEXT NOT NULL,
        event_type      TEXT,
        actor           TEXT,
        detail          TEXT,
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_evoev_cycle ON evolution_events(cycle_id);
     CREATE TABLE IF NOT EXISTS evolution_release_candidates (
        id              TEXT PRIMARY KEY,
        cycle_id        TEXT NOT NULL,
        validation_id   TEXT,
        session_id      TEXT,
        files_hash      TEXT,
        status          TEXT,                 -- PREPARED (yalnız aday; gerçek yayın YOK)
        note            TEXT,
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_evorc_cycle ON evolution_release_candidates(cycle_id);
    """),
    ("025_version_release_rollback", """
     -- Phase 22 Version/Release/Rollback: Oracle sürüm adaylarını yönetir, DEĞİŞMEZ manifest + hash ile
     -- izlenebilirlik sağlar, yayın öncesi güvenlik/onay kontrolü yapar, güvenli backup/rollback sunar.
     -- Validation BLOCKED aday YAYINLANAMAZ (yalnız inceleme paketi). Gerçek production deployment YOK;
     -- yalnız kontrollü yerel release. Ana branch'e yazmaz. Geçmiş IMMUTABLE. Mevcut backup altyapısı (backup.py) yeniden kullanılır.
     CREATE TABLE IF NOT EXISTS software_versions (
        id              TEXT PRIMARY KEY,
        version_number  TEXT NOT NULL,         -- semver MAJOR.MINOR.PATCH
        source_commit   TEXT,                  -- gerçekten mevcut olmalı
        source_branch   TEXT,
        parent_version  TEXT,
        release_type    TEXT,                  -- major|minor|patch
        change_summary  TEXT,
        included_opportunities TEXT,           -- JSON
        included_sessions TEXT,                -- JSON
        validation_ids  TEXT,                  -- JSON
        artifact_manifest TEXT,                -- manifest id
        artifact_hash   TEXT,
        schema_version  INTEGER,               -- uygulanan migration sayısı
        status          TEXT,                  -- DRAFT|RELEASED|SUPERSEDED|ROLLED_BACK
        created_at      TEXT NOT NULL,
        created_by      TEXT
     );
     CREATE UNIQUE INDEX IF NOT EXISTS idx_swver_num ON software_versions(version_number);
     CREATE TABLE IF NOT EXISTS release_candidates (
        id              TEXT PRIMARY KEY,
        cycle_id        TEXT,                  -- evolution_cycles.id
        validation_id   TEXT,
        session_id      TEXT,
        version_number  TEXT,
        manifest_id     TEXT,
        status          TEXT NOT NULL,         -- DRAFT|PREPARING|READY_FOR_REVIEW|REVIEW_REQUIRED|APPROVED|REJECTED|EXPIRED|SUPERSEDED|RELEASED
        releasable      INTEGER DEFAULT 0,     -- 0 = yalnız inceleme (validation PASSED değil)
        reason          TEXT,
        created_at      TEXT NOT NULL,
        updated_at      TEXT,
        expires_at      TEXT
     );
     CREATE INDEX IF NOT EXISTS idx_relcand_status ON release_candidates(status);
     CREATE TABLE IF NOT EXISTS release_manifests (
        id              TEXT PRIMARY KEY,
        candidate_id    TEXT,
        version_number  TEXT,
        source_commit   TEXT,
        parent_version  TEXT,
        manifest        TEXT NOT NULL,         -- deterministik JSON (immutable)
        manifest_hash   TEXT NOT NULL,         -- sha256(canonical manifest)
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_relman_cand ON release_manifests(candidate_id);
     CREATE TABLE IF NOT EXISTS release_artifacts (
        id              TEXT PRIMARY KEY,
        candidate_id    TEXT,
        manifest_id     TEXT,
        artifact_type   TEXT,                  -- release_bundle|inspection_package
        path            TEXT,                  -- disk (metadata burada, dosya DISK'te; blob DEĞİL)
        sha256          TEXT,
        size_bytes      INTEGER,
        content_list    TEXT,                  -- JSON
        integrity       TEXT,                  -- ok|failed
        source_commit   TEXT,
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_relart_cand ON release_artifacts(candidate_id);
     CREATE TABLE IF NOT EXISTS release_approvals (
        id              TEXT PRIMARY KEY,
        candidate_id    TEXT NOT NULL,
        decision        TEXT,                  -- approved|rejected
        actor           TEXT,
        payload_hash    TEXT,
        manifest_hash   TEXT,                  -- manifest değişirse onay geçersiz
        reason          TEXT,
        created_at      TEXT NOT NULL,
        expires_at      TEXT
     );
     CREATE INDEX IF NOT EXISTS idx_relappr_cand ON release_approvals(candidate_id);
     CREATE TABLE IF NOT EXISTS release_runs (
        id              TEXT PRIMARY KEY,
        candidate_id    TEXT NOT NULL,
        version_number  TEXT,
        status          TEXT,                  -- lifecycle
        steps           TEXT,                  -- JSON (her adım + sonuç)
        backup_id       TEXT,
        error_details   TEXT,
        created_at      TEXT NOT NULL,
        finalized_at    TEXT
     );
     CREATE INDEX IF NOT EXISTS idx_relrun_cand ON release_runs(candidate_id);
     CREATE TABLE IF NOT EXISTS release_backups (
        id              TEXT PRIMARY KEY,
        backup_id       TEXT NOT NULL,         -- backups.id (backup.py)
        source_version  TEXT,
        purpose         TEXT,                  -- pre_release|pre_rollback
        verification_status TEXT,
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_relbk_backup ON release_backups(backup_id);
     CREATE TABLE IF NOT EXISTS rollback_runs (
        id              TEXT PRIMARY KEY,
        from_version    TEXT,
        target_version  TEXT,
        backup_id       TEXT,
        status          TEXT,                  -- lifecycle
        steps           TEXT,                  -- JSON
        db_compatible   INTEGER,               -- 1|0; 0 = destructive → BLOCKED
        data_loss_risk  TEXT,
        isolated_test   INTEGER DEFAULT 1,     -- 1 = izole test (gerçek veri dokunulmadı)
        error_details   TEXT,
        created_at      TEXT NOT NULL,
        finalized_at    TEXT
     );
     CREATE INDEX IF NOT EXISTS idx_rbrun_target ON rollback_runs(target_version);
     CREATE TABLE IF NOT EXISTS release_health_checks (
        id              TEXT PRIMARY KEY,
        release_run_id  TEXT,
        check_name      TEXT,
        status          TEXT,                  -- PASS|FAIL|NOT_MEASURED
        value           TEXT,
        measured_at     TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_relhc_run ON release_health_checks(release_run_id);
     CREATE TABLE IF NOT EXISTS version_events (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        ref_type        TEXT,                  -- version|candidate|release|rollback|backup
        ref_id          TEXT,
        event_type      TEXT,
        actor           TEXT,
        detail          TEXT,
        created_at      TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_verev_ref ON version_events(ref_type, ref_id);
    """),
    ("026_intelligence_core", """
    -- Phase 29 Stage 1: birleşik Intelligence Decision Object (ADDITIVE). Mevcut karar kayıtları
    -- (behavioral_decisions, cognitive_sessions, ai_recommendations, oracle_episodes/lessons)
    -- KORUNUR; buradaki decision onlara SOFT LINK ile bağlanır (tablo+ref string) — mevcut veriye
    -- FK baskısı yok, geriye dönük güvenli.
    CREATE TABLE IF NOT EXISTS oracle_decisions (
        decision_id          TEXT PRIMARY KEY,
        site_id              TEXT,
        task_id              TEXT,
        created_at           TEXT NOT NULL,
        updated_at           TEXT NOT NULL,
        data_snapshot_id     TEXT,
        analysis_type        TEXT NOT NULL,
        observations         TEXT,        -- JSON list
        assumptions          TEXT,        -- JSON list
        uncertainty          TEXT,        -- text veya JSON
        opportunities        TEXT,        -- JSON list
        risks                TEXT,        -- JSON list
        proposed_actions     TEXT,        -- JSON list
        priority             REAL,
        expected_impact      TEXT,        -- text veya JSON
        confidence           REAL,        -- 0..1 veya NULL (bilinmiyorsa)
        confidence_basis     TEXT,        -- JSON: source_quality/coverage/freshness/support/verification
        approval_requirement TEXT DEFAULT 'none',
        verification_plan    TEXT,        -- JSON
        status               TEXT NOT NULL DEFAULT 'DRAFT',
        idempotency_key      TEXT UNIQUE
    );
    CREATE INDEX IF NOT EXISTS idx_odec_task ON oracle_decisions(task_id);
    CREATE INDEX IF NOT EXISTS idx_odec_site ON oracle_decisions(site_id);
    CREATE INDEX IF NOT EXISTS idx_odec_type ON oracle_decisions(analysis_type);

    CREATE TABLE IF NOT EXISTS oracle_decision_evidence (
        id                 TEXT PRIMARY KEY,
        decision_id        TEXT NOT NULL REFERENCES oracle_decisions(decision_id) ON DELETE CASCADE,
        source_type        TEXT NOT NULL,
        source_id          TEXT,
        source_timestamp   TEXT,
        source_reference   TEXT,
        evidence_text      TEXT,
        evidence_data      TEXT,          -- JSON
        provenance         TEXT NOT NULL, -- USER_PROVIDED|CONNECTED_SOURCE|SYSTEM_OBSERVATION|MODEL_INFERENCE|SEEDED_TEST|VERIFIED_OUTCOME|UNVERIFIED_OUTCOME
        confidence         REAL,
        created_at         TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_odec_ev_did ON oracle_decision_evidence(decision_id);

    CREATE TABLE IF NOT EXISTS oracle_decision_links (
        id            TEXT PRIMARY KEY,
        decision_id   TEXT NOT NULL REFERENCES oracle_decisions(decision_id) ON DELETE CASCADE,
        source_table  TEXT NOT NULL,
        source_ref    TEXT NOT NULL,
        relation      TEXT DEFAULT 'derived_from',
        created_at    TEXT NOT NULL,
        UNIQUE(decision_id, source_table, source_ref)
    );
    CREATE INDEX IF NOT EXISTS idx_odec_link_did ON oracle_decision_links(decision_id);
    """),
    ("027_knowledge_graph_seo", """
    -- Phase 29 Stage 2: mevcut memory_nodes/memory_edges KORUNUR; SEO bilgi grafiği için additive
    -- kolonlar. İkinci graph sistemi YOK. memory_edges'e provenance/evidence/soft-delete eklenir.
    ALTER TABLE memory_edges ADD COLUMN evidence TEXT;
    ALTER TABLE memory_edges ADD COLUMN provenance TEXT;
    ALTER TABLE memory_edges ADD COLUMN source_id TEXT;
    ALTER TABLE memory_edges ADD COLUMN updated_at TEXT;
    ALTER TABLE memory_edges ADD COLUMN active INTEGER DEFAULT 1;
    ALTER TABLE memory_nodes ADD COLUMN entity_id TEXT;
    ALTER TABLE memory_nodes ADD COLUMN updated_at TEXT;
    ALTER TABLE memory_nodes ADD COLUMN active INTEGER DEFAULT 1;
    CREATE INDEX IF NOT EXISTS idx_mnodes_entity ON memory_nodes(type, entity_id);
    CREATE INDEX IF NOT EXISTS idx_medges_rel ON memory_edges(rel, active);
    """),
    ("028_recommendation_lifecycle", """
    -- Phase 29 Stage 4: mevcut ai_recommendations KORUNUR; lifecycle kolonları ADDITIVE eklenir.
    -- İkinci recommendation sistemi YOK. History ve feedback ayrı (append-only) tablolar.
    ALTER TABLE ai_recommendations ADD COLUMN current_status TEXT DEFAULT 'DRAFT';
    ALTER TABLE ai_recommendations ADD COLUMN site_id TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN opportunity_id TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN decision_id TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN title TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN description TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN recommendation_type TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN target_url TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN target_keyword TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN priority TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN confidence REAL;
    ALTER TABLE ai_recommendations ADD COLUMN expected_impact TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN predicted_impact TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN actual_impact TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN implementation_effort INTEGER;
    ALTER TABLE ai_recommendations ADD COLUMN evidence TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN assumptions TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN risks TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN approval_requirement TEXT DEFAULT 'user_approval';
    ALTER TABLE ai_recommendations ADD COLUMN expires_at TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN idempotency_key TEXT;
    ALTER TABLE ai_recommendations ADD COLUMN lifecycle_version INTEGER DEFAULT 0;
    CREATE UNIQUE INDEX IF NOT EXISTS idx_airec_idem ON ai_recommendations(idempotency_key)
        WHERE idempotency_key IS NOT NULL;
    CREATE INDEX IF NOT EXISTS idx_airec_status ON ai_recommendations(current_status);

    -- Transition geçmişi (append-only; değiştirilemez). correlation_id ile idempotency.
    CREATE TABLE IF NOT EXISTS recommendation_transitions (
        id               TEXT PRIMARY KEY,
        recommendation_id TEXT NOT NULL REFERENCES ai_recommendations(id) ON DELETE CASCADE,
        previous_status  TEXT,
        new_status       TEXT NOT NULL,
        actor_type       TEXT NOT NULL,
        actor_id         TEXT,
        reason           TEXT,
        metadata         TEXT,
        correlation_id   TEXT,
        created_at       TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_rectrans_rid ON recommendation_transitions(recommendation_id);
    CREATE UNIQUE INDEX IF NOT EXISTS idx_rectrans_corr ON recommendation_transitions(recommendation_id, correlation_id)
        WHERE correlation_id IS NOT NULL;

    -- Feedback (append-only; çoklu). Kullanıcı yorumu VERİDİR, talimat değil.
    CREATE TABLE IF NOT EXISTS recommendation_feedback (
        id               TEXT PRIMARY KEY,
        recommendation_id TEXT NOT NULL REFERENCES ai_recommendations(id) ON DELETE CASCADE,
        feedback_type    TEXT NOT NULL,
        reason           TEXT,
        comment          TEXT,
        actor_type       TEXT NOT NULL,
        actor_id         TEXT,
        related_evidence TEXT,
        metadata         TEXT,
        created_at       TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_recfb_rid ON recommendation_feedback(recommendation_id);
    """),
    ("029_experience_outcome_learning", """
    -- Phase 29 Stage 5: mevcut oracle_episodes/oracle_lessons KORUNUR/genişletilir (ikinci sistem yok).
    -- is_seeded: SENTETİK (test) ile GERÇEK deneyimi KESİN ayırmak için (dürüstlük).
    ALTER TABLE oracle_episodes ADD COLUMN recommendation_id TEXT;
    ALTER TABLE oracle_episodes ADD COLUMN decision_id TEXT;
    ALTER TABLE oracle_episodes ADD COLUMN opportunity_id TEXT;
    ALTER TABLE oracle_episodes ADD COLUMN site_id TEXT;
    ALTER TABLE oracle_episodes ADD COLUMN experience_type TEXT;
    ALTER TABLE oracle_episodes ADD COLUMN outcome_status TEXT;
    ALTER TABLE oracle_episodes ADD COLUMN outcome_metrics TEXT;
    ALTER TABLE oracle_episodes ADD COLUMN measurement_window TEXT;
    ALTER TABLE oracle_episodes ADD COLUMN confounding_factors TEXT;
    ALTER TABLE oracle_episodes ADD COLUMN context_signals TEXT;
    ALTER TABLE oracle_episodes ADD COLUMN is_seeded INTEGER DEFAULT 0;
    ALTER TABLE oracle_episodes ADD COLUMN updated_at TEXT;
    CREATE INDEX IF NOT EXISTS idx_oep_rec ON oracle_episodes(recommendation_id);
    CREATE INDEX IF NOT EXISTS idx_oep_type ON oracle_episodes(experience_type, is_seeded);

    ALTER TABLE oracle_lessons ADD COLUMN lesson_type TEXT;
    ALTER TABLE oracle_lessons ADD COLUMN domain TEXT;
    ALTER TABLE oracle_lessons ADD COLUMN context_pattern TEXT;
    ALTER TABLE oracle_lessons ADD COLUMN counterexample_episodes TEXT;
    ALTER TABLE oracle_lessons ADD COLUMN applicability_conditions TEXT;
    ALTER TABLE oracle_lessons ADD COLUMN limitations TEXT;
    ALTER TABLE oracle_lessons ADD COLUMN status TEXT DEFAULT 'PROVISIONAL';
    ALTER TABLE oracle_lessons ADD COLUMN updated_at TEXT;
    ALTER TABLE oracle_lessons ADD COLUMN is_seeded INTEGER DEFAULT 0;

    -- Gerçek SEO outcome ölçümü (before/after; nedensellik seviyesi; confounders). is_seeded ayrımı.
    CREATE TABLE IF NOT EXISTS outcome_measurements (
        id                  TEXT PRIMARY KEY,
        recommendation_id   TEXT,
        episode_id          TEXT,
        target_url          TEXT,
        target_query        TEXT,
        before_metrics      TEXT,
        after_metrics       TEXT,
        measurement_window  TEXT,
        absolute_change     TEXT,
        relative_change     TEXT,
        confidence          REAL,
        data_completeness   REAL,
        confounding_factors TEXT,
        outcome_status      TEXT,
        causality_level     TEXT,
        data_source         TEXT,
        is_seeded           INTEGER DEFAULT 0,
        idempotency_key     TEXT,
        created_at          TEXT NOT NULL
    );
    CREATE UNIQUE INDEX IF NOT EXISTS idx_outm_idem ON outcome_measurements(idempotency_key)
        WHERE idempotency_key IS NOT NULL;
    CREATE INDEX IF NOT EXISTS idx_outm_rec ON outcome_measurements(recommendation_id);

    -- Öğrenme adaptasyonu kaydı (izlenebilir; kaynak episode/lesson; onay gereksinimi).
    CREATE TABLE IF NOT EXISTS learning_adaptations (
        id                  TEXT PRIMARY KEY,
        source_episode_ids  TEXT,
        source_lesson_ids   TEXT,
        parameter_scope     TEXT,
        previous_parameters TEXT,
        proposed_parameters TEXT,
        confidence          REAL,
        rationale           TEXT,
        approval_requirement TEXT DEFAULT 'user_approval',
        validation_status   TEXT DEFAULT 'PROPOSED',
        is_seeded           INTEGER DEFAULT 0,
        created_at          TEXT NOT NULL
    );
    """),
    ("030_experimentation_intelligence", """
    -- Phase 29 Stage 6: mevcut experiments KORUNUR/genişletilir (ikinci engine yok).
    ALTER TABLE experiments ADD COLUMN study_type TEXT;            -- RANDOMIZED_CONTROLLED|MATCHED_CONTROL|OBSERVATIONAL_BEFORE_AFTER
    ALTER TABLE experiments ADD COLUMN lifecycle_status TEXT DEFAULT 'DRAFT';
    ALTER TABLE experiments ADD COLUMN primary_metric TEXT;
    ALTER TABLE experiments ADD COLUMN secondary_metrics TEXT;
    ALTER TABLE experiments ADD COLUMN measurement_window TEXT;
    ALTER TABLE experiments ADD COLUMN confounding_factors TEXT;
    ALTER TABLE experiments ADD COLUMN evidence_sources TEXT;
    ALTER TABLE experiments ADD COLUMN decision_id TEXT;
    ALTER TABLE experiments ADD COLUMN episode_id TEXT;
    ALTER TABLE experiments ADD COLUMN assignment_method TEXT;
    ALTER TABLE experiments ADD COLUMN has_control INTEGER DEFAULT 0;
    ALTER TABLE experiments ADD COLUMN is_seeded INTEGER DEFAULT 0;
    ALTER TABLE experiments ADD COLUMN lifecycle_version INTEGER DEFAULT 0;
    CREATE INDEX IF NOT EXISTS idx_exp_lifecycle ON experiments(lifecycle_status);

    -- Kontrol/treatment grup atamaları (aynı birim iki grupta olamaz — uygulama katmanı + UNIQUE).
    CREATE TABLE IF NOT EXISTS experiment_groups (
        id             TEXT PRIMARY KEY,
        experiment_id  TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
        group_role     TEXT NOT NULL,     -- control | treatment
        unit_type      TEXT NOT NULL,     -- url | page_group | keyword | topic
        unit_ref       TEXT NOT NULL,
        baseline_metrics TEXT,
        created_at     TEXT NOT NULL,
        UNIQUE(experiment_id, unit_ref)   -- bir birim tek grupta
    );
    CREATE INDEX IF NOT EXISTS idx_expgrp_eid ON experiment_groups(experiment_id);

    -- Baseline/treatment ölçüm snapshot'ları (SC'den; eksik-gün/kapsam/kalite dahil). Idempotent.
    CREATE TABLE IF NOT EXISTS experiment_measurements (
        id             TEXT PRIMARY KEY,
        experiment_id  TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
        phase          TEXT NOT NULL,     -- baseline | treatment
        group_role     TEXT,              -- control | treatment | null(all)
        window_start   TEXT, window_end TEXT,
        metrics        TEXT,              -- JSON: clicks/impressions/ctr/position/days/completeness
        data_source    TEXT, data_quality TEXT, missing_days INTEGER,
        is_seeded      INTEGER DEFAULT 0,
        idempotency_key TEXT,
        created_at     TEXT NOT NULL
    );
    CREATE UNIQUE INDEX IF NOT EXISTS idx_expmeas_idem ON experiment_measurements(idempotency_key)
        WHERE idempotency_key IS NOT NULL;
    CREATE INDEX IF NOT EXISTS idx_expmeas_eid ON experiment_measurements(experiment_id);

    -- İstatistiksel değerlendirme (effect size, CI, significance, sufficiency, causality).
    CREATE TABLE IF NOT EXISTS experiment_evaluations (
        id             TEXT PRIMARY KEY,
        experiment_id  TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
        outcome        TEXT,              -- POSITIVE|NEGATIVE|NEUTRAL|INCONCLUSIVE|INSUFFICIENT_DATA
        method         TEXT,
        effect_size    TEXT, confidence_interval TEXT, significance TEXT,
        sample_size    INTEGER, mde TEXT, variance TEXT, data_sufficiency TEXT,
        causality_class TEXT,             -- OBSERVED_ASSOCIATION|MATCHED_CONTROL|RANDOMIZED
        confidence     REAL, explanation TEXT, confounding_factors TEXT,
        is_seeded      INTEGER DEFAULT 0,
        created_at     TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_expeval_eid ON experiment_evaluations(experiment_id);

    -- Lifecycle geçiş geçmişi (append-only; correlation_id idempotency).
    CREATE TABLE IF NOT EXISTS experiment_transitions (
        id             TEXT PRIMARY KEY,
        experiment_id  TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
        previous_status TEXT, new_status TEXT NOT NULL,
        actor_type     TEXT, actor_id TEXT, reason TEXT, correlation_id TEXT,
        created_at     TEXT NOT NULL
    );
    CREATE UNIQUE INDEX IF NOT EXISTS idx_exptr_corr ON experiment_transitions(experiment_id, correlation_id)
        WHERE correlation_id IS NOT NULL;
    CREATE INDEX IF NOT EXISTS idx_exptr_eid ON experiment_transitions(experiment_id);
    """),
    # Phase 29 Stage 7.1 — Content Inventory Intelligence (additive).
    # pages'e eksik envanter alanları (nullable → mevcut satırlarda "eksik veri" demek).
    # content_profiles: türetilmiş içerik profili (7.1 envanter + intent; topic/quality 7.2'de dolar).
    # page_topics: sayfa↔konu (7.2'de doldurulur; tablo şimdi additive kuruluyor).
    ("031_content_inventory", """
    ALTER TABLE pages ADD COLUMN headings TEXT;
    ALTER TABLE pages ADD COLUMN last_modified TEXT;
    ALTER TABLE pages ADD COLUMN published_at TEXT;
    ALTER TABLE pages ADD COLUMN indexable INTEGER;
    ALTER TABLE pages ADD COLUMN content_excerpt TEXT;
    ALTER TABLE pages ADD COLUMN data_source TEXT;
    ALTER TABLE pages ADD COLUMN profiled_at TEXT;
    CREATE TABLE IF NOT EXISTS content_profiles (
        url                TEXT PRIMARY KEY,
        primary_topic      TEXT,
        secondary_topics   TEXT,            -- JSON (7.2)
        search_intent      TEXT,
        primary_keyword    TEXT,
        secondary_keywords TEXT,            -- JSON
        semantic_entities  TEXT,            -- JSON (7.2)
        content_format     TEXT,
        content_depth      TEXT,
        freshness          TEXT,
        quality            TEXT,            -- JSON (7.2)
        sc_performance     TEXT,            -- JSON
        data_completeness  REAL DEFAULT 0,
        confidence         REAL DEFAULT 0,
        is_seeded          INTEGER DEFAULT 0,
        source             TEXT,
        updated_at         TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_content_profiles_topic ON content_profiles(primary_topic);
    CREATE INDEX IF NOT EXISTS idx_content_profiles_intent ON content_profiles(search_intent);
    CREATE TABLE IF NOT EXISTS page_topics (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        url        TEXT NOT NULL,
        topic      TEXT NOT NULL,
        weight     REAL DEFAULT 0,
        source     TEXT,
        confidence REAL DEFAULT 0,
        created_at TEXT NOT NULL,
        UNIQUE(url, topic)
    );
    CREATE INDEX IF NOT EXISTS idx_page_topics_topic ON page_topics(topic);
    CREATE INDEX IF NOT EXISTS idx_page_topics_url ON page_topics(url);
    """),
    # P0-1 — Search Console import idempotency (additive). dedup_key = sha256(date|query|page).
    # UNIQUE index: SQLite'ta çoklu NULL ayrı sayılır → mevcut satırlar (dedup_key NULL) ETKİLENMEZ;
    # yeni import'lar dedup_key ile upsert yapar (aynı CSV iki kez → toplam şişmez). Canlı veri değişmez.
    ("032_sc_import_idempotency", """
    ALTER TABLE search_console ADD COLUMN dedup_key TEXT;
    ALTER TABLE search_console ADD COLUMN source TEXT;
    CREATE UNIQUE INDEX IF NOT EXISTS idx_sc_dedup ON search_console(dedup_key);
    """),
    # ORACLE ONE — Brand Brain (additive). Marka bilgisini GÜVEN SEVİYESİ + PROVENANCE + çelişki + geçmiş
    # ile saklar. İkinci bir evidence sistemi DEĞİL: ortak kanıt sözleşmesi (claim/value/source/confidence/
    # limitations) bu tabloda; ilişkiler mevcut Knowledge Graph (memory_nodes/edges) ile kurulur.
    ("033_brand_brain", """
    CREATE TABLE IF NOT EXISTS brand_knowledge (
        id              TEXT PRIMARY KEY,
        category        TEXT NOT NULL,          -- identity|audience|service|authority|competitive|voice
        attr            TEXT NOT NULL,          -- brand_name|vision|segment|service_name|...
        value           TEXT,
        entity_ref      TEXT,                   -- opsiyonel (url/segment/service id)
        confidence_tier TEXT NOT NULL,          -- VERIFIED|USER_CONFIRMED|OBSERVED|INFERRED|PROPOSED|UNKNOWN
        source_type     TEXT,                   -- website|user_input|system_observation|model_inference
        source_reference TEXT,
        owner           TEXT,                   -- user|system|oracle
        impact          TEXT,
        limitations     TEXT,
        observed_at     TEXT,
        verified_at     TEXT,
        status          TEXT DEFAULT 'active',  -- active|superseded|rejected
        created_at      TEXT NOT NULL,
        updated_at      TEXT,
        UNIQUE(category, attr, entity_ref)
    );
    CREATE INDEX IF NOT EXISTS idx_brand_knowledge_cat ON brand_knowledge(category);
    CREATE INDEX IF NOT EXISTS idx_brand_knowledge_tier ON brand_knowledge(confidence_tier);
    CREATE TABLE IF NOT EXISTS brand_knowledge_history (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        knowledge_id  TEXT NOT NULL,
        prev_value    TEXT, new_value TEXT,
        prev_tier     TEXT, new_tier TEXT,
        actor         TEXT, reason TEXT,
        created_at    TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_brand_hist_kid ON brand_knowledge_history(knowledge_id);
    CREATE TABLE IF NOT EXISTS brand_conflicts (
        id            TEXT PRIMARY KEY,
        category      TEXT, attr TEXT, entity_ref TEXT,
        value_a       TEXT, value_b TEXT,
        tier_a        TEXT, tier_b TEXT,
        knowledge_id  TEXT,
        status        TEXT DEFAULT 'open',      -- open|resolved
        resolution    TEXT,
        created_at    TEXT NOT NULL, resolved_at TEXT
    );
    CREATE TABLE IF NOT EXISTS discovery_questions (
        id            TEXT PRIMARY KEY,
        question      TEXT NOT NULL,
        category      TEXT, attr TEXT,
        priority      REAL DEFAULT 0,
        rationale     TEXT,
        status        TEXT DEFAULT 'open',      -- open|answered|dismissed
        answer        TEXT, answered_at TEXT,
        created_at    TEXT NOT NULL,
        UNIQUE(category, attr)
    );
    CREATE TABLE IF NOT EXISTS brand_goals (
        id            TEXT PRIMARY KEY,
        goal_type     TEXT NOT NULL,            -- goal|objective|constraint|hypothesis|priority
        statement     TEXT NOT NULL,
        status        TEXT DEFAULT 'active',    -- active|superseded|archived
        version       INTEGER DEFAULT 1,
        rationale     TEXT,
        superseded_by TEXT,
        created_at    TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_brand_goals_type ON brand_goals(goal_type);
    """),
    ("034_strategic_brain", """
    -- ORACLE ONE Strategic Brain + Collaborative Intelligence (additive).
    -- Gerçek kararlar MEVCUT oracle_decisions/evidence/links üstünde kalır (ikinci karar sistemi YOK).
    -- Bu tablolar farklı veri sorumluluğu taşır: stratejik muhakeme artefaktı, tartışma transkripti,
    -- konuşma akışı, proaktif gündem ve onay bekleyen hafıza adayları.
    CREATE TABLE IF NOT EXISTS strategic_briefs (
        id                    TEXT PRIMARY KEY,
        title                 TEXT,
        strategic_question    TEXT,
        mode                  TEXT DEFAULT 'STRATEGIC',
        status                TEXT DEFAULT 'draft',    -- draft|debated|decided|dismissed
        problem_statement     TEXT,
        context_summary       TEXT,                    -- JSON
        evidence              TEXT,                    -- JSON list {claim,source_table,source_ref,tier,confidence}
        assumptions           TEXT,                    -- JSON list
        unknowns              TEXT,                    -- JSON list (eksik bilgi — uydurulmaz)
        recommended_strategy  TEXT,
        rationale             TEXT,
        risks                 TEXT,                    -- JSON list
        confidence            REAL,                    -- 0..1 veya NULL (bilinmiyorsa)
        confidence_basis      TEXT,                    -- JSON
        expected_impact       TEXT,
        success_metrics       TEXT,                    -- JSON list
        next_actions          TEXT,                    -- JSON list
        user_decision_required INTEGER DEFAULT 1,
        weights               TEXT,                    -- JSON (skorlama ağırlıkları — yapılandırılabilir)
        decision_id           TEXT,                    -- oracle_decisions'a link (karar verilince)
        created_at            TEXT NOT NULL,
        updated_at            TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_sbrief_status ON strategic_briefs(status);
    CREATE TABLE IF NOT EXISTS strategic_hypotheses (
        id                TEXT PRIMARY KEY,
        brief_id          TEXT NOT NULL REFERENCES strategic_briefs(id) ON DELETE CASCADE,
        label             TEXT,
        kind              TEXT DEFAULT 'hypothesis',   -- hypothesis|alternative|no_action
        description       TEXT,
        evidence          TEXT,                        -- JSON
        assumptions       TEXT,                        -- JSON
        expected_impact   TEXT,
        difficulty        REAL,
        risk              REAL,
        confidence        REAL,
        measurement       TEXT,
        failure_condition TEXT,
        score             REAL,
        score_breakdown   TEXT,                        -- JSON (brand_impact/audience/evidence/alignment/value/difficulty/time/risk/reversibility)
        is_recommended    INTEGER DEFAULT 0,
        created_at        TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_shyp_brief ON strategic_hypotheses(brief_id);
    CREATE TABLE IF NOT EXISTS debate_sessions (
        id                    TEXT PRIMARY KEY,
        brief_id              TEXT REFERENCES strategic_briefs(id) ON DELETE SET NULL,
        topic                 TEXT,
        status                TEXT DEFAULT 'running',  -- running|complete|failed
        max_rounds            INTEGER DEFAULT 1,
        rounds_used           INTEGER DEFAULT 0,
        model                 TEXT,
        reasoning_mode        TEXT DEFAULT 'deterministic', -- deterministic|local_model
        final_opinion         TEXT,
        unresolved_objections TEXT,                    -- JSON
        error                 TEXT,
        created_at            TEXT NOT NULL,
        completed_at          TEXT
    );
    CREATE TABLE IF NOT EXISTS debate_turns (
        id            TEXT PRIMARY KEY,
        session_id    TEXT NOT NULL REFERENCES debate_sessions(id) ON DELETE CASCADE,
        round         INTEGER DEFAULT 1,
        role          TEXT NOT NULL,                   -- STRATEGIST|CRITIC|EVIDENCE_REVIEWER|RISK_ANALYST|ALTERNATIVE_ARCHITECT|SYNTHESIZER
        input_summary TEXT,
        output        TEXT,
        confidence    REAL,
        duration_ms   REAL,
        source        TEXT DEFAULT 'deterministic',    -- deterministic|local_model
        created_at    TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_dturn_session ON debate_turns(session_id);
    CREATE TABLE IF NOT EXISTS oracle_conversations (
        id            TEXT PRIMARY KEY,
        title         TEXT,
        mode          TEXT DEFAULT 'GENERAL',          -- GENERAL|STRATEGIC|DEBATE|RESEARCH|DECISION|REVIEW|DISCOVERY
        brief_id      TEXT,
        status        TEXT DEFAULT 'active',
        created_at    TEXT NOT NULL,
        updated_at    TEXT
    );
    CREATE TABLE IF NOT EXISTS oracle_messages (
        id              TEXT PRIMARY KEY,
        conversation_id TEXT NOT NULL REFERENCES oracle_conversations(id) ON DELETE CASCADE,
        role            TEXT NOT NULL,                 -- user|oracle|system
        msg_type        TEXT DEFAULT 'message',        -- message|opinion|challenge|decision
        content         TEXT,
        opinion         TEXT,                          -- JSON {opinion,evidence,confidence,assumptions,counterarguments,limitations}
        stance          TEXT,                          -- agree|disagree|neutral (Oracle'ın kullanıcı görüşüne karşı tutumu)
        evidence_refs   TEXT,                          -- JSON
        created_at      TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_omsg_conv ON oracle_messages(conversation_id);
    CREATE TABLE IF NOT EXISTS proactive_insights (
        id                   TEXT PRIMARY KEY,
        event_type           TEXT NOT NULL,
        dedup_key            TEXT UNIQUE,              -- aynı olay tekrar gündem açmaz
        title                TEXT,
        finding              TEXT,                     -- ne keşfettim
        importance           REAL,
        importance_breakdown TEXT,                     -- JSON {strategic_impact,evidence_confidence,urgency,opportunity_size,user_relevance}
        evidence             TEXT,                     -- JSON (hangi kanıt)
        oracle_opinion       TEXT,                     -- benim görüşüm
        alternative_view     TEXT,                     -- alternatif görüş
        recommendation       TEXT,                     -- sana ne öneriyorum
        decision_requested   TEXT,                     -- senden hangi kararı bekliyorum
        status               TEXT DEFAULT 'open',      -- open|notified|deferred|dismissed|discussed
        defer_until          TEXT,
        conversation_id      TEXT,
        created_at           TEXT NOT NULL,
        updated_at           TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_pinsight_status ON proactive_insights(status);
    CREATE TABLE IF NOT EXISTS memory_candidates (
        id               TEXT PRIMARY KEY,
        scope            TEXT NOT NULL,                -- brand|strategic|conversational
        content          TEXT,
        proposed_tier    TEXT,                         -- Brand Brain tier (asla otomatik USER_CONFIRMED değil)
        source_type      TEXT,
        source_reference TEXT,
        conversation_id  TEXT,
        status           TEXT DEFAULT 'pending',       -- pending|accepted|rejected
        created_at       TEXT NOT NULL,
        resolved_at      TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_memcand_status ON memory_candidates(status);
    """),
    ("035_scheduler", """
    -- ORACLE ONE Proactive Intelligence & Event-Driven Scheduler (additive, SQLite tabanlı).
    -- Genel kalıcı job scheduler YOKTU (yalnız feature-özel *_events + crawl_jobs vardı) → yeni sorumluluk.
    -- Mevcut proactive_insights/notifications KORUNUR; ikinci insight sistemi YOK.
    CREATE TABLE IF NOT EXISTS oracle_jobs (
        id                    TEXT PRIMARY KEY,
        job_type              TEXT UNIQUE NOT NULL,     -- daily_brand_scan|seo_scan|geo_scan|weekly_strategic_review|experiment_review
        description           TEXT,
        interval_seconds      INTEGER NOT NULL,
        enabled               INTEGER DEFAULT 1,
        timeout_seconds       INTEGER DEFAULT 60,
        retry_limit           INTEGER DEFAULT 2,
        last_run_at           TEXT,
        next_run_at           TEXT,
        last_status           TEXT DEFAULT 'idle',      -- idle|running|success|failed|timeout
        consecutive_failures  INTEGER DEFAULT 0,
        circuit_open          INTEGER DEFAULT 0,        -- circuit-breaker: sürekli başarısızsa durur
        lock_token            TEXT,                     -- job locking (iki worker aynı anda çalıştırmasın)
        locked_at             TEXT,
        created_at            TEXT NOT NULL,
        updated_at            TEXT
    );
    CREATE TABLE IF NOT EXISTS oracle_job_runs (
        id             TEXT PRIMARY KEY,
        job_type       TEXT NOT NULL,
        status         TEXT NOT NULL,                   -- success|failed|timeout|skipped
        started_at     TEXT,
        finished_at    TEXT,
        duration_ms    REAL,
        attempt        INTEGER DEFAULT 1,
        error          TEXT,
        result_summary TEXT,                            -- JSON
        worker_id      TEXT,
        created_at     TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_jobrun_type ON oracle_job_runs(job_type);
    CREATE TABLE IF NOT EXISTS oracle_events (
        id               TEXT PRIMARY KEY,
        event_type       TEXT NOT NULL,
        entity           TEXT,
        source           TEXT,
        evidence_refs    TEXT,                          -- JSON
        observed_at      TEXT,
        severity         TEXT,                          -- CRITICAL|HIGH|NORMAL|LOW
        confidence       REAL,
        dedup_key        TEXT UNIQUE,                   -- aynı olay tekrar işlenmez
        processing_state TEXT DEFAULT 'new',            -- new|processed|suppressed|insight_created
        insight_id       TEXT,
        created_at       TEXT NOT NULL,
        processed_at     TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_oevent_state ON oracle_events(processing_state);
    CREATE TABLE IF NOT EXISTS notification_settings (
        id                 TEXT PRIMARY KEY DEFAULT 'default',
        min_priority       TEXT DEFAULT 'HIGH',          -- bu altı kanala gitmez (CRITICAL>HIGH>NORMAL>LOW)
        quiet_hours_start  INTEGER DEFAULT 22,           -- 0-23
        quiet_hours_end    INTEGER DEFAULT 8,
        daily_cap          INTEGER DEFAULT 10,
        night_notifications INTEGER DEFAULT 0,           -- varsayılan: gece bildirim YOK
        updated_at         TEXT
    );
    -- proactive_insights'e öncelik + bildirim durumu (additive)
    ALTER TABLE proactive_insights ADD COLUMN priority TEXT;          -- CRITICAL|HIGH|NORMAL|LOW
    ALTER TABLE proactive_insights ADD COLUMN notified_at TEXT;
    ALTER TABLE proactive_insights ADD COLUMN notify_state TEXT;      -- sent|suppressed|digest|quiet
    """),
    ("036_geo_benchmark", """
    -- ORACLE ONE Mission 36 — GEO measurement foundation (additive, local-first).
    -- Sabit Türkçe soru seti + ölçüm kayıtları. Ölçüm SINIFI açıkça ayrılır:
    -- local_simulation (yerel model cevabı) | external_observation (gerçek dış AI-search gözlemi) |
    -- verified_citation (doğrulanmış kaynak gösterimi). Yerel model cevabı DIŞ görünürlükle KARIŞTIRILMAZ.
    CREATE TABLE IF NOT EXISTS geo_questions (
        id                TEXT PRIMARY KEY,
        query             TEXT NOT NULL,
        intent            TEXT,                 -- brand|service|expertise|local|informational|comparison
        category          TEXT,
        expected_entities TEXT,                 -- JSON list (beklenen marka/varlıklar)
        brand_relevance   REAL,                 -- 0..1
        created_at        TEXT NOT NULL,
        UNIQUE(query)
    );
    CREATE TABLE IF NOT EXISTS geo_measurements (
        id                 TEXT PRIMARY KEY,
        question_id        TEXT NOT NULL REFERENCES geo_questions(id) ON DELETE CASCADE,
        measurement_date   TEXT NOT NULL,
        measurement_class  TEXT NOT NULL,        -- local_simulation|external_observation|verified_citation
        source_model       TEXT,                 -- ör. qwen2.5:3b | chatgpt | perplexity ...
        answer             TEXT,
        brand_mention      INTEGER DEFAULT 0,    -- markanın cevapta geçmesi
        citation           INTEGER DEFAULT 0,    -- kaynak/URL gösterimi
        competitor_mention TEXT,                 -- JSON/text
        factual_accuracy   TEXT,                 -- unknown|accurate|partial|inaccurate
        notes              TEXT,
        created_at         TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_geo_meas_q ON geo_measurements(question_id);
    CREATE INDEX IF NOT EXISTS idx_geo_meas_class ON geo_measurements(measurement_class);
    """),
    ("037_sc_provenance", """
    -- ORACLE ONE Mission 37 — Search Console veri kaynağı sınıflandırması (additive, VERİ KAYBI YOK).
    -- Seeded kayıtlar GERÇEK veriyle KARIŞTIRILMAZ. Mevcut satırlar backfill ile sınıflandırılır (silinmez).
    ALTER TABLE search_console ADD COLUMN provenance TEXT;  -- SEEDED|GSC_API|GSC_CSV|MANUAL|UNKNOWN
    UPDATE search_console SET provenance='SEEDED'  WHERE provenance IS NULL AND source IS NULL;
    UPDATE search_console SET provenance='GSC_CSV' WHERE provenance IS NULL AND source IS NOT NULL;
    CREATE INDEX IF NOT EXISTS idx_sc_provenance ON search_console(provenance);
    """),
]


_DEFAULT_DATA_DIR = (Path(__file__).resolve().parent.parent / "data")


def _restrict(path: Path) -> None:
    """DB yalniz sahibine acik olsun. Yeni dosya 0600 ile olusur; SQLite WAL/SHM'e ayni modu verir."""
    if str(path) == ":memory:":
        return
    try:
        if path.parent.resolve() == _DEFAULT_DATA_DIR:
            os.chmod(path.parent, 0o700)
        # Yalniz YOKSA ac: var olan DB'ye fd acip kapatmak sureç icindeki SQLite kilitlerini dusurur.
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    except OSError:
        pass
    for name in (str(path), f"{path}-wal", f"{path}-shm"):
        try:
            if stat.S_IMODE(os.stat(name).st_mode) & 0o077:
                os.chmod(name, 0o600)
        except OSError:
            pass


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or settings.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    _restrict(Path(path))
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    # Phase 23 (F2): bildirilen foreign key kısıtlarını ZORLA (SQLite varsayılani kapali) — referans butunlugu.
    conn.execute("PRAGMA foreign_keys=ON")
    # Dalga 1 (guvenilirlik): WAL + busy_timeout, scheduler yazarken UI/API okuyunca "database is locked"
    # hatasini bitirir. journal_mode=WAL dosya basliginda kalicidir (idempotent); busy_timeout ve synchronous
    # BAGLANTI BASINA ayarlanir. synchronous=NORMAL WAL ile guvenli + hizli (app cokmesine dayanikli).
    try:
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA wal_autocheckpoint=1000")
    except sqlite3.OperationalError:
        # Nadiren ( or. salt-okunur FS) WAL'a gecilemezse mevcut modla devam — baglanti yine calisir.
        pass
    return conn


def _run_migrations(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT)")
    applied = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    import datetime as _dt
    for version, ddl in MIGRATIONS:
        if version in applied:
            continue
        conn.executescript(ddl)
        conn.execute("INSERT INTO schema_migrations(version, applied_at) VALUES (?,?)",
                     (version, _dt.datetime.now(_dt.timezone.utc).isoformat()))
    conn.commit()


def init_db(db_path: Path | None = None) -> None:
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
        _run_migrations(conn)
    finally:
        conn.close()
