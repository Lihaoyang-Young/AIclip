"""任务工作流、工具授权和成片发布。"""

import json
import re
from collections.abc import Callable
from dataclasses import asdict, replace
from pathlib import Path
from subprocess import TimeoutExpired
from tempfile import mkdtemp
from threading import RLock
from typing import Literal

from .analyzer import analyze
from .creation import ASSESSMENT_CONTRACT, CreationPlan, parse_creation
from .pipeline import probe_uploads, publish_plan
from .scene import SceneSkill
from .schemas import EditPlan, JobResult, RenderOptions, Source, Upload
from .transcription import transcribe_selected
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
    '对白复查明确给出句尾时，可以设置 audio_end（原片秒数），将后面至多 0.5 秒的画面静音。'
    'end 仍是画面结束时间，计入用户时长限制。'
)


def _dialogue_review(plan: EditPlan, rows: list[dict], *, review_questions: bool) -> list[str]:
    hints = []
    for index, clip in enumerate(plan.clips):
        audio_end = clip.end if clip.audio_end is None else clip.audio_end
        following = plan.clips[index + 1] if index + 1 < len(plan.clips) else None
        continuous = (
            following is not None and following.source_id == clip.source_id
            and abs(clip.end - following.start) < 0.001 and audio_end == clip.end
        )
        for row in rows:
            if row["source_id"] != clip.source_id:
                continue
            stops = [
                stop for stop in row.get("sentence_stops", ())
                if max(clip.start, audio_end - 2) <= stop <= audio_end + 0.05
            ]
            if not continuous and stops and row["start"] < audio_end < row["end"] - 0.15:
                stop = max(stops)
                hint = f"{clip.source_id} {audio_end:.3f} 秒仍有后续对白，已识别的上一句句尾为 {stop:.3f} 秒。"
                if following is not None and following.source_id != clip.source_id:
                    gap = row.get("sentence_gaps", {}).get(stop)
                    if gap is not None and gap >= 0.33:
                        hint += f"可保留原声并在 {stop + min(gap - 0.03, 0.4):.3f} 秒切换。"
                    elif gap is not None:
                        hint += (
                            f"下一句紧接。若画面适合短暂停留，设置 audio_end={stop:.3f}，"
                            "画面 end 晚约 0.35 秒；也可改选有自然停顿的完整句。"
                        )
                hints.append(hint)
            speech = str(row.get("text", "")).strip()
            if not review_questions or not speech.endswith(("?", "？")):
                continue
            if not clip.start <= row["start"] < row["end"] <= audio_end:
                continue
            next_speech = any(
                other["source_id"] == clip.source_id and row["end"] <= other["start"] <= row["end"] + 2
                and other["end"] <= audio_end for other in rows
            )
            if not next_speech:
                hints.append(
                    f"{clip.source_id} {row['start']:.3f}–{row['end']:.3f} 秒有问句 {speech!r}，"
                    "随后两秒内未识别到同段对白。核对是否有画面回应，否则从同期声实际选段中排除该问句。"
                )
    return list(dict.fromkeys(hints))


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
        with (self.directory / "tool_events.jsonl").open("a", encoding="utf-8") as log:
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
        assessor=None,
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
            folder = Path(mkdtemp(prefix=f"assessment-{self._revision}-", dir=self.directory))
            (folder / "skill.json").write_text(json.dumps(asdict(skill), ensure_ascii=False, indent=2), encoding="utf-8")
            self.sources = []
            self.sources = self._tool("probe", lambda: probe_uploads(uploads))
            self._source_paths = uploads
            prompt = f"{skill.prompt}\n目标：{goal}\n必须逐项评估：{'、'.join(skill.nodes)}。"
            workflow = load_workflow(PRESET_ID)
            request = prompt
            for attempt in (1, 2):
                attempt_dir = folder if attempt == 1 else folder / "retry"
                raw = self._tool("evaluate", lambda: (assessor or analyze)(
                    self.sources, workflow, attempt_dir, prompt_override=request,
                    target_total_s=skill.target_s, response_contract=ASSESSMENT_CONTRACT,
                ))
                try:
                    creation = parse_creation(raw, self.sources, skill, self._revision, goal)
                except ValueError as exc:
                    self._event("evaluate", "rejected", code="INVALID_ASSESSMENT", attempt=attempt)
                    if attempt == 2:
                        raise ValueError(f"素材评估重试后仍未通过：{exc}") from exc
                    nodes = json.dumps(skill.nodes, ensure_ascii=False)
                    request = (
                        f"{prompt}\n上一次评估未通过：{exc}。请重新输出完整 JSON。"
                        f"steps 中的 node 必须逐字使用这些节点：{nodes}，每个恰好出现一次，不得改写。"
                    )
                else:
                    break
            (folder / "creation.json").write_text(
                json.dumps(asdict(creation), ensure_ascii=False, indent=2), encoding="utf-8",
            )
            self.creation = creation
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

    def prepare_edit(self, *, selector=None) -> None:
        with self._lock:
            creation, skill = self.creation, self.skill
            self._require(
                self.stage == "prepare_edit" and creation is not None
                and self._approved.get("creation") == (creation.revision, self.authorization),
                "select_segments", "请先确认当前创作计划",
            )
            self._revision += 1
            self.validation = None
            self._edit_dir = Path(mkdtemp(prefix=f"edit-{self._revision}-", dir=self.directory))
            prompt = (
                f"{skill.prompt}\n只根据已确认的创作计划安排片段，优先覆盖已有素材的节点。"
                "按播放顺序列出 clips，理由说明该段怎样承接上一段。不得把缺失内容写成已拍摄事实。"
                "采访后优先接可印证刚说内容的现场镜头；比赛过程优先保留同一动作或回合中可见的起因和结果。"
                "开场受限时优先取同一画面能看到比赛场地与参与者的区间；避免在原片切点前后不到半秒再切一次。"
                "交代比赛经过时保留可看清的动作、操作结果和对应记分画面，避免把不同回合的比分当成同一个结果。"
                "采访接现场时优先保留能具体解释下个镜头的完整信息，例如组织者提到学校参与时接学生入场，再接同一场比赛的操作。"
                "删减控制器、走动、候场等未展示关键动作的插镜，尤其不要在操作展示后倒叙到准备。"
                "不要用无后续的孤立问句做叙事过渡，也不要仅凭整数秒或画面切点宣称对白完整。"
                "保留对白时，优先在可辨认语义结束后的停顿切出；若整句放不下，选更短但独立成立的句子。\n"
                + json.dumps(asdict(creation), ensure_ascii=False)
            )
            workflow = load_workflow(PRESET_ID)
            request = prompt
            for attempt in (1, 2):
                folder = self._edit_dir / f"proposal-{attempt}"
                self._raw = self._select(selector or analyze, workflow, folder, request, skill.target_s)
                validation = self._tool("validate", lambda: self._review(self._revision))
                if attempt == 1 and validation.plan is not None and self.options.subtitles and self.options.keep_original:
                    folder.mkdir(parents=True, exist_ok=True)
                    rows, _ = transcribe_selected(validation.plan, self.sources, folder, context_s=3)
                    hints = _dialogue_review(validation.plan, rows, review_questions=skill.skill_id == "campus")
                    if hints:
                        self._event("validate", "issue", code="SPEECH_BOUNDARY", hints=hints)
                        self._revision = validation.revision + 1
                        request = (
                            prompt + "\n请按原声复查结果重新组装：" + " ".join(hints)
                            + "\n继续严格遵守剪辑目标中的时间窗和时长上限。"
                            "不要用加长开场或加入无关镜头补足目标时长。保持已有的合规且不受复查影响的段落。"
                            "如果调整采访句尾，尽量保留已确认的关键事实，让接下来的现场画面能印证采访。"
                            + "\n上份方案：" + json.dumps(asdict(validation.plan), ensure_ascii=False)
                        )
                        continue
                self._revision = validation.revision
                self.validation = validation
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "validation.json").write_text(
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

    def render(self) -> JobResult:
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
            self._require(checked == validation, "render", "校验结果与已批准的剪辑方案不一致")
            render_dir = Path(mkdtemp(prefix="render-", dir=self._edit_dir))
            result = self._tool("render", lambda: publish_plan(
                validation.plan, self.sources, render_dir, self.options, transcribe=self.options.subtitles,
            ))
            self.last_success = result
            self.artifact_revision = validation.revision
            self.stage = "complete"
            self._event("publish", "completed", artifact=str(result.output_path.relative_to(self.directory)))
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
