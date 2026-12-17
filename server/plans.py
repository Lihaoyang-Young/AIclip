"""DU-03 versioned plans, persistent milestone approvals and workflow advancement."""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import asdict
from typing import Any

from core.creation import CreationPlan
from core.scene import SceneSkill
from core.validator import ValidationResult
from server.database import Database
from server.jobs import ClaimedJob, JobService
from server.models import ProjectResponse
from server.services import (
    ProjectService,
    ResourceNotFound,
    ServiceError,
    _json_dumps,
    _json_loads,
    _now_text,
    _project_response,
)


def _micros(value: float) -> int:
    return int(round(value * 1_000_000))


def edit_plan_payload(
    validation: ValidationResult,
    asset_bindings: list[dict[str, Any]],
    raw_plan: str,
) -> dict[str, Any]:
    if validation.plan is None or validation.issue is not None:
        raise ServiceError(422, "invalid_edit_plan", "非法剪辑方案不能发布")
    return {
        "schema_version": 1,
        "workflow_id": validation.plan.workflow_id,
        "revision": validation.revision,
        "clips": [
            {
                "source_id": clip.source_id,
                "start_us": _micros(clip.start),
                "end_us": _micros(clip.end),
                "reason": clip.reason,
            }
            for clip in validation.plan.clips
        ],
        "repairs": [asdict(issue) for issue in validation.repairs],
        "preferences": [asdict(issue) for issue in validation.preferences],
        "asset_bindings": asset_bindings,
        "raw_plan": raw_plan,
    }


class PlanService:
    def __init__(
        self, database: Database, projects: ProjectService, jobs: JobService,
        timelines: Any | None = None,
    ) -> None:
        self.database = database
        self.projects = projects
        self.jobs = jobs
        self.timelines = timelines

    def next_revision(self, owner_id: str, project_id: str, kind: str) -> int:
        with self.database.read() as connection:
            value = connection.execute(
                "SELECT COALESCE(MAX(revision), 0) + 1 FROM project_documents "
                "WHERE project_id = ? AND owner_id = ? AND kind = ?",
                (project_id, owner_id, kind),
            ).fetchone()[0]
        return int(value)

    @staticmethod
    def _state(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        state = _json_loads(row["state_json"])
        if not isinstance(state, dict):
            raise ServiceError(500, "state_invalid", "项目状态损坏")
        return state

    def selection_base_ref(
        self, connection: sqlite3.Connection, owner_id: str, project_id: str,
        state: dict[str, Any], base_ref: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        """Return the effective selection base or raise the stable 409 conflict.

        Single source of truth lives in TimelineService.selection_base_matches:
        an existing ref must match exactly; only a missing base for an untouched
        read-only initial rev1 Timeline is compatible. Any real manual command
        (even if later deleted back to empty) fails closed.
        """
        active = state.get("active_timeline_ref")
        if self.timelines is not None:
            matches = self.timelines.selection_base_matches(
                connection, owner_id, project_id, base_ref,
            )
        else:
            matches = base_ref == active
        if matches:
            return active if base_ref is None and active is not None else base_ref
        raise ServiceError(
            409,
            "timeline_conflict",
            "选段期间Timeline已有手动修改，旧结果未覆盖",
            current_revision=(
                active.get("revision") if isinstance(active, dict) else None
            ),
        )

    def _ensure_timeline_for_selection(
        self, connection: sqlite3.Connection, current: sqlite3.Row,
        state: dict[str, Any],
    ) -> dict[str, Any]:
        """Create the initial active Timeline inside the approval transaction.

        This fixes the selection baseline atomically with the approval (without
        an extra project revision or a nested write transaction), so a later
        read-only GET /timeline cannot create a false conflict.
        """
        if self.timelines is None or state.get("active_timeline_ref"):
            return {}
        project_id = current["project_id"]
        owner_id = current["owner_id"]
        timeline_id = state.get("active_timeline_id") or f"timeline-{uuid.uuid4().hex[:24]}"
        revision = self.timelines._next_revision(connection, project_id)
        edit_ref = state.get("edit_plan_ref")
        if edit_ref:
            payload = self.timelines._legacy_document(connection, project_id, edit_ref)
            timeline = self.timelines._convert_legacy(
                project_id=project_id, timeline_id=timeline_id, revision=revision,
                edit_payload=payload, edit_ref=edit_ref,
                options=state.get("export_settings", {}),
                assets=self.timelines._assets(connection, owner_id, project_id),
                captions=self.timelines._raw_legacy_captions(payload), warnings=(),
            )
        else:
            from server.timeline_models import Timeline, default_tracks

            timeline = Timeline(
                id=timeline_id, project_id=project_id, revision=revision,
                tracks=default_tracks(), metadata={"origin": "user"},
            )
        ref = self.timelines._store(connection, owner_id, timeline)
        return {"active_timeline_id": timeline_id, "active_timeline_ref": ref}

    def _existing_queued_job(
        self, owner_id: str, project_id: str, job_type: str, idempotency_key: str,
    ) -> bool:
        with self.database.read() as connection:
            row = connection.execute(
                "SELECT 1 FROM jobs WHERE project_id = ? AND owner_id = ? "
                "AND type = ? AND idempotency_key = ?",
                (project_id, owner_id, job_type, idempotency_key),
            ).fetchone()
        return row is not None

    @staticmethod
    def _ref(kind: str, revision: int, payload: dict[str, Any]) -> dict[str, Any]:
        serialized = _json_dumps(payload)
        import hashlib
        return {
            "kind": kind,
            "revision": revision,
            "hash": hashlib.sha256(serialized.encode("utf-8")).hexdigest(),
        }

    def document(
        self, owner_id: str, project_id: str, ref: dict[str, Any],
    ) -> dict[str, Any]:
        with self.database.read() as connection:
            row = connection.execute(
                "SELECT * FROM project_documents WHERE project_id = ? AND owner_id = ? "
                "AND kind = ? AND revision = ?",
                (project_id, owner_id, ref["kind"], ref["revision"]),
            ).fetchone()
        if row is None or row["payload_hash"] != ref["hash"]:
            raise ResourceNotFound("project")
        payload = _json_loads(row["payload_json"])
        if not isinstance(payload, dict):
            raise ServiceError(500, "plan_invalid", "计划文档损坏")
        return payload

    def record_conversation(
        self,
        *,
        owner_id: str,
        project_id: str,
        goal: str,
        expected_revision: int,
        idempotency_key: str,
        connection: sqlite3.Connection | None = None,
    ) -> ProjectResponse:
        """Persist goal changes alone or inside the caller's assessment transaction."""
        if connection is not None:
            return self._record_conversation(
                connection,
                owner_id=owner_id,
                project_id=project_id,
                goal=goal,
                expected_revision=expected_revision,
                idempotency_key=idempotency_key,
            )
        with self.database.write(immediate=True) as transaction:
            return self._record_conversation(
                transaction,
                owner_id=owner_id,
                project_id=project_id,
                goal=goal,
                expected_revision=expected_revision,
                idempotency_key=idempotency_key,
            )

    def _record_conversation(
        self,
        connection: sqlite3.Connection,
        *,
        owner_id: str,
        project_id: str,
        goal: str,
        expected_revision: int,
        idempotency_key: str,
    ) -> ProjectResponse:
        current = connection.execute(
            "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? "
            "AND status = 'active'",
            (project_id, owner_id),
        ).fetchone()
        if current is None:
            raise ResourceNotFound("project")
        latest = connection.execute(
            "SELECT * FROM project_documents WHERE project_id = ? AND owner_id = ? "
            "AND kind = 'conversation' ORDER BY revision DESC LIMIT 1",
            (project_id, owner_id),
        ).fetchone()
        latest_payload = _json_loads(latest["payload_json"]) if latest is not None else {}
        if latest_payload.get("idempotency_key") == idempotency_key:
            return _project_response(current)
        if int(current["project_revision"]) != expected_revision:
            raise ServiceError(
                409, "revision_conflict", "项目版本已变化，请重新加载目标",
                current_revision=int(current["project_revision"]),
            )
        messages = latest_payload.get("messages", [])
        if not isinstance(messages, list):
            raise ServiceError(500, "conversation_invalid", "对话状态损坏")
        now = _now_text()
        revision = int(latest["revision"]) + 1 if latest is not None else 1
        payload = {
            "schema_version": 1,
            "idempotency_key": idempotency_key,
            "goal": goal,
            "messages": [
                *messages,
                {"role": "user", "text": goal, "created_at": now},
                {
                    "role": "system",
                    "text": "已更新剪辑目标，将重新评估素材；上一成功成片保留。",
                    "created_at": now,
                },
            ],
        }
        ref = self._ref("conversation", revision, payload)
        connection.execute(
            "INSERT INTO project_documents(project_id, owner_id, kind, revision, "
            "schema_version, payload_json, payload_hash, created_at, updated_at) "
            "VALUES (?, ?, 'conversation', ?, 1, ?, ?, ?, ?)",
            (
                project_id, owner_id, revision, _json_dumps(payload),
                ref["hash"], now, now,
            ),
        )
        return self._commit(connection, current, {"conversation_ref": ref})

    def current_workspace(self, owner_id: str, project_id: str) -> dict[str, Any]:
        project = self.projects.resources.get_project(owner_id, project_id)
        state = self._state(project)
        creation = None
        edit = None
        if state.get("creation_plan_ref"):
            creation_payload = self.document(
                owner_id, project_id, state["creation_plan_ref"],
            )
            creation = {
                **creation_payload["plan"],
                "asset_bindings": creation_payload["asset_bindings"],
            }
        if state.get("edit_plan_ref"):
            payload = self.document(owner_id, project_id, state["edit_plan_ref"])
            edit = {
                key: value for key, value in payload.items()
                if key != "raw_plan"
            }
        conversation = []
        if state.get("conversation_ref"):
            conversation_payload = self.document(
                owner_id, project_id, state["conversation_ref"],
            )
            conversation = conversation_payload.get("messages", [])
        analysis = state.get("analysis_settings", {})
        pending = {
            "creation_review": "creation",
            "preference_review": "preference",
            "cut_review": "cut",
        }.get(state.get("workflow_stage"))
        return {
            "workflow_mode": state.get("workflow_mode", "collaborative"),
            "workflow_stage": state.get("workflow_stage", "assess"),
            "pending_milestone": pending,
            "goal": analysis.get("goal", ""),
            "target_duration_us": analysis.get("target_duration_us"),
            "prompt": analysis.get("prompt"),
            "render_options": state.get("export_settings", {}),
            "conversation": conversation,
            "creation_plan": creation,
            "edit_plan": edit,
            "creation_plan_ref": state.get("creation_plan_ref"),
            "edit_plan_ref": state.get("edit_plan_ref"),
            "last_success_artifact_id": state.get("last_success_artifact_id"),
        }

    def _commit(
        self,
        connection: sqlite3.Connection,
        current: sqlite3.Row,
        changes: dict[str, Any],
    ) -> ProjectResponse:
        return self.projects._commit_index_and_state(
            connection,
            current,
            name=current["name"],
            active_stage=current["active_stage"],
            status=current["status"],
            now=_now_text(),
            state_changes=changes,
        )

    def publish_creation(
        self,
        claimed: ClaimedJob,
        creation: CreationPlan,
        skill: SceneSkill,
        asset_bindings: list[dict[str, Any]],
    ) -> dict[str, Any]:
        payload = {
            "schema_version": 1,
            "plan": asdict(creation),
            "asset_bindings": asset_bindings,
        }
        ref = self._ref("creation_plan", creation.revision, payload)
        with self.database.write(immediate=True) as connection:
            current = connection.execute(
                "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? "
                "AND status = 'active'",
                (claimed.project_id, claimed.owner_id),
            ).fetchone()
            if current is None:
                raise ResourceNotFound("project")
            state = self._state(current)
            if state.get("analysis_input_hash") != claimed.input_hash:
                raise ServiceError(409, "stale_job", "已有新的素材评估输入，旧结果未覆盖")
            existing = connection.execute(
                "SELECT payload_hash FROM project_documents WHERE project_id = ? "
                "AND kind = 'creation_plan' AND revision = ?",
                (claimed.project_id, creation.revision),
            ).fetchone()
            if existing is not None and existing["payload_hash"] != ref["hash"]:
                raise ServiceError(500, "plan_revision_conflict", "计划修订冲突")
            if existing is None:
                connection.execute(
                    "INSERT INTO project_documents(project_id, owner_id, kind, revision, "
                    "schema_version, payload_json, payload_hash, created_at, updated_at) "
                    "VALUES (?, ?, 'creation_plan', ?, 1, ?, ?, ?, ?)",
                    (
                        claimed.project_id, claimed.owner_id, creation.revision,
                        _json_dumps(payload), ref["hash"], _now_text(), _now_text(),
                    ),
                )
            changed = state.get("creation_plan_ref") != ref
            self._commit(connection, current, {
                "creation_plan_ref": ref,
                "scene_skill_snapshot": asdict(skill),
                "workflow_stage": "creation_review",
                "edit_plan_ref": None if changed else state.get("edit_plan_ref"),
                "render_input_hash": None if changed else state.get("render_input_hash"),
            })
        return ref

    def publish_edit(
        self,
        claimed: ClaimedJob,
        validation: ValidationResult,
        skill: SceneSkill,
        asset_bindings: list[dict[str, Any]],
        raw_plan: str,
        captions: Any = (),
        transcription_warnings: Any = (),
    ) -> dict[str, Any]:
        payload = edit_plan_payload(validation, asset_bindings, raw_plan)
        ref = self._ref("edit_plan", validation.revision, payload)
        with self.database.write(immediate=True) as connection:
            current = connection.execute(
                "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? "
                "AND status = 'active'",
                (claimed.project_id, claimed.owner_id),
            ).fetchone()
            if current is None:
                raise ResourceNotFound("project")
            state = self._state(current)
            if state.get("selection_input_hash") != claimed.input_hash:
                raise ServiceError(409, "stale_job", "已有新的选段输入，旧结果未覆盖")
            base_timeline_ref = claimed.input.get("base_timeline_ref")
            if self.timelines is not None:
                base_timeline_ref = self.selection_base_ref(
                    connection, claimed.owner_id, claimed.project_id, state,
                    base_timeline_ref,
                )
            existing = connection.execute(
                "SELECT payload_hash FROM project_documents WHERE project_id = ? "
                "AND kind = 'edit_plan' AND revision = ?",
                (claimed.project_id, validation.revision),
            ).fetchone()
            if existing is not None and existing["payload_hash"] != ref["hash"]:
                raise ServiceError(500, "plan_revision_conflict", "剪辑计划修订冲突")
            if existing is None:
                connection.execute(
                    "INSERT INTO project_documents(project_id, owner_id, kind, revision, "
                    "schema_version, payload_json, payload_hash, created_at, updated_at) "
                    "VALUES (?, ?, 'edit_plan', ?, 1, ?, ?, ?, ?)",
                    (
                        claimed.project_id, claimed.owner_id, validation.revision,
                        _json_dumps(payload), ref["hash"], _now_text(), _now_text(),
                    ),
                )
            requires_preference = (
                state.get("workflow_mode") == "fine" and bool(validation.preferences)
            )
            timeline_changes: dict[str, Any] = {}
            if self.timelines is not None:
                timeline_changes = self.timelines.import_legacy(
                    connection, current, edit_payload=payload, edit_ref=ref,
                    base_timeline_ref=base_timeline_ref,
                    captions=captions, warnings=transcription_warnings,
                )
            self._commit(connection, current, {
                "edit_plan_ref": ref,
                "scene_skill_snapshot": asdict(skill),
                "workflow_stage": "preference_review" if requires_preference else "cut_review",
                "render_input_hash": None,
                **timeline_changes,
            })
        return ref

    def _complete_waiting(self, state: dict[str, Any], milestone: str) -> None:
        if milestone == "preference":
            return
        key = "assessment_job_id" if milestone == "creation" else "selection_job_id"
        job_id = state.get(key)
        if not job_id:
            return
        current = self.jobs.get(state["owner_id"], state["project_id"], job_id)
        if current.status == "waiting_approval":
            self.jobs.complete_waiting(state["owner_id"], state["project_id"], job_id)

    def _queue_next(
        self,
        *,
        owner_id: str,
        project_id: str,
        milestone: str,
        approval_id: str,
        expected_ref: dict[str, Any],
        expected_timeline_ref: dict[str, Any] | None = None,
    ) -> ProjectResponse:
        project = self.projects.get(owner_id, project_id)
        with self.database.read() as connection:
            row = connection.execute(
                "SELECT * FROM projects WHERE project_id = ?", (project_id,),
            ).fetchone()
        state = self._state(row)
        ref_key = "creation_plan_ref" if milestone == "creation" else "edit_plan_ref"
        if state.get(ref_key) != expected_ref:
            raise ServiceError(409, "stale_plan", "批准后的计划已变化，不创建旧任务")
        if milestone == "creation":
            idempotency_key = f"selection:{approval_id}"
            # Approval replay must reuse the already queued Job and its frozen
            # baseline; recapturing a newer Timeline ref would change the job
            # input hash and turn idempotent replay into idempotency_conflict.
            if self._existing_queued_job(owner_id, project_id, "selection", idempotency_key):
                return project
            job_id = uuid.uuid4().hex
            input_data = {
                "creation_plan_ref": state["creation_plan_ref"],
                "analysis_settings": state.get("analysis_settings", {}),
                "base_timeline_ref": state.get("active_timeline_ref"),
            }
            digest = self.jobs.input_digest("selection", input_data)
            self.jobs.create(
                owner_id=owner_id,
                project_id=project_id,
                job_type="selection",
                input_data=input_data,
                expected_revision=project.project_revision,
                idempotency_key=idempotency_key,
                state_changes={
                    "selection_job_id": job_id,
                    "selection_input_hash": digest,
                    "workflow_stage": "prepare_edit",
                },
                job_id=job_id,
            )
        elif milestone == "cut":
            timeline = None
            timeline_ref = None
            if self.timelines is not None:
                current_timeline = self.timelines.current(owner_id, project_id)
                if current_timeline is None:
                    # Legacy projects approved for cut before ever opening the
                    # editor: migrate/initialize now and refresh project rev.
                    self.timelines.get_or_create(owner_id, project_id)
                    project = self.projects.get(owner_id, project_id)
                    with self.database.read() as connection:
                        row = connection.execute(
                            "SELECT * FROM projects WHERE project_id = ?", (project_id,),
                        ).fetchone()
                    state = self._state(row)
                    if state.get(ref_key) != expected_ref:
                        raise ServiceError(409, "stale_plan", "批准后的计划已变化，不创建旧任务")
                    current_timeline = self.timelines.current(owner_id, project_id)
                if current_timeline is None:
                    raise ServiceError(409, "timeline_not_initialized", "Timeline尚未初始化")
                timeline, timeline_ref, _ = current_timeline
                if expected_timeline_ref is not None and timeline_ref != expected_timeline_ref:
                    raise ServiceError(
                        409, "timeline_conflict", "Timeline已变化，未创建旧渲染",
                        current_revision=(
                            timeline_ref.get("revision") if isinstance(timeline_ref, dict) else None
                        ),
                    )
            pending = bool(
                timeline is not None
                and timeline.metadata.get("legacy_subtitles_pending") is True
            )
            if pending:
                idempotency_key = f"subtitles:{approval_id}"
                if self._existing_queued_job(
                    owner_id, project_id, "timeline_subtitles", idempotency_key,
                ):
                    return project
                assert timeline is not None and timeline_ref is not None
                job_id = uuid.uuid4().hex
                input_data = {
                    "edit_plan_ref": state["edit_plan_ref"],
                    "analysis_settings": state.get("analysis_settings", {}),
                    "timeline_ref": timeline_ref,
                    "timeline": self.timelines._timeline_payload(timeline),
                    "approval_id": approval_id,
                }
                digest = self.jobs.input_digest("timeline_subtitles", input_data)
                self.jobs.create(
                    owner_id=owner_id,
                    project_id=project_id,
                    job_type="timeline_subtitles",
                    input_data=input_data,
                    expected_revision=project.project_revision,
                    idempotency_key=idempotency_key,
                    state_changes={
                        "subtitle_job_id": job_id,
                        "subtitle_input_hash": digest,
                        "workflow_stage": "prepare_subtitles",
                    },
                    job_id=job_id,
                )
            else:
                idempotency_key = f"render:{approval_id}"
                if self._existing_queued_job(owner_id, project_id, "render", idempotency_key):
                    return project
                job_id = uuid.uuid4().hex
                input_data = {
                    "edit_plan_ref": state["edit_plan_ref"],
                    "analysis_settings": state.get("analysis_settings", {}),
                }
                if timeline is not None and timeline_ref is not None:
                    input_data.update({
                        "timeline_ref": timeline_ref,
                        "timeline": self.timelines._timeline_payload(timeline),
                        "export_kind": "approved_legacy_plan",
                    })
                    if timeline.audio_master.normalization == "normalize":
                        permission, authorization = self.timelines.normalization_permission_for_request(
                            owner_id, project_id, timeline, timeline_ref,
                            purpose="export", authorization_id=None,
                        )
                        if permission is not None and permission["overrides_protected_audio"]:
                            raise ServiceError(
                                409, "normalization_override_authorization_required",
                                "自动渲染不能绕过归一化受保护音频覆盖；请手动查看范围并单次授权",
                            )
                        if permission is not None:
                            input_data["normalization_permission"] = permission
                digest = self.jobs.input_digest("render", input_data)
                self.jobs.create(
                    owner_id=owner_id,
                    project_id=project_id,
                    job_type="render",
                    input_data=input_data,
                    expected_revision=project.project_revision,
                    idempotency_key=idempotency_key,
                    state_changes={
                        "render_job_id": job_id,
                        "render_input_hash": digest,
                        "workflow_stage": "render",
                    },
                    job_id=job_id,
                )
        return self.projects.get(owner_id, project_id)

    def approve(
        self,
        *,
        owner_id: str,
        project_id: str,
        milestone: str,
        plan_revision: int,
        plan_hash: str,
        expected_revision: int,
        automatic: bool = False,
    ) -> tuple[ProjectResponse, bool]:
        with self.database.write(immediate=True) as connection:
            current = connection.execute(
                "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? "
                "AND status = 'active'",
                (project_id, owner_id),
            ).fetchone()
            if current is None:
                raise ResourceNotFound("project")
            state = self._state(current)
            mode = state.get("workflow_mode", "collaborative")
            if automatic and mode != "auto":
                raise ServiceError(403, "automatic_forbidden", "只有服务端auto模式可以自动批准")
            existing = connection.execute(
                "SELECT * FROM plan_approvals WHERE project_id = ? AND owner_id = ? "
                "AND milestone = ? AND plan_revision = ? AND mode = ?",
                (project_id, owner_id, milestone, plan_revision, mode),
            ).fetchone()
            if existing is not None and existing["plan_hash"] != plan_hash:
                raise ServiceError(409, "approval_conflict", "同一修订的批准内容不一致")
            if existing is None:
                if int(current["project_revision"]) != expected_revision:
                    raise ServiceError(
                        409, "revision_conflict", "项目版本已变化，请加载最新计划",
                        current_revision=int(current["project_revision"]),
                    )
                ref_key = "creation_plan_ref" if milestone == "creation" else "edit_plan_ref"
                expected_stage = {
                    "creation": "creation_review",
                    "preference": "preference_review",
                    "cut": "cut_review",
                }.get(milestone)
                ref = state.get(ref_key)
                if expected_stage is None or state.get("workflow_stage") != expected_stage:
                    raise ServiceError(409, "milestone_not_pending", "当前没有这项待确认操作")
                if not ref or ref["revision"] != plan_revision or ref["hash"] != plan_hash:
                    raise ServiceError(409, "stale_plan", "计划已更新，请确认最新版本")
                if milestone == "preference" and mode != "fine":
                    raise ServiceError(409, "preference_not_required", "当前模式不需要偏好确认")
                if milestone == "cut" and mode == "fine":
                    document = self.document(owner_id, project_id, ref)
                    if document.get("preferences"):
                        preference = connection.execute(
                            "SELECT 1 FROM plan_approvals WHERE project_id = ? AND owner_id = ? "
                            "AND milestone = 'preference' AND plan_revision = ? AND plan_hash = ? "
                            "AND mode = 'fine'",
                            (project_id, owner_id, plan_revision, plan_hash),
                        ).fetchone()
                        if preference is None:
                            raise ServiceError(409, "preference_required", "请先确认策略偏差")
                timeline_changes: dict[str, Any] = {}
                if milestone == "creation":
                    timeline_changes = self._ensure_timeline_for_selection(
                        connection, current, state,
                    )
                approval_id = uuid.uuid4().hex
                connection.execute(
                    "INSERT INTO plan_approvals(approval_id, project_id, owner_id, milestone, "
                    "plan_revision, plan_hash, mode, automatic, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        approval_id, project_id, owner_id, milestone, plan_revision,
                        plan_hash, mode, automatic, _now_text(),
                    ),
                )
                next_stage = {
                    "creation": "prepare_edit",
                    "preference": "cut_review",
                    "cut": "render",
                }[milestone]
                self._commit(connection, current, {
                    "workflow_stage": next_stage, **timeline_changes,
                })
            else:
                # A replay is idempotent only while it still names the current
                # semantic plan. Never rely on a downstream Job-key collision.
                ref_key = "creation_plan_ref" if milestone == "creation" else "edit_plan_ref"
                current_ref = state.get(ref_key)
                if state.get("workflow_stage") == "assess":
                    raise ServiceError(409, "stale_plan", "替代评估尚未完成，请确认最新计划")
                if not current_ref or current_ref["revision"] != plan_revision or current_ref["hash"] != plan_hash:
                    raise ServiceError(409, "stale_plan", "计划已更新，请确认最新版本")
                approval_id = existing["approval_id"]
            state["project_revision"] = int(current["project_revision"]) + (1 if existing is None else 0)
        # The waiting Job has no active lease and must not rerun its provider call.
        if not automatic:
            self._complete_waiting(state, milestone)
        expected_ref = state.get(
            "creation_plan_ref" if milestone == "creation" else "edit_plan_ref"
        )
        for attempt in (0, 1):
            try:
                project = self._queue_next(
                    owner_id=owner_id,
                    project_id=project_id,
                    milestone=milestone,
                    approval_id=approval_id,
                    expected_ref=expected_ref,
                )
                break
            except ServiceError as exc:
                # A stage navigation may advance CAS after approval.  Retry once
                # only while the approved plan reference is still identical.
                if exc.code != "revision_conflict" or attempt == 1:
                    raise
        return project, existing is None
