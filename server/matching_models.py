"""Versioned storyboard/Asset bindings, independent of Timeline transactions."""
from typing import Literal, Any
from pydantic import Field, StrictInt, model_validator
from server.shooting_models import StrictModel

class MatchDependency(StrictModel):
    asset_id: str = Field(min_length=1,max_length=80)
    start_us: StrictInt = Field(ge=0)
    end_us: StrictInt = Field(gt=0)

    @model_validator(mode='after')
    def interval(self):
        if self.start_us >= self.end_us:
            raise ValueError('依赖区间无效')
        return self


class MatchCandidate(StrictModel):
    asset_id: str = Field(min_length=1, max_length=80)
    start_us: StrictInt = Field(ge=0)
    end_us: StrictInt = Field(gt=0)
    evidence: str = Field(min_length=1, max_length=4000)
    confidence: Literal['supported', 'uncertain'] = 'uncertain'
    dependencies: list[MatchDependency] = Field(default_factory=list,max_length=40)

    @model_validator(mode='after')
    def interval(self):
        if self.start_us >= self.end_us:
            raise ValueError('区间终点必须晚于起点')
        return self

class MatchRow(StrictModel):
    shot_id: str
    purpose: str
    required: bool
    candidates: list[MatchCandidate]
    selected: MatchCandidate | None = None
    manual: bool = False
    needs_review: bool = False
    semantic_hash: str = ""
    gap: str = ''

class MatchResponse(StrictModel):
    version: int
    plan_version: int
    input_hash: str
    stale: bool
    skill_id: str
    skill_version: str
    skill_snapshot: dict[str, Any] = Field(default_factory=dict)
    model_snapshot: dict[str, Any] = Field(default_factory=dict)
    rows: list[MatchRow]
    analysis_traces: list[dict[str, Any]] = Field(default_factory=list)
    provider_calls: int = 0
    cache_hits: int = 0
    video_provider_calls: int = 0
    video_cache_hits: int = 0
    pair_provider_calls: int = 0
    pair_cache_hits: int = 0
    advice: list[str] = Field(default_factory=list)

class MatchCommand(StrictModel):
    action: Literal['refresh', 'manual']
    expected_revision: StrictInt = Field(ge=0)
    expected_plan_version: StrictInt = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=128, pattern=r'^[a-zA-Z0-9_-]+$')
    skill_id: Literal['campus', 'talk', 'basketball'] = 'campus'
    shot_id: str = Field(default='', max_length=80)
    selection: MatchCandidate | None = None

class MatchRenderCommand(StrictModel):
    expected_revision: StrictInt = Field(ge=1)
    expected_project_revision: StrictInt = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=128)
