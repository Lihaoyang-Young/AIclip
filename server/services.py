"""Transactional authentication, project lifecycle and ownership services."""

from __future__ import annotations

import json
import shutil
import sqlite3
import time
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping

from core.filesystem import comparison_path, io_path
from server.database import Database
from server.models import (
    AuthResponse,
    ProjectListResponse,
    ProjectResponse,
    UserResponse,
)
from server.security import (
    SessionTokens,
    hash_password,
    new_token,
    normalize_username,
    token_hash,
    verify_password,
)

ACTIVE_JOB_STATUSES = ("queued", "running", "waiting_approval")


class ServiceError(RuntimeError):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        current_revision: int | None = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.retryable = retryable
        self.current_revision = current_revision
        self.details = details


class ResourceNotFound(ServiceError):
    """Uniform lookup failure: callers cannot distinguish other/unknown IDs."""

    def __init__(self, resource: str = "project"):
        labels = {
            "project": "项目不存在",
            "asset": "素材不存在",
            "job": "任务不存在",
            "artifact": "产物不存在",
        }
        super().__init__(404, f"{resource}_not_found", labels[resource])


@dataclass(frozen=True, slots=True)
class SessionPrincipal:
    session_id: str
    user_id: str
    username: str
    csrf_hash: str
    expires_at: int


@dataclass(frozen=True, slots=True)
class AuthResult:
    response: AuthResponse
    tokens: SessionTokens


def _now_epoch() -> int:
    return int(time.time())


def _now_text() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _json_dumps(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _json_loads(value: str) -> Any:
    def reject_constant(constant: str) -> None:
        raise ValueError(f"non-finite JSON number: {constant}")

    return json.loads(value, parse_constant=reject_constant)


def _project_name(raw: str) -> str:
    if not isinstance(raw, str):
        raise ServiceError(422, "validation_failed", "项目名称必须是字符串")
    name = unicodedata.normalize("NFKC", raw).strip()
    if not name:
        raise ServiceError(422, "validation_failed", "项目名称不能为空")
    if len(name) > 100:
        raise ServiceError(422, "validation_failed", "项目名称最多100个字符")
    if any(unicodedata.category(character).startswith("C") for character in name):
        raise ServiceError(422, "validation_failed", "项目名称不能包含控制或格式字符")
    return name


def _idempotency_key(raw: str | None) -> str | None:
    if raw is None:
        return None
    key = raw.strip()
    if not 1 <= len(key) <= 128:
        raise ServiceError(422, "validation_failed", "幂等键长度必须为1到128个字符")
    if any(unicodedata.category(character).startswith("C") for character in key):
        raise ServiceError(422, "validation_failed", "幂等键不能包含控制字符")
    return key


def _project_response(row: sqlite3.Row | Mapping[str, Any]) -> ProjectResponse:
    return ProjectResponse(
        project_id=row["project_id"],
        name=row["name"],
        start_mode=row["start_mode"],
        status=row["status"],
        active_stage=row["active_stage"],
        project_revision=row["project_revision"],
        schema_version=row["schema_version"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class AuthService:
    def __init__(self, database: Database):
        self.database = database
        # One valid Argon2id record makes unknown-user login perform equivalent
        # password work without putting any plaintext credential in the DB.
        self._unknown_user_hash, _ = hash_password("Unknown-user-password-001")

    def _new_session(
        self, connection: sqlite3.Connection, user_id: str, *, now: int | None = None
    ) -> SessionTokens:
        created = _now_epoch() if now is None else now
        tokens = SessionTokens(
            session_id=str(uuid.uuid4()),
            session_token=new_token(),
            csrf_token=new_token(),
            expires_at=created + self.database.settings.session_ttl_seconds,
        )
        connection.execute(
            "INSERT INTO sessions(session_id, token_hash, csrf_hash, user_id, "
            "created_at, expires_at, revoked_at) VALUES (?, ?, ?, ?, ?, ?, NULL)",
            (
                tokens.session_id,
                token_hash(tokens.session_token),
                token_hash(tokens.csrf_token),
                user_id,
                created,
                tokens.expires_at,
            ),
        )
        return tokens

    @staticmethod
    def _response(
        user_id: str, username: str, tokens: SessionTokens
    ) -> AuthResponse:
        return AuthResponse(
            user=UserResponse(user_id=user_id, username=username),
            expires_at=datetime.fromtimestamp(tokens.expires_at, timezone.utc),
        )

    def register(self, username: str, password: str) -> AuthResult:
        try:
            display, normalized = normalize_username(username)
            password_hash, parameters_json = hash_password(password)
        except ValueError as exc:
            raise ServiceError(422, "validation_failed", str(exc)) from exc

        now_text = _now_text()
        user_id = str(uuid.uuid4())
        try:
            with self.database.write(immediate=True) as connection:
                # There is no fixed account-count quota. Normalized-name
                # uniqueness and insertion still share one BEGIN IMMEDIATE
                # transaction, with SQLite uniqueness as the second safeguard.
                duplicate = connection.execute(
                    "SELECT 1 FROM users WHERE username_normalized = ?", (normalized,)
                ).fetchone()
                if duplicate:
                    raise ServiceError(409, "username_conflict", "用户名已被使用")
                connection.execute(
                    "INSERT INTO users(user_id, username, username_normalized, "
                    "password_hash, password_algorithm, password_params_json, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, 'argon2id', ?, ?, ?)",
                    (
                        user_id,
                        display,
                        normalized,
                        password_hash,
                        parameters_json,
                        now_text,
                        now_text,
                    ),
                )
                tokens = self._new_session(connection, user_id)
        except sqlite3.IntegrityError as exc:
            # A competing insert may win between application-level decisions only
            # if schema/transaction behavior changes; still expose no raw 500.
            if "username_normalized" in str(exc) or "users" in str(exc):
                raise ServiceError(409, "username_conflict", "用户名已被使用") from exc
            raise
        return AuthResult(self._response(user_id, display, tokens), tokens)

    def login(
        self, username: str, password: str, current_session_token: str | None = None
    ) -> AuthResult:
        try:
            _, normalized = normalize_username(username)
        except ValueError as exc:
            raise ServiceError(401, "invalid_credentials", "用户名或密码错误") from exc
        with self.database.read() as connection:
            user = connection.execute(
                "SELECT * FROM users WHERE username_normalized = ?", (normalized,)
            ).fetchone()
        encoded = user["password_hash"] if user is not None else self._unknown_user_hash
        if not verify_password(encoded, password):
            raise ServiceError(401, "invalid_credentials", "用户名或密码错误")

        now = _now_epoch()
        with self.database.write(immediate=True) as connection:
            if current_session_token:
                principal = self.get_session(current_session_token)
                if principal is not None:
                    connection.execute(
                        "UPDATE sessions SET revoked_at = ? WHERE session_id = ?",
                        (now, principal.session_id),
                    )
            tokens = self._new_session(connection, user["user_id"], now=now)
        return AuthResult(self._response(user["user_id"], user["username"], tokens), tokens)

    def get_session(self, raw_token: str | None) -> SessionPrincipal | None:
        if not raw_token or len(raw_token) != 43:
            return None
        if any(character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for character in raw_token):
            return None
        now = _now_epoch()
        with self.database.read() as connection:
            row = connection.execute(
                "SELECT s.session_id, s.user_id, s.csrf_hash, s.expires_at, u.username "
                "FROM sessions s JOIN users u ON u.user_id = s.user_id "
                "WHERE s.token_hash = ? AND s.revoked_at IS NULL AND s.expires_at > ?",
                (token_hash(raw_token), now),
            ).fetchone()
        if row is None:
            return None
        return SessionPrincipal(
            session_id=row["session_id"],
            user_id=row["user_id"],
            username=row["username"],
            csrf_hash=row["csrf_hash"],
            expires_at=row["expires_at"],
        )

    def me(self, principal: SessionPrincipal) -> AuthResponse:
        return AuthResponse(
            user=UserResponse(user_id=principal.user_id, username=principal.username),
            expires_at=datetime.fromtimestamp(principal.expires_at, timezone.utc),
        )

    def logout(self, principal: SessionPrincipal) -> None:
        with self.database.write(immediate=True) as connection:
            connection.execute(
                "UPDATE sessions SET revoked_at = COALESCE(revoked_at, ?) "
                "WHERE session_id = ?",
                (_now_epoch(), principal.session_id),
            )

    def logout_token(self, raw_token: str | None, csrf_hash: str) -> None:
        """Revoke only the matching raw-token/CSRF hashes; safe to replay logout."""
        if not raw_token:
            return
        with self.database.write(immediate=True) as connection:
            connection.execute(
                "UPDATE sessions SET revoked_at = COALESCE(revoked_at, ?) "
                "WHERE token_hash = ? AND csrf_hash = ?",
                (_now_epoch(), token_hash(raw_token), csrf_hash),
            )


class ResourceService:
    """Single nested ownership boundary reused by current and future services."""

    def __init__(self, database: Database):
        self.database = database

    def get_project(
        self, owner_id: str, project_id: str, *, include_deleted: bool = False
    ) -> dict[str, Any]:
        deleted_clause = "" if include_deleted else "AND status <> 'deleted'"
        with self.database.read() as connection:
            row = connection.execute(
                f"SELECT * FROM projects WHERE project_id = ? AND owner_id = ? {deleted_clause}",
                (project_id, owner_id),
            ).fetchone()
        if row is None:
            raise ResourceNotFound("project")
        return dict(row)

    def _get_nested(
        self, resource: str, table: str, id_column: str, owner_id: str, project_id: str, resource_id: str
    ) -> dict[str, Any]:
        # Table/column names are fixed by the three callers, never request data.
        with self.database.read() as connection:
            row = connection.execute(
                f"SELECT r.* FROM {table} r "
                "JOIN projects p ON p.project_id = r.project_id "
                "AND p.owner_id = r.owner_id "
                f"WHERE r.{id_column} = ? AND r.project_id = ? AND r.owner_id = ? "
                "AND p.status <> 'deleted'",
                (resource_id, project_id, owner_id),
            ).fetchone()
        if row is None:
            raise ResourceNotFound(resource)
        return dict(row)

    def get_asset(self, owner_id: str, project_id: str, asset_id: str) -> dict[str, Any]:
        return self._get_nested("asset", "assets", "asset_id", owner_id, project_id, asset_id)

    def get_job(self, owner_id: str, project_id: str, job_id: str) -> dict[str, Any]:
        return self._get_nested("job", "jobs", "job_id", owner_id, project_id, job_id)

    def get_artifact(
        self, owner_id: str, project_id: str, artifact_id: str
    ) -> dict[str, Any]:
        return self._get_nested(
            "artifact", "artifacts", "artifact_id", owner_id, project_id, artifact_id
        )


class ProjectService:
    def __init__(self, database: Database):
        self.database = database
        self.resources = ResourceService(database)

    def list(self, owner_id: str) -> ProjectListResponse:
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT * FROM projects WHERE owner_id = ? AND status <> 'deleted' "
                "ORDER BY created_at ASC, project_id ASC",
                (owner_id,),
            ).fetchall()
        return ProjectListResponse(projects=[_project_response(row) for row in rows])

    def get(self, owner_id: str, project_id: str) -> ProjectResponse:
        return _project_response(self.resources.get_project(owner_id, project_id))

    def create(
        self, owner_id: str, name: str, start_mode: str, idempotency_key: str | None
    ) -> tuple[ProjectResponse, bool]:
        """Return ``(project, created)``; same-key replay returns created=False."""
        clean_name = _project_name(name)
        key = _idempotency_key(idempotency_key)
        request_hash = __import__("hashlib").sha256(
            _json_dumps({"name": clean_name, "start_mode": start_mode}).encode("utf-8")
        ).hexdigest()
        with self.database.write(immediate=True) as connection:
            if key is not None:
                existing = connection.execute(
                    "SELECT * FROM projects WHERE owner_id = ? AND idempotency_key = ?",
                    (owner_id, key),
                ).fetchone()
                if existing is not None:
                    if existing["create_request_hash"] != request_hash:
                        raise ServiceError(
                            409,
                            "idempotency_conflict",
                            "同一幂等键不能用于不同的项目创建请求",
                        )
                    return _project_response(existing), False

            project_id = str(uuid.uuid4())
            now = _now_text()
            stage = "planning" if start_mode == "idea" else "assets"
            state = self._initial_state(
                project_id=project_id,
                owner_id=owner_id,
                name=clean_name,
                start_mode=start_mode,
                stage=stage,
                now=now,
            )
            connection.execute(
                "INSERT INTO projects(project_id, owner_id, name, start_mode, status, "
                "active_stage, project_revision, schema_version, state_json, "
                "idempotency_key, create_request_hash, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 'active', ?, 1, 1, ?, ?, ?, ?, ?)",
                (
                    project_id,
                    owner_id,
                    clean_name,
                    start_mode,
                    stage,
                    _json_dumps(state),
                    key,
                    request_hash if key is not None else None,
                    now,
                    now,
                ),
            )
            row = connection.execute(
                "SELECT * FROM projects WHERE project_id = ?", (project_id,)
            ).fetchone()
            return _project_response(row), True

    @staticmethod
    def _initial_state(
        *, project_id: str, owner_id: str, name: str, start_mode: str, stage: str, now: str
    ) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "project_id": project_id,
            "owner_id": owner_id,
            "name": name,
            "start_mode": start_mode,
            "status": "active",
            "active_stage": stage,
            "project_revision": 1,
            "scene_skill_snapshot": None,
            "shooting_plan_ref": None,
            "creation_plan_ref": None,
            "asset_refs": [],
            "active_timeline_id": None,
            "conversation_ref": None,
            "export_settings": {},
            "generation_policy": {"enabled": False, "allowed_purposes": []},
            "workflow_mode": "collaborative",
            "workflow_stage": "assess",
            "edit_plan_ref": None,
            "render_input_hash": None,
            "last_success_artifact_id": None,
            "created_at": now,
            "updated_at": now,
        }

    @staticmethod
    def _commit_index_and_state(
        connection: sqlite3.Connection,
        current: sqlite3.Row,
        *,
        name: str,
        active_stage: str,
        status: str,
        now: str,
        state_changes: Mapping[str, Any] | None = None,
    ) -> ProjectResponse:
        expected = int(current["project_revision"])
        new_revision = expected + 1
        try:
            state = _json_loads(current["state_json"])
        except (ValueError, json.JSONDecodeError) as exc:
            raise ServiceError(500, "state_invalid", "项目状态损坏，未执行修改") from exc
        if not isinstance(state, dict):
            raise ServiceError(500, "state_invalid", "项目状态损坏，未执行修改")
        if state_changes is not None:
            state.update(state_changes)
        state.update(
            {
                "schema_version": int(current["schema_version"]),
                "project_id": current["project_id"],
                "owner_id": current["owner_id"],
                "name": name,
                "start_mode": current["start_mode"],
                "status": status,
                "active_stage": active_stage,
                "project_revision": new_revision,
                "updated_at": now,
            }
        )
        serialized = _json_dumps(state)
        updated = connection.execute(
            "UPDATE projects SET name = ?, active_stage = ?, status = ?, "
            "project_revision = ?, state_json = ?, updated_at = ? "
            "WHERE project_id = ? AND owner_id = ? AND project_revision = ? "
            "AND status <> 'deleted'",
            (
                name,
                active_stage,
                status,
                new_revision,
                serialized,
                now,
                current["project_id"],
                current["owner_id"],
                expected,
            ),
        )
        if updated.rowcount != 1:
            latest = connection.execute(
                "SELECT project_revision FROM projects WHERE project_id = ? AND owner_id = ?",
                (current["project_id"], current["owner_id"]),
            ).fetchone()
            raise ServiceError(
                409,
                "revision_conflict",
                "项目已被其他请求修改",
                current_revision=(int(latest["project_revision"]) if latest else None),
            )
        row = connection.execute(
            "SELECT * FROM projects WHERE project_id = ?", (current["project_id"],)
        ).fetchone()
        return _project_response(row)

    def patch(
        self,
        owner_id: str,
        project_id: str,
        *,
        name: str | None,
        active_stage: str | None,
        expected_revision: int,
    ) -> ProjectResponse:
        clean_name = _project_name(name) if name is not None else None
        with self.database.write(immediate=True) as connection:
            current = connection.execute(
                "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? "
                "AND status <> 'deleted'",
                (project_id, owner_id),
            ).fetchone()
            if current is None:
                raise ResourceNotFound("project")
            if int(current["project_revision"]) != expected_revision:
                raise ServiceError(
                    409,
                    "revision_conflict",
                    "项目版本已变化，请重新加载后提交",
                    current_revision=int(current["project_revision"]),
                )
            if current["status"] != "active":
                raise ServiceError(409, "project_deleting", "项目正在删除，不能继续修改")
            return self._commit_index_and_state(
                connection,
                current,
                name=clean_name if clean_name is not None else current["name"],
                active_stage=active_stage or current["active_stage"],
                status=current["status"],
                now=_now_text(),
            )

    def delete(
        self, owner_id: str, project_id: str, *, expected_revision: int
    ) -> tuple[int, ProjectResponse | None]:
        with self.database.write(immediate=True) as connection:
            current = connection.execute(
                "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? "
                "AND status <> 'deleted'",
                (project_id, owner_id),
            ).fetchone()
            if current is None:
                raise ResourceNotFound("project")
            if int(current["project_revision"]) != expected_revision:
                raise ServiceError(
                    409,
                    "revision_conflict",
                    "项目版本已变化，请重新加载后删除",
                    current_revision=int(current["project_revision"]),
                )
            placeholders = ",".join("?" for _ in ACTIVE_JOB_STATUSES)
            active_jobs = connection.execute(
                f"SELECT * FROM jobs WHERE project_id = ? AND owner_id = ? "
                f"AND status IN ({placeholders}) ORDER BY created_at, job_id",
                (project_id, owner_id, *ACTIVE_JOB_STATUSES),
            ).fetchall()
            job_ids = [
                row["job_id"] for row in connection.execute(
                    "SELECT job_id FROM jobs WHERE project_id = ? AND owner_id = ?",
                    (project_id, owner_id),
                ).fetchall()
            ]
            now = _now_text()
            if active_jobs:
                # Queued/waiting work has no executing producer and can finish
                # cancellation in this transaction. Only running jobs need 202.
                from server.jobs import JobService

                for job in active_jobs:
                    immediate = job["status"] in {"queued", "waiting_approval"}
                    if immediate:
                        connection.execute(
                            "UPDATE jobs SET status = 'cancelled', cancel_requested = 1, "
                            "error_code = 'cancelled', error_message = '任务已取消', "
                            "finished_at = ?, lease_owner = NULL, lease_expires_at = NULL, "
                            "heartbeat_at = NULL, updated_at = ? WHERE job_id = ?",
                            (now, now, job["job_id"]),
                        )
                    else:
                        connection.execute(
                            "UPDATE jobs SET cancel_requested = 1, updated_at = ? "
                            "WHERE job_id = ? AND status = 'running'",
                            (now, job["job_id"]),
                        )
                    updated = connection.execute(
                        "SELECT * FROM jobs WHERE job_id = ?", (job["job_id"],),
                    ).fetchone()
                    JobService._event(
                        connection,
                        updated,
                        stage=job["type"],
                        action="cancelled" if immediate else "cancel_requested",
                        status="cancelled" if immediate else "running",
                        payload={"reason": "project_delete"},
                    )
                if any(job["status"] == "running" for job in active_jobs):
                    project = self._commit_index_and_state(
                        connection,
                        current,
                        name=current["name"],
                        active_stage=current["active_stage"],
                        status="deleting",
                        now=now,
                        state_changes={"deleted_job_ids": job_ids},
                    )
                    return 202, project

            # A tombstone prevents stale responses from resurrecting the ID. Job
            # IDs remain only there so crash/restart cleanup can find attempt dirs.
            self._commit_index_and_state(
                connection,
                current,
                name=current["name"],
                active_stage=current["active_stage"],
                status="deleted",
                now=now,
                state_changes={"deleted_job_ids": job_ids},
            )
            # Keep the project tombstone, but delete associated data in the same
            # transaction. Artifacts precede jobs because of their job FK.
            for table in (
                "artifacts", "analysis_cache", "project_documents", "plan_approvals", "assets", "jobs",
            ):
                connection.execute(
                    f"DELETE FROM {table} WHERE project_id = ? AND owner_id = ?",
                    (project_id, owner_id),
                )
        self.cleanup_deleted_files()
        return 204, None

    def cleanup_deleted_files(self) -> None:
        """Best-effort, restartable reclamation rooted only at deleted tombstones."""
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT project_id, state_json FROM projects WHERE status = 'deleted'"
            ).fetchall()
        settings = self.database.settings
        for row in rows:
            project_id = row["project_id"]
            try:
                state = _json_loads(row["state_json"])
            except (ValueError, json.JSONDecodeError):
                state = {}
            for root in (settings.media_root, settings.artifact_root, settings.proxy_root):
                try:
                    target = (root / project_id).resolve()
                    comparison_path(target).relative_to(comparison_path(root.resolve()))
                    if comparison_path(target) != comparison_path(root.resolve()):
                        shutil.rmtree(io_path(target, force_extended=True))
                except FileNotFoundError:
                    pass
                except (OSError, ValueError):
                    # The deleted tombstone makes this idempotent; a later Worker
                    # recovery retries without exposing any media through the API.
                    pass
            # Project-scoped proxy generation staging/locks are disposable derived
            # work; never reclaim the shared work/proxies root or other projects.
            try:
                proxies_root = (settings.work_root / "proxies").resolve()
                staging_target = (proxies_root / project_id).resolve()
                comparison_path(staging_target).relative_to(comparison_path(proxies_root))
                if comparison_path(staging_target) != comparison_path(proxies_root):
                    shutil.rmtree(io_path(staging_target, force_extended=True))
            except FileNotFoundError:
                pass
            except (OSError, ValueError):
                pass
            job_ids = state.get("deleted_job_ids", []) if isinstance(state, dict) else []
            if not isinstance(job_ids, list):
                continue
            for job_id in dict.fromkeys(job_ids):
                if not isinstance(job_id, str) or len(job_id) != 32 or any(
                    character not in "0123456789abcdef" for character in job_id
                ):
                    continue
                for candidate in io_path(settings.work_root, force_extended=True).glob(f"{job_id}-*"):
                    try:
                        target = candidate.resolve()
                        comparison_path(target).relative_to(comparison_path(settings.work_root.resolve()))
                        if comparison_path(target.parent) == comparison_path(settings.work_root.resolve()):
                            shutil.rmtree(io_path(target, force_extended=True))
                    except FileNotFoundError:
                        pass
                    except (OSError, ValueError):
                        pass

    def reconcile_deleting(self) -> int:
        """Finalize deleting projects only after no producer remains active."""
        placeholders = ",".join("?" for _ in ACTIVE_JOB_STATUSES)
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT project_id, owner_id, project_revision FROM projects p "
                "WHERE status = 'deleting' AND NOT EXISTS ("
                "SELECT 1 FROM jobs j WHERE j.project_id = p.project_id "
                "AND j.owner_id = p.owner_id "
                f"AND j.status IN ({placeholders}))",
                ACTIVE_JOB_STATUSES,
            ).fetchall()
        finalized = 0
        for row in rows:
            try:
                status, _ = self.delete(
                    row["owner_id"], row["project_id"],
                    expected_revision=int(row["project_revision"]),
                )
            except ServiceError as exc:
                if exc.code not in {"revision_conflict", "project_not_found"}:
                    raise
                continue
            finalized += int(status == 204)
        self.cleanup_deleted_files()
        return finalized
