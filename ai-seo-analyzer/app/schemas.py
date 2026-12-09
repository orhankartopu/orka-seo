"""SEO Analyzer API modelleri."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ImportRequest(BaseModel):
    filename: str = Field(..., description="data/raw icindeki CSV dosya adi")


class ImportResult(BaseModel):
    kind: str
    filename: str
    rows: int


class CrawlRequest(BaseModel):
    url: str | None = None
    max_pages: int = Field(25, ge=1, le=100)


class CompetitorRequest(BaseModel):
    domain: str = Field(..., min_length=3)
    max_pages: int = Field(15, ge=1, le=60)


class ExperimentRequest(BaseModel):
    url: str = Field(..., min_length=3)
    area: str = "içerik"
    hypothesis: str = ""
    change_date: str = ""


class TaskCreate(BaseModel):
    title: str = Field(..., min_length=2)
    description: str = ""
    url: str | None = None
    keyword: str | None = None
    impact: int = 3
    effort: int = 3


class TaskStatus(BaseModel):
    status: str


class AgentRunRequest(BaseModel):
    task: str = Field(..., min_length=2)


class SiteDiscover(BaseModel):
    domain: str | None = None


class SnapshotImport(BaseModel):
    filename: str = Field(..., min_length=1)
    date_start: str = Field(..., min_length=4)
    date_end: str = Field(..., min_length=4)


class ContentCreate(BaseModel):
    title: str = Field(..., min_length=1)
    keyword: str | None = None
    cluster_id: str | None = None
    url: str | None = None
    body: str = ""


class ContentUpdate(BaseModel):
    title: str | None = None
    keyword: str | None = None
    url: str | None = None
    status: str | None = None
    body: str | None = None
    note: str | None = None


class ContentAssist(BaseModel):
    action: str


class ExperimentCreate2(BaseModel):
    url: str = Field(..., min_length=3)
    name: str = ""
    keyword: str = ""
    change_type: str = "content_update"
    hypothesis: str = ""
    change_date: str = ""


class CrawlStart(BaseModel):
    domain: str | None = None
    limit: int = Field(50, ge=1, le=300)


class WorkflowRun(BaseModel):
    goal: str = Field(..., min_length=3)


class RuleToggle(BaseModel):
    enabled: bool


class BridgeSend(BaseModel):
    summary: str = Field(..., min_length=3)
    task_type: str = "analysis"


class ReviewAction(BaseModel):
    type: str
    ref_id: str
    action: str  # approve | reject | defer


class OppAction(BaseModel):
    action: str  # create_task | create_brief | dismiss


class BridgeAccept(BaseModel):
    summary: str = Field(..., min_length=2)
    source_project: str = "local-ai-control-center"
    task_type: str = "seo_analysis"


class SearchQuery(BaseModel):
    query: str = Field(..., min_length=2)


class RuleCreate(BaseModel):
    name: str = Field(..., min_length=2)
    trigger: str
    conditions: list = []
    action: str
    logic: str = "AND"
    requires_approval: bool = True
    cooldown_sec: int = 300
    max_exec: int = 0


class RuleRun(BaseModel):
    ctx: dict = {}
    simulate: bool = False


class WorkflowCreate(BaseModel):
    type: str
    input: dict = {}
    approval_required: bool = True


class WorkflowAction(BaseModel):
    note: str = ""
    actor: str = "user"


class WorkflowTransition(BaseModel):
    to_state: str
    note: str = ""
    actor: str = "user"


class BackupCreate(BaseModel):
    note: str = ""


class BackupRestore(BaseModel):
    label: str


# ---- Phase 8: Growth Validation & Calibration ----
class ExperimentPlan(BaseModel):
    name: str = Field(..., min_length=2)
    url: str
    hypothesis: str = ""
    change_type: str
    change_description: str = ""
    keyword: str | None = None
    opportunity_id: str | None = None
    task_id: str | None = None


class ExperimentImplement(BaseModel):
    implemented_date: str | None = None


class ExperimentLessons(BaseModel):
    lessons: str
    decision: str | None = None


class AiRecord(BaseModel):
    agent: str
    task_type: str
    recommendation: str
    model: str = "qwen2.5:3b"
    input_summary: str = ""
    ref_type: str | None = None
    ref_id: str | None = None


class AiFeedback(BaseModel):
    feedback: str | None = None
    user_action: str | None = None
    outcome: str | None = None
    executed: bool | None = None


class GrowthStart(BaseModel):
    days: int = 30
    note: str = ""


class LearningReview(BaseModel):
    actionable: bool | None = None
