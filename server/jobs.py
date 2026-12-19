"""DU-03 persistent jobs, atomic leases, cancellation and retry semantics."""

from __future__ import annotations

import hashlib
import sqlite3
from contextlib import nullcontext
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from server.database import Database
from server.models import JobListResponse, JobResponse
from server.services import (
    ProjectService,
    ResourceNotFound,
    ServiceError,
    _idempotency_key,
    _json_dumps,
    _json_loads,
    _now_text,
)

TERMINAL_JOB_STATUSES = {"succeeded", "failed", "cancelled", "interrupted"}


class LeaseLost(RuntimeError):
    """The caller no longer owns the current job lease/fencing generation."""


@dataclass(frozen=True, slots=True)
class ClaimedJob:
    job_id: str
    project_id: str
    owner_id: str
    type: str
    input: dict[str, Any]
    input_revision: int
    input_hash: str
    attempt: int
    lease_owner: str
    lease_generation: int


class JobService:
    @staticmethod
    def input_digest(job_type: str, input_data: dict[str, Any]) -> str:
        return hashlib.sha256(
            _json_dumps({"type": job_type, "input": input_data}).encode("utf-8")
        ).hexdigest()

    def __init__(self, database: Database, projects: ProjectService) -> None:
        self.database = database
        self.projects = projects
        self.resources = projects.resources

    @staticmethod
    def _response(row: sqlite3.Row | dict[str, Any]) -> JobResponse:
        result = _json_loads(row["result_json"]) if row["result_json"] is not None else None
        return JobResponse(
            job_id=row["job_id"],
            project_id=row["project_id"],
            type=row["type"],
            status=row["status"],
            input_revision=int(row["input_revision"]),
            input_hash=row["input_hash"],
            attempt=int(row["attempt"]),
            progress=float(row["progress"]),
            cancel_requested=bool(row["cancel_requested"]),
            result=result,
            error_code=row["error_code"],
            error_message=row["error_message"],
            retry_of_job_id=row["retry_of_job_id"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            finished_at=row["finished_at"],
        )

    def get(self, owner_id: str, project_id: str, job_id: str) -> JobResponse:
        return self._response(self.resources.get_job(owner_id, project_id, job_id))

    def list(self, owner_id: str, project_id: str) -> JobListResponse:
        self.resources.get_project(owner_id, project_id)
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT * FROM jobs WHERE project_id = ? AND owner_id = ? "
                "ORDER BY created_at ASC, job_id ASC",
                (project_id, owner_id),
            ).fetchall()
        return JobListResponse(jobs=[self._response(row) for row in rows])

    @staticmethod
    def _event(
        connection: sqlite3.Connection,
        row: sqlite3.Row | dict[str, Any],
        *,
        stage: str,
        action: str,
        status: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
        seq = connection.execute(
            "SELECT COALESCE(MAX(seq), 0) + 1 FROM job_events WHERE job_id = ?",
            (row["job_id"],),
        ).fetchone()[0]
        connection.execute(
            "INSERT INTO job_events(job_id, project_id, owner_id, seq, stage, action, "
            "status, payload_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                row["job_id"], row["project_id"], row["owner_id"], seq, stage,
                action, status, _json_dumps(payload or {}), _now_text(),
            ),
        )

    @staticmethod
    def _project_row(
        connection: sqlite3.Connection, owner_id: str, project_id: str,
    ) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? "
            "AND status <> 'deleted'",
            (project_id, owner_id),
        ).fetchone()
        if row is None:
            raise ResourceNotFound("project")
        return row

    def create(
        self,
        *,
        owner_id: str,
        project_id: str,
        job_type: str,
        input_data: dict[str, Any],
        expected_revision: int,
        idempotency_key: str | None,
        attempt: int = 1,
        retry_of: str | None = None,
        state_changes: Mapping[str, Any] | None = None,
        job_id: str | None = None,
        supersede_waiting_types: tuple[str, ...] = (),
        before_create: Callable[[sqlite3.Connection, sqlite3.Row], int] | None = None,
    ) -> tuple[JobResponse, bool]:
        """Create or deduplicate a queued job in one database transaction.

        ``before_create`` is an internal transaction hook used by assessment to
        persist conversation after idempotency/active dedup but before CAS/state.
        It returns the expected revision produced by that same transaction.
        """
        if not job_type or not isinstance(input_data, dict) or attempt < 1:
            raise ServiceError(422, "validation_failed", "任务类型或输入无效")
        key = _idempotency_key(idempotency_key)
        try:
            serialized_input = _json_dumps(input_data)
            request_hash = self.input_digest(job_type, input_data)
        except (TypeError, ValueError) as exc:
            raise ServiceError(422, "validation_failed", "任务输入必须是严格JSON") from exc
        current = self.projects.get(owner_id, project_id)
        if current.status != "active":
            raise ServiceError(409, "project_deleting", "项目正在删除，不能创建任务")
        if current.project_revision != expected_revision and key is None:
            raise ServiceError(
                409, "revision_conflict", "项目版本已变化，请重新加载后创建任务",
                current_revision=current.project_revision,
            )
        with self.database.write(immediate=True) as connection:
            current_row = self._project_row(connection, owner_id, project_id)
            if key is not None:
                existing = connection.execute(
                    "SELECT * FROM jobs WHERE project_id = ? AND owner_id = ? "
                    "AND type = ? AND idempotency_key = ?",
                    (project_id, owner_id, job_type, key),
                ).fetchone()
                if existing is not None:
                    if existing["request_hash"] != request_hash:
                        raise ServiceError(
                            409, "idempotency_conflict", "同一幂等键不能用于不同任务输入",
                        )
                    return self._response(existing), False
            # The database partial unique index enforces this under every process.
            active = connection.execute(
                "SELECT * FROM jobs WHERE project_id = ? AND type = ? AND input_hash = ? "
                "AND status IN ('queued', 'running', 'waiting_approval')",
                (project_id, job_type, request_hash),
            ).fetchone()
            if active is not None:
                return self._response(active), False
            if current_row["status"] != "active":
                raise ServiceError(409, "project_deleting", "项目正在删除，不能创建任务")
            if before_create is not None:
                expected_revision = before_create(connection, current_row)
                current_row = self._project_row(connection, owner_id, project_id)
            if int(current_row["project_revision"]) != expected_revision:
                raise ServiceError(
                    409, "revision_conflict", "项目版本已变化，请重新加载后创建任务",
                    current_revision=int(current_row["project_revision"]),
                )
            input_revision = int(current_row["project_revision"])
            if state_changes is not None:
                updated_project = self.projects._commit_index_and_state(
                    connection,
                    current_row,
                    name=current_row["name"],
                    active_stage=current_row["active_stage"],
                    status=current_row["status"],
                    now=_now_text(),
                    state_changes=state_changes,
                )
                input_revision = updated_project.project_revision
            if supersede_waiting_types:
                placeholders = ",".join("?" for _ in supersede_waiting_types)
                superseded = connection.execute(
                    f"SELECT * FROM jobs WHERE project_id = ? AND owner_id = ? "
                    f"AND type IN ({placeholders}) AND status = 'waiting_approval'",
                    (project_id, owner_id, *supersede_waiting_types),
                ).fetchall()
                for old in superseded:
                    connection.execute(
                        "UPDATE jobs SET status = 'cancelled', cancel_requested = 1, "
                        "result_json = NULL, error_code = 'superseded', "
                        "error_message = '已被新的素材评估取代', finished_at = ?, "
                        "lease_owner = NULL, lease_expires_at = NULL, heartbeat_at = NULL, "
                        "updated_at = ? WHERE job_id = ? AND status = 'waiting_approval'",
                        (_now_text(), _now_text(), old["job_id"]),
                    )
                    updated = connection.execute(
                        "SELECT * FROM jobs WHERE job_id = ?", (old["job_id"],),
                    ).fetchone()
                    self._event(
                        connection, updated, stage=old["type"], action="superseded",
                        status="cancelled", payload={"replacement_type": job_type},
                    )
            job_id = job_id or uuid.uuid4().hex
            now = _now_text()
            row_values = {
                "job_id": job_id,
                "project_id": project_id,
                "owner_id": owner_id,
            }
            connection.execute(
                "INSERT INTO jobs(job_id, project_id, owner_id, type, status, "
                "input_revision, input_hash, attempt, progress, cancel_requested, "
                "cost_json, created_at, updated_at, idempotency_key, request_hash, "
                "input_json, retry_of_job_id, lease_generation) "
                "VALUES (?, ?, ?, ?, 'queued', ?, ?, ?, 0, 0, '{}', ?, ?, ?, ?, ?, ?, 0)",
                (
                    job_id, project_id, owner_id, job_type,
                    input_revision, request_hash, attempt,
                    now, now, key, request_hash, serialized_input, retry_of,
                ),
            )
            self._event(
                connection,
                row_values,
                stage=job_type,
                action="retry_created" if retry_of else "created",
                status="queued",
                payload={"retry_of": retry_of} if retry_of else {},
            )
            row = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            return self._response(row), True

    def retry(
        self,
        *,
        owner_id: str,
        project_id: str,
        job_id: str,
        expected_revision: int,
        idempotency_key: str | None,
    ) -> tuple[JobResponse, bool]:
        old = self.resources.get_job(owner_id, project_id, job_id)
        if old["status"] not in {"failed", "interrupted"}:
            raise ServiceError(409, "job_not_retryable", "只有失败或中断任务可以重试")
        if old["type"] == "generation_reconcile":
            raise ServiceError(
                409, "generation_reconcile_via_request",
                "请从原生成请求查询任务，不能直接重试历史对账任务",
            )
        if old["type"] == "generation":
            raise ServiceError(
                409, "generation_new_authorization_required",
                "视频生成失败或中断后必须重新检查请求并逐次授权，不能重放旧授权",
            )
        input_data = _json_loads(old["input_json"]) if old["input_json"] else {}
        if not isinstance(input_data, dict):
            raise ServiceError(500, "job_input_invalid", "任务输入损坏，不能重试")
        if old["type"] in {"timeline_export", "timeline_preview", "render"} and (
            isinstance(input_data.get("normalization_permission"), dict)
            or old["error_code"] in {
                "normalization_dynamic_authorization_required",
                "normalization_override_authorization_required",
                "normalization_authorization_invalid",
                "normalization_authorization_consumed",
            }
        ):
            raise ServiceError(
                409, "normalization_authorization_required",
                "归一化任务重试需要新的一次性授权；不能复制旧权限或复用旧Job",
            )
        state_changes = None
        new_job_id = None
        pointers = {
            "assessment": ("assessment_job_id", "analysis_input_hash"),
            "selection": ("selection_job_id", "selection_input_hash"),
            "render": ("render_job_id", "render_input_hash"),
            "timeline_export": ("render_job_id", "render_input_hash"),
            "timeline_subtitles": ("subtitle_job_id", "subtitle_input_hash"),
        }
        if old["type"] in pointers:
            with self.database.read() as connection:
                project = connection.execute(
                    "SELECT state_json FROM projects WHERE project_id = ? AND owner_id = ? "
                    "AND status = 'active'",
                    (project_id, owner_id),
                ).fetchone()
            if project is None:
                raise ResourceNotFound("project")
            state = _json_loads(project["state_json"])
            job_key, hash_key = pointers[old["type"]]
            # A retry of the current failed attempt becomes the new pointer used
            # by approval/fencing. A replay after that advance stays idempotent.
            if state.get(job_key) == job_id and state.get(hash_key) == old["input_hash"]:
                new_job_id = uuid.uuid4().hex
                state_changes = {job_key: new_job_id}
        return self.create(
            owner_id=owner_id,
            project_id=project_id,
            job_type=old["type"],
            input_data=input_data,
            expected_revision=expected_revision,
            idempotency_key=idempotency_key,
            attempt=int(old["attempt"]) + 1,
            retry_of=job_id,
            state_changes=state_changes,
            job_id=new_job_id,
        )

    def cancel(
        self, owner_id: str, project_id: str, job_id: str,
        *, via_generation_request: bool = False,
         transaction: sqlite3.Connection | None = None,
    ) -> JobResponse:
        scope = nullcontext(transaction) if transaction is not None else self.database.write(immediate=True)
        with scope as connection:
            row = connection.execute(
                "SELECT j.* FROM jobs j JOIN projects p ON p.project_id = j.project_id "
                "AND p.owner_id = j.owner_id WHERE j.job_id = ? AND j.project_id = ? "
                "AND j.owner_id = ? AND p.status <> 'deleted'",
                (job_id, project_id, owner_id),
            ).fetchone()
            if row is None:
                raise ResourceNotFound("job")
            if row["type"] in {"generation", "generation_reconcile"} and not via_generation_request:
                raise ServiceError(
                    409, "generation_cancel_via_request",
                    "请通过对应生成请求取消，以同步请求、Provider对账和候选状态",
                    details={"request_id": (_json_loads(row["input_json"]) or {}).get("request_id")},
                )
            status = row["status"]
            if status == "cancelled":
                return self._response(row)
            if status in TERMINAL_JOB_STATUSES:
                raise ServiceError(409, "job_terminal", "任务已结束，不能取消")
            if row["cancel_requested"]:
                return self._response(row)
            immediate = status in {"queued", "waiting_approval"}
            next_status = "cancelled" if immediate else "running"
            now = _now_text()
            connection.execute(
                "UPDATE jobs SET cancel_requested = 1, status = ?, "
                "finished_at = CASE WHEN ? THEN ? ELSE finished_at END, "
                "lease_owner = CASE WHEN ? THEN NULL ELSE lease_owner END, "
                "lease_expires_at = CASE WHEN ? THEN NULL ELSE lease_expires_at END, "
                "heartbeat_at = CASE WHEN ? THEN NULL ELSE heartbeat_at END, "
                "updated_at = ? WHERE job_id = ?",
                (
                    next_status, immediate, now, immediate, immediate, immediate,
                    now, job_id,
                ),
            )
            updated = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            self._event(
                connection, updated, stage=row["type"],
                action="cancelled" if immediate else "cancel_requested",
                status=next_status,
            )
            return self._response(updated)

    def recover(self, *, now: int | None = None) -> dict[str, int]:
        """Reconcile expired running leases and already-cancelled queued jobs."""
        current_time = int(time.time()) if now is None else now
        recovered = {"interrupted": 0, "cancelled": 0}
        with self.database.write(immediate=True) as connection:
            rows = connection.execute(
                "SELECT * FROM jobs WHERE status = 'running' "
                "AND (lease_expires_at IS NULL OR lease_expires_at <= ?)",
                (current_time,),
            ).fetchall()
            for row in rows:
                status = "cancelled" if row["cancel_requested"] else "interrupted"
                now = _now_text()
                connection.execute(
                    "UPDATE jobs SET status = ?, error_code = ?, error_message = ?, "
                    "finished_at = ?, lease_owner = NULL, lease_expires_at = NULL, "
                    "heartbeat_at = NULL, updated_at = ? WHERE job_id = ? "
                    "AND status = 'running' AND lease_generation = ?",
                    (
                        status,
                        "cancelled" if status == "cancelled" else "worker_interrupted",
                        "任务已取消" if status == "cancelled" else "Worker中断，可安全重试",
                        now, now, row["job_id"], row["lease_generation"],
                    ),
                )
                updated = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (row["job_id"],)).fetchone()
                self._event(connection, updated, stage=row["type"], action=status, status=status)
                recovered[status] += 1
            queued = connection.execute(
                "SELECT * FROM jobs WHERE status = 'queued' AND cancel_requested = 1"
            ).fetchall()
            for row in queued:
                now = _now_text()
                connection.execute(
                    "UPDATE jobs SET status = 'cancelled', finished_at = ?, updated_at = ? "
                    "WHERE job_id = ? AND status = 'queued'",
                    (now, now, row["job_id"]),
                )
                updated = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (row["job_id"],)).fetchone()
                self._event(connection, updated, stage=row["type"], action="cancelled", status="cancelled")
                recovered["cancelled"] += 1
            failed_artifacts = connection.execute(
                "UPDATE artifacts SET status = 'failed', updated_at = ? "
                "WHERE status = 'pending' AND EXISTS ("
                "SELECT 1 FROM jobs j WHERE j.job_id = artifacts.job_id "
                "AND j.status IN ('failed', 'cancelled', 'interrupted', 'succeeded')"
                ")",
                (_now_text(),),
            ).rowcount
            recovered["artifacts_failed"] = int(failed_artifacts)
        return recovered

    def claim(
        self, *, worker_id: str, lease_seconds: int = 30, now: int | None = None,
    ) -> ClaimedJob | None:
        if not worker_id or lease_seconds <= 0:
            raise ValueError("worker_id and positive lease_seconds are required")
        current_time = int(time.time()) if now is None else now
        with self.database.write(immediate=True) as connection:
            row = connection.execute(
                "SELECT j.* FROM jobs j JOIN projects p ON p.project_id = j.project_id "
                "AND p.owner_id = j.owner_id WHERE j.status = 'queued' "
                "AND j.cancel_requested = 0 AND p.status = 'active' "
                "ORDER BY j.created_at ASC, j.job_id ASC LIMIT 1",
            ).fetchone()
            if row is None:
                return None
            generation = int(row["lease_generation"]) + 1
            updated = connection.execute(
                "UPDATE jobs SET status = 'running', lease_owner = ?, lease_expires_at = ?, "
                "heartbeat_at = ?, lease_generation = ?, finished_at = NULL, updated_at = ? "
                "WHERE job_id = ? AND status = 'queued' AND cancel_requested = 0",
                (
                    worker_id, current_time + lease_seconds, current_time, generation,
                    _now_text(), row["job_id"],
                ),
            )
            if updated.rowcount != 1:
                return None
            claimed_row = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (row["job_id"],)).fetchone()
            input_data = _json_loads(claimed_row["input_json"]) if claimed_row["input_json"] else {}
            if not isinstance(input_data, dict):
                raise ServiceError(500, "job_input_invalid", "任务输入损坏，不能执行")
            self._event(
                connection, claimed_row, stage=row["type"], action="claimed", status="running",
                payload={"lease_generation": generation},
            )
            return ClaimedJob(
                job_id=row["job_id"], project_id=row["project_id"], owner_id=row["owner_id"],
                type=row["type"], input=input_data,
                input_revision=int(row["input_revision"]), input_hash=row["input_hash"],
                attempt=int(row["attempt"]), lease_owner=worker_id,
                lease_generation=generation,
            )

    def heartbeat(
        self,
        claimed: ClaimedJob,
        *,
        now: int | None = None,
        lease_seconds: int = 30,
        progress: float | None = None,
    ) -> bool:
        current_time = int(time.time()) if now is None else now
        if progress is not None and not 0 <= progress <= 1:
            raise ValueError("progress must be between zero and one")
        with self.database.write(immediate=True) as connection:
            updated = connection.execute(
                "UPDATE jobs SET lease_expires_at = ?, heartbeat_at = ?, "
                "progress = COALESCE(?, progress), updated_at = ? WHERE job_id = ? "
                "AND status = 'running' AND lease_owner = ? AND lease_generation = ?",
                (
                    current_time + lease_seconds, current_time, progress, _now_text(),
                    claimed.job_id, claimed.lease_owner, claimed.lease_generation,
                ),
            )
            if updated.rowcount != 1:
                raise LeaseLost("job lease/fencing generation changed")
            row = connection.execute(
                "SELECT cancel_requested FROM jobs WHERE job_id = ?", (claimed.job_id,),
            ).fetchone()
            return not bool(row["cancel_requested"])

    def is_running(self, claimed: ClaimedJob) -> bool:
        with self.database.read() as connection:
            row = connection.execute(
                "SELECT 1 FROM jobs WHERE job_id = ? AND status = 'running' "
                "AND lease_owner = ? AND lease_generation = ?",
                (claimed.job_id, claimed.lease_owner, claimed.lease_generation),
            ).fetchone()
        return row is not None

    def should_cancel(self, claimed: ClaimedJob) -> bool:
        with self.database.read() as connection:
            row = connection.execute(
                "SELECT j.cancel_requested, p.status AS project_status FROM jobs j "
                "JOIN projects p ON p.project_id = j.project_id AND p.owner_id = j.owner_id "
                "WHERE j.job_id = ? AND j.lease_generation = ?",
                (claimed.job_id, claimed.lease_generation),
            ).fetchone()
        return row is None or bool(row["cancel_requested"]) or row["project_status"] != "active"

    @staticmethod
    def _owned_running(
        connection: sqlite3.Connection, claimed: ClaimedJob,
    ) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM jobs WHERE job_id = ? AND status = 'running' "
            "AND lease_owner = ? AND lease_generation = ?",
            (claimed.job_id, claimed.lease_owner, claimed.lease_generation),
        ).fetchone()
        if row is None:
            raise LeaseLost("job lease/fencing generation changed")
        return row

    def _finish(
        self,
        claimed: ClaimedJob,
        *,
        desired_status: str,
        result: dict[str, Any] | None,
        progress: float,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> JobResponse:
        with self.database.write(immediate=True) as connection:
            row = self._owned_running(connection, claimed)
            project = connection.execute(
                "SELECT status FROM projects WHERE project_id = ? AND owner_id = ?",
                (claimed.project_id, claimed.owner_id),
            ).fetchone()
            cancelled = bool(row["cancel_requested"]) or project is None or project["status"] != "active"
            status = "cancelled" if cancelled else desired_status
            now = _now_text()
            terminal = status in TERMINAL_JOB_STATUSES
            connection.execute(
                "UPDATE jobs SET status = ?, progress = ?, result_json = ?, "
                "error_code = ?, error_message = ?, finished_at = ?, lease_owner = NULL, "
                "lease_expires_at = NULL, heartbeat_at = NULL, updated_at = ? WHERE job_id = ?",
                (
                    status, 1.0 if status == "succeeded" else progress,
                    _json_dumps(result) if result is not None and not cancelled else None,
                    "cancelled" if status == "cancelled" else None if status == "succeeded" else error_code,
                    "任务已取消" if status == "cancelled" else None if status == "succeeded" else error_message,
                    now if terminal else None, now, claimed.job_id,
                ),
            )
            updated = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (claimed.job_id,)).fetchone()
            self._event(
                connection, updated, stage=claimed.type, action=status, status=status,
            )
            return self._response(updated)

    def complete(self, claimed: ClaimedJob, result: dict[str, Any]) -> JobResponse:
        return self._finish(
            claimed, desired_status="succeeded", result=result, progress=1.0,
        )

    def wait_approval(
        self, claimed: ClaimedJob, result: dict[str, Any], *, progress: float = 0.8,
    ) -> JobResponse:
        return self._finish(
            claimed,
            desired_status="waiting_approval",
            result=result,
            progress=progress,
        )

    def fail(
        self, claimed: ClaimedJob, *, code: str, message: str, progress: float = 0,
    ) -> JobResponse:
        return self._finish(
            claimed,
            desired_status="failed",
            result=None,
            progress=progress,
            error_code=code,
            error_message=message,
        )

    def record_event(
        self,
        claimed: ClaimedJob,
        *,
        action: str,
        status: str = "running",
        payload: dict[str, Any] | None = None,
    ) -> None:
        """Record a real provider/tool event only while this lease still owns the Job."""
        with self.database.write(immediate=True) as connection:
            row = self._owned_running(connection, claimed)
            self._event(
                connection, row, stage=claimed.type, action=action,
                status=status, payload=payload,
            )

    def complete_waiting(self, owner_id: str, project_id: str, job_id: str) -> JobResponse:
        """A waiting analysis Job needs no model rerun after its approval."""
        with self.database.write(immediate=True) as connection:
            self._project_row(connection, owner_id, project_id)
            row = connection.execute(
                "SELECT * FROM jobs WHERE job_id = ? AND project_id = ? AND owner_id = ? "
                "AND status = 'waiting_approval' AND cancel_requested = 0",
                (job_id, project_id, owner_id),
            ).fetchone()
            if row is None:
                raise ServiceError(409, "job_not_waiting", "任务不在待批准状态")
            now = _now_text()
            connection.execute(
                "UPDATE jobs SET status = 'succeeded', progress = 1, finished_at = ?, "
                "updated_at = ? WHERE job_id = ?",
                (now, now, job_id),
            )
            updated = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            self._event(
                connection, updated, stage=row["type"],
                action="approved_complete", status="succeeded",
            )
            return self._response(updated)

    def requeue_after_approval(self, owner_id: str, project_id: str, job_id: str) -> JobResponse:
        with self.database.write(immediate=True) as connection:
            self._project_row(connection, owner_id, project_id)
            row = connection.execute(
                "SELECT * FROM jobs WHERE job_id = ? AND project_id = ? AND owner_id = ? "
                "AND status = 'waiting_approval' AND cancel_requested = 0",
                (job_id, project_id, owner_id),
            ).fetchone()
            if row is None:
                raise ServiceError(409, "job_not_waiting", "任务不在可推进的待批准状态")
            connection.execute(
                "UPDATE jobs SET status = 'queued', lease_owner = NULL, "
                "lease_expires_at = NULL, heartbeat_at = NULL, updated_at = ? WHERE job_id = ?",
                (_now_text(), job_id),
            )
            updated = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            self._event(connection, updated, stage=row["type"], action="approved_requeue", status="queued")
            return self._response(updated)
