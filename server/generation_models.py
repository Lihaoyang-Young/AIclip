"""DU11 controlled generation API contracts; no provider credentials or raw replies."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator, model_validator

from server.models import JobResponse, ProjectResponse
from server.timeline_models import TimelineCommandResponse

GenerationPurpose = Literal["broll", "transition", "intro_outro", "explainer", "image_to_video"]
GenerationMode = Literal["text_to_video", "image_to_video", "first_last_frame"]
GenerationRequestStatus = Literal[
    "awaiting_approval", "queued", "submitted", "ready_for_review", "adopting",
    "adopted", "discarded", "failed", "reconcile_required", "cancelling", "cancelled",
]
GENERATION_PURPOSES: tuple[str, ...] = (
    "broll", "transition", "intro_outro", "explainer", "image_to_video",
)


class GenerationModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class GenerationPolicy(GenerationModel):
    enabled: StrictBool = False
    allowed_purposes: list[GenerationPurpose] = Field(default_factory=list, max_length=5)

    @field_validator("allowed_purposes")
    @classmethod
    def unique_purposes(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("allowed_purposes must be unique")
        return value


class GenerationPolicyUpdate(GenerationPolicy):
    expected_revision: StrictInt = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=128)


class GenerationPolicyResponse(GenerationModel):
    policy: GenerationPolicy
    project: ProjectResponse
    created: bool


class ProviderCapability(GenerationModel):
    provider: str
    model: str
    configured: bool
    modes: list[GenerationMode]
    min_duration_us: int
    max_duration_us: int
    sizes: list[str]
    async_submit: bool
    query: bool
    cancel: bool
    reference_transport: Literal["not_required", "unavailable", "signed_url"]
    notes: list[str] = Field(default_factory=list)


class ProviderCapabilityResponse(GenerationModel):
    providers: list[ProviderCapability]


class GenerationSuggestion(GenerationModel):
    suggestion_id: str = ""
    purpose: GenerationPurpose
    prompt: str = Field(min_length=1, max_length=1500)
    rationale: str = Field(min_length=1, max_length=1000)
    duration_us: StrictInt = Field(ge=2_000_000, le=15_000_000)
    reference_asset_ids: list[str] = Field(default_factory=list, max_length=2)

    @field_validator("duration_us")
    @classmethod
    def whole_seconds(cls, value: int) -> int:
        if value % 1_000_000:
            raise ValueError("generation duration must use whole seconds")
        return value


class GenerationSuggestionPayload(GenerationModel):
    suggestions: list[GenerationSuggestion] = Field(min_length=1, max_length=3)


class GenerationSuggestionJobCreate(GenerationModel):
    instruction: str = Field(default="", max_length=2000)
    expected_revision: StrictInt = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=128)


class GenerationRequestCreate(GenerationModel):
    purpose: GenerationPurpose
    mode: GenerationMode = "text_to_video"
    prompt: str = Field(min_length=1, max_length=1500)
    negative_prompt: str = Field(default="", max_length=500)
    duration_us: StrictInt = Field(ge=2_000_000, le=15_000_000)
    size: Literal["1280*720", "720*1280", "960*960"] = "1280*720"
    reference_asset_ids: list[str] = Field(default_factory=list, max_length=2)
    source_suggestion_id: str | None = Field(default=None, max_length=100)
    regeneration_of: str | None = Field(default=None, max_length=80)
    target_track_id: str = Field(default="video-v1", min_length=1, max_length=80)
    target_timeline_start: StrictInt | None = Field(default=None, ge=0)
    expected_revision: StrictInt = Field(ge=1)
    expected_timeline_revision: StrictInt = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=128)

    @field_validator("duration_us")
    @classmethod
    def whole_seconds(cls, value: int) -> int:
        if value % 1_000_000:
            raise ValueError("generation duration must use whole seconds")
        return value

    @field_validator("reference_asset_ids")
    @classmethod
    def unique_references(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("reference_asset_ids must be unique")
        return value

    @model_validator(mode="after")
    def references_match_mode(self) -> "GenerationRequestCreate":
        expected = {"text_to_video": 0, "image_to_video": 1, "first_last_frame": 2}[self.mode]
        if len(self.reference_asset_ids) != expected:
            raise ValueError(f"{self.mode} requires exactly {expected} reference assets")
        return self


class GenerationRequestResponse(GenerationModel):
    request_id: str
    project_id: str
    status: GenerationRequestStatus
    purpose: GenerationPurpose
    mode: GenerationMode
    prompt: str
    negative_prompt: str
    duration_us: int
    size: str
    reference_asset_ids: list[str]
    reference_content_hashes: list[str]
    source_suggestion_id: str | None
    regeneration_of: str | None
    provider: str
    model: str
    request_fingerprint: str
    timeline_id: str
    timeline_revision: int
    target_track_id: str
    target_timeline_start: int | None
    job_id: str | None
    provider_task_id: str | None
    candidate_asset_id: str | None
    adopted_clip_ids: list[str] = Field(default_factory=list)
    usage: dict[str, Any] = Field(default_factory=dict)
    cost_status: Literal["unknown", "reported"] = "unknown"
    error_code: str | None = None
    error_message: str | None = None
    created_at: str
    updated_at: str


class GenerationRequestCreateResponse(GenerationModel):
    request: GenerationRequestResponse
    created: bool


class GenerationAuthorizeRequest(GenerationModel):
    request_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_revision: StrictInt = Field(ge=1)
    expected_timeline_revision: StrictInt = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=128)


class GenerationAuthorizeResponse(GenerationModel):
    request: GenerationRequestResponse
    job: JobResponse
    project: ProjectResponse
    created: bool


class GenerationActionRequest(GenerationModel):
    idempotency_key: str = Field(min_length=8, max_length=128)


class GenerationAdoptRequest(GenerationActionRequest):
    timeline_id: str = Field(min_length=1, max_length=80)
    expected_revision: StrictInt = Field(ge=1)
    expected_project_revision: StrictInt = Field(ge=1)


class GenerationActionResponse(GenerationModel):
    request: GenerationRequestResponse


class GenerationAdoptResponse(GenerationModel):
    request: GenerationRequestResponse
    timeline: TimelineCommandResponse


class GenerationUsage(GenerationModel):
    uploaded_duration_us: int = 0
    generated_duration_us: int = 0
    adopted_generated_duration_us: int = 0
    timeline_duration_us: int = 0
    generated_assets: int = 0
    adopted_generated_clips: int = 0
    actual_cost: None = None
    cost_status: Literal["unknown"] = "unknown"


class GenerationListResponse(GenerationModel):
    policy: GenerationPolicy
    requests: list[GenerationRequestResponse]
    usage: GenerationUsage
