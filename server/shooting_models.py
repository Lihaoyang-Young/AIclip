"""DU-09 planning contracts. ShootingPlan.version is independent of project revision."""
from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator
from server.models import ErrorResponse

Kind = Literal['plan', 'script', 'shot', 'checklist']

class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

class ScriptBlock(StrictModel):
    id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=8000)
    shot_ids: list[str] = Field(min_length=1, max_length=80)

class Shot(StrictModel):
    id: str = Field(min_length=1, max_length=80)
    purpose: str = Field(min_length=1, max_length=2000)
    action: str = Field(min_length=1, max_length=4000)
    dialogue: str = Field(default='', max_length=4000)
    framing: str = Field(min_length=1, max_length=500)
    camera_position: str = Field(min_length=1, max_length=500)
    movement: str = Field(min_length=1, max_length=500)
    required: StrictBool = True
    status: Literal['planned', 'filmed', 'skipped'] = 'planned'

class ChecklistItem(StrictModel):
    id: str = Field(min_length=1, max_length=80)
    shot_id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=2000)
    notes: str = Field(default='', max_length=2000)
    completed: StrictBool = False

class ShootingPlan(StrictModel):
    schema_version: Literal[1] = 1
    version: StrictInt = Field(ge=1)
    goal: str = Field(min_length=1, max_length=8000)
    narrative: str = Field(min_length=1, max_length=8000)
    script: list[ScriptBlock] = Field(min_length=1, max_length=80)
    storyboard_shots: list[Shot] = Field(min_length=1, max_length=80)
    checklist: list[ChecklistItem] = Field(min_length=1, max_length=160)
    # kind:id -> protected field names. Server-owned; models cannot remove these.
    protected_properties: dict[str, list[str]] = Field(default_factory=dict)

    @model_validator(mode='after')
    def references(self):
        collections = [self.script, self.storyboard_shots, self.checklist]
        for collection in collections:
            if len({x.id for x in collection}) != len(collection):
                raise ValueError('对象ID必须唯一')
        ids = {x.id for x in self.storyboard_shots}
        if any(not set(x.shot_ids) <= ids or len(set(x.shot_ids)) != len(x.shot_ids) for x in self.script):
            raise ValueError('脚本引用了失效或重复的分镜ID')
        if any(x.shot_id not in ids for x in self.checklist):
            raise ValueError('清单引用了失效分镜ID')
        if {x.shot_id for x in self.checklist} != ids or set().union(*(set(x.shot_ids) for x in self.script)) != ids:
            raise ValueError('每个分镜必须有脚本和清单引用')
        for shot in self.storyboard_shots:
            done = all(x.completed for x in self.checklist if x.shot_id == shot.id)
            if (shot.status == 'filmed') != done:
                raise ValueError('拍摄进度与清单不一致')
        return self

class Target(StrictModel):
    kind: Kind
    id: str = Field(min_length=1, max_length=80)

class PlanPatch(Target):
    changes: dict[str, Any] = Field(min_length=1, max_length=12)

class PlanCommand(StrictModel):
    action: Literal['generate', 'edit', 'regenerate', 'protect']
    expected_revision: StrictInt = Field(ge=0)
    idempotency_key: str = Field(min_length=8, max_length=128, pattern=r'^[a-zA-Z0-9_-]+$')
    goal: str = Field(default='', max_length=8000)
    clarification: str = Field(default='', max_length=8000)
    instruction: str = Field(default='', max_length=8000)
    targets: list[Target] = Field(default_factory=list, max_length=161)
    patches: list[PlanPatch] = Field(default_factory=list, max_length=161)
    protected_fields: list[str] = Field(default_factory=list, max_length=12)
    protect: StrictBool = True

    @model_validator(mode='after')
    def arguments(self):
        if self.action == 'generate' and (not self.goal or self.expected_revision != 0):
            raise ValueError('首次生成需要创意和版本0；已有计划请选中对象局部修改')
        if self.action == 'edit' and not self.patches:
            raise ValueError('手工编辑不能为空')
        if self.action in ('regenerate', 'protect') and not self.targets:
            raise ValueError('必须明确选择修改对象')
        if self.action == 'regenerate' and not self.instruction:
            raise ValueError('请输入修改要求')
        if self.action == 'protect' and not self.protected_fields:
            raise ValueError('请选择保护属性')
        return self

class PlanningResponse(StrictModel):
    plan: ShootingPlan | None
    current_revision: StrictInt = Field(ge=0)
    progress: dict[str, int]
    questions: list[str]
    warnings: list[str]

class PlanningCommandResponse(PlanningResponse):
    replayed: bool = False

class PlanningConflictResponse(ErrorResponse):
    # Conflicts before the first plan and duplicate in-flight requests may not
    # have a plan revision. Timeline/project ConflictResponse requires >= 1.
    current_revision: StrictInt | None = Field(default=None, ge=0)
