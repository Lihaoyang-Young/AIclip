"""DU11 controlled generation requests, one-shot authorization and review workflow."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import uuid
from typing import Any

from pydantic import ValidationError

from server.agent import AgentService
from server.assets import AssetService
from server.config import Settings
from server.database import Database
from server.generation_models import (
    GenerationActionRequest,
    GenerationActionResponse,
    GenerationAdoptRequest,
    GenerationAdoptResponse,
    GenerationAuthorizeRequest,
    GenerationAuthorizeResponse,
    GenerationListResponse,
    GenerationPolicy,
    GenerationPolicyResponse,
    GenerationPolicyUpdate,
    GenerationRequestCreate,
    GenerationRequestCreateResponse,
    GenerationRequestResponse,
    GenerationSuggestionJobCreate,
    GenerationSuggestionPayload,
    GenerationUsage,
)
from server.generation_provider import DashscopeGenerationProvider, ProviderResult
from server.jobs import ClaimedJob, JobService
from server.models import JobCreateResponse
from server.services import (
    ProjectService,
    ResourceNotFound,
    ServiceError,
    _idempotency_key,
    _json_dumps,
    _json_loads,
    _now_text,
)
from server.timeline import TimelineService
from server.timeline_models import AddClipCommand, TimelineCommandRequest
from server.worker import JobCancelled, JobContext, JobOutcome

_GENERATION_JOB = "generation"
_RECONCILE_JOB = "generation_reconcile"
_SUGGESTION_JOB = "generation_suggestion"
_UNKNOWN_CODES = {
    "generation_submit_unknown", "generation_query_unknown", "generation_query_invalid",
    "generation_query_failed", "generation_result_invalid", "generation_download_failed",
}


def _parse_suggestions(text: str) -> GenerationSuggestionPayload:
    """Normalize model output only. Public request and authorization schemas stay strict."""
    try:
        value = json.loads(text)
    except (ValueError, TypeError) as exc:
        raise ServiceError(422, "invalid_generation_suggestion", "AI建议未返回有效 JSON，未创建生成请求") from exc
    if isinstance(value, list):
        value = {"suggestions": value}
    elif isinstance(value, dict) and "purpose" in value:
        value = {"suggestions": [value]}
    rows = value.get("suggestions") if isinstance(value, dict) else None
    if isinstance(rows, list) and not rows:
        raise ServiceError(422, "invalid_generation_suggestion", "AI没有返回建议，请补充镜头用途和时长")
    for row in rows if isinstance(rows, list) else ():
        if not isinstance(row, dict):
            continue
        # Never resolve conflicting unit fields or round a fractional duration.
        seconds = "duration_seconds" in row and "duration_us" not in row
        duration = row.pop("duration_seconds") if seconds else row.get("duration_us")
        if isinstance(duration, str) and duration.isascii() and duration.isdigit() and len(duration) <= 8:
            duration = int(duration)
        if type(duration) is int and 2 <= duration <= 15:
            row["duration_us"] = duration * 1_000_000
        elif not seconds and "duration_us" in row:
            row["duration_us"] = duration
    try:
        return GenerationSuggestionPayload.model_validate(value)
    except ValidationError as exc:
        # Only report known field names, never raw model content or arbitrary keys.
        fields = {"purpose": "用途", "prompt": "画面描述", "rationale": "推荐理由",
                  "duration_us": "时长（须为 2～15 整秒）", "reference_asset_ids": "参考素材"}
        first = exc.errors(include_input=False, include_url=False)[0]
        field = next((fields[k] for k in first["loc"] if k in fields), "结构")
        raise ServiceError(422, "invalid_generation_suggestion", f"AI建议的{field}无效，未创建生成请求") from exc


class GenerationService:
    def __init__(
        self, settings: Settings, database: Database, projects: ProjectService,
        assets: AssetService, jobs: JobService, timelines: TimelineService,
        agents: AgentService, matching: Any = None,
    ) -> None:
        self.settings = settings
        self.database = database
        self.projects = projects
        self.assets = assets
        self.jobs = jobs
        self.timelines = timelines
        self.agents = agents
        self.matching = matching
        self.provider = DashscopeGenerationProvider(settings)

    # ------------------------------------------------------------------
    # Documents and policy
    # ------------------------------------------------------------------

    @staticmethod
    def _request_kind(request_id: str) -> str:
        return f"generation_request:{request_id}"

    @staticmethod
    def _policy(state: dict[str, Any]) -> GenerationPolicy:
        try:
            return GenerationPolicy.model_validate(state.get("generation_policy") or {})
        except ValidationError as exc:
            raise ServiceError(500, "state_invalid", "生成策略损坏，已停止生成") from exc

    def _project(
        self, connection: sqlite3.Connection, owner_id: str, project_id: str,
    ) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? AND status = 'active'",
            (project_id, owner_id),
        ).fetchone()
        if row is None:
            raise ResourceNotFound("project")
        return row

    def _request_row(
        self, connection: sqlite3.Connection, owner_id: str, project_id: str, request_id: str,
    ) -> sqlite3.Row:
        self._project(connection, owner_id, project_id)
        row = connection.execute(
            "SELECT * FROM project_documents WHERE project_id = ? AND owner_id = ? "
            "AND kind = ? AND revision = 1",
            (project_id, owner_id, self._request_kind(request_id)),
        ).fetchone()
        if row is None:
            raise ResourceNotFound("generation request")
        return row

    @staticmethod
    def _payload(row: sqlite3.Row) -> dict[str, Any]:
        payload = _json_loads(row["payload_json"])
        if not isinstance(payload, dict) or not isinstance(payload.get("request"), dict):
            raise ServiceError(500, "generation_request_invalid", "生成请求记录损坏")
        return payload

    @staticmethod
    def _response(row: sqlite3.Row) -> GenerationRequestResponse:
        return GenerationRequestResponse.model_validate(GenerationService._payload(row)["request"])

    @staticmethod
    def _save_payload(
        connection: sqlite3.Connection, row: sqlite3.Row, payload: dict[str, Any],
    ) -> None:
        serialized = _json_dumps(payload)
        connection.execute(
            "UPDATE project_documents SET payload_json = ?, payload_hash = ?, updated_at = ? "
            "WHERE project_id = ? AND owner_id = ? AND kind = ? AND revision = 1",
            (
                serialized, hashlib.sha256(serialized.encode("utf-8")).hexdigest(),
                _now_text(), row["project_id"], row["owner_id"], row["kind"],
            ),
        )

    def _update_request(
        self, connection: sqlite3.Connection, row: sqlite3.Row, **changes: Any,
    ) -> GenerationRequestResponse:
        payload = self._payload(row)
        request = GenerationRequestResponse.model_validate(payload["request"])
        updated = request.model_copy(update={**changes, "updated_at": _now_text()})
        payload["request"] = updated.model_dump(mode="json")
        self._save_payload(connection, row, payload)
        return updated

    def capabilities(self):
        capability = getattr(self.provider, "capabilities", None)
        if callable(capability):
            return capability()
        # Test adapters inherit the configured model's declared boundaries.
        return DashscopeGenerationProvider(self.settings).capabilities()

    def _require_policy(
        self, state: dict[str, Any], purpose: str,
    ) -> GenerationPolicy:
        policy = self._policy(state)
        if not policy.enabled:
            raise ServiceError(403, "generation_disabled", "AI辅助生成总开关已关闭")
        if purpose not in policy.allowed_purposes:
            raise ServiceError(403, "generation_purpose_disabled", "此生成用途未在项目白名单中启用")
        return policy

    def update_policy(
        self, owner_id: str, project_id: str, request: GenerationPolicyUpdate,
    ) -> GenerationPolicyResponse:
        key = _idempotency_key(request.idempotency_key)
        assert key is not None
        request_hash = hashlib.sha256(_json_dumps({
            "owner_id": owner_id, "project_id": project_id,
            "enabled": request.enabled, "allowed_purposes": request.allowed_purposes,
            "expected_revision": request.expected_revision,
        }).encode("utf-8")).hexdigest()
        with self.database.write(immediate=True) as connection:
            existing = connection.execute(
                "SELECT * FROM project_documents WHERE project_id = ? AND owner_id = ? "
                "AND kind = 'generation_policy_command' AND json_extract(payload_json, '$.idempotency_key') = ? "
                "ORDER BY revision DESC LIMIT 1", (project_id, owner_id, key),
            ).fetchone()
            if existing is not None:
                payload = _json_loads(existing["payload_json"])
                if payload.get("request_hash") != request_hash:
                    raise ServiceError(409, "idempotency_conflict", "同一幂等键不能用于不同生成策略")
                return GenerationPolicyResponse.model_validate(payload["response"]).model_copy(update={"created": False})
            current = self._project(connection, owner_id, project_id)
            if int(current["project_revision"]) != request.expected_revision:
                raise ServiceError(
                    409, "revision_conflict", "项目已更新，请载入最新生成策略",
                    current_revision=int(current["project_revision"]),
                )
            # The submit reservation and policy changes share the SQLite writer.
            # Do not hold a database lock during a remote HTTP call.
            pending = connection.execute(
                "SELECT 1 FROM project_documents d JOIN jobs j "
                "ON j.job_id = json_extract(d.payload_json, '$.request.job_id') "
                "WHERE d.project_id = ? AND d.owner_id = ? AND d.kind LIKE 'generation_request:%' "
                "AND j.type = 'generation' AND j.status = 'running' "
                "AND json_extract(d.payload_json, '$.request.status') IN ('submitted', 'cancelling') "
                "AND json_extract(d.payload_json, '$.request.provider_task_id') IS NULL LIMIT 1",
                (project_id, owner_id),
            ).fetchone()
            if pending:
                raise ServiceError(409, "generation_submit_in_progress",
                                   "生成请求正在提交，设置尚未更改，请稍后重新保存")
            policy = GenerationPolicy(enabled=request.enabled, allowed_purposes=request.allowed_purposes)
            project = self.projects._commit_index_and_state(
                connection, current, name=current["name"], active_stage=current["active_stage"],
                status=current["status"], now=_now_text(),
                state_changes={"generation_policy": policy.model_dump(mode="json")},
            )
            response = GenerationPolicyResponse(policy=policy, project=project, created=True)
            payload = {
                "idempotency_key": key, "request_hash": request_hash,
                "response": response.model_dump(mode="json"),
            }
            serialized = _json_dumps(payload)
            connection.execute(
                "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, "
                "payload_json, payload_hash, created_at, updated_at) VALUES (?, ?, "
                "'generation_policy_command', ?, 1, ?, ?, ?, ?)",
                (
                    project_id, owner_id, project.project_revision, serialized,
                    hashlib.sha256(serialized.encode("utf-8")).hexdigest(), _now_text(), _now_text(),
                ),
            )
            return response

    # ------------------------------------------------------------------
    # Requests and one-shot authorization
    # ------------------------------------------------------------------

    def _validate_capability(self, request: GenerationRequestCreate) -> None:
        if request.purpose == "image_to_video" and request.mode == "text_to_video":
            raise ServiceError(422, "generation_reference_required", "图转视频需要参考图，不能用纯文本生成代替")
        capability = self.capabilities().providers[0]
        if request.mode not in capability.modes:
            raise ServiceError(422, "generation_capability_unsupported", "当前模型不支持此生成方式")
        if not capability.min_duration_us <= request.duration_us <= capability.max_duration_us:
            raise ServiceError(422, "generation_duration_unsupported", "生成时长超出当前模型能力")
        if request.size not in capability.sizes:
            raise ServiceError(422, "generation_size_unsupported", "生成尺寸超出当前模型能力")
        if request.mode != "text_to_video" and capability.reference_transport == "unavailable":
            raise ServiceError(
                422, "generation_reference_unavailable",
                "当前Provider尚未配置受控参考图传输，不能提交图生或首尾帧",
            )

    def create_request(
        self, owner_id: str, project_id: str, request: GenerationRequestCreate,
    ) -> GenerationRequestCreateResponse:
        key = _idempotency_key(request.idempotency_key)
        assert key is not None
        with self.database.write(immediate=True) as connection:
            project = self._project(connection, owner_id, project_id)
            existing = connection.execute(
                "SELECT * FROM project_documents WHERE project_id = ? AND owner_id = ? "
                "AND kind LIKE 'generation_request:%' "
                "AND json_extract(payload_json, '$.idempotency_key') = ? LIMIT 1",
                (project_id, owner_id, key),
            ).fetchall()
            if existing:
                row = existing[0]
                if self._payload(row).get("intent") != request.model_dump(mode="json"):
                    raise ServiceError(409, "idempotency_conflict", "同一幂等键不能用于不同生成请求")
                return GenerationRequestCreateResponse(request=self._response(row), created=False)
            state = self.timelines._state(project)
            self._require_policy(state, request.purpose)
            self._validate_capability(request)
            ref = state.get("active_timeline_ref")
            if not ref:
                raise ServiceError(409, "timeline_not_initialized", "请先打开Timeline再准备生成")
            timeline = self.timelines._load_ref(connection, project_id, ref)
            if timeline.revision != request.expected_timeline_revision:
                raise ServiceError(
                    409, "revision_conflict", "Timeline已更新，请重新确认生成位置",
                    current_revision=timeline.revision,
                )
            if int(project["project_revision"]) != request.expected_revision:
                raise ServiceError(
                    409, "revision_conflict", "项目已更新，请重新确认生成请求",
                    current_revision=int(project["project_revision"]),
                )
            try:
                track = self.timelines._find_track(timeline, request.target_track_id)
            except ServiceError:
                raise ServiceError(422, "generation_target_invalid", "生成目标轨道不存在") from None
            if track.kind != "video":
                raise ServiceError(422, "generation_target_invalid", "辅助视频只能插入视频轨")
            reference_hashes: list[str] = []
            for asset_id in request.reference_asset_ids:
                asset = connection.execute(
                    "SELECT * FROM assets WHERE asset_id = ? AND project_id = ? AND owner_id = ?",
                    (asset_id, project_id, owner_id),
                ).fetchone()
                if asset is None:
                    raise ServiceError(422, "generation_reference_invalid", "参考素材不存在或不属于当前项目")
                reference_hashes.append(asset["content_hash"])
            if request.regeneration_of:
                previous = self._response(self._request_row(
                    connection, owner_id, project_id, request.regeneration_of,
                ))
                if previous.status != "discarded" and previous.status != "ready_for_review":
                    raise ServiceError(409, "generation_regeneration_invalid", "请先舍弃或评估原候选")
            request_id = uuid.uuid4().hex
            fingerprint_payload = {
                "owner_id": owner_id, "project_id": project_id,
                "purpose": request.purpose, "mode": request.mode, "prompt": request.prompt,
                "negative_prompt": request.negative_prompt, "duration_us": request.duration_us,
                "size": request.size, "reference_asset_ids": request.reference_asset_ids,
                "reference_content_hashes": reference_hashes,
                "source_suggestion_id": request.source_suggestion_id,
                "regeneration_of": request.regeneration_of,
                "timeline_id": timeline.id, "timeline_revision": timeline.revision,
                "target_track_id": request.target_track_id,
                "target_timeline_start": request.target_timeline_start,
                "provider": "dashscope", "model": self.settings.generation_model,
            }
            fingerprint = hashlib.sha256(_json_dumps(fingerprint_payload).encode("utf-8")).hexdigest()
            now = _now_text()
            response = GenerationRequestResponse(
                request_id=request_id, project_id=project_id, status="awaiting_approval",
                purpose=request.purpose, mode=request.mode, prompt=request.prompt,
                negative_prompt= request.negative_prompt, duration_us=request.duration_us,
                size=request.size, reference_asset_ids=request.reference_asset_ids,
                reference_content_hashes=reference_hashes,
                source_suggestion_id=request.source_suggestion_id,
                regeneration_of=request.regeneration_of, provider="dashscope",
                model=self.settings.generation_model, request_fingerprint=fingerprint,
                timeline_id=timeline.id, timeline_revision=timeline.revision,
                target_track_id=request.target_track_id,
                target_timeline_start=request.target_timeline_start,
                job_id=None, provider_task_id=None, candidate_asset_id=None,
                created_at=now, updated_at=now,
            )
            payload = {
                "idempotency_key": key, "intent": request.model_dump(mode="json"),
                "request": response.model_dump(mode="json"),
            }
            serialized = _json_dumps(payload)
            connection.execute(
                "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, "
                "payload_json, payload_hash, created_at, updated_at) VALUES (?, ?, ?, 1, 1, ?, ?, ?, ?)",
                (
                    project_id, owner_id, self._request_kind(request_id), serialized,
                    hashlib.sha256(serialized.encode("utf-8")).hexdigest(), now, now,
                ),
            )
            return GenerationRequestCreateResponse(request=response, created=True)

    def authorize(
        self, owner_id: str, project_id: str, request_id: str, request: GenerationAuthorizeRequest,
    ) -> GenerationAuthorizeResponse:
        key = _idempotency_key(request.idempotency_key)
        assert key is not None
        with self.database.read() as connection:
            existing = connection.execute(
                "SELECT * FROM jobs WHERE project_id = ? AND owner_id = ? AND type = ? "
                "AND idempotency_key = ?", (project_id, owner_id, _GENERATION_JOB, key),
            ).fetchone()
            if existing is not None:
                frozen = _json_loads(existing["input_json"]) if existing["input_json"] else {}
                if frozen.get("request_id") != request_id or frozen.get("request_fingerprint") != request.request_fingerprint:
                    raise ServiceError(409, "idempotency_conflict", "同一授权幂等键不能用于其他生成")
                row = self._request_row(connection, owner_id, project_id, request_id)
                return GenerationAuthorizeResponse(
                    request=self._response(row), job=self.jobs._response(existing),
                    project=self.projects.get(owner_id, project_id), created=False,
                )
        job_id = uuid.uuid4().hex
        authorization_id = f"auth_{request_id}"
        input_data = {
            "request_id": request_id, "authorization_id": authorization_id,
            "request_fingerprint": request.request_fingerprint,
        }

        def consume(connection: sqlite3.Connection, current: sqlite3.Row) -> int:
            row = self._request_row(connection, owner_id, project_id, request_id)
            payload = self._payload(row)
            generation = self._response(row)
            if generation.request_fingerprint != request.request_fingerprint:
                raise ServiceError(409, "generation_authorization_mismatch", "批准指纹与生成请求不一致")
            if generation.status != "awaiting_approval":
                raise ServiceError(409, "generation_authorization_consumed", "此生成请求已经授权或处理")
            state = self.timelines._state(current)
            self._require_policy(state, generation.purpose)
            if int(current["project_revision"]) != request.expected_revision or generation.timeline_revision != request.expected_timeline_revision:
                raise ServiceError(409, "revision_conflict", "批准时的项目或Timeline版本已变化")
            ref = state.get("active_timeline_ref")
            if not ref:
                raise ServiceError(409, "timeline_not_initialized", "Timeline不可用")
            timeline = self.timelines._load_ref(connection, project_id, ref)
            if timeline.id != generation.timeline_id or timeline.revision != generation.timeline_revision:
                raise ServiceError(409, "generation_authorization_stale", "Timeline已变化，请重新准备生成")
            now = _now_text()
            auth = {
                "authorization_id": authorization_id, "request_id": request_id,
                "owner_id": owner_id, "project_id": project_id,
                "request_fingerprint": request.request_fingerprint,
                "timeline_id": generation.timeline_id, "timeline_revision": generation.timeline_revision,
                "job_id": job_id, "status": "consumed", "created_at": now, "consumed_at": now,
            }
            serialized = _json_dumps(auth)
            connection.execute(
                "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, "
                "payload_json, payload_hash, created_at, updated_at) VALUES (?, ?, ?, 1, 1, ?, ?, ?, ?)",
                (
                    project_id, owner_id, f"generation_authorization:{authorization_id}", serialized,
                    hashlib.sha256(serialized.encode("utf-8")).hexdigest(), now, now,
                ),
            )
            self._update_request(connection, row, status="queued", job_id=job_id)
            return int(current["project_revision"])

        job, created = self.jobs.create(
            owner_id=owner_id, project_id=project_id, job_type=_GENERATION_JOB,
            input_data=input_data, expected_revision=request.expected_revision,
            idempotency_key=key, job_id=job_id, before_create=consume,
        )
        with self.database.read() as connection:
            row = self._request_row(connection, owner_id, project_id, request_id)
            response = self._response(row)
        return GenerationAuthorizeResponse(
            request=response, job=job, project=self.projects.get(owner_id, project_id), created=created,
        )

    # ------------------------------------------------------------------
    # Worker execution and candidate publication
    # ------------------------------------------------------------------

    @staticmethod
    def _require_current_job(claimed: ClaimedJob, current: GenerationRequestResponse) -> None:
        if current.job_id != claimed.job_id or current.status not in {"queued", "submitted"}:
            raise ServiceError(409, "generation_job_stale", "生成请求已处理或不再属于此任务")

    def _reserve_submit(self, claimed: ClaimedJob) -> None:
        with self.database.write(immediate=True) as connection:
            job = self.jobs._owned_running(connection, claimed)
            if job["cancel_requested"]:
                raise JobCancelled("cancelled before submit")
            row = self._request_row(connection, claimed.owner_id, claimed.project_id, claimed.input["request_id"])
            current = self._response(row)
            self._require_current_job(claimed, current)
            if current.status != "queued" or current.provider_task_id:
                raise ServiceError(409, "generation_job_stale", "此请求已开始提交")
            project = self._project(connection, claimed.owner_id, claimed.project_id)
            self._require_policy(self.timelines._state(project), current.purpose)
            self._update_request(connection, row, status="submitted")

    def _load_for_worker(self, claimed: ClaimedJob) -> GenerationRequestResponse:
        with self.database.read() as connection:
            row = self._request_row(
                connection, claimed.owner_id, claimed.project_id, claimed.input["request_id"],
            )
            generation = self._response(row)
            self._require_current_job(claimed, generation)
            project = self._project(connection, claimed.owner_id, claimed.project_id)
            if claimed.type == _GENERATION_JOB:
                # Only a new paid submit is gated by the current switch/purpose.
                self._require_policy(self.timelines._state(project), generation.purpose)
                auth = connection.execute(
                    "SELECT * FROM project_documents WHERE project_id = ? AND owner_id = ? "
                    "AND kind = ? AND revision = 1",
                    (
                        claimed.project_id, claimed.owner_id,
                        f"generation_authorization:{claimed.input['authorization_id']}",
                    ),
                ).fetchone()
                if auth is None:
                    raise ServiceError(409, "generation_authorization_invalid", "生成授权不存在")
                auth_payload = _json_loads(auth["payload_json"])
                if (
                    auth_payload.get("status") != "consumed"
                    or auth_payload.get("job_id") != claimed.job_id
                    or auth_payload.get("request_fingerprint") != generation.request_fingerprint
                ):
                    raise ServiceError(409, "generation_authorization_invalid", "生成授权与任务不匹配")
            if claimed.type == _RECONCILE_JOB and not generation.provider_task_id:
                raise ServiceError(409, "generation_reconcile_unavailable", "没有可对账的Provider任务ID")
            return generation

    def _mark_provider_task(self, claimed: ClaimedJob, task_id: str) -> None:
        with self.database.write(immediate=True) as connection:
            self.jobs._owned_running(connection, claimed)
            row = self._request_row(
                connection, claimed.owner_id, claimed.project_id, claimed.input["request_id"],
            )
            generation = self._response(row)
            if generation.job_id != claimed.job_id or generation.status not in {"queued", "submitted", "cancelling"}:
                raise ServiceError(409, "generation_job_stale", "提交已不属于当前任务")
            if generation.provider_task_id and generation.provider_task_id != task_id:
                raise ServiceError(409, "provider_task_conflict", "Provider任务ID不一致，停止处理")
            self._update_request(
                connection, row, status="submitted", provider_task_id=task_id,
                error_code=None, error_message=None,
            )
            connection.execute(
                "UPDATE jobs SET provider_job_id = ?, cost_json = ?, updated_at = ? WHERE job_id = ?",
                (task_id, _json_dumps({"status": "unknown", "actual_cost": None}), _now_text(), claimed.job_id),
            )
        self.jobs.record_event(
            claimed, action="provider_submitted", payload={"provider_task_id": task_id},
        )

    def _save_candidate(
        self, claimed: ClaimedJob, generation: GenerationRequestResponse, result: ProviderResult,
    ) -> GenerationRequestResponse:
        with self.database.write(immediate=True) as connection:
            row = self._request_row(
                connection, claimed.owner_id, claimed.project_id, generation.request_id,
            )
            self.jobs._owned_running(connection, claimed)
            current = self._response(row)
            self._require_current_job(claimed, current)
            if current.candidate_asset_id:
                return self._update_request(
                    connection, row, status="ready_for_review", usage=result.usage,
                    cost_status="reported" if result.usage else "unknown",
                    error_code=None, error_message=None,
                )
            self._update_request(
                connection, row, usage=result.usage,
                cost_status="reported" if result.usage else "unknown",
            )
        work = self.settings.work_root / "generation" / claimed.job_id
        work.mkdir(parents=True, exist_ok=True)
        target = work / "candidate.mp4"
        if not result.video_url:
            raise ServiceError(502, "generation_result_invalid", "成功任务缺少候选视频地址")
        self.provider.download(result.video_url, target)
        try:
            request_payload = generation.model_dump(mode="json")
            request_payload["provider_task_id"] = result.task_id
            request_payload["usage"] = result.usage
            asset = self.assets.register_generated(
                claimed.owner_id, claimed.project_id, target, request_payload,
            )
        finally:
            target.unlink(missing_ok=True)
        with self.database.write(immediate=True) as connection:
            self.jobs._owned_running(connection, claimed)
            row = self._request_row(
                connection, claimed.owner_id, claimed.project_id, generation.request_id,
            )
            self._require_current_job(claimed, self._response(row))
            return self._update_request(
                connection, row, status="ready_for_review", candidate_asset_id=asset.asset_id,
                usage=result.usage, cost_status="reported" if result.usage else "unknown",
                error_code=None, error_message=None,
            )

    def _run_generation(self, claimed: ClaimedJob, context: JobContext) -> JobOutcome:
        generation = self._load_for_worker(claimed)
        context.check(progress=0.1)
        task_id = generation.provider_task_id
        if claimed.type == _GENERATION_JOB and task_id is None:
            references: list[str] = []  # Reference transport is deliberately unavailable until verified.
            self._reserve_submit(claimed)
            submission = self.provider.submit(generation.model_dump(mode="json"), references)
            task_id = submission.task_id
            self._mark_provider_task(claimed, task_id)
            generation = generation.model_copy(update={"provider_task_id": task_id, "status": "submitted"})
        if task_id is None:
            raise ServiceError(409, "generation_reconcile_unavailable", "没有Provider任务可对账")
        started = time.monotonic()
        while True:
            context.check(progress=0.35)
            result = self.provider.query(task_id)
            if result.task_id != task_id:
                raise ServiceError(502, "generation_query_invalid", "Provider返回了其他任务")
            if result.status == "SUCCEEDED":
                ready = self._save_candidate(claimed, generation, result)
                return JobOutcome(status="succeeded", result={
                    "request_id": ready.request_id, "candidate_asset_id": ready.candidate_asset_id,
                    "review_status": "candidate", "provider_task_id": task_id,
                    "usage": result.usage, "cost_status": ready.cost_status,
                })
            if result.status == "UNKNOWN":
                raise ServiceError(
                    502, "generation_query_unknown", "Provider任务状态未知，请先对账，不要重新生成",
                    retryable=True,
                )
            if result.status in {"FAILED", "CANCELED"}:
                code = "generation_provider_cancelled" if result.status == "CANCELED" else "generation_provider_failed"
                raise ServiceError(409, code, "Provider生成未成功；请核对后重新准备生成")
            if result.status not in {"PENDING", "RUNNING"}:
                raise ServiceError(502, "generation_query_invalid", "Provider任务状态未知，请对账")
            elapsed = time.monotonic() - started
            if elapsed >= self.settings.generation_timeout_s:
                raise ServiceError(
                    504, "generation_query_unknown", "生成结果尚未确认，请使用对账而不是重新生成",
                    retryable=True,
                )
            context.cancel_event.wait(min(
                self.settings.generation_poll_seconds,
                max(0.01, self.settings.generation_timeout_s - elapsed),
            ))

    def run_generation(self, claimed: ClaimedJob, context: JobContext) -> JobOutcome:
        try:
            return self._run_generation(claimed, context)
        except JobCancelled:
            with self.database.write(immediate=True) as connection:
                row = self._request_row(
                    connection, claimed.owner_id, claimed.project_id, claimed.input["request_id"],
                )
                current = self._response(row)
                if current.job_id != claimed.job_id or current.status not in {"queued", "submitted", "cancelling"}:
                    raise
                uncertain = bool(current.provider_task_id) or current.status in {"submitted", "cancelling"}
                self._update_request(
                    connection, row,
                    status="reconcile_required" if uncertain else "cancelled",
                    error_code="generation_cancel_reconcile_required" if uncertain else "cancelled",
                    error_message=(
                        "本地已停止等待；远端任务和费用仍需对账，未自动重新生成"
                        if uncertain else "已在提交Provider前取消"
                    ),
                )
            raise
        except ServiceError as exc:
            with self.database.write(immediate=True) as connection:
                row = self._request_row(
                    connection, claimed.owner_id, claimed.project_id, claimed.input["request_id"],
                )
                current = self._response(row)
                if (exc.code == "generation_job_stale" or current.job_id != claimed.job_id
                        or current.status not in {"queued", "submitted"}):
                    raise
                status = "reconcile_required" if exc.code in _UNKNOWN_CODES else "failed"
                self._update_request(
                    connection, row, status=status, error_code=exc.code, error_message=exc.message,
                )
            raise

    @staticmethod
    def _action_replay(
        row: sqlite3.Row, key: str, action: str,
    ) -> GenerationActionResponse | None:
        payload = GenerationService._payload(row)
        receipt = payload.get("action_receipts", {}).get(key)
        if receipt is None:
            return None
        if receipt.get("action") != action:
            raise ServiceError(409, "idempotency_conflict", "同一幂等键不能用于其他生成操作")
        return GenerationActionResponse.model_validate(receipt["response"])

    @staticmethod
    def _record_action(
        connection: sqlite3.Connection, row: sqlite3.Row, key: str, action: str,
        response: GenerationActionResponse,
    ) -> None:
        payload = GenerationService._payload(row)
        # sqlite.Row still contains the pre-update payload. The response carries
        # the just-persisted request; never write the stale request back.
        payload["request"] = response.request.model_dump(mode="json")
        receipts = dict(payload.get("action_receipts", {}))
        receipts[key] = {"action": action, "response": response.model_dump(mode="json")}
        payload["action_receipts"] = receipts
        GenerationService._save_payload(connection, row, payload)

    # ------------------------------------------------------------------
    # Reconcile, cancel, discard and adoption
    # ------------------------------------------------------------------

    def reconcile(
        self, owner_id: str, project_id: str, request_id: str, request: GenerationActionRequest,
    ) -> JobCreateResponse:
        job_id = uuid.uuid4().hex

        def reserve(connection: sqlite3.Connection, current: sqlite3.Row) -> int:
            row = self._request_row(connection, owner_id, project_id, request_id)
            generation = self._response(row)
            if not generation.provider_task_id or generation.status != "reconcile_required":
                raise ServiceError(409, "generation_reconcile_unavailable", "当前请求不需要或不能对账")
            self._update_request(connection, row, status="queued", job_id=job_id,
                                 error_code=None, error_message=None)
            return int(current["project_revision"])

        job, created = self.jobs.create(
            owner_id=owner_id, project_id=project_id, job_type=_RECONCILE_JOB,
            job_id=job_id, before_create=reserve,
            input_data={"request_id": request_id},
            expected_revision=self.projects.get(owner_id, project_id).project_revision,
            idempotency_key=request.idempotency_key,
        )
        return JobCreateResponse(
            job=job, project=self.projects.get(owner_id, project_id), created=created,
        )

    def cancel(
        self, owner_id: str, project_id: str, request_id: str, request: GenerationActionRequest,
    ) -> GenerationActionResponse:
        key = _idempotency_key(request.idempotency_key)
        assert key is not None
        with self.database.write(immediate=True) as connection:
            row = self._request_row(connection, owner_id, project_id, request_id)
            replay = self._action_replay(row, key, "cancel")
            if replay is not None:
                return replay
            generation = self._response(row)
            if generation.status in {"adopted", "discarded", "cancelled", "reconcile_required"}:
                raise ServiceError(409, "generation_cancel_invalid", "当前生成请求不能取消")
            if generation.job_id:
                job = self.jobs.cancel(
                    owner_id, project_id, generation.job_id, via_generation_request=True, transaction=connection,
                )
                status = "cancelled" if job.status == "cancelled" else "cancelling"
            else:
                status = "cancelled"
            if status == "cancelled" and generation.provider_task_id:
                status = "reconcile_required"
            response = GenerationActionResponse(request=self._update_request(
                connection, row, status=status,
                error_code={
                    "cancelled": "cancelled",
                    "cancelling": "cancel_requested",
                    "reconcile_required": "generation_cancel_reconcile_required",
                }[status],
                error_message="本地已取消；远端状态与费用仍需对账" if status != "cancelled" else "已取消",
            ))
            self._record_action(connection, row, key, "cancel", response)
            return response

    def discard(
        self, owner_id: str, project_id: str, request_id: str, request: GenerationActionRequest,
    ) -> GenerationActionResponse:
        key = _idempotency_key(request.idempotency_key)
        assert key is not None
        with self.database.write(immediate=True) as connection:
            row = self._request_row(connection, owner_id, project_id, request_id)
            replay = self._action_replay(row, key, "discard")
            if replay is not None:
                return replay
            generation = self._response(row)
            if generation.status in {"adopted", "adopting"} or generation.status not in {
                "awaiting_approval", "ready_for_review", "failed", "reconcile_required", "cancelled",
            }:
                raise ServiceError(409, "generation_discard_invalid", "已采用或进行中的请求不能直接舍弃")
            if generation.candidate_asset_id:
                self.assets.set_generated_review_status(
                    owner_id, project_id, generation.candidate_asset_id, "discarded", transaction=connection,
                )
            response = GenerationActionResponse(request=self._update_request(connection, row, status="discarded"))
            self._record_action(connection, row, key, "discard", response)
            return response

    def adopt(
        self, owner_id: str, project_id: str, request_id: str, request: GenerationAdoptRequest,
    ) -> GenerationAdoptResponse:
        key = _idempotency_key(request.idempotency_key)
        assert key is not None
        with self.database.write(immediate=True) as connection:
            row = self._request_row(connection, owner_id, project_id, request_id)
            payload = self._payload(row)
            generation = self._response(row)
            if generation.status == "adopted":
                if payload.get("adoption_idempotency_key") != key or not payload.get("adopt_response"):
                    raise ServiceError(409, "generation_already_adopted", "此候选已经采用")
                return GenerationAdoptResponse.model_validate(payload["adopt_response"])
            if generation.status not in {"ready_for_review", "adopting"} or not generation.candidate_asset_id:
                raise ServiceError(409, "generation_not_adoptable", "候选尚未通过媒体校验或已处理")
            # Older versions persisted the intent and asset before the command.
            # A receipt proves the command committed even if the response was lost.
            command_key = f"generation-adopt-{request_id}"
            if generation.status == "adopting" and not connection.execute(
                "SELECT 1 FROM project_documents WHERE project_id = ? AND owner_id = ? "
                "AND kind = 'timeline_command' AND json_extract(payload_json, '$.idempotency_key') = ?",
                (project_id, owner_id, command_key),
            ).fetchone():
                self.assets.set_generated_review_status(
                    owner_id, project_id, generation.candidate_asset_id, "candidate", transaction=connection,
                )
                for field in ("adoption_command", "adoption_project_revision", "adoption_idempotency_key"):
                    payload.pop(field, None)
                payload["request"]["status"] = "ready_for_review"
                self._save_payload(connection, row, payload)
            if "adoption_command" in payload:
                command = TimelineCommandRequest.model_validate(payload["adoption_command"])
            else:
                current = self._project(connection, owner_id, project_id)
                if int(current["project_revision"]) != request.expected_project_revision:
                    raise ServiceError(409, "revision_conflict", "项目已更新，请重新确认采用位置")
                timeline = self.timelines._load_ref(
                    connection, project_id, self.timelines._state(current)["active_timeline_ref"],
                )
                if timeline.id != request.timeline_id or timeline.revision != request.expected_revision:
                    raise ServiceError(409, "revision_conflict", "Timeline已更新，请重新确认采用位置")
                command = TimelineCommandRequest(
                    timeline_id=request.timeline_id, expected_revision=request.expected_revision,
                    idempotency_key=command_key,
                    commands=[AddClipCommand(
                        type="add_clip", track_id=generation.target_track_id,
                        asset_id=generation.candidate_asset_id,
                        timeline_start=generation.target_timeline_start,
                        loop=False, audio_mode="linked",
                    )],
                )
                payload["adoption_project_revision"] = request.expected_project_revision

        def begin_adoption(connection: sqlite3.Connection) -> None:
            # Called inside the Timeline transaction, after CAS and only on a fresh command.
            latest = self._request_row(connection, owner_id, project_id, request_id)
            current = self._response(latest)
            if current.status != "ready_for_review" or current.candidate_asset_id != generation.candidate_asset_id:
                raise ServiceError(409, "generation_not_adoptable", "候选状态已变化，请重新加载")
            intent = self._payload(latest)
            intent.update(
                adoption_command=command.model_dump(mode="json"),
                adoption_project_revision=request.expected_project_revision,
                adoption_idempotency_key=key,
                request=current.model_copy(update={"status": "adopting", "updated_at": _now_text()}).model_dump(mode="json"),
            )
            self._save_payload(connection, latest, intent)
            self.assets.set_generated_review_status(
                owner_id, project_id, current.candidate_asset_id, "adopted", transaction=connection,
            )

        timeline_response = self.timelines.execute(
            owner_id, project_id, command,
            expected_project_revision=payload["adoption_project_revision"], before_apply=begin_adoption,
        )
        clip_ids = [clip_id for change in timeline_response.changes for clip_id in change.clip_ids]
        with self.database.write(immediate=True) as connection:
            row = self._request_row(connection, owner_id, project_id, request_id)
            adopted = self._update_request(
                connection, row, status="adopted", adopted_clip_ids=clip_ids,
                error_code=None, error_message=None,
            )
            response = GenerationAdoptResponse(request=adopted, timeline=timeline_response)
            payload = self._payload(row)
            payload["request"] = adopted.model_dump(mode="json")
            payload["adoption_idempotency_key"] = key
            payload["adopt_response"] = response.model_dump(mode="json")
            self._save_payload(connection, row, payload)
        return response

    # ------------------------------------------------------------------
    # AI suggestions (text model only; never submits video generation)
    # ------------------------------------------------------------------

    def create_suggestions(
        self, owner_id: str, project_id: str, request: GenerationSuggestionJobCreate,
    ) -> JobCreateResponse:
        with self.database.read() as connection:
            project = self._project(connection, owner_id, project_id)
            policy = self._policy(self.timelines._state(project))
            if not policy.enabled:
                raise ServiceError(403, "generation_disabled", "AI辅助生成总开关已关闭")
            if not policy.allowed_purposes:
                raise ServiceError(403, "generation_purpose_disabled", "请至少启用一种生成用途")
        job, created = self.jobs.create(
            owner_id=owner_id, project_id=project_id, job_type=_SUGGESTION_JOB,
            input_data={
                "instruction": request.instruction, "allowed_purposes": policy.allowed_purposes,
            },
            expected_revision=request.expected_revision, idempotency_key=request.idempotency_key,
        )
        return JobCreateResponse(
            job=job, project=self.projects.get(owner_id, project_id), created=created,
        )

    def run_suggestions(self, claimed: ClaimedJob, context: JobContext) -> JobOutcome:
        with self.database.read() as connection:
            project = self._project(connection, claimed.owner_id, claimed.project_id)
            state = self.timelines._state(project)
            policy = self._policy(state)
            if not policy.enabled:
                raise ServiceError(403, "generation_disabled", "AI辅助生成总开关已关闭")
            if not set(claimed.input["allowed_purposes"]) <= set(policy.allowed_purposes):
                raise ServiceError(403, "generation_purpose_disabled", "建议用途已在排队后被取消")
            assets = connection.execute(
                "SELECT asset_id, display_name, media_type, origin, source_range_json FROM assets "
                "WHERE project_id = ? AND owner_id = ? ORDER BY created_at",
                (claimed.project_id, claimed.owner_id),
            ).fetchall()
            asset_summaries = [{
                "asset_id": row["asset_id"], "name": row["display_name"],
                "media_type": row["media_type"], "origin": row["origin"],
                "source_range": _json_loads(row["source_range_json"]),
            } for row in assets]
            analysis = state.get("analysis_settings", {})
            goal = analysis.get("goal", "") if isinstance(analysis, dict) else ""
        gaps: list[str] = []
        if self.matching is not None:
            try:
                matched = self.matching.get(claimed.owner_id, claimed.project_id)
                gaps = [row.gap for row in matched.rows if row.gap]
            except ServiceError as exc:
                if exc.code not in {"planning_missing", "matching_not_found"}:
                    raise
        context.check(progress=0.1)
        example = {"suggestions": [{
            "purpose": claimed.input["allowed_purposes"][0], "prompt": "具体镜头描述",
            "rationale": "推荐理由", "duration_us": 5_000_000, "reference_asset_ids": [],
        }]}
        prompt = (
            "GENERATION_SUGGESTION_V1\n只输出一个 JSON 对象，禁止解释文字、代码块或额外字段。"
            "必须提供1至3项建议。格式示例：" + _json_dumps(example)
            + "\npurpose 必须是以下英文标识之一：" + _json_dumps(claimed.input["allowed_purposes"])
            + "。duration_us 是整数微秒，须为2000000到15000000之间的1000000的整数倍，5秒写5000000。"
            "prompt 和 rationale 必须是非空字符串。无参考素材时 reference_asset_ids 写 []。"
            "建议只能补充空镜、转场、片头片尾、解释画面或图转视频，不虚构真实拍摄事实。"
            "不要提交生成、不要输出代码或工具。\n项目目标：" + str(goal)
            + "\n素材摘要：" + _json_dumps(asset_summaries)
            + "\n已确认缺口：" + _json_dumps(gaps)
            + "\n用户补充：" + claimed.input.get("instruction", "")
        )
        raw = self.agents._call_provider(
            self.settings.analysis_model, self.settings.analysis_api_url,
            [{"role": "user", "content": prompt}],
        )
        suggestions = _parse_suggestions(self.agents._strip_json_fence(raw)).suggestions
        allowed = set(claimed.input["allowed_purposes"])
        known_assets = {row["asset_id"] for row in assets}
        result = []
        for index, suggestion in enumerate(suggestions, 1):
            if suggestion.purpose not in allowed or not set(suggestion.reference_asset_ids) <= known_assets:
                raise ServiceError(422, "invalid_generation_suggestion", "AI建议越过用途或素材范围")
            result.append(suggestion.model_copy(update={
                "suggestion_id": f"suggest_{claimed.job_id}_{index}",
            }).model_dump(mode="json"))
        return JobOutcome(status="succeeded", result={
            "suggestions": result, "video_generation_submitted": False,
        })

    # ------------------------------------------------------------------
    # Read model / usage
    # ------------------------------------------------------------------

    def list(self, owner_id: str, project_id: str) -> GenerationListResponse:
        with self.database.read_snapshot() as connection:
            project = self._project(connection, owner_id, project_id)
            state = self.timelines._state(project)
            policy = self._policy(state)
            rows = connection.execute(
                "SELECT * FROM project_documents WHERE project_id = ? AND owner_id = ? "
                "AND kind LIKE 'generation_request:%' ORDER BY created_at, kind",
                (project_id, owner_id),
            ).fetchall()
            requests = [self._response(row) for row in rows]
            asset_rows = connection.execute(
                "SELECT * FROM assets WHERE project_id = ? AND owner_id = ?",
                (project_id, owner_id),
            ).fetchall()
            uploaded_duration = 0
            generated_duration = 0
            generated_assets = 0
            generated_ids: set[str] = set()
            for asset in asset_rows:
                source = _json_loads(asset["source_range_json"])
                duration = int(source["end_us"]) - int(source["start_us"])
                if asset["origin"] == "generated":
                    generated_assets += 1
                    generated_duration += duration
                    generated_ids.add(asset["asset_id"])
                elif asset["media_type"] == "video":
                    uploaded_duration += duration
            adopted_duration = 0
            adopted_clips = 0
            timeline_duration = 0
            ref = state.get("active_timeline_ref")
            if ref:
                timeline = self.timelines._load_ref(connection, project_id, ref)
                timeline_duration = timeline.duration_us
                for track in timeline.tracks:
                    if track.kind != "video":
                        continue
                    for clip in track.clips:
                        if clip.asset_id in generated_ids:
                            adopted_clips += 1
                            adopted_duration += clip.duration_us
            return GenerationListResponse(
                policy=policy, requests=requests,
                usage=GenerationUsage(
                    uploaded_duration_us=uploaded_duration,
                    generated_duration_us=generated_duration,
                    adopted_generated_duration_us=adopted_duration,
                    timeline_duration_us=timeline_duration,
                    generated_assets=generated_assets, adopted_generated_clips=adopted_clips,
                ),
            )

    def recover_cancelled(self, claimed: ClaimedJob) -> None:
        """Compensate every Worker cancellation exit, including after handler return."""
        if claimed.type not in {_GENERATION_JOB, _RECONCILE_JOB}:
            return
        with self.database.write(immediate=True) as connection:
            row = self._request_row(
                connection, claimed.owner_id, claimed.project_id, claimed.input["request_id"],
            )
            generation = self._response(row)
            if generation.job_id != claimed.job_id or generation.status in {"adopting", "adopted", "discarded"}:
                return
            job = connection.execute(
                "SELECT provider_job_id FROM jobs WHERE job_id = ? AND project_id = ? AND owner_id = ?",
                (claimed.job_id, claimed.project_id, claimed.owner_id),
            ).fetchone()
            provider_task_id = generation.provider_task_id or (job["provider_job_id"] if job else None)
            if provider_task_id or generation.candidate_asset_id or generation.status in {
                "submitted", "cancelling", "ready_for_review", "reconcile_required",
            }:
                self._update_request(
                    connection, row, status="reconcile_required",
                    provider_task_id=provider_task_id,
                    error_code="generation_cancel_reconcile_required",
                    error_message=(
                        "本地任务已取消；候选/远端费用仍需用原任务对账，未重新生成" if provider_task_id else
                        "本地已停止等待，未保存远端任务 ID。请到服务商控制台人工核对任务和账单，请勿重复提交"
                    ),
                )
            else:
                self._update_request(
                    connection, row, status="cancelled", error_code="cancelled",
                    error_message="已在确认Provider提交前取消",
                )

    def recover_interrupted(self) -> dict[str, int]:
        """Mark interrupted generation for reconciliation without any Provider call."""
        recovered = 0
        with self.database.write(immediate=True) as connection:
            rows = connection.execute(
                "SELECT * FROM jobs WHERE type IN (?, ?) "
                "AND status IN ('interrupted', 'failed', 'cancelled')",
                (_GENERATION_JOB, _RECONCILE_JOB),
            ).fetchall()
            for job in rows:
                input_data = _json_loads(job["input_json"]) if job["input_json"] else {}
                request_id = input_data.get("request_id") if isinstance(input_data, dict) else None
                if not request_id:
                    continue
                try:
                    row = self._request_row(
                        connection, job["owner_id"], job["project_id"], request_id,
                    )
                except ResourceNotFound:
                    continue
                generation = self._response(row)
                if generation.job_id != job["job_id"]:
                    continue
                if generation.status not in {"queued", "submitted", "cancelling"}:
                    continue
                provider_task_id = generation.provider_task_id or job["provider_job_id"]
                # A cancellation may have raced a remote submit before its ID was persisted.
                if job["status"] == "cancelled" and not provider_task_id and generation.status == "queued":
                    self._update_request(
                        connection, row, status="cancelled", error_code="cancelled",
                        error_message="已在确认Provider提交前取消",
                    )
                else:
                    self._update_request(
                        connection, row, status="reconcile_required",
                        provider_task_id=provider_task_id,
                        error_code="generation_recovery_reconcile_required",
                        error_message=(
                            "Worker中断或任务已结束；请先对账，不会自动重新生成" if provider_task_id else
                            "提交结果未知，未保存远端任务 ID。请到服务商控制台人工核对任务和账单，请勿重复提交"
                        ),
                    )
                recovered += 1
        return {"generation_reconcile_required": recovered}

    def handlers(self) -> dict[str, Any]:
        return {
            _GENERATION_JOB: self.run_generation,
            _RECONCILE_JOB: self.run_generation,
            _SUGGESTION_JOB: self.run_suggestions,
        }
