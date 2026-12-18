"""DU-05 persistent Agent edit tasks, property protection and authorizations.

The model is called over real HTTP with the existing Qwen-compatible Settings
outside every database write transaction.  Its untrusted output is parsed as a
strict allowlisted command proposal, dry-run against the frozen base Timeline,
and committed in one short CAS transaction through TimelineService.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from typing import Any

import requests
from pydantic import Field, TypeAdapter, ValidationError

from server.assets import AssetService
from server.config import Settings
from server.database import Database
from server.jobs import ClaimedJob, JobService, LeaseLost
from server.models import (
    AgentTaskCreateRequest,
    AuthorizationCreateRequest,
    AuthorizationListResponse,
    AuthorizationRecord,
    AuthorizationResponse,
    JobResponse,
    PlanRefResponse,
    ProjectResponse,
)
from server.services import (
    ProjectService,
    ResourceNotFound,
    ServiceError,
    _idempotency_key,
    _json_dumps,
    _json_loads,
    _now_text,
    _project_response,
)
from server.timeline import TimelineService
from server.timeline_models import (
    MAX_AUTHORIZATION_GRANTS,
    AgentCommand,
    IRModel,
    Timeline,
)
from server.worker import JobCancelled, JobContext, JobOutcome

_AGENT_MARKER = "AGENT_EDIT_V1"
_AGENT_SYSTEM_PROMPT = (
    "你是AIclip的受控剪辑命令规划器。你只能输出一个JSON对象："
    '{"summary":"简短说明","commands":[...]}。'
    'commands中每个对象必须采用扁平结构，包含"type":"命令名"和该命令的参数；'
    '禁止使用{"set_audio":{...}}等按命令名嵌套参数的结构，禁止用command或tool替代type。'
    '合法示例：{"summary":"请求调整音量，受保护时等待用户批准","commands":[{"type":"set_audio","clip_id":"clip-example","volume":0.2}]}。'
    '示例clip-example仅为格式占位，必须替换为上下文中真实存在的片段ID。'
    '例如将选中视频保留原片第0至1秒并保持音画联动时，完整输出为：'
    '{"summary":"裁切选中视频，保留音量","commands":[{"type":"trim_clip","clip_id":"clip-example","source_in":0,"source_out":1000000,"link_mode":"linked"}]}。'
    '视频裁切使用selected_clips中目标片段的id作为clip_id，时间为整数微秒，不加引号或单位。'
    'link_mode只允许"linked"（保持联动）或"current"（仅当前轨）。联动由应用执行，无需另发原声命令。'
    '仅裁切视频时不要输出timeline_end_us、duration_us、volume、muted或授权字段。保护校验由应用负责。'
    "commands只能使用以下命令字段：trim_clip(clip_id, source_in?, source_out?, timeline_end_us?, link_mode), "
    "move_clip(clip_id, timeline_start, link_mode), reorder_clip(clip_id, target_index), "
    "delete_clip(clip_id, link_mode), replace_clip(clip_id, asset_id, source_in?, source_out?, link_mode), "
    "add_clip(track_id, asset_id, source_in?, source_out?, timeline_start?, loop, audio_mode?), "
    "subtitle(clip_id?, text, timeline_start?, timeline_end?), set_audio(clip_id, volume?, muted?), "
    "set_playback_rate(clip_id,playback_rate:{num,den},link_mode), set_track_layer(clip_id,z_order), "
    "set_effect(clip_id,effect:{registry_id,version:1,params,keyframes}), "
    "remove_effect(clip_id,registry_id), set_keyframes(clip_id,registry_id,property,keyframes), "
    "set_transition(clip_id,to_clip_id?,transition_type,duration_us,start_us?,ripple_mode), "
    "set_audio_master(normalization:off|normalize)。"
    "音频轨可用volume与fade_in/fade_out(start_us,duration_us)，视频轨可用transform与fade；"
    "DU08视频还可用rotate(angle_deg，可关键帧)、color(brightness可关键帧,contrast,saturation,preset=custom|vivid|mono|soft)、blur(sigma)；"
    "扩展转场fade_white/slide_left/wipe_left/zoom_in/blur均为显式重叠，速度仅0.25～4且联动源字幕/原声；"
    "自动避让ducking仅可用于audio-music轨，参数enabled(boolean),threshold_db,ratio,attack_ms,release_ms,amount_db，无keyframes；"
    "相邻音频交叉淡化用同批显式重叠移轨与互补fade，J/L Cut用audio片段的move/trim的link_mode=current。"
    "归一化目标/容差/preset由服务端冻结，不能输出目标、容差或allow_dynamic字段；"
    "选中片段时不得修改全片set_audio_master。"
    "时间为整数微秒，区间半开；不得输出任何工具名、代码、文件路径或FFmpeg命令；"
    "只能引用上下文中明确给出的对象ID；受保护的手动属性不得假装已获批准。"
)


class AgentProposal(IRModel):
    summary: str = Field(default="", max_length=2000)
    commands: list[AgentCommand] = Field(min_length=1, max_length=50)  # type: ignore[valid-type]


def _proposal_diagnostic(exc: ValidationError) -> dict[str, object]:
    """Only schema tokens may enter job events. Unknown keys can contain private text."""
    allowed = {
        "summary", "commands", "trim_clip", "move_clip", "reorder_clip", "delete_clip",
        "replace_clip", "add_clip", "subtitle", "set_audio", "clip_id", "asset_id",
        "track_id", "source_in", "source_out", "timeline_end_us", "link_mode",
        "timeline_start", "timeline_end", "target_index", "loop", "volume", "muted", "text",
    }
    first = exc.errors(include_input=False, include_context=False, include_url=False)[0]
    path = [part if isinstance(part, int) or part in allowed else "unknown"
            for part in first["loc"][:4]]
    return {"reason": first["type"], "path": path, "count": exc.error_count()}


class AgentService:
    def __init__(
        self, settings: Settings, database: Database, projects: ProjectService,
        assets: AssetService, jobs: JobService, timelines: TimelineService,
    ) -> None:
        self.settings = settings
        self.database = database
        self.projects = projects
        self.assets = assets
        self.jobs = jobs
        self.timelines = timelines

    # ------------------------------------------------------------------
    # Provider helpers (Settings Qwen-compatible HTTP, loopback explicit)
    # ------------------------------------------------------------------

    def _endpoint(self, url: str) -> str:
        from urllib.parse import urlsplit

        parsed = urlsplit(url)
        return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"

    def _validate_provider_url(self, url: str) -> None:
        from urllib.parse import urlsplit

        parsed = urlsplit(url)
        production = parsed.scheme == "https" and parsed.hostname == "dashscope.aliyuncs.com"
        loopback = (
            self.settings.provider_allow_loopback
            and parsed.scheme == "http"
            and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        )
        if not production and not loopback:
            raise ServiceError(503, "provider_url_forbidden", "Agent模型服务地址不在允许范围")

    def _require_provider(self, endpoint_url: str) -> str:
        if not self.settings.dashscope_api_key:
            raise ServiceError(
                503, "provider_not_configured", "真实Agent模型服务尚未配置，请联系管理员",
            )
        self._validate_provider_url(endpoint_url)
        return self.settings.dashscope_api_key

    @staticmethod
    def _strip_json_fence(text: str) -> str:
        stripped = text.strip()
        lines = stripped.splitlines()
        if len(lines) >= 3 and lines[0].strip().lower() in ("```", "```json") and lines[-1].strip() == "```":
            return "\n".join(lines[1:-1])
        return stripped

    def _call_provider(self, model_id: str, endpoint_url: str, messages: list[dict[str, str]]) -> str:
        api_key = self._require_provider(endpoint_url)
        try:
            response = requests.post(
                endpoint_url,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model_id,
                    "messages": messages,
                    "temperature": 0,
                    "stream": False,
                },
                timeout=self.settings.analysis_timeout_s,
            )
        except requests.Timeout as exc:
            raise ServiceError(
                504, "provider_timeout", "Agent模型服务响应超时，可安全重试", retryable=True,
            ) from exc
        except requests.RequestException as exc:
            raise ServiceError(
                502, "provider_error", "Agent模型服务暂不可用，可安全重试", retryable=True,
            ) from exc
        if response.status_code != 200:
            raise ServiceError(
                502, "provider_error", "Agent模型服务返回错误，可安全重试", retryable=True,
            )
        try:
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ServiceError(
                502, "invalid_agent_response", "Agent模型服务返回了无法读取的内容",
            ) from exc
        if not isinstance(content, str):
            raise ServiceError(502, "invalid_agent_response", "Agent模型服务返回了无法读取的内容")
        return content

    # ------------------------------------------------------------------
    # Context serialization (only explicitly included chips are sent)
    # ------------------------------------------------------------------

    @staticmethod
    def _clip_detail(timeline: Timeline, clip_id: str, assets: dict[str, sqlite3.Row]) -> dict[str, Any] | None:
        for track in timeline.tracks:
            for clip in track.clips:
                if clip.id != clip_id:
                    continue
                asset = assets.get(clip.asset_id or "")
                return {
                    "id": clip.id, "track_id": clip.track_id, "asset_id": clip.asset_id,
                    "asset_name": asset["display_name"] if asset is not None else None,
                    "media_type": asset["media_type"] if asset is not None else None,
                    "source_in": clip.source_in, "source_out": clip.source_out,
                    "timeline_start": clip.timeline_start, "duration_us": clip.duration_us,
                    "playback_rate": clip.playback_rate.model_dump(mode="json"),
                    "linked_group_id": clip.linked_group_id, "text": clip.text,
                    "volume": clip.volume, "muted": clip.muted, "loop": clip.loop,
                    "locked": clip.locked,
                    "protected_properties": list(clip.protected_properties),
                    "provenance": clip.provenance,
                    "effects": [e.model_dump(mode="json") for e in clip.effects],
                    "outgoing_transitions": [t.model_dump(mode="json") for t in timeline.transitions
                                             if t.from_clip_id == clip.id],
                }
        return None

    @staticmethod
    def _track_detail(timeline: Timeline, track_id: str) -> dict[str, Any] | None:
        for track in timeline.tracks:
            if track.id == track_id:
                return {
                    "id": track.id, "name": track.name, "kind": track.kind,
                    "role": track.role, "z_order": track.z_order,
                }
        return None

    def _context_prompt(self, claimed: ClaimedJob, timeline: Timeline, assets: dict[str, sqlite3.Row]) -> str:
        context = claimed.input["context"]
        payload: dict[str, Any] = {
            "project_id": context["project_id"],
            "project_name": claimed.input.get("project_name", ""),
            "active_stage": context["active_stage"],
            "timeline_id": timeline.id,
            "timeline_revision": context["timeline_revision"],
        }
        from server.effects import registry
        payload["effect_registry"] = registry()
        payload["audio_master"] = timeline.audio_master.model_dump(mode="json")
        payload["timeline_protected_properties"] = list(timeline.protected_properties)
        if context.get("playhead_us", 0) > 0:
            payload["playhead_us"] = context["playhead_us"]
        if context.get("selected_track_id"):
            detail = self._track_detail(timeline, context["selected_track_id"])
            if detail is not None:
                payload["selected_track"] = detail
        if context.get("selected_clip_ids"):
            payload["selected_clips"] = [
                detail for clip_id in context["selected_clip_ids"]
                if (detail := self._clip_detail(timeline, clip_id, assets)) is not None
            ]
        if context.get("selected_time_range"):
            payload["selected_time_range"] = context["selected_time_range"]
        if context.get("explicit_references"):
            references: list[dict[str, Any]] = []
            for ref in context["explicit_references"]:
                clip = self._clip_detail(timeline, ref, assets)
                if clip is not None:
                    references.append({"kind": "clip", **clip})
                    continue
                track = self._track_detail(timeline, ref)
                if track is not None:
                    references.append({"kind": "track", **track})
                    continue
                asset = assets.get(ref)
                if asset is not None:
                    references.append({
                        "kind": "asset", "id": asset["asset_id"],
                        "display_name": asset["display_name"],
                        "media_type": asset["media_type"],
                    })
            payload["explicit_references"] = references
        return (
            f"{_AGENT_MARKER}\n"
            "可用上下文（仅包含用户未移除的上下文芯片对象）：\n"
            "AGENT_CONTEXT_JSON:\n"
            + _json_dumps(payload)
            + "\n用户指令：\n"
            + claimed.input["instruction"]
        )

    # ------------------------------------------------------------------
    # Create task (short transaction, persistent Job)
    # ------------------------------------------------------------------

    def create_task(
        self, owner_id: str, project_id: str, payload: AgentTaskCreateRequest,
    ) -> tuple[JobResponse, ProjectResponse, bool]:
        key = _idempotency_key(payload.idempotency_key)
        assert key is not None
        request_payload = payload.model_dump(mode="json")
        with self.database.read() as connection:
            project = self.timelines._project(connection, owner_id, project_id)
            existing = connection.execute(
                "SELECT * FROM jobs WHERE project_id = ? AND owner_id = ? "
                "AND type = 'agent_edit' AND idempotency_key = ?",
                (project_id, owner_id, key),
            ).fetchone()
            if existing is not None:
                frozen = _json_loads(existing["input_json"]) if existing["input_json"] else {}
                if not isinstance(frozen, dict) or frozen.get("request_payload") != request_payload:
                    raise ServiceError(
                        409, "idempotency_conflict", "同一幂等键不能用于不同的Agent请求",
                    )
                return self.jobs._response(existing), self.projects.get(owner_id, project_id), False
            project_revision = int(project["project_revision"])
            if payload.expected_revision != project_revision:
                raise ServiceError(
                    409, "revision_conflict", "项目版本已变化，请加载最新上下文后重试",
                    current_revision=project_revision,
                )
            state = self.timelines._state(project)
            ref = state.get("active_timeline_ref")
            if not ref:
                raise ServiceError(409, "timeline_not_initialized", "请先打开并初始化Timeline")
            timeline = self.timelines._load_ref(connection, project_id, ref)
            self.timelines.validate_context(connection, owner_id, project, timeline, payload.context)
            project_name = project["name"]
            active_stage = project["active_stage"]
        input_data = {
            "request_payload": request_payload,
            "instruction": payload.instruction,
            "context": payload.context.model_dump(mode="json"),
            "project_name": project_name,
            "active_stage": active_stage,
            "timeline_id": timeline.id,
            "base_revision": timeline.revision,
            "timeline_ref": ref,
            "model": {
                "id": self.settings.analysis_model,
                "revision": self.settings.analysis_model_revision,
            },
            "provider_endpoint": self._endpoint(self.settings.analysis_api_url),
        }
        job_id = uuid.uuid4().hex
        job, created = self.jobs.create(
            owner_id=owner_id, project_id=project_id, job_type="agent_edit",
            input_data=input_data, expected_revision=payload.expected_revision,
            idempotency_key=key, job_id=job_id,
        )
        return job, self.projects.get(owner_id, project_id), created

    # ------------------------------------------------------------------
    # Worker handler
    # ------------------------------------------------------------------

    def _load_frozen(self, claimed: ClaimedJob) -> tuple[Timeline, dict[str, sqlite3.Row]]:
        with self.database.read() as connection:
            project = connection.execute(
                "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? AND status = 'active'",
                (claimed.project_id, claimed.owner_id),
            ).fetchone()
            if project is None:
                raise ServiceError(409, "stale_job", "项目不可执行旧Agent任务")
            timeline = self.timelines._load_ref(
                connection, claimed.project_id, claimed.input["timeline_ref"],
            )
            assets = self.timelines._assets(connection, claimed.owner_id, claimed.project_id)
        if (
            timeline.id != claimed.input["timeline_id"]
            or timeline.revision != claimed.input["base_revision"]
        ):
            raise ServiceError(409, "stale_job", "Agent任务冻结的Timeline引用不一致")
        return timeline, assets

    @staticmethod
    def _validate_scope(commands: list[Any], context: dict[str, Any]) -> None:
        selected = set(context.get("selected_clip_ids", []))
        if not selected:
            return
        for command in commands:
            clip_id = getattr(command, "clip_id", None)
            if command.type == "add_clip" or (command.type == "subtitle" and clip_id is None):
                raise ServiceError(
                    422, "outside_selected_scope", "选中片段时AI只能修改所选片段，不能新建其他片段",
                )
            if command.type == "set_audio_master":
                raise ServiceError(
                    422, "outside_selected_scope",
                    "选中片段时AI不能修改全片归一化策略；请移除选中上下文或使用明确全片操作",
                )
            if clip_id is not None and clip_id not in selected:
                raise ServiceError(
                    422, "outside_selected_scope", "AI提案修改了未选中的片段，已拒绝",
                    details={"clip_id": clip_id, "selected_clip_ids": sorted(selected)},
                )
            target = getattr(command, "to_clip_id", None)
            if target is not None and target not in selected:
                raise ServiceError(422, "outside_selected_scope", "转场两端必须都在选中范围")

    def _enter_waiting_approval(
        self, claimed: ClaimedJob, timeline: Timeline, result: dict[str, Any],
        conflict_count: int, fingerprint: str,
    ) -> None:
        """Atomically persist waiting_approval or cancel a stale proposal.

        The dry-run happens outside any write lock; this short transaction
        rechecks lease fencing, cancellation, project state and the active
        Timeline reference/revision before exposing a pending proposal.
        """
        with self.database.write(immediate=True) as connection:
            row = connection.execute(
                "SELECT status, lease_owner, lease_generation, cancel_requested FROM jobs "
                "WHERE job_id = ? AND project_id = ? AND owner_id = ?",
                (claimed.job_id, claimed.project_id, claimed.owner_id),
            ).fetchone()
            if (
                row is None or row["status"] != "running"
                or row["lease_owner"] != claimed.lease_owner
                or int(row["lease_generation"]) != claimed.lease_generation
            ):
                raise LeaseLost("job lease/fencing generation changed")
            if row["cancel_requested"]:
                raise JobCancelled("job cancelled")
            project = self.timelines._project(connection, claimed.owner_id, claimed.project_id)
            state = self.timelines._state(project)
            active_ref = state.get("active_timeline_ref")
            current_revision: int | None = None
            unchanged = (
                isinstance(active_ref, dict)
                and active_ref == claimed.input.get("timeline_ref")
                and active_ref.get("revision") == timeline.revision
            )
            if not unchanged and isinstance(active_ref, dict):
                current_revision = active_ref.get("revision")
                try:
                    current_timeline = self.timelines._load_ref(
                        connection, claimed.project_id, active_ref,
                    )
                except ServiceError:
                    current_timeline = None
                if current_timeline is not None:
                    unchanged = (
                        current_timeline.id == timeline.id
                        and current_timeline.revision == timeline.revision
                    )
                    current_revision = current_timeline.revision
            now = _now_text()
            if not unchanged:
                updated = connection.execute(
                    "UPDATE jobs SET status = 'cancelled', cancel_requested = 1, "
                    "result_json = NULL, error_code = 'proposal_stale', error_message = ?, "
                    "finished_at = ?, lease_owner = NULL, lease_expires_at = NULL, "
                    "heartbeat_at = NULL, updated_at = ? "
                    "WHERE job_id = ? AND status = 'running' AND lease_owner = ? AND lease_generation = ?",
                    (
                        "时间轴已变化，待批准的Agent提案已失效", now, now, claimed.job_id,
                        claimed.lease_owner, claimed.lease_generation,
                    ),
                )
                if updated.rowcount != 1:
                    raise LeaseLost("job lease/fencing generation changed")
                job_row = connection.execute(
                    "SELECT * FROM jobs WHERE job_id = ?", (claimed.job_id,),
                ).fetchone()
                self.jobs._event(
                    connection, job_row, stage="agent_edit", action="invalidated",
                    status="cancelled",
                    payload={"reason": "timeline_changed", "current_revision": current_revision},
                )
                return
            payload = {
                "base_revision": timeline.revision,
                "protected_conflicts": conflict_count,
                "candidate_fingerprint": fingerprint,
            }
            updated = connection.execute(
                "UPDATE jobs SET status = 'waiting_approval', progress = 0.8, result_json = ?, "
                "error_code = NULL, error_message = NULL, finished_at = NULL, "
                "lease_owner = NULL, lease_expires_at = NULL, heartbeat_at = NULL, updated_at = ? "
                "WHERE job_id = ? AND status = 'running' AND lease_owner = ? AND lease_generation = ?",
                (
                    _json_dumps(result), now, claimed.job_id,
                    claimed.lease_owner, claimed.lease_generation,
                ),
            )
            if updated.rowcount != 1:
                raise LeaseLost("job lease/fencing generation changed")
            job_row = connection.execute(
                "SELECT * FROM jobs WHERE job_id = ?", (claimed.job_id,),
            ).fetchone()
            self.jobs._event(
                connection, job_row, stage="agent_edit", action="proposal_waiting_approval",
                status="waiting_approval", payload=payload,
            )
            self.jobs._event(
                connection, job_row, stage="agent_edit", action="waiting_approval",
                status="waiting_approval", payload={},
            )

    @staticmethod
    def _proposal_result(
        claimed: ClaimedJob, timeline: Timeline, proposal: AgentProposal,
        changes: list[Any], conflicts: list[dict[str, Any]], fingerprint: str,
        model_id: str,
    ) -> dict[str, Any]:
        return {
            "status": "approval_required",
            "proposal_id": claimed.job_id,
            "job_id": claimed.job_id,
            "timeline_id": timeline.id,
            "base_revision": timeline.revision,
            "candidate_fingerprint": fingerprint,
            "summary": proposal.summary or "；".join(change.summary for change in changes),
            "commands": [command.model_dump(mode="json") for command in proposal.commands],
            "changes": [change.model_dump(mode="json") for change in changes],
            "conflicts": conflicts,
            "model": model_id,
            "provider_calls": 1,
        }

    def run_task(self, claimed: ClaimedJob, context: JobContext) -> JobOutcome:
        input_data = claimed.input
        timeline, assets = self._load_frozen(claimed)
        model_id = input_data["model"]["id"]
        endpoint_url = input_data["provider_endpoint"]
        self._require_provider(endpoint_url)
        context.check()
        user_prompt = self._context_prompt(claimed, timeline, assets)
        messages = [
            {"role": "system", "content": _AGENT_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]
        call_number = int(getattr(context, "provider_calls", 0)) + 1
        context.provider_calls = call_number
        self.jobs.record_event(
            claimed, action="provider_started", payload={"call": call_number, "model": model_id},
        )
        try:
            raw_content = self._call_provider(model_id, endpoint_url, messages)
        except ServiceError as exc:
            self.jobs.record_event(
                claimed, action="provider_failed", status="failed",
                payload={"call": call_number, "code": exc.code},
            )
            raise
        context.check()
        self.jobs.record_event(
            claimed, action="provider_completed",
            payload={"call": call_number, "model": model_id},
        )
        try:
            parsed = json.loads(self._strip_json_fence(raw_content))
        except (ValueError, RecursionError) as exc:
            raise ServiceError(422, "invalid_agent_response", "Agent模型没有返回合法JSON命令提案") from exc
        if not isinstance(parsed, dict):
            raise ServiceError(422, "invalid_agent_response", "Agent模型输出必须是JSON对象")
        try:
            proposal = AgentProposal.model_validate(parsed)
        except ValidationError as exc:
            self.jobs.record_event(
                claimed, action="candidate_rejected", status="failed",
                payload={"code": "invalid_agent_response", **_proposal_diagnostic(exc)},
            )
            raise ServiceError(
                422, "invalid_agent_response", "AI 返回的编辑指令格式不符合要求，本次修改未应用。"
            ) from None
        self._validate_scope(proposal.commands, input_data["context"])
        try:
            _candidate, changes, conflicts, fingerprint = self.timelines.prepare_agent_batch(
                timeline, proposal.commands, assets, claimed.job_id,
            )
        except ServiceError as exc:
            self.jobs.record_event(
                claimed, action="candidate_rejected", status="failed",
                payload={"code": exc.code},
            )
            raise
        if conflicts:
            if len(conflicts) > MAX_AUTHORIZATION_GRANTS:
                raise ServiceError(
                    413, "authorization_limit",
                    "受保护变更数量超过单次精确授权上限，未进入待批准状态",
                    details={"conflicts": len(conflicts), "limit": MAX_AUTHORIZATION_GRANTS},
                )
            result = self._proposal_result(
                claimed, timeline, proposal, changes, conflicts, fingerprint, model_id,
            )
            self._enter_waiting_approval(
                claimed, timeline, result, len(conflicts), fingerprint,
            )
            return JobOutcome("waiting_approval", result, 0.8)
        commands = proposal.commands
        request_hash = hashlib.sha256(_json_dumps({
            "job_id": claimed.job_id, "timeline_id": timeline.id,
            "base_revision": timeline.revision,
            "commands": [command.model_dump(mode="json") for command in commands],
        }).encode("utf-8")).hexdigest()
        try:
            with self.database.write(immediate=True) as connection:
                row = connection.execute(
                    "SELECT status, lease_owner, lease_generation, cancel_requested FROM jobs "
                    "WHERE job_id = ? AND project_id = ? AND owner_id = ?",
                    (claimed.job_id, claimed.project_id, claimed.owner_id),
                ).fetchone()
                if (
                    row is None or row["status"] != "running"
                    or row["lease_owner"] != claimed.lease_owner
                    or int(row["lease_generation"]) != claimed.lease_generation
                ):
                    raise LeaseLost("job lease/fencing generation changed")
                if row["cancel_requested"]:
                    raise JobCancelled("job cancelled")
                transaction_id = uuid.uuid4().hex
                commit = self.timelines.commit_agent_in_transaction(
                    connection, owner_id=claimed.owner_id, project_id=claimed.project_id,
                    job_id=claimed.job_id, timeline_id=timeline.id,
                    expected_revision=timeline.revision, commands=commands,
                    authorization_refs=[], request_hash=request_hash,
                    transaction_id=transaction_id,
                )
                now = _now_text()
                applied = {
                    "status": "applied", "transaction_id": commit.transaction_id,
                    "timeline_id": commit.timeline.id, "timeline_ref": commit.ref,
                    "new_revision": commit.response.new_revision,
                    "summary": commit.summary,
                    "changes": [change.model_dump(mode="json") for change in commit.response.changes],
                    "model": model_id, "provider_calls": 1,
                }
                updated = connection.execute(
                    "UPDATE jobs SET status = 'succeeded', progress = 1.0, result_json = ?, "
                    "error_code = NULL, error_message = NULL, finished_at = ?, lease_owner = NULL, "
                    "lease_expires_at = NULL, heartbeat_at = NULL, updated_at = ? "
                    "WHERE job_id = ? AND status = 'running' AND lease_owner = ? AND lease_generation = ?",
                    (
                        _json_dumps(applied), now, now, claimed.job_id,
                        claimed.lease_owner, claimed.lease_generation,
                    ),
                )
                if updated.rowcount != 1:
                    raise LeaseLost("job lease/fencing generation changed")
                job_row = connection.execute(
                    "SELECT * FROM jobs WHERE job_id = ?", (claimed.job_id,),
                ).fetchone()
                self.jobs._event(
                    connection, job_row, stage="agent_edit", action="succeeded",
                    status="succeeded",
                    payload={
                        "transaction_id": commit.transaction_id,
                        "new_revision": commit.response.new_revision,
                        "provider_calls": 1,
                    },
                )
        except ServiceError as exc:
            try:
                self.jobs.record_event(
                    claimed, action="commit_failed", status="failed",
                    payload={
                        "code": exc.code,
                        "current_revision": exc.current_revision,
                    },
                )
            except (LeaseLost, ServiceError):
                pass
            raise
        return JobOutcome("succeeded", applied)

    # ------------------------------------------------------------------
    # Authorization approval (atomic create + consume + commit + job update)
    # ------------------------------------------------------------------

    def approve(
        self, owner_id: str, project_id: str, payload: AuthorizationCreateRequest,
    ) -> tuple[AuthorizationResponse, bool]:
        key = _idempotency_key(payload.idempotency_key)
        assert key is not None
        request_hash = hashlib.sha256(_json_dumps({
            "owner_id": owner_id, "project_id": project_id,
            "request": payload.model_dump(mode="json"),
        }).encode("utf-8")).hexdigest()
        with self.database.write(immediate=True) as connection:
            project = self.timelines._project(connection, owner_id, project_id)
            existing = connection.execute(
                "SELECT * FROM project_documents WHERE project_id = ? AND owner_id = ? "
                "AND kind = 'authorization_command' "
                "AND json_extract(payload_json, '$.idempotency_key') = ? "
                "ORDER BY revision DESC LIMIT 1",
                (project_id, owner_id, key),
            ).fetchone()
            if existing is not None:
                receipt = _json_loads(existing["payload_json"])
                if receipt.get("request_hash") != request_hash:
                    raise ServiceError(409, "idempotency_conflict", "同一幂等键不能用于不同授权请求")
                replayed = AuthorizationResponse.model_validate(receipt["response"])
                return replayed.model_copy(update={"created": False}), False
            state = self.timelines._state(project)
            ref = state.get("active_timeline_ref")
            if not ref:
                raise ServiceError(409, "timeline_not_initialized", "Timeline尚未初始化")
            timeline = self.timelines._load_ref(connection, project_id, ref)
            if timeline.id != payload.timeline_id:
                raise ServiceError(409, "timeline_changed", "当前Timeline已更换，请重新加载",
                                   current_revision=timeline.revision)
            if timeline.revision != payload.expected_revision:
                raise ServiceError(
                    409, "revision_conflict", "Timeline已变化，旧提案与授权失效",
                    current_revision=timeline.revision,
                )
            job_row = connection.execute(
                "SELECT * FROM jobs WHERE job_id = ? AND project_id = ? AND owner_id = ? "
                "AND type = 'agent_edit'",
                (payload.job_id, project_id, owner_id),
            ).fetchone()
            if job_row is None:
                raise ResourceNotFound("job")
            if job_row["status"] == "cancelled" and job_row["error_code"] == "proposal_stale":
                raise ServiceError(
                    409, "proposal_stale", "时间轴已变化，旧提案与授权已失效，请重新提出",
                    current_revision=timeline.revision,
                )
            proposal = _json_loads(job_row["result_json"]) if job_row["result_json"] else None
            if (
                job_row["status"] != "waiting_approval"
                or not isinstance(proposal, dict)
                or proposal.get("status") != "approval_required"
            ):
                raise ServiceError(409, "proposal_not_pending", "Agent任务当前没有待批准提案")
            if (
                proposal.get("base_revision") != timeline.revision
                or proposal.get("timeline_id") != timeline.id
            ):
                raise ServiceError(
                    409, "proposal_stale", "提案绑定的Timeline revision已过期",
                    current_revision=timeline.revision,
                )
            try:
                commands = TypeAdapter(list[AgentCommand]).validate_python(proposal.get("commands"))
            except ValidationError as exc:
                raise ServiceError(409, "proposal_invalid", "待批准提案损坏，请重新提出") from exc
            fingerprint = TimelineService.authorization_fingerprint(
                timeline.id, timeline.revision, job_row["job_id"], commands,
            )
            if proposal.get("candidate_fingerprint") != fingerprint:
                raise ServiceError(409, "proposal_invalid", "待批准提案指纹不一致，请重新提出")
            assets = self.timelines._assets(connection, owner_id, project_id)
            try:
                _candidate, changes, conflicts, _ = self.timelines.prepare_agent_batch(
                    timeline, commands, assets, job_row["job_id"],
                )
            except ServiceError as exc:
                raise ServiceError(409, "proposal_invalid", "待批准提案已无法应用，请重新提出") from exc
            if not conflicts:
                raise ServiceError(409, "proposal_stale", "提案不再包含需要批准的受保护字段，请重新提出")
            conflict_map = {
                (conflict["clip_id"], conflict["property"]): conflict for conflict in conflicts
            }
            requested_pairs = [(grant.clip_id, grant.property) for grant in payload.grants]
            expected_keys = list(conflict_map)
            if set(requested_pairs) != set(expected_keys) or len(requested_pairs) != len(conflict_map):
                raise ServiceError(
                    409, "authorization_scope_mismatch",
                    "授权必须逐项且仅列明提案涉及的受保护字段",
                    details={
                        "required": [
                            {"clip_id": key_pair[0], "property": key_pair[1]}
                            for key_pair in expected_keys
                        ],
                        "requested": [
                            {"clip_id": key_pair[0], "property": key_pair[1]}
                            for key_pair in requested_pairs
                        ],
                    },
                )
            now = _now_text()
            auth_revision = self.timelines._next_kind_revision(connection, project_id, "authorization")
            authorization_ids: list[str] = []
            records: list[dict[str, Any]] = []
            for clip_id, prop in requested_pairs:
                conflict = conflict_map[(clip_id, prop)]
                authorization_id = f"auth-{uuid.uuid4().hex[:24]}"
                record = {
                    "schema_version": 1,
                    "authorization_id": authorization_id,
                    "owner_id": owner_id, "project_id": project_id,
                    "timeline_id": timeline.id, "job_id": job_row["job_id"],
                    "base_revision": timeline.revision,
                    "clip_id": clip_id, "property": prop,
                    "old_value": conflict["old_value"], "new_value": conflict["new_value"],
                    "old_digest": conflict["old_digest"], "new_digest": conflict["new_digest"],
                    "candidate_fingerprint": fingerprint,
                    "status": "active", "created_at": now,
                    "consumed_at": None, "consumed_revision": None,
                    "transaction_id": None,
                }
                self.timelines._insert_document(
                    connection, owner_id, project_id, "authorization",
                    auth_revision, record, now,
                )
                auth_revision += 1
                authorization_ids.append(authorization_id)
                records.append({
                    "authorization_id": authorization_id,
                    "project_id": project_id, "timeline_id": timeline.id,
                    "job_id": job_row["job_id"], "base_revision": timeline.revision,
                    "clip_id": clip_id, "property": prop,
                    "old_value": conflict["old_value"], "new_value": conflict["new_value"],
                    "old_digest": conflict["old_digest"], "new_digest": conflict["new_digest"],
                    "candidate_fingerprint": fingerprint,
                    "status": "consumed", "created_at": now,
                    "consumed_at": now,
                    "consumed_revision": timeline.revision + 1,
                    "transaction_id": None,
                })
            transaction_id = uuid.uuid4().hex
            commit_request_hash = hashlib.sha256(_json_dumps({
                "job_id": job_row["job_id"], "timeline_id": timeline.id,
                "base_revision": timeline.revision,
                "commands": [command.model_dump(mode="json") for command in commands],
                "authorization_refs": authorization_ids,
            }).encode("utf-8")).hexdigest()
            commit = self.timelines.commit_agent_in_transaction(
                connection, owner_id=owner_id, project_id=project_id,
                job_id=job_row["job_id"], timeline_id=timeline.id,
                expected_revision=timeline.revision, commands=commands,
                authorization_refs=authorization_ids,
                request_hash=commit_request_hash, transaction_id=transaction_id,
            )
            for record in records:
                record["transaction_id"] = commit.transaction_id
                record["consumed_revision"] = commit.response.new_revision
            applied = {
                "status": "applied", "transaction_id": commit.transaction_id,
                "timeline_id": commit.timeline.id, "timeline_ref": commit.ref,
                "new_revision": commit.response.new_revision,
                "summary": commit.summary,
                "changes": [change.model_dump(mode="json") for change in commit.response.changes],
                "authorized_properties": [
                    {"clip_id": clip_id, "property": prop}
                    for clip_id, prop in requested_pairs
                ],
                "authorization_ids": authorization_ids,
                "model": proposal.get("model"),
                "provider_calls": proposal.get("provider_calls", 1),
            }
            updated_job = connection.execute(
                "UPDATE jobs SET status = 'succeeded', progress = 1.0, result_json = ?, "
                "error_code = NULL, error_message = NULL, finished_at = ?, lease_owner = NULL, "
                "lease_expires_at = NULL, heartbeat_at = NULL, updated_at = ? "
                "WHERE job_id = ? AND status = 'waiting_approval'",
                (_json_dumps(applied), now, now, job_row["job_id"]),
            )
            if updated_job.rowcount != 1:
                raise ServiceError(409, "proposal_not_pending", "Agent任务不再等待批准")
            job_after = connection.execute(
                "SELECT * FROM jobs WHERE job_id = ?", (job_row["job_id"],),
            ).fetchone()
            self.jobs._event(
                connection, job_after, stage="agent_edit", action="succeeded",
                status="succeeded",
                payload={
                    "transaction_id": commit.transaction_id,
                    "new_revision": commit.response.new_revision,
                    "authorization_ids": authorization_ids,
                    "approved_properties": len(requested_pairs),
                },
            )
            project_after = connection.execute(
                "SELECT * FROM projects WHERE project_id = ? AND owner_id = ?",
                (project_id, owner_id),
            ).fetchone()
            response = AuthorizationResponse(
                project=_project_response(project_after),
                timeline=commit.timeline,
                timeline_ref=PlanRefResponse(
                    kind="timeline", revision=commit.ref["revision"], hash=commit.ref["hash"],
                ),
                transaction_id=commit.transaction_id,
                new_revision=commit.response.new_revision,
                authorizations=[AuthorizationRecord.model_validate(record) for record in records],
                job=self.jobs._response(job_after),
                created=True,
            )
            receipt = {
                "schema_version": 1, "idempotency_key": key,
                "request_hash": request_hash, "transaction_id": commit.transaction_id,
                "new_revision": commit.response.new_revision,
                "authorization_ids": authorization_ids, "created_at": now,
                "response": response.model_dump(mode="json"),
            }
            self.timelines._insert_document(
                connection, owner_id, project_id, "authorization_command",
                commit.response.new_revision, receipt, now,
            )
        return response, True

    # ------------------------------------------------------------------
    # Authorization audit listing
    # ------------------------------------------------------------------

    def list_authorizations(self, owner_id: str, project_id: str) -> AuthorizationListResponse:
        with self.database.read() as connection:
            project = self.timelines._project(connection, owner_id, project_id)
            state = self.timelines._state(project)
            ref = state.get("active_timeline_ref")
            current_revision = int(ref["revision"]) if isinstance(ref, dict) else 0
            rows = connection.execute(
                "SELECT payload_json FROM project_documents WHERE project_id = ? AND owner_id = ? "
                "AND kind = 'authorization' ORDER BY revision ASC",
                (project_id, owner_id),
            ).fetchall()
            consumed_rows = connection.execute(
                "SELECT payload_json FROM project_documents WHERE project_id = ? AND owner_id = ? "
                "AND kind = 'authorization_consumption' ORDER BY revision ASC",
                (project_id, owner_id),
            ).fetchall()
        consumption: dict[str, dict[str, Any]] = {}
        for row in consumed_rows:
            try:
                data = _json_loads(row["payload_json"])
            except (ValueError, TypeError):
                continue
            if isinstance(data, dict) and isinstance(data.get("authorization_id"), str):
                consumption[data["authorization_id"]] = data
        records: list[AuthorizationRecord] = []
        for row in rows:
            try:
                data = _json_loads(row["payload_json"])
            except (ValueError, TypeError):
                continue
            if not isinstance(data, dict):
                continue
            consumption_row = consumption.get(data.get("authorization_id"))
            status = "active"
            consumed_at = None
            consumed_revision = None
            transaction_id = None
            if consumption_row is not None:
                status = "consumed"
                consumed_at = consumption_row.get("consumed_at")
                consumed_revision = consumption_row.get("consumed_revision")
                transaction_id = consumption_row.get("transaction_id")
            elif data.get("base_revision") != current_revision:
                status = "invalidated"
            records.append(AuthorizationRecord(
                authorization_id=data["authorization_id"],
                project_id=data["project_id"],
                timeline_id=data["timeline_id"],
                job_id=data["job_id"],
                base_revision=data["base_revision"],
                clip_id=data["clip_id"],
                property=data["property"],
                old_value=data.get("old_value"),
                new_value=data.get("new_value"),
                old_digest=data["old_digest"],
                new_digest=data["new_digest"],
                candidate_fingerprint=data["candidate_fingerprint"],
                status=status,
                created_at=data["created_at"],
                consumed_at=consumed_at,
                consumed_revision=consumed_revision,
                transaction_id=transaction_id,
            ))
        return AuthorizationListResponse(authorizations=records)

    def handlers(self) -> dict[str, Any]:
        return {"agent_edit": self.run_task}
