"""DU-01 固定元信息与 Pydantic 响应模型（P3-R002）。

本模块是 /api/meta 返回内容的唯一真源：应用名、DU-01 版本/阶段、固定基线
SHA、build_commit 解析规则与四阶段导航定义。字段语义与 docs/ARCHITECTURE.md
“OpenAPI 应成为实际请求响应的机器可读契约”一致，由 FastAPI 自动进入
app.openapi()，不由前端另行手写。
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from server.effects import RegistryResponse, registry
from server.timeline_models import (
    MAX_AUTHORIZATION_GRANTS,
    AgentContext,
    IRModel,
    ObjectId,
    ProtectedProperty,
    Timeline,
    TimelineHistoryResponse,
)

# ---------------------------------------------------------------------------
# 固定常量（DU-01 契约，修改必须同步 tests/p3/test_du01.py 与证据）
# ---------------------------------------------------------------------------

APP_NAME: str = "AIclip"
"""应用名称，与 PRD/PROJECT_PLAN 的产品名一致。"""

PHASE: str = "phase3"
"""当前开发阶段：第三阶段。"""

CURRENT_DU: str = "DU-11"
"""当前交付单元：受控辅助生成闭环。"""

RELEASE_STAGE: Literal["skeleton"] = "skeleton"
"""发布形态：真实但最小的应用骨架（非完整业务、非 Mock 产品）。"""

API_VERSION: str = "3.0.0-du11"
"""第三阶段 DU-05 版本标识。"""

BASELINE_COMMIT: str = "7bdbd350568eac7f90bbe74253e5bc8818bc9aea"
"""AGENTS.md 与 tasks/DU-01.md 固定的计划基线 SHA，不随当前 HEAD 变化。"""

BUILD_COMMIT_ENV: str = "AICLIP_BUILD_COMMIT"
"""构建提交的环境变量名。"""

BUILD_COMMIT_PLACEHOLDER: str = "local"
"""未提供 AICLIP_BUILD_COMMIT 时的取值。

诚实性约束：本地导入时读不到真实构建提交就返回 "local"，绝不把运行机器的
当前 git HEAD 或别的提交伪装成 build_commit。正式构建/CI 必须显式注入。
"""

_StageKey = Literal["planning", "assets", "editing", "delivery"]

# 四阶段导航：key 为稳定契约值，label 为 UI_DESIGN.md 的中文标签。
_STAGE_DEFS: tuple[tuple[_StageKey, str], ...] = (
    ("planning", "拍摄规划"),
    ("assets", "素材准备"),
    ("editing", "智能剪辑"),
    ("delivery", "成片交付"),
)


def resolve_build_commit(environ: dict[str, str] | None = None) -> str:
    """按 AICLIP_BUILD_COMMIT 解析 build_commit，缺省/空白时为 "local"。"""
    env = os.environ if environ is None else environ
    raw = env.get(BUILD_COMMIT_ENV, "")
    value = raw.strip()
    return value if value else BUILD_COMMIT_PLACEHOLDER


def build_static_not_built_payload() -> dict[str, str]:
    """前端未构建时的统一 JSON 负载，不泄露服务器磁盘路径。"""
    return {
        "error": "web_not_built",
        "app_name": APP_NAME,
        "message": (
            "前端尚未构建：未找到 web/dist/index.html。"
            "请先构建 React 前端（例如 npm --prefix web run build），"
            "API 端点 /api/health 与 /api/meta 不受影响。"
        ),
    }


# ---------------------------------------------------------------------------
# 响应模型
# ---------------------------------------------------------------------------


class HealthResponse(BaseModel):
    """GET /api/health 的响应：进程与路由真实可应答即为 ok。"""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"
    app_name: str = APP_NAME


class StageInfo(BaseModel):
    """四阶段导航项。status="planned" 表示本 DU 仅提供导航契约。"""

    model_config = ConfigDict(extra="forbid")

    key: _StageKey
    label: str
    status: Literal["planned"]


class MetaResponse(BaseModel):
    """GET /api/meta 的响应：固定版本与阶段元信息。"""

    model_config = ConfigDict(extra="forbid")

    app_name: str
    version: str
    phase: str
    du: str
    release_stage: Literal["skeleton"]
    baseline_commit: str = Field(
        pattern=r"^[0-9a-f]{40}$",
        description="固定计划基线 SHA（docs 与 AGENTS.md），不随构建变化。",
    )
    build_commit: str = Field(
        description=(
            "构建注入的真实提交（环境变量 AICLIP_BUILD_COMMIT）；"
            "未注入时为 'local'，不代表任何 git 提交。"
        ),
    )
    stages: list[StageInfo] = Field(min_length=4, max_length=4)

    @field_validator("baseline_commit")
    @classmethod
    def _must_be_frozen_baseline(cls, value: str) -> str:
        if value != BASELINE_COMMIT:
            raise ValueError(
                f"baseline_commit 必须等于固定基线 {BASELINE_COMMIT}，收到 {value!r}"
            )
        return value


def stages() -> list[StageInfo]:
    """构造四阶段导航列表（稳定顺序：planning/assets/editing/delivery）。"""
    return [StageInfo(key=key, label=label, status="planned") for key, label in _STAGE_DEFS]


# ---------------------------------------------------------------------------
# DU-02 authentication and project contracts
# ---------------------------------------------------------------------------

StartMode = Literal["idea", "assets"]
ProjectStatus = Literal["active", "deleting", "deleted"]
ActiveStage = Literal["planning", "assets", "editing", "delivery"]


class UserResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str
    username: str


class AuthResponse(BaseModel):
    """Successful register/login/me; raw session and CSRF stay in cookies only."""

    model_config = ConfigDict(extra="forbid")

    user: UserResponse
    expires_at: datetime


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str
    password: str


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str
    password: str


class ProjectResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str
    name: str
    start_mode: StartMode
    status: ProjectStatus
    active_stage: ActiveStage
    project_revision: int = Field(ge=1)
    schema_version: int = Field(ge=1)
    created_at: datetime
    updated_at: datetime


class ProjectListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    projects: list[ProjectResponse]


class ProjectCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    start_mode: StartMode
    idempotency_key: str | None = None


class ProjectPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    active_stage: ActiveStage | None = None
    expected_revision: int = Field(ge=1)

    @field_validator("name")
    @classmethod
    def _explicit_null_name_is_invalid(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("name cannot be null")
        return value

    @field_validator("active_stage")
    @classmethod
    def _explicit_null_stage_is_invalid(cls, value: ActiveStage | None) -> ActiveStage | None:
        if value is None:
            raise ValueError("active_stage cannot be null")
        return value

    @model_validator(mode="after")
    def _at_least_one_change(self) -> "ProjectPatchRequest":
        if self.name is None and self.active_stage is None:
            raise ValueError("at least one of name or active_stage is required")
        return self


class ErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    retryable: bool
    trace_id: str
    details: dict[str, Any] | None = None


class ConflictResponse(ErrorResponse):
    current_revision: int = Field(ge=1)


class TimelineErrorResponse(ErrorResponse):
    """Some Timeline conflicts report a revision; locks/idempotency do not."""

    current_revision: int | None = Field(default=None, ge=1)


# ---------------------------------------------------------------------------
# DU-03 assets and media contracts
# ---------------------------------------------------------------------------


class SourceRangeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_us: int = Field(ge=0)
    end_us: int = Field(ge=1)


class AssetProbeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    video_start_us: int | None = Field(default=None, ge=0)
    video_end_us: int | None = Field(default=None, ge=1)
    container_duration_us: int | None = Field(default=None, ge=1)
    has_audio: bool
    video_stream_index: int | None = Field(default=None, ge=0)
    audio_stream_index: int | None = Field(default=None, ge=0)
    video_codec: str | None = None
    audio_codec: str | None = None
    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)
    pix_fmt: str | None = None
    frame_rate: str | None = None
    audio_sample_rate: int | None = Field(default=None, gt=0)
    audio_channels: int | None = Field(default=None, gt=0)


class AssetResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: str
    project_id: str
    media_type: Literal["video", "audio", "image"]
    origin: Literal["upload", "generated"]
    display_name: str
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)
    mime_type: str
    probe: AssetProbeResponse
    source_range: SourceRangeResponse
    media_url: str
    provenance: dict[str, Any] | None = None
    created_at: datetime

    @model_validator(mode="after")
    def _probe_matches_media_type(self) -> "AssetResponse":
        if self.media_type == "video" and any(
            value is None for value in (
                self.probe.video_start_us,
                self.probe.video_end_us,
                self.probe.video_stream_index,
                self.probe.video_codec,
                self.probe.width,
                self.probe.height,
            )
        ):
            raise ValueError("video Asset requires complete selected video metadata")
        if self.media_type == "audio" and (
            not self.probe.has_audio
            or self.probe.audio_stream_index is None
            or not self.probe.audio_codec
        ):
            raise ValueError("audio Asset requires selected audio metadata")
        return self


class AssetListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assets: list[AssetResponse]


JobStatus = Literal[
    "queued", "running", "waiting_approval", "succeeded", "failed",
    "cancelled", "interrupted",
]


class JobResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    project_id: str
    type: str
    status: JobStatus
    input_revision: int = Field(ge=1)
    input_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    attempt: int = Field(ge=1)
    progress: float = Field(ge=0, le=1)
    cancel_requested: bool
    result: Any = None
    error_code: str | None = None
    error_message: str | None = None
    retry_of_job_id: str | None = None
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None = None


class JobListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jobs: list[JobResponse]


class ArtifactResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    artifact_id: str
    project_id: str
    job_id: str
    kind: str
    revision: int = Field(ge=1)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)
    mime_type: str
    status: Literal["pending", "ready", "failed", "deleted"]
    current: bool
    download_url: str
    created_at: datetime


class ArtifactListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    artifacts: list[ArtifactResponse]


WorkflowMode = Literal["auto", "collaborative", "fine"]
Milestone = Literal["creation", "preference", "cut"]


class RenderOptionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subtitles: bool = False
    keep_original: bool = True
    fade: bool = False
    music_asset_id: str | None = None


class AssessmentJobCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_ids: list[str] = Field(min_length=1, max_length=50)
    goal: str
    target_duration_us: int = Field(ge=1_000_000, le=600_000_000)
    prompt: str | None = None
    skill_id: str = "campus"
    mode: WorkflowMode = "collaborative"
    render_options: RenderOptionsRequest = Field(default_factory=RenderOptionsRequest)
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=128)


class JobCreateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job: JobResponse
    project: ProjectResponse
    created: bool


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    milestone: Milestone
    plan_revision: int = Field(ge=1)
    plan_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_revision: int = Field(ge=1)


class ApprovalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project: ProjectResponse
    approved: bool


class JobRetryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=128)


class AssetBindingResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str
    asset_id: str
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class CreationStepResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node: str
    source_ids: list[str]
    evidence: str
    action: str
    purpose: str
    fallback: str


class CreationPlanResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=1)
    goal: str
    summary: str
    steps: list[CreationStepResponse]
    asset_bindings: list[AssetBindingResponse]


class EditClipResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str
    start_us: int = Field(ge=0)
    end_us: int = Field(ge=1)
    reason: str


class ValidationIssueResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    clip: int | None = None
    repairable: bool = False


class EditPlanResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int = Field(ge=1)
    workflow_id: str
    revision: int = Field(ge=1)
    clips: list[EditClipResponse]
    repairs: list[ValidationIssueResponse]
    preferences: list[ValidationIssueResponse]
    asset_bindings: list[AssetBindingResponse]


class PlanRefResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    revision: int = Field(ge=1)
    hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class ConversationMessageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "system"]
    text: str
    created_at: datetime


class AgentTaskCreateRequest(IRModel):
    instruction: str = Field(min_length=1, max_length=4000)
    context: AgentContext
    expected_revision: int = Field(strict=True, ge=1)
    idempotency_key: str = Field(min_length=1, max_length=128)

    @field_validator("instruction")
    @classmethod
    def _instruction_printable(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("instruction cannot be blank")
        if any(ord(character) < 32 and character not in "\n\t" or ord(character) == 127 for character in text):
            raise ValueError("instruction contains control characters")
        return text

    @field_validator("idempotency_key")
    @classmethod
    def _task_key_printable(cls, value: str) -> str:
        key = value.strip()
        if not key or any(ord(character) < 32 or ord(character) == 127 for character in key):
            raise ValueError("idempotency_key must be printable and non-empty")
        return key


class AuthorizationGrantRequest(IRModel):
    clip_id: ObjectId
    property: ProtectedProperty


class AuthorizationCreateRequest(IRModel):
    timeline_id: ObjectId
    expected_revision: int = Field(strict=True, ge=1)
    job_id: ObjectId
    grants: list[AuthorizationGrantRequest] = Field(
        min_length=1, max_length=MAX_AUTHORIZATION_GRANTS,
        description=(
            "逐字段精确授权；上限为 MAX_CLIPS × 受保护属性全集"
            f"（{MAX_AUTHORIZATION_GRANTS}），覆盖受支持Agent提案可能产生的全部冲突。"
        ),
    )
    idempotency_key: str = Field(min_length=1, max_length=128)

    @field_validator("grants")
    @classmethod
    def _unique_grants(cls, value: list[AuthorizationGrantRequest]) -> list[AuthorizationGrantRequest]:
        pairs = [(grant.clip_id, grant.property) for grant in value]
        if len(set(pairs)) != len(pairs):
            raise ValueError("grants must not repeat clip/property")
        return value

    @field_validator("idempotency_key")
    @classmethod
    def _authorization_key_printable(cls, value: str) -> str:
        key = value.strip()
        if not key or any(ord(character) < 32 or ord(character) == 127 for character in key):
            raise ValueError("idempotency_key must be printable and non-empty")
        return key


class AuthorizationRecord(IRModel):
    authorization_id: ObjectId
    project_id: ObjectId
    timeline_id: ObjectId
    job_id: str
    base_revision: int = Field(strict=True, ge=1)
    clip_id: ObjectId
    property: ProtectedProperty
    old_value: Any
    new_value: Any
    old_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    new_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    candidate_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: Literal["active", "consumed", "invalidated"]
    created_at: datetime
    consumed_at: datetime | None = None
    consumed_revision: int | None = Field(default=None, strict=True, ge=1)
    transaction_id: str | None = None


class AuthorizationResponse(IRModel):
    project: ProjectResponse
    timeline: Timeline
    timeline_ref: PlanRefResponse
    transaction_id: str
    new_revision: int = Field(strict=True, ge=1)
    authorizations: list[AuthorizationRecord]
    job: JobResponse
    created: bool


class AuthorizationListResponse(IRModel):
    authorizations: list[AuthorizationRecord]


class NormalizationScopePreviewRequest(IRModel):
    timeline_id: ObjectId
    expected_revision: int = Field(strict=True, ge=1)
    purpose: Literal["preview", "export"]
    allow_dynamic: bool = Field(default=False, strict=True)


class NormalizationScopePreviewResponse(IRModel):
    timeline_id: ObjectId
    base_revision: int = Field(strict=True, ge=1)
    timeline_ref: PlanRefResponse
    purpose: Literal["preview", "export"]
    allow_dynamic: bool
    audio_master: dict[str, Any]
    expected_samples: int = Field(strict=True, ge=1)
    overrides_protected_audio: bool
    affected_protected_clips: list[dict[str, Any]]
    preset_id: str
    algorithm_version: str
    authorization_required: bool
    scope_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    candidate_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    warnings: list[str] = Field(default_factory=list)


class NormalizationAuthorizationCreateRequest(IRModel):
    timeline_id: ObjectId
    expected_revision: int = Field(strict=True, ge=1)
    purpose: Literal["preview", "export"]
    allow_dynamic: bool = Field(default=False, strict=True)
    ack_scope_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    idempotency_key: str = Field(min_length=1, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _normalization_key_printable(cls, value: str) -> str:
        key = value.strip()
        if not key or any(ord(character) < 32 or ord(character) == 127 for character in key):
            raise ValueError("idempotency_key must be printable and non-empty")
        return key


class NormalizationAuthorizationResponse(IRModel):
    authorization_id: ObjectId
    status: Literal["active"]
    timeline_id: ObjectId
    base_revision: int = Field(strict=True, ge=1)
    timeline_ref: PlanRefResponse
    purpose: Literal["preview", "export"]
    expected_samples: int = Field(strict=True, ge=1)
    allow_dynamic: bool
    overrides_protected_audio: bool
    affected_protected_clips: list[dict[str, Any]]
    audio_master: dict[str, Any]
    preset_id: str
    algorithm_version: str
    scope_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    candidate_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: datetime
    created: bool


class WorkspaceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project: ProjectResponse
    assets: list[AssetResponse]
    jobs: list[JobResponse]
    artifacts: list[ArtifactResponse]
    workflow_mode: WorkflowMode
    workflow_stage: str
    pending_milestone: Milestone | None = None
    goal: str = ""
    target_duration_us: int | None = None
    prompt: str | None = None
    render_options: RenderOptionsRequest = Field(default_factory=RenderOptionsRequest)
    conversation: list[ConversationMessageResponse] = Field(default_factory=list)
    creation_plan: CreationPlanResponse | None = None
    edit_plan: EditPlanResponse | None = None
    creation_plan_ref: PlanRefResponse | None = None
    edit_plan_ref: PlanRefResponse | None = None
    timeline: Timeline | None = None
    timeline_ref: PlanRefResponse | None = None
    last_success_artifact_id: str | None = None
    effect_registry: RegistryResponse = Field(
        default_factory=lambda: RegistryResponse.model_validate(registry()),
    )
    preview_artifacts: list[ArtifactResponse] = Field(default_factory=list)
