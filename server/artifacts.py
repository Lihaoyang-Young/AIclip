"""DU-03 verified, immutable render Artifact publication and download."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from pathlib import Path
from typing import Any

from core.editor import _run
from core.filesystem import comparison_path, io_path
from server.cache import hash_file
from server.config import Settings
from server.database import Database
from server.jobs import ClaimedJob, JobService
from server.models import ArtifactListResponse, ArtifactResponse
from server.services import ProjectService, ServiceError, _json_dumps, _json_loads, _now_text
from server.storage import AtomicFileStore


class ArtifactService:
    def __init__(
        self, database: Database, settings: Settings, projects: ProjectService, jobs: JobService,
    ) -> None:
        self.database = database
        self.settings = settings
        self.projects = projects
        self.jobs = jobs
        self.store = AtomicFileStore(settings.artifact_root)

    def _response(self, row: sqlite3.Row | dict[str, Any], current_id: str | None) -> ArtifactResponse:
        return ArtifactResponse(
            artifact_id=row["artifact_id"],
            project_id=row["project_id"],
            job_id=row["job_id"],
            kind=row["kind"],
            revision=int(row["revision"]),
            content_hash=row["content_hash"],
            size_bytes=int(row["size_bytes"]),
            mime_type=row["mime_type"] or "video/mp4",
            status=row["status"],
            current=row["artifact_id"] == current_id,
            download_url=(
                f"/api/projects/{row['project_id']}/artifacts/{row['artifact_id']}/download"
            ),
            created_at=row["created_at"],
        )

    def list(self, owner_id: str, project_id: str) -> ArtifactListResponse:
        self.projects.resources.get_project(owner_id, project_id)
        with self.database.read() as connection:
            project = connection.execute(
                "SELECT state_json FROM projects WHERE project_id = ? AND owner_id = ?",
                (project_id, owner_id),
            ).fetchone()
            state = _json_loads(project["state_json"])
            rows = connection.execute(
                "SELECT * FROM artifacts WHERE project_id = ? AND owner_id = ? "
                "AND status = 'ready' AND kind = 'render' ORDER BY created_at DESC, artifact_id DESC",
                (project_id, owner_id),
            ).fetchall()
            current_id = state.get("last_success_artifact_id")
            if current_id:
                current_job = connection.execute(
                    "SELECT j.input_hash FROM jobs j JOIN artifacts a ON a.job_id = j.job_id "
                    "WHERE a.artifact_id = ? AND a.project_id = ? AND a.owner_id = ? "
                    "AND j.status = 'succeeded'", (current_id, project_id, owner_id),
                ).fetchone()
                if current_job is None or current_job["input_hash"] != state.get("render_input_hash"):
                    current_id = None
        return ArtifactListResponse(artifacts=[
            self._response(row, current_id) for row in rows
        ])

    @staticmethod
    def _verify_output(
        path: Path, expected_duration_us: int, cancel_event: threading.Event | None,
        dimensions: tuple[int, int] = (1280, 720),
    ) -> dict[str, Any]:
        metadata = json.loads(_run("ffprobe", "核验成片规格", [
            "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path),
        ], cancel_event=cancel_event))
        streams = metadata.get("streams", [])
        video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
        audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
        if video is None or audio is None:
            raise ServiceError(422, "invalid_artifact", "成片缺少视频或音频轨")
        actual_us = int(round(float(metadata["format"]["duration"]) * 1_000_000))
        if abs(actual_us - expected_duration_us) > 2 * 1_000_000 // 30:
            raise ServiceError(422, "artifact_duration_mismatch", "成片时长与获准计划不符")
        if not (
            video.get("codec_name") == "h264"
            and video.get("pix_fmt") == "yuv420p"
            and int(video.get("width", 0)) == dimensions[0]
            and int(video.get("height", 0)) == dimensions[1]
            and video.get("r_frame_rate") == "30/1"
            and audio.get("codec_name") == "aac"
            and int(audio.get("sample_rate", 0)) == 48_000
            and int(audio.get("channels", 0)) == 2
        ):
            raise ServiceError(422, "invalid_artifact",
                               f"媒体规格不符合H.264/AAC {dimensions[0]}×{dimensions[1]} 30fps基线")
        _run("ffmpeg", "完整解码成片", [
            "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-",
        ], cancel_event=cancel_event)
        return metadata

    def publish(
        self,
        claimed: ClaimedJob,
        *,
        output: Path,
        revision: int,
        expected_duration_us: int,
        result_details: dict[str, Any] | None = None,
        cancel_event: threading.Event | None = None,
        kind: str = "render",
        publish_fence: dict[str, Any] | None = None,
    ) -> ArtifactResponse:
        """Verify and publish one attempt, then atomically commit Job+Artifact+state."""
        try:
            comparison_path(output.resolve()).relative_to(comparison_path(self.settings.work_root.resolve()))
        except ValueError as exc:
            raise ServiceError(500, "artifact_source_forbidden", "只能发布当前Worker工作目录产物") from exc
        if not io_path(output).is_file() or io_path(output).stat().st_size == 0:
            raise ServiceError(422, "invalid_artifact", "没有生成可发布的成片")
        if kind not in {"render", "preview"}:
            raise ValueError("unsupported artifact kind")
        metadata = self._verify_output(output, expected_duration_us, cancel_event,
                                       (640, 360) if kind == "preview" else (1280, 720))
        size = io_path(output).stat().st_size
        content_hash = hash_file(output)
        artifact_id = uuid.uuid4().hex
        storage_key = f"{claimed.project_id}/{artifact_id}.mp4"
        now = _now_text()
        published: Path | None = None
        published_created = False
        committed = False
        keep_published = False
        try:
            # A pending row is never downloadable and lets startup recovery mark
            # a crash as failed without exposing a partial file.
            with self.database.write(immediate=True) as connection:
                self.jobs._owned_running(connection, claimed)
                connection.execute(
                    "INSERT INTO artifacts(artifact_id, project_id, owner_id, job_id, kind, "
                    "revision, storage_key, content_hash, size_bytes, status, created_at, "
                    "updated_at, mime_type, metadata_json) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, 'video/mp4', ?)",
                    (
                        artifact_id, claimed.project_id, claimed.owner_id, claimed.job_id, kind,
                        revision, storage_key, content_hash, size, now, now,
                        _json_dumps({"ffprobe": metadata}),
                    ),
                )
            with io_path(output).open("rb") as source:
                published, published_created = self.store.publish(
                    storage_key,
                    source,
                    expected_sha256=content_hash,
                    expected_size=size,
                )

            with self.database.write(immediate=True) as connection:
                job = self.jobs._owned_running(connection, claimed)
                project = connection.execute(
                    "SELECT * FROM projects WHERE project_id = ? AND owner_id = ?",
                    (claimed.project_id, claimed.owner_id),
                ).fetchone()
                cancelled = (
                    bool(job["cancel_requested"]) or project is None
                    or project["status"] != "active"
                )
                if not cancelled and 'shot_matches' in claimed.input:
                    from server.matching import MatchingService
                    snapshot = claimed.input['shot_matches']
                    *_, fingerprint = MatchingService.inputs(connection, claimed.owner_id,
                        claimed.project_id, snapshot['skill_id'], self.settings)
                    latest = connection.execute("SELECT revision FROM project_documents WHERE project_id=? AND kind='shot_matches' ORDER BY revision DESC LIMIT 1", (claimed.project_id,)).fetchone()
                    if fingerprint != snapshot['input_hash'] or not latest or latest[0] != snapshot['version']:
                        raise ServiceError(409, 'matching_stale', '匹配输入已更新，旧成片不发布')
                now = _now_text()
                fenced = bool(publish_fence and publish_fence.get("required"))
                consumption = None
                if fenced and not cancelled:
                    # Normalized preview/export has an explicit single-use
                    # permission scope. Re-check the active timeline ref,
                    # lease/cancel state, permission consumption and output
                    # hash inside the very transaction that makes it ready.
                    state = _json_loads(project["state_json"])
                    if project is None or project["status"] != "active":
                        raise ServiceError(409, "stale_job", "项目状态已变化，未采用旧归一化产物")
                    if state.get("active_timeline_ref") != publish_fence.get("timeline_ref"):
                        raise ServiceError(
                            409, "stale_job", "归一化渲染期间Timeline已变化，旧产物未采用",
                            current_revision=(state.get("active_timeline_ref") or {}).get("revision"),
                        )
                    if publish_fence.get("final_artifact_sha256") != content_hash:
                        raise ServiceError(422, "invalid_artifact", "归一化输出hash与发布内容不一致")
                    if publish_fence.get("authorization_required"):
                        from server.timeline import TimelineService
                        consumption = TimelineService.normalization_consumption_for_job(
                            connection, claimed.owner_id, claimed.project_id, claimed.job_id,
                        )
                        if (
                            consumption is None
                            or consumption.get("candidate_fingerprint") != publish_fence.get("candidate_fingerprint")
                            or consumption.get("purpose") != publish_fence.get("purpose")
                        ):
                            raise ServiceError(
                                409, "normalization_authorization_invalid",
                                "归一化单次授权未消费或与本次发布candidate不一致",
                            )
                    from server.timeline import TimelineService
                    receipt = {
                        "schema_version": 1,
                        "kind": "normalization_render_receipt",
                        "owner_id": claimed.owner_id,
                        "project_id": claimed.project_id,
                        "timeline_id": publish_fence.get("timeline_id"),
                        "timeline_ref": publish_fence.get("timeline_ref"),
                        "base_revision": publish_fence.get("base_revision"),
                        "job_id": claimed.job_id,
                        "job_type": claimed.type,
                        "purpose": publish_fence.get("purpose"),
                        "artifact_id": artifact_id,
                        "artifact_kind": kind,
                        "artifact_content_hash": content_hash,
                        "final_artifact_sha256": content_hash,
                        "authorization_id": (consumption or {}).get("authorization_id"),
                        "authorization_required": bool(publish_fence.get("authorization_required")),
                        "allow_dynamic": bool(publish_fence.get("allow_dynamic")),
                        "overrides_protected_audio": bool(publish_fence.get("overrides_protected_audio")),
                        "scope_digest": publish_fence.get("scope_digest"),
                        "candidate_fingerprint": publish_fence.get("candidate_fingerprint"),
                        "registry_version": publish_fence.get("registry_version"),
                        "preset_id": publish_fence.get("preset_id"),
                        "algorithm_version": publish_fence.get("algorithm_version"),
                        "audio_mix_sha256": publish_fence.get("audio_mix_sha256"),
                        "output_pcm_sha256": publish_fence.get("output_pcm_sha256"),
                        "output_aac_sha256": publish_fence.get("output_aac_sha256"),
                        "normalization": publish_fence.get("normalization"),
                        "created_at": now,
                    }
                    TimelineService.record_normalization_receipt(
                        connection, claimed.owner_id, claimed.project_id, receipt, now,
                    )
                if cancelled:
                    connection.execute(
                        "UPDATE artifacts SET status = 'deleted', updated_at = ? "
                        "WHERE artifact_id = ?",
                        (now, artifact_id),
                    )
                else:
                    connection.execute(
                        "UPDATE artifacts SET status = 'ready', updated_at = ? "
                        "WHERE artifact_id = ? AND status = 'pending'",
                        (now, artifact_id),
                    )
                result = None if cancelled else {
                    **(result_details or {}),
                    "artifact_id": artifact_id,
                }
                if result is not None and consumption is not None:
                    result["normalization_authorization_id"] = consumption.get("authorization_id")
                connection.execute(
                    "UPDATE jobs SET status = ?, progress = ?, result_json = ?, "
                    "error_code = ?, error_message = ?, finished_at = ?, lease_owner = NULL, "
                    "lease_expires_at = NULL, heartbeat_at = NULL, updated_at = ? "
                    "WHERE job_id = ?",
                    (
                        "cancelled" if cancelled else "succeeded",
                        0 if cancelled else 1,
                        _json_dumps(result) if result is not None else None,
                        "cancelled" if cancelled else None,
                        "任务已取消" if cancelled else None,
                        now, now, claimed.job_id,
                    ),
                )
                updated_job = connection.execute(
                    "SELECT * FROM jobs WHERE job_id = ?", (claimed.job_id,),
                ).fetchone()
                self.jobs._event(
                    connection, updated_job, stage=claimed.type,
                    action="cancelled" if cancelled else "published",
                    status="cancelled" if cancelled else "succeeded",
                    payload={} if cancelled else {"artifact_id": artifact_id},
                )
                current = False
                if not cancelled:
                    state = _json_loads(project["state_json"])
                    current = kind == "render" and state.get("render_input_hash") == claimed.input_hash
                    if current:
                        self.projects._commit_index_and_state(
                            connection,
                            project,
                            name=project["name"],
                            active_stage=project["active_stage"],
                            status=project["status"],
                            now=now,
                            state_changes={
                                "last_success_artifact_id": artifact_id,
                                "workflow_stage": "complete",
                            },
                        )
                committed = True
                keep_published = not cancelled
                row = connection.execute(
                    "SELECT * FROM artifacts WHERE artifact_id = ?", (artifact_id,),
                ).fetchone()
                return self._response(row, artifact_id if current else None)
        finally:
            if published is not None and published_created and not keep_published:
                io_path(published).unlink(missing_ok=True)
            if not committed:
                with self.database.write(immediate=True) as connection:
                    connection.execute(
                        "UPDATE artifacts SET status = 'failed', updated_at = ? "
                        "WHERE artifact_id = ? AND status = 'pending'",
                        (_now_text(), artifact_id),
                    )

    def reconcile_files(self) -> int:
        """Remove orphan/stale files without touching ready or live pending artifacts."""
        root = io_path(self.store.root, force_extended=True)
        if not root.exists():
            return 0
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT storage_key FROM artifacts WHERE status IN ('ready', 'pending')"
            ).fetchall()
        keep = {row["storage_key"] for row in rows}
        removed = 0
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            key = path.relative_to(root).as_posix()
            if key not in keep:
                path.unlink()
                removed += 1
        for directory in sorted(
            (path for path in root.rglob("*") if path.is_dir()),
            key=lambda path: len(path.parts),
            reverse=True,
        ):
            try:
                directory.rmdir()
            except OSError:
                pass
        return removed

    def download_path(
        self, owner_id: str, project_id: str, artifact_id: str,
    ) -> tuple[Path, sqlite3.Row]:
        artifact = self.projects.resources.get_artifact(owner_id, project_id, artifact_id)
        if artifact["status"] != "ready":
            raise ServiceError(409, "artifact_not_ready", "成片尚未完成或已不可用")
        with self.database.read() as connection:
            job = connection.execute(
                "SELECT status FROM jobs WHERE job_id = ? AND project_id = ? AND owner_id = ?",
                (artifact["job_id"], project_id, owner_id),
            ).fetchone()
        if job is None or job["status"] != "succeeded":
            raise ServiceError(409, "artifact_not_ready", "成片任务未成功完成")
        path = self.store.resolve(artifact["storage_key"])
        if not io_path(path).is_file():
            raise ServiceError(410, "artifact_missing", "成片文件不可用，请重试渲染")
        if (
            io_path(path).stat().st_size != int(artifact["size_bytes"])
            or hash_file(path) != artifact["content_hash"]
        ):
            raise ServiceError(410, "artifact_corrupt", "成片文件校验失败，请重试渲染")
        return path, artifact
