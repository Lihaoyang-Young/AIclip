"""DU-03 real Analyzer/ASR/FFmpeg handlers backed by SQLite, not Streamlit state."""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import uuid
from dataclasses import asdict, replace
from pathlib import Path
from core.filesystem import io_path
from typing import Any
from urllib.parse import urlsplit

from core.analyzer import analyze
from core.creation import CreationPlan, parse_creation
from core.editor import _segment_lengths
from core.pipeline import probe_uploads
from core.scene import SceneSkill, load_skills
from core.schemas import RenderOptions, Upload, validate_captions, validate_plan
from core.validator import ValidationIssue, ValidationResult
from core.workflow import PRESET_ID
from core.workspace import Workspace
from server.artifacts import ArtifactService
from server.assets import AssetService
from server.cache import AnalysisCacheService, build_cache_material, full_text_sha256
from server.config import Settings
from server.database import Database
from server.jobs import ClaimedJob, JobService
from server.models import JobResponse, ProjectResponse
from server.plans import PlanService, edit_plan_payload
from server.services import ProjectService, ServiceError, _json_dumps, _json_loads
from server.worker import JobContext, JobOutcome

ANALYZER_VERSION = "du03-core-adapter-1"
_CACHE_SCHEMA = {"type": "object"}
_ASSESSMENT_GROUNDING = (
    "证据纪律：只写素材中可直接看到或听到的事实，不得为满足目标、叙事结构或预期补拍而补全。"
    "物体名称须同时核对可见的颜色和形状，区分圆环、实心圆盘、锥体、目标底座与立柱；"
    "不得用赛事常识或剪辑目标推断素材里有什么。"
    "只有连续画面清楚显示夹爪接触、夹紧、提升和移动，才可写夹取、抓取、搬运或放置；"
    "只能确认行驶、靠近、接触、推动或堆叠时，就使用相应的保守动词。"
    "若无法确认具体操作，必须保留缺口并填写action、purpose、fallback，不得宣称已覆盖；新增素材不自动等于缺口已覆盖。"
    "人物只写可见行为，不推断未清楚显示的视线、情绪、身份或观众反应。"
    "只有明确听到时才引用对白或具体声源，否则使用现场环境声等中性表述。"
    "evidence引用的每个时间区间都必须直接包含对应物体、动作或人物行为，不得把其他时刻的画面归入该区间。"
    "各step建议选段时长必须合计等于目标秒数，在summary写明时长算式；"
    "仅允许输出帧量化造成的既有容差，不得输出不足或超出的算术。"
    "没有明确结果画面时继续说明缺口与降级，不得虚构颁奖、比分或名次。"
    "无论节点是纯缺口还是同时含可用素材的混合节点，只要存在缺口，action必须只写该缺口所需的补拍动作，"
    "purpose必须只写该补拍用途，fallback写现有素材的降级用法；source_ids和evidence可描述可用素材，"
    "但不得把已有画面的动作或用途填进补拍action或purpose。"
    "证据时间区间应按实际镜头切换收紧，宁可缩短也不跨入不支持该描述的相邻镜头。"
    "物体形状无法确认时只写可见颜色加物体等中性词，不列举圆盘或锥体等猜测；"
    "排队区不得推断为赛前或赛后，人物身份只采用明确字幕等直接证据。"
    "若画面直接可见黄色六边形底座及竖直立柱/箭头柱，必须分别使用这些名称；"
    "不得称为黄色锥状标记或锥体，也不得把底座与立柱合并成锥状物体；无法确认时仅写黄色物体。"
    "每项证据描述必须停留在单一镜头内；人物采访在溶解或转场前结束，硬切只写切换，不得写成摇镜。"
    "没有明确字幕等直接身份证据时，一律写人群或人员；不得仅据外观写学生、观众或军人，"
    "穿迷彩服的人只能按其可见服装描述。"
    "每一轮（包括只含现有素材的第一轮）的summary都必须以‘时长算式：’明确列出各节点建议秒数并相加等于目标秒数；"
    "evidence时间区间不能替代该算式。"
    "任何颜色都不得凭局部形状或颜色猜测锥体；除非能直接辨认完整圆锥形物体，否则不得使用锥体或锥状。"
    "红圆环堆叠在黄色底座上仍是红圆环，不得写成橙色锥体；橙色电缆或电源设备不是赛场锥体。"
    "若采访约9.4秒开始溶解，使用0–9秒或更短，不得写0–12秒；其他镜头同样在切点前结束。"
    "人群仅站立时不得写观看、围观或观众反应。"
    "纯缺口（source_ids=[]）的evidence必须为空字符串，不得把‘素材中无…’等缺口说明写入evidence；"
    "缺口说明只能写入action、purpose、fallback。混合节点保留source_ids时，evidence只写这些素材实际可见或可听的内容。"
)


def _skill(snapshot: dict[str, Any]) -> SceneSkill:
    values = dict(snapshot)
    values["nodes"] = tuple(values["nodes"])
    return SceneSkill(**values)


def _creation_semantics(creation: CreationPlan) -> dict[str, Any]:
    """Exclude revision bookkeeping from the content understood by the model/cache."""
    return {
        "goal": creation.goal,
        "summary": creation.summary,
        "steps": [asdict(step) for step in creation.steps],
    }


def sanitize_asr_captions(
    rows: Any, sources: list[Any],
) -> tuple[tuple[Any, ...], tuple[str, ...]]:
    """Validate raw ASR rows through the legacy caption contract.

    Returns ``(captions, warnings)``. Invalid rows (non-string/blank/NUL/too
    long text, unknown source, bad or out-of-range time) are discarded and
    summarized in one warning; they never become Timeline clips or fail the
    selection job. Reusable by the F-04 legacy subtitle job.
    """
    captions, discarded = validate_captions(rows, sources)
    warnings: tuple[str, ...] = ()
    if discarded:
        warnings = (f"已跳过 {discarded} 条无效字幕。",)
    return captions, warnings


def _validation(payload: dict[str, Any], sources: list, workflow_id: str) -> ValidationResult:
    # Persisted API plans use integer microseconds while FFprobe exposes binary
    # floats (for example 24.023999999999997 -> 24.024000). Validate the stored
    # boundaries in that same microsecond domain; Workspace.render still reruns
    # the original raw-plan Validator against the original probe values below.
    quantized_sources = [
        replace(
            source,
            video_start_s=round(source.video_start_s * 1_000_000) / 1_000_000,
            duration_s=round(source.duration_s * 1_000_000) / 1_000_000,
        )
        for source in sources
    ]
    clips = [
        {
            "source_id": clip["source_id"],
            "start": clip["start_us"] / 1_000_000,
            "end": clip["end_us"] / 1_000_000,
            "reason": clip["reason"],
        }
        for clip in payload["clips"]
    ]
    plan = validate_plan(
        _json_dumps({"workflow_id": workflow_id, "clips": clips}),
        quantized_sources,
        workflow_id,
        allow_reorder=True,
    )
    return ValidationResult(
        plan=plan,
        revision=int(payload["revision"]),
        repairs=tuple(ValidationIssue(**item) for item in payload["repairs"]),
        preferences=tuple(ValidationIssue(**item) for item in payload["preferences"]),
    )


class AnalysisService:
    """Use Workspace only as an ephemeral adapter reconstructed from SQLite."""

    def __init__(
        self,
        settings: Settings,
        database: Database,
        projects: ProjectService,
        assets: AssetService,
        jobs: JobService,
        plans: PlanService,
        artifacts: ArtifactService,
        timelines: Any | None = None,
    ) -> None:
        self.settings = settings
        self.database = database
        self.projects = projects
        self.assets = assets
        self.jobs = jobs
        self.plans = plans
        self.artifacts = artifacts
        self.timelines = timelines
        self.cache = AnalysisCacheService(database)

    @staticmethod
    def _endpoint(url: str) -> str:
        parsed = urlsplit(url)
        return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"

    def _validate_provider_url(self, url: str) -> None:
        parsed = urlsplit(url)
        production = parsed.scheme == "https" and parsed.hostname == "dashscope.aliyuncs.com"
        loopback = (
            self.settings.provider_allow_loopback
            and parsed.scheme == "http"
            and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        )
        if not production and not loopback:
            raise ServiceError(503, "provider_url_forbidden", "分析服务地址不在允许范围")

    def _require_provider(self) -> None:
        if not self.settings.dashscope_api_key:
            raise ServiceError(
                503, "provider_not_configured", "真实分析服务尚未配置，请联系管理员",
            )
        self._validate_provider_url(self.settings.analysis_api_url)

    def create_assessment(
        self,
        *,
        owner_id: str,
        project_id: str,
        asset_ids: list[str],
        goal: str,
        target_duration_us: int,
        prompt: str | None,
        skill_id: str,
        mode: str,
        render_options: dict[str, Any],
        expected_revision: int,
        idempotency_key: str,
    ) -> tuple[JobResponse, ProjectResponse, bool]:
        if (
            not asset_ids or len(asset_ids) > 50 or len(set(asset_ids)) != len(asset_ids)
            or any(not isinstance(asset_id, str) or not asset_id for asset_id in asset_ids)
        ):
            raise ServiceError(422, "validation_failed", "请选择1到50个不重复素材")
        goal = goal.strip()
        if not goal or len(goal) > 2000:
            raise ServiceError(422, "validation_failed", "剪辑目标不能为空且最多2000字")
        if prompt is not None and len(prompt) > 10_000:
            raise ServiceError(422, "validation_failed", "自定义提示词最多10000字")
        if (
            type(target_duration_us) is not int
            or target_duration_us < 1_000_000
            or target_duration_us > 600_000_000
            or target_duration_us % 1_000_000
        ):
            raise ServiceError(422, "validation_failed", "目标时长须为1到600秒的整数秒")
        if mode not in {"auto", "collaborative", "fine"}:
            raise ServiceError(422, "validation_failed", "协作模式无效")
        if any(type(render_options.get(key)) is not bool for key in ("subtitles", "keep_original", "fade")):
            raise ServiceError(422, "validation_failed", "字幕、原声和淡黑设置必须为布尔值")
        skills = load_skills()
        if skill_id not in skills:
            raise ServiceError(422, "validation_failed", "场景Skill不存在")
        # Subtitles are a RenderOptions concern; changing them must not create a
        # different paid analysis Skill snapshot when no analysis prompt changes.
        skill = skills[skill_id].customize(
            target_s=target_duration_us // 1_000_000,
        )
        for asset_id in asset_ids:
            asset = self.assets.resources.get_asset(owner_id, project_id, asset_id)
            if asset["media_type"] != "video":
                raise ServiceError(422, "validation_failed", "素材分析只接受视频Asset；音频请用作配乐")
        music_asset_id = render_options.get("music_asset_id")
        if music_asset_id is not None:
            music_asset = self.assets.resources.get_asset(
                owner_id, project_id, music_asset_id,
            )
            if music_asset["media_type"] != "audio":
                raise ServiceError(422, "validation_failed", "配乐必须引用音频Asset")
        endpoint = self._endpoint(self.settings.analysis_api_url)
        input_data = {
            "asset_ids": asset_ids,
            "goal": goal,
            "target_duration_us": target_duration_us,
            "prompt": prompt.strip() if prompt and prompt.strip() else None,
            "skill_snapshot": asdict(skill),
            "mode": mode,
            "render_options": {
                **{
                    key: render_options[key]
                    for key in ("subtitles", "keep_original", "fade")
                },
                "music_asset_id": music_asset_id,
            },
            "model": {
                "id": self.settings.analysis_model,
                "revision": self.settings.analysis_model_revision,
            },
            "provider_endpoint": endpoint,
        }
        digest = self.jobs.input_digest("assessment", input_data)
        def record_current_conversation(
            connection: sqlite3.Connection, _current: sqlite3.Row,
        ) -> int:
            # JobService checks idempotency and active identical input in this
            # same BEGIN IMMEDIATE transaction before invoking this callback.
            # A fresh-key double submit therefore cannot add a duplicate
            # conversation or race a separate revision check before Job creation.
            return self.plans.record_conversation(
                owner_id=owner_id,
                project_id=project_id,
                goal=goal,
                expected_revision=expected_revision,
                idempotency_key=idempotency_key,
                connection=connection,
            ).project_revision

        job_id = uuid.uuid4().hex
        job, created = self.jobs.create(
            owner_id=owner_id,
            project_id=project_id,
            job_type="assessment",
            input_data=input_data,
            expected_revision=expected_revision,
            idempotency_key=idempotency_key,
            state_changes={
                "analysis_input_hash": digest,
                "assessment_job_id": job_id,
                "analysis_settings": input_data,
                "workflow_mode": mode,
                "workflow_stage": "assess",
                "scene_skill_snapshot": asdict(skill),
                "export_settings": input_data["render_options"],
                # Invalidate descendants before the new assessment finishes. An
                # already-running render may remain historical, never current.
                "selection_job_id": None,
                "selection_input_hash": None,
                "render_job_id": None,
                "render_input_hash": None,
                "edit_plan_ref": None,
            },
            job_id=job_id,
            supersede_waiting_types=("assessment", "selection", "render"),
            before_create=record_current_conversation,
        )
        return job, self.projects.get(owner_id, project_id), created

    def _stage_workspace(
        self, claimed: ClaimedJob, settings: dict[str, Any], kind: str,
    ) -> tuple[Workspace, list, list[dict[str, Any]], SceneSkill]:
        workdir = self.settings.work_root / f"{claimed.job_id}-{claimed.attempt}" / kind
        input_dir = workdir / "input"
        io_path(input_dir).mkdir(parents=True, exist_ok=True)
        uploads = []
        bindings = []
        for index, asset_id in enumerate(settings["asset_ids"], start=1):
            source_path, asset = self.assets.media_path(
                claimed.owner_id, claimed.project_id, asset_id,
            )
            source_id = f"video_{index:02d}"
            staged = input_dir / f"{source_id}.mp4"
            try:
                os.link(io_path(source_path), io_path(staged))
            except OSError:
                shutil.copyfile(io_path(source_path), io_path(staged))
            uploads.append(Upload(source_id, staged))
            bindings.append({
                "source_id": source_id,
                "asset_id": asset_id,
                "content_hash": asset["content_hash"],
            })
        sources = probe_uploads(uploads)
        skill = _skill(settings["skill_snapshot"])
        options_data = settings["render_options"]
        music = None
        if options_data.get("music_asset_id"):
            music_asset = self.assets.resources.get_asset(
                claimed.owner_id, claimed.project_id, options_data["music_asset_id"],
            )
            if music_asset["media_type"] != "audio":
                raise ServiceError(422, "validation_failed", "配乐必须引用音频Asset")
            # Freeze the optional input inside this attempt, as required by Core.
            # A copy/probe failure must not bypass the Renderer's visible fallback.
            staged_music = workdir / "music.audio"
            try:
                shutil.copyfile(
                    io_path(self.assets.store.resolve(music_asset["storage_key"])), io_path(staged_music),
                )
            except OSError:
                music = workdir / "unavailable-music.audio"
            else:
                music = staged_music
        options = RenderOptions(
            subtitles=options_data["subtitles"],
            keep_original=options_data["keep_original"],
            fade=options_data["fade"],
            music=music,
        )
        workspace = Workspace(workdir)
        workspace.authorization = settings["mode"]
        workspace.sources = sources
        workspace.skill = skill
        workspace.options = options
        workspace._source_paths = tuple(uploads)
        return workspace, sources, bindings, skill

    def _material(
        self,
        *,
        analysis_type: str,
        sources: list,
        settings: dict[str, Any],
        skill: SceneSkill,
        prompt: str,
        target: dict[str, Any],
        result_schema_version: str,
    ) -> dict[str, Any]:
        return build_cache_material(
            analysis_type=analysis_type,
            media=[
                {
                    "asset_id": binding["asset_id"],
                    "content_hash": binding["content_hash"],
                    "selected_streams": {
                        "video": source.video_stream_index,
                        "audio": source.audio_stream_index,
                    },
                    "source_range": {
                        "start_us": int(round(source.video_start_s * 1_000_000)),
                        "end_us": int(round(source.duration_s * 1_000_000)),
                    },
                }
                for binding, source in zip(settings["bindings"], sources)
            ],
            model=settings["model"],
            prompt=prompt,
            skill={
                "id": skill.skill_id,
                "version": skill.version,
                "snapshot": asdict(skill),
            },
            parameters={
                # Mode and RenderOptions still live in the frozen Job input, but
                # do not alter Analyzer output. Target duration affects selection.
                "target_duration_us": settings["target_duration_us"],
            },
            analyzer_version=ANALYZER_VERSION,
            result_schema_version=result_schema_version,
            target=target,
        )

    def _analyze(
        self,
        claimed: ClaimedJob,
        context: JobContext,
        sources: list,
        workflow: Any,
        folder: Path,
        kwargs: dict[str, Any],
    ) -> str:
        settings = claimed.input if claimed.type == "assessment" else claimed.input["analysis_settings"]
        self._require_provider()
        context.check()
        call_number = int(getattr(context, "provider_calls", 0)) + 1
        context.provider_calls = call_number
        self.jobs.record_event(
            claimed,
            action="provider_started",
            payload={"call": call_number, "model": settings["model"]["id"]},
        )
        try:
            raw = analyze(
                sources,
                workflow,
                folder,
                **kwargs,
                api_key=self.settings.dashscope_api_key,
                model=settings["model"]["id"],
                api_url=self.settings.analysis_api_url,
                timeout_s=self.settings.analysis_timeout_s,
                allow_dotenv=False,
            )
        except (TimeoutError, subprocess.TimeoutExpired) as exc:
            self.jobs.record_event(
                claimed, action="provider_failed", status="failed",
                payload={"call": call_number, "code": "provider_timeout"},
            )
            raise ServiceError(
                504, "provider_timeout", "分析服务响应超时，可安全重试", retryable=True,
            ) from exc
        except Exception:
            self.jobs.record_event(
                claimed, action="provider_failed", status="failed",
                payload={"call": call_number},
            )
            raise
        usage = None
        meta_path = folder / "analysis_meta.json"
        if io_path(meta_path).exists():
            usage = _json_loads(io_path(meta_path).read_text(encoding="utf-8")).get("usage")
        self.jobs.record_event(
            claimed,
            action="provider_completed",
            payload={"call": call_number, "usage": usage},
        )
        context.check()
        return raw

    def assess(self, claimed: ClaimedJob, context: JobContext) -> JobOutcome:
        settings = dict(claimed.input)
        skill = _skill(settings["skill_snapshot"])
        next_revision = self.plans.next_revision(
            claimed.owner_id, claimed.project_id, "creation_plan",
        )
        custom = settings.get("prompt")
        requirements = (
            f"目标：{settings['goal']}\n"
            f"必须逐项评估：{'、'.join(skill.nodes)}。"
            "每个 step 的 node 必须原样使用上述名称，不得翻译或改写。"
        )
        # A custom prompt replaces the preset creative guidance, not the user's
        # goal or the Skill's structural node contract. Keep its full text while
        # always sending the exact enum required by parse_creation.
        prompt = (
            f"{custom}\n{requirements}" if custom
            else f"{skill.prompt}\n{requirements}\n{_ASSESSMENT_GROUNDING}"
        )
        workspace, sources, bindings, skill = self._stage_workspace(
            claimed, settings, "assessment",
        )
        settings["bindings"] = bindings
        material = self._material(
            analysis_type="assessment",
            sources=sources,
            settings=settings,
            skill=skill,
            prompt=prompt,
            target={"goal": settings["goal"]},
            result_schema_version="creation-plan-v1",
        )
        cached = self.cache.lookup_ready(
            owner_id=claimed.owner_id, project_id=claimed.project_id, material=material,
        )
        provider_calls = 0
        if cached is not None:
            creation = parse_creation(
                _json_dumps(cached["result"]["plan"]),
                sources,
                skill,
                next_revision,
                settings["goal"],
            )
        else:
            self._require_provider()
            workspace._revision = next_revision - 1

            def assessor(source_rows: list, workflow: Any, folder: Path, **kwargs: Any) -> str:
                nonlocal provider_calls
                provider_calls += 1
                # Core receives a composed override in both branches; preserve
                # whether the original product input was user-custom or preset.
                kwargs["prompt_source"] = "custom" if custom else "preset"
                return self._analyze(claimed, context, source_rows, workflow, folder, kwargs)

            try:
                workspace.assess(
                    tuple(workspace._source_paths),
                    settings["goal"],
                    skill,
                    workspace.options,
                    assessor=assessor,
                    prompt_override=prompt,
                )
            except ValueError as exc:
                raise ServiceError(
                    422, "invalid_assessment", "素材评估结果未通过校验，请调整后重试",
                ) from exc
            creation = workspace.creation
            if creation is None:
                raise ServiceError(422, "invalid_assessment", "素材评估没有生成有效计划")
            self.cache.store_ready(
                owner_id=claimed.owner_id,
                project_id=claimed.project_id,
                material=material,
                result={"plan": asdict(creation), "asset_bindings": bindings},
                result_schema=_CACHE_SCHEMA,
            )
        ref = self.plans.publish_creation(claimed, creation, skill, bindings)
        result = {
            "creation_plan_ref": ref,
            "cached": cached is not None,
            "provider_calls": provider_calls,
        }
        if settings["mode"] == "auto":
            current = self.projects.get(claimed.owner_id, claimed.project_id)
            self.plans.approve(
                owner_id=claimed.owner_id,
                project_id=claimed.project_id,
                milestone="creation",
                plan_revision=ref["revision"],
                plan_hash=ref["hash"],
                expected_revision=current.project_revision,
                automatic=True,
            )
            return JobOutcome("succeeded", result)
        return JobOutcome("waiting_approval", result, 0.8)

    def _has_approval(
        self,
        owner_id: str,
        project_id: str,
        milestone: str,
        ref: dict[str, Any],
        mode: str,
    ) -> bool:
        with self.database.read() as connection:
            row = connection.execute(
                "SELECT 1 FROM plan_approvals WHERE project_id = ? AND owner_id = ? "
                "AND milestone = ? AND plan_revision = ? AND plan_hash = ? AND mode = ?",
                (
                    project_id, owner_id, milestone, ref["revision"],
                    ref["hash"], mode,
                ),
            ).fetchone()
        return row is not None

    def _assert_selection_base(
        self, claimed: ClaimedJob, creation_ref: dict[str, Any],
    ) -> None:
        """Reject a stale selection before model/ASR work or at transaction CAS."""
        with self.database.read() as connection:
            project = connection.execute(
                "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? "
                "AND status = 'active'",
                (claimed.project_id, claimed.owner_id),
            ).fetchone()
            if project is None:
                raise ServiceError(409, "stale_job", "项目不可执行旧选段任务")
            state = _json_loads(project["state_json"])
            if (
                state.get("selection_input_hash") != claimed.input_hash
                or state.get("creation_plan_ref") != creation_ref
            ):
                raise ServiceError(409, "stale_job", "已有新的选段输入，旧任务未执行")
            self.plans.selection_base_ref(
                connection, claimed.owner_id, claimed.project_id, state,
                claimed.input.get("base_timeline_ref"),
            )

    def select(self, claimed: ClaimedJob, context: JobContext) -> JobOutcome:
        settings = claimed.input["analysis_settings"]
        with self.database.read() as connection:
            project = connection.execute(
                "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? "
                "AND status = 'active'",
                (claimed.project_id, claimed.owner_id),
            ).fetchone()
        if project is None:
            raise ServiceError(409, "stale_job", "项目不可执行旧选段任务")
        state = _json_loads(project["state_json"])
        creation_ref = claimed.input["creation_plan_ref"]
        if state.get("selection_input_hash") != claimed.input_hash or state.get("creation_plan_ref") != creation_ref:
            raise ServiceError(409, "stale_job", "已有新的选段输入，旧任务未执行")
        if not self._has_approval(
            claimed.owner_id, claimed.project_id, "creation", creation_ref, settings["mode"],
        ):
            raise ServiceError(409, "approval_required", "当前创作计划尚未批准")
        self._assert_selection_base(claimed, creation_ref)
        workspace, sources, bindings, skill = self._stage_workspace(claimed, settings, "selection")
        creation_payload = self.plans.document(
            claimed.owner_id, claimed.project_id, creation_ref,
        )
        creation = parse_creation(
            _json_dumps(creation_payload["plan"]),
            sources,
            skill,
            int(creation_payload["plan"]["revision"]),
            creation_payload["plan"]["goal"],
        )
        workspace.creation = creation
        workspace.stage = "prepare_edit"
        workspace._approved["creation"] = (creation.revision, settings["mode"])
        next_revision = self.plans.next_revision(
            claimed.owner_id, claimed.project_id, "edit_plan",
        )
        workspace._revision = next_revision - 1
        creation_semantics = _creation_semantics(creation)
        prompt = (
            f"{skill.prompt}\n只根据已确认的创作计划安排片段，优先覆盖已有素材的节点。"
            "按播放顺序列出 clips，理由说明对应内容。不得把缺失内容写成已拍摄事实。\n"
            + _json_dumps(creation_semantics)
        )
        material_settings = {**settings, "bindings": bindings}
        material = self._material(
            analysis_type="selection",
            sources=sources,
            settings=material_settings,
            skill=skill,
            prompt=prompt,
            target={
                "creation_plan_sha256": full_text_sha256(_json_dumps(creation_semantics)),
            },
            result_schema_version="edit-plan-v1",
        )
        cached = self.cache.lookup_ready(
            owner_id=claimed.owner_id, project_id=claimed.project_id, material=material,
        )
        provider_calls = 0
        if cached is not None:
            validation = replace(
                _validation(cached["result"], sources, PRESET_ID),
                revision=next_revision,
            )
            workspace._raw = cached["result"]["raw_plan"]
        else:
            self._require_provider()

            def selector(source_rows: list, workflow: Any, folder: Path, **kwargs: Any) -> str:
                nonlocal provider_calls
                provider_calls += 1
                # Selection guidance is server-composed from the Skill and the
                # approved plan, even when the earlier assessment was custom.
                kwargs["prompt_source"] = "preset"
                return self._analyze(claimed, context, source_rows, workflow, folder, kwargs)

            try:
                workspace.prepare_edit(selector=selector, prompt_override=prompt)
            except (ValueError, PermissionError) as exc:
                validation = workspace.validation
                issue = validation.issue if validation is not None else None
                issue_code = issue.code if issue is not None else "WORKFLOW_STAGE_REJECTED"
                self.jobs.record_event(
                    claimed,
                    action="validation_rejected",
                    status="failed",
                    payload={
                        "code": issue_code,
                        "clip": issue.clip if issue is not None else None,
                    },
                )
                raise ServiceError(
                    422, "invalid_edit_plan", "选段方案未通过校验，请修改目标后重试",
                ) from exc
            validation = workspace.validation
            if validation is None or validation.plan is None:
                raise ServiceError(422, "invalid_edit_plan", "没有生成合法剪辑方案")
            if validation.repairs:
                self.jobs.record_event(
                    claimed,
                    action="validation_repaired",
                    payload={"codes": [issue.code for issue in validation.repairs]},
                )
            payload = edit_plan_payload(validation, bindings, workspace._raw or "")
            self.cache.store_ready(
                owner_id=claimed.owner_id,
                project_id=claimed.project_id,
                material=material,
                result=payload,
                result_schema=_CACHE_SCHEMA,
            )
        captions: Any = ()
        transcription_warnings: tuple[str, ...] = ()
        if settings["render_options"].get("subtitles") and validation.plan is not None:
            # Recheck after the model call: a manual edit made while the model
            # was running must fail before paid ASR work starts.
            self._assert_selection_base(claimed, creation_ref)
            from core.transcription import transcribe_selected
            self._validate_provider_url(self.settings.asr_api_url)
            context.check(progress=0.65)
            rows, transcription_warnings = transcribe_selected(
                validation.plan, sources, workspace._edit_dir or workspace.directory,
                cancel_event=context.cancel_event,
                api_key=self.settings.dashscope_api_key,
                api_url=self.settings.asr_api_url,
                allow_dotenv=False,
            )
            captions, caption_warnings = sanitize_asr_captions(rows, sources)
            transcription_warnings = (
                *tuple(transcription_warnings or ()), *caption_warnings,
            )
        ref = self.plans.publish_edit(
            claimed,
            validation,
            skill,
            bindings,
            workspace._raw or "",
            captions=captions,
            transcription_warnings=transcription_warnings,
        )
        result = {
            "edit_plan_ref": ref,
            "cached": cached is not None,
            "provider_calls": provider_calls,
        }
        if settings["mode"] == "auto":
            current = self.projects.get(claimed.owner_id, claimed.project_id)
            self.plans.approve(
                owner_id=claimed.owner_id,
                project_id=claimed.project_id,
                milestone="cut",
                plan_revision=ref["revision"],
                plan_hash=ref["hash"],
                expected_revision=current.project_revision,
                automatic=True,
            )
            return JobOutcome("succeeded", result)
        return JobOutcome("waiting_approval", result, 0.8)

    def render(self, claimed: ClaimedJob, context: JobContext) -> JobOutcome:
        if "shot_matches" in claimed.input:
            return self.render_matches(claimed, context)
        settings = claimed.input["analysis_settings"]
        with self.database.read() as connection:
            project = connection.execute(
                "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? "
                "AND status = 'active'",
                (claimed.project_id, claimed.owner_id),
            ).fetchone()
        if project is None:
            raise ServiceError(409, "stale_job", "项目不可执行旧渲染任务")
        state = _json_loads(project["state_json"])
        edit_ref = claimed.input["edit_plan_ref"]
        if state.get("render_input_hash") != claimed.input_hash or state.get("edit_plan_ref") != edit_ref:
            raise ServiceError(409, "stale_job", "已有新的渲染输入，旧任务未发布")
        mode = settings["mode"]
        if not self._has_approval(claimed.owner_id, claimed.project_id, "cut", edit_ref, mode):
            raise ServiceError(409, "approval_required", "当前剪辑方案尚未批准")
        workspace, sources, bindings, skill = self._stage_workspace(claimed, settings, "render")
        edit_payload = self.plans.document(claimed.owner_id, claimed.project_id, edit_ref)
        validation = _validation(edit_payload, sources, edit_payload["workflow_id"])
        if mode == "fine" and validation.preferences and not self._has_approval(
            claimed.owner_id, claimed.project_id, "preference", edit_ref, mode,
        ):
            raise ServiceError(409, "preference_required", "请先确认策略偏差")
        if "timeline_ref" in claimed.input:
            if self.timelines is None:
                raise ServiceError(500, "timeline_unavailable", "Timeline渲染服务未配置")
            return self.timelines.renderer().render(claimed, context)
        creation_payload = self.plans.document(
            claimed.owner_id, claimed.project_id, state["creation_plan_ref"],
        )
        creation = parse_creation(
            _json_dumps(creation_payload["plan"]),
            sources,
            skill,
            int(creation_payload["plan"]["revision"]),
            creation_payload["plan"]["goal"],
        )
        workspace.creation = creation
        workspace.validation = validation
        workspace.stage = "render"
        workspace._approved["cut"] = (validation.revision, mode)
        if mode == "fine" and validation.preferences:
            workspace._approved["preference"] = (validation.revision, mode)
        workspace._edit_dir = workspace.directory
        workspace._revision = validation.revision
        workspace._raw = edit_payload["raw_plan"]
        context.check(progress=0.1)
        if workspace.options.subtitles:
            self._validate_provider_url(self.settings.asr_api_url)
        result = workspace.render(
            cancel_event=context.cancel_event,
            asr_config={
                "api_key": self.settings.dashscope_api_key,
                "api_url": self.settings.asr_api_url,
                "allow_dotenv": False,
            },
        )
        if result.output_path is None:
            raise ServiceError(422, "invalid_artifact", "渲染没有生成成片")
        expected_us = int(round(
            sum(_segment_lengths(validation.plan.clips)) / 30 * 1_000_000
        ))
        artifact = self.artifacts.publish(
            claimed,
            output=result.output_path,
            revision=validation.revision,
            expected_duration_us=expected_us,
            result_details={
                "warnings": list(result.warnings),
                "effects": list(result.effects),
                "subtitles_vtt": result.subtitles_vtt,
            },
            cancel_event=context.cancel_event,
        )
        return JobOutcome("succeeded", {
            "artifact_id": artifact.artifact_id,
            "download_url": artifact.download_url,
            "warnings": list(result.warnings),
            "effects": list(result.effects),
            "subtitles_vtt": result.subtitles_vtt,
        })

    def render_matches(self, claimed, context):
        from server.matching import MatchingService
        from server.shooting import ShootingService
        from core.schemas import Clip, EditPlan
        from core.editor import render_with_options
        matching = MatchingService(self.database, self.projects, self.assets,
            ShootingService(self.database, self.projects, self.settings), self.settings)
        snapshot = claimed.input['shot_matches']
        current = matching.get(claimed.owner_id, claimed.project_id)
        if current.stale or current.version != snapshot['version']:
            raise ServiceError(409, 'matching_stale', '匹配已变化，旧任务不再导出')
        uploads = []
        for aid in dict.fromkeys(x['asset_id'] for x in claimed.input['clips']):
            path, _ = self.assets.media_path(claimed.owner_id, claimed.project_id, aid)
            uploads.append(Upload(aid, path))
        sources = probe_uploads(uploads)
        clips = tuple(Clip(x['asset_id'], x['start_us']/1e6, x['end_us']/1e6, x['evidence']) for x in claimed.input['clips'])
        plan = EditPlan('storyboard-match-v1', clips)
        folder = self.settings.work_root / f'{claimed.job_id}-{claimed.attempt}' / 'matched-render'
        context.check(progress=0.1)
        result = render_with_options(plan, sources, folder, RenderOptions(), cancel_event=context.cancel_event)
        current = matching.get(claimed.owner_id, claimed.project_id)
        if current.stale or current.version != snapshot['version']:
            raise ServiceError(409, 'matching_stale', '渲染期间匹配变化，原成片保留')
        artifact = self.artifacts.publish(claimed, output=result.path, revision=snapshot['version'],
            expected_duration_us=round(sum(_segment_lengths(clips))/30*1e6),
            result_details={'shot_matches':snapshot, 'warnings':list(result.warnings)}, cancel_event=context.cancel_event)
        return JobOutcome('succeeded', {'artifact_id':artifact.artifact_id, 'download_url':artifact.download_url})

    def handlers(self) -> dict[str, Any]:
        handlers: dict[str, Any] = {
            "assessment": self.assess, "selection": self.select, "render": self.render,
        }
        if self.timelines is not None:
            from server.timeline_subtitles import LegacySubtitleRestorer
            handlers["timeline_subtitles"] = LegacySubtitleRestorer(self).restore
        return handlers
