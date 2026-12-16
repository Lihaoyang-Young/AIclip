"""任务工作流、工具授权和成片发布。"""

import json
import re
import threading
from collections.abc import Callable
from dataclasses import asdict, replace
from pathlib import Path
from subprocess import TimeoutExpired
from tempfile import mkdtemp
from threading import RLock
from typing import Literal

from .analyzer import analyze
from .filesystem import comparison_path, io_path
from .creation import ASSESSMENT_CONTRACT, CreationPlan, parse_creation
from .pipeline import probe_uploads, publish_plan
from .scene import SceneSkill
from .schemas import JobResult, RenderOptions, Source, Upload
from .validator import ValidationIssue, ValidationResult, review_plan
from .workflow import PRESET_ID, load_workflow

Authorization = Literal["auto", "collaborative", "fine"]
_TOOL_STAGES = {
    "probe": {"assess"},
    "evaluate": {"assess"},
    "select_segments": {"prepare_edit"},
    "inspect_sources": {"prepare_edit"},
    "assemble": {"prepare_edit"},
    "validate": {"prepare_edit", "render"},
    "render": {"render"},
}
_EDIT_CONTRACT = (
    '可直接调用 {"tool":"assemble","workflow_id":"campus_vlog_v1",'
    '"clips":[{"source_id":"video_01","start":0.0,"end":1.0,"reason":"取舍依据"}]}，'
    '或先调用 {"tool":"inspect_sources","source_ids":["video_01"]} 查询指定原片的精确可剪区间、音轨和关联叙事节点。'
    '已有足够依据时直接组装；需要核对边界或来源时先查询。每次返回一个工具请求。'
)


def _microseconds(value: float) -> int:
    return round(value * 1_000_000)


def _validation_key(result: ValidationResult) -> tuple:
    """Compare approved/revalidated content in the persisted microsecond domain.

    Raw FFprobe/JSON floats can differ below one microsecond after API storage.
    Revision, reasons, captions, issues, repairs and preferences remain exact.
    """
    plan = result.plan
    plan_key = None if plan is None else (
        plan.workflow_id,
        tuple(
            (clip.source_id, _microseconds(clip.start), _microseconds(clip.end), clip.reason)
            for clip in plan.clips
        ),
        tuple(
            (
                caption.source_id, _microseconds(caption.start), _microseconds(caption.end),
                caption.text,
            )
            for caption in plan.captions
        ),
        plan.discarded_captions,
    )
    return plan_key, result.revision, result.issue, result.repairs, result.preferences


class Workspace:
    def __init__(self, directory: Path):
        self.directory = directory.resolve()
        self.authorization: Authorization = "collaborative"
        self.stage = "assess"
        self.sources: list[Source] = []
        self.creation: CreationPlan | None = None
        self.validation: ValidationResult | None = None
        self.last_success: JobResult | None = None
        self.artifact_revision: int | None = None
        self.skill: SceneSkill | None = None
        self.options = RenderOptions()
        self.messages: list[tuple[str, str]] = []
        self.events: list[dict] = []
        self.error: str | None = None
        self._revision = 0
        self._source_paths: tuple[Upload, ...] = ()
        self._raw: str | None = None
        self._edit_dir: Path | None = None
        self._approved: dict[str, tuple[int, Authorization]] = {}
        self._lock = RLock()

    def _event(self, action: str, status: str, **details: object) -> None:
        entry = {"stage": self.stage, "action": action, "status": status, "revision": self._revision, **details}
        with io_path(self.directory / "tool_events.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self.events.append(entry)

    def _require(self, condition: bool, action: str, message: str) -> None:
        if not condition:
            self._event(action, "denied", code="NOT_AUTHORIZED")
            raise PermissionError(message)

    def _tool(self, name: str, operation: Callable):
        self._require(self.stage in _TOOL_STAGES[name], name, "当前阶段不允许执行此工具")
        self._event(name, "started")
        try:
            result = operation()
        except (ValueError, RuntimeError, OSError, TimeoutExpired):
            self._event(name, "failed")
            raise
        self._event(name, "completed")
        return result

    def set_authorization(self, authorization: Authorization) -> None:
        with self._lock:
            if authorization not in ("auto", "collaborative", "fine"):
                raise ValueError("授权模式无效")
            if self.authorization == authorization:
                return
            self.authorization = authorization
            self._approved.clear()
            if self.creation is not None and self.stage != "complete":
                self.stage = "creation_review"
            self._event("authorization", "changed", mode=authorization)

    def invalidate(self) -> None:
        with self._lock:
            self._approved.clear()
            self.stage = "assess"
            self.creation = self.validation = None
            self.error = None
            self._event("revision", "invalidated")

    def _assert_sources(self, uploads: tuple[Upload, ...]) -> None:
        input_dir = self.directory / "input"
        if any(
            upload.path.resolve().parent != input_dir
            or not re.fullmatch(r"video_[0-9]+", upload.source_id)
            or upload.path.stem != upload.source_id
            for upload in uploads
        ):
            raise ValueError("只能使用当前任务登记的素材")

    def assess(
        self, uploads: tuple[Upload, ...], goal: str, skill: SceneSkill, options: RenderOptions, *,
        assessor=None, prompt_override: str | None = None,
    ) -> None:
        with self._lock:
            self._assert_sources(uploads)
            if options.music is not None and options.music.resolve().parent != self.directory:
                raise ValueError("配乐必须保存在当前任务内")
            self._approved.clear()
            self.stage = "assess"
            self.creation = self.validation = None
            self._revision += 1
            self.skill, self.options = skill, options
            folder = Path(mkdtemp(prefix=f"assessment-{self._revision}-", dir=io_path(self.directory, force_extended=True)))
            io_path(folder / "skill.json").write_text(json.dumps(asdict(skill), ensure_ascii=False, indent=2), encoding="utf-8")
            self.sources = []
            self.sources = self._tool("probe", lambda: probe_uploads(uploads))
            self._source_paths = uploads
            prompt = prompt_override if prompt_override is not None else (
                f"{skill.prompt}\n目标：{goal}\n必须逐项评估：{'、'.join(skill.nodes)}。"
            )
            workflow = load_workflow(PRESET_ID)
            raw = self._tool("evaluate", lambda: (assessor or analyze)(
                self.sources, workflow, folder, prompt_override=prompt,
                target_total_s=skill.target_s, response_contract=ASSESSMENT_CONTRACT,
            ))
            try:
                self.creation = parse_creation(raw, self.sources, skill, self._revision, goal)
            except ValueError:
                self._event("evaluate", "rejected", code="INVALID_ASSESSMENT")
                raise
            io_path(folder / "creation.json").write_text(
                json.dumps(asdict(self.creation), ensure_ascii=False, indent=2), encoding="utf-8",
            )
            self.stage = "creation_review"

    def approve(self, milestone: str, revision: int, *, automatic: bool = False) -> None:
        with self._lock:
            stages = {"creation": "creation_review", "preference": "preference_review", "cut": "cut_review"}
            self._require(stages.get(milestone) == self.stage, milestone, "当前没有这项待确认操作")
            self._require(not automatic or self.authorization == "auto", milestone, "需要用户确认")
            current = self.creation if milestone == "creation" else self.validation
            self._require(current is not None and revision == current.revision, milestone, "方案已更新，请确认最新版本")
            self._approved[milestone] = (revision, self.authorization)
            self._event(milestone, "approved", automatic=automatic, mode=self.authorization)
            self.stage = {"creation": "prepare_edit", "preference": "cut_review", "cut": "render"}[milestone]

    def _review(self, revision: int) -> ValidationResult:
        validation = review_plan(self._raw, self.sources, PRESET_ID, revision, self.skill)
        if validation.plan is None:
            return validation
        first_use = {}
        for index, clip in enumerate(validation.plan.clips):
            first_use.setdefault(clip.source_id, index)
        preferences = list(validation.preferences)
        previous = 0
        for step in self.creation.steps:
            positions = [first_use[source_id] for source_id in step.source_ids if source_id in first_use]
            if not positions:
                message = (
                    f"{step.node}缺少已登记依据，创作计划提供了降级方案"
                    if not step.source_ids else f"未选用{step.node}的参考素材"
                )
                preferences.append(ValidationIssue("STORY_COVERAGE", message))
            elif max(positions) < previous:
                preferences.append(ValidationIssue("STORY_ORDER", f"{step.node}的参考素材先于上一节点出现"))
            else:
                previous = min(position for position in positions if position >= previous)
        return replace(validation, preferences=tuple(preferences))

    def _tool_request(self, proposal: str) -> dict:
        if not isinstance(proposal, str):
            raise ValueError("模型没有返回剪辑方案文本")
        text = proposal.strip()
        lines = text.splitlines()
        if len(lines) >= 3 and lines[0].lower() in ("```", "```json") and lines[-1] == "```":
            text = "\n".join(lines[1:-1])
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            # 格式错误交给 Validator 诊断。
            return {}
        return data if isinstance(data, dict) else {}

    def _inspect_sources(self, source_ids: object) -> list[dict]:
        by_id = {source.source_id: source for source in self.sources}
        if not isinstance(source_ids, list) or not source_ids or any(
            not isinstance(source_id, str) or source_id not in by_id for source_id in source_ids
        ):
            self._event("inspect_sources", "rejected", code="INVALID_SOURCE_IDS")
            raise ValueError("查询必须使用当前任务登记的素材编号")
        return [
            {"source_id": source_id, "start": by_id[source_id].video_start_s,
             "end": by_id[source_id].duration_s, "has_audio": by_id[source_id].has_audio,
             "story_nodes": [step.node for step in self.creation.steps if source_id in step.source_ids]}
            for source_id in dict.fromkeys(source_ids)
        ]

    def _select(self, selector, workflow, folder, prompt, target) -> str:
        for turn in range(2):
            proposal = self._tool("select_segments", lambda: selector(
                self.sources, workflow, folder / f"turn-{turn + 1}", prompt_override=prompt,
                allow_reorder=True, target_total_s=target, response_contract=_EDIT_CONTRACT,
            ))
            request = self._tool_request(proposal)
            name = request.get("tool", "assemble")
            if name == "assemble":
                return self._tool("assemble", lambda: proposal)
            self._require(name == "inspect_sources", "agent_tool", "模型请求了当前阶段禁止的工具")
            self._require(turn == 0, "inspect_sources", "素材查询次数已达上限，请重新生成剪辑方案")
            result = self._tool("inspect_sources", lambda: self._inspect_sources(request.get("source_ids")))
            self._event("inspect_sources", "returned", source_ids=[row["source_id"] for row in result])
            prompt += "\n素材查询结果：\n" + json.dumps(result, ensure_ascii=False) + "\n现在请调用 assemble。"
        raise RuntimeError("模型没有完成剪辑方案")

    def prepare_edit(self, *, selector=None, prompt_override: str | None = None) -> None:
        with self._lock:
            creation, skill = self.creation, self.skill
            self._require(
                self.stage == "prepare_edit" and creation is not None
                and self._approved.get("creation") == (creation.revision, self.authorization),
                "select_segments", "请先确认当前创作计划",
            )
            self._revision += 1
            self.validation = None
            self._edit_dir = Path(mkdtemp(prefix=f"edit-{self._revision}-", dir=io_path(self.directory, force_extended=True)))
            prompt = prompt_override if prompt_override is not None else (
                f"{skill.prompt}\n只根据已确认的创作计划安排片段，优先覆盖已有素材的节点。"
                "按播放顺序列出 clips，理由说明对应内容。不得把缺失内容写成已拍摄事实。\n"
                + json.dumps(asdict(creation), ensure_ascii=False)
            )
            workflow = load_workflow(PRESET_ID)
            request = prompt
            for attempt in (1, 2):
                folder = self._edit_dir / f"proposal-{attempt}"
                self._raw = self._select(selector or analyze, workflow, folder, request, skill.target_s)
                validation = self._tool("validate", lambda: self._review(self._revision))
                self._revision = validation.revision
                self.validation = validation
                io_path(folder).mkdir(parents=True, exist_ok=True)
                io_path(folder / "validation.json").write_text(
                    json.dumps(asdict(validation), ensure_ascii=False, indent=2), encoding="utf-8",
                )
                for issue in validation.repairs + validation.preferences:
                    self._event("validate", "issue", code=issue.code, clip=issue.clip)
                if validation.issue is None:
                    break
                issue = validation.issue
                self._event("validate", "rejected", code=issue.code, clip=issue.clip)
                if attempt == 2:
                    raise ValueError(issue.message)
                self._revision += 1
                request = f"{prompt}\n上一份剪辑方案被拒绝（{issue.code}）。{issue.message}。重新生成完整方案。"
            self.stage = (
                "preference_review" if self.authorization == "fine" and validation.preferences else "cut_review"
            )

    def render(
        self,
        *,
        cancel_event: threading.Event | None = None,
        asr_config: dict | None = None,
    ) -> JobResult:
        with self._lock:
            validation = self.validation
            self._require(
                self.stage == "render" and validation is not None and validation.plan is not None
                and self._approved.get("cut") == (validation.revision, self.authorization),
                "render", "剪辑方案未获准，或已被替换",
            )
            self._assert_sources(self._source_paths)
            self._require(
                {(source.source_id, source.path) for source in self.sources}
                == {(upload.source_id, upload.path.resolve()) for upload in self._source_paths},
                "render", "素材与当前任务登记不一致",
            )
            self._require(
                self.authorization != "fine" or not validation.preferences
                or self._approved.get("preference") == (validation.revision, self.authorization),
                "render", "请先确认策略偏差",
            )
            # 使用原始已校验内容复查渲染所持修订，用户确认之后不改动方案。
            checked = self._tool(
                "validate", lambda: self._review(validation.revision - bool(validation.repairs)),
            )
            self._require(
                _validation_key(checked) == _validation_key(validation),
                "render", "校验结果与已批准的剪辑方案不一致",
            )
            render_dir = Path(mkdtemp(prefix="render-", dir=io_path(self._edit_dir, force_extended=True)))
            result = self._tool("render", lambda: publish_plan(
                validation.plan, self.sources, render_dir, self.options,
                transcribe=self.options.subtitles, cancel_event=cancel_event,
                asr_config=asr_config,
            ))
            self.last_success = result
            self.artifact_revision = validation.revision
            self.stage = "complete"
            self._event("publish", "completed", artifact=str(
                comparison_path(result.output_path).relative_to(comparison_path(self.directory))
            ))
            return result

    def advance(self) -> None:
        """自动模式连跑，其他模式推进至下一个确认点。"""
        with self._lock:
            self.error = None
            try:
                if self.stage == "creation_review" and self.authorization == "auto":
                    self.approve("creation", self.creation.revision, automatic=True)
                if self.stage == "prepare_edit":
                    self.prepare_edit()
                if self.stage == "cut_review" and self.authorization == "auto":
                    self.approve("cut", self.validation.revision, automatic=True)
                if self.stage == "render":
                    self.render()
            except (OSError, RuntimeError, ValueError, TimeoutExpired) as exc:
                self.error = str(exc)
