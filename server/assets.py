"""DU-03 streaming asset upload, probe, ownership and media storage services."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import time
import unicodedata
import uuid
from math import isfinite
from pathlib import Path
from typing import Any

from starlette.datastructures import UploadFile

from core.editor import _run
from core.pipeline import probe_source_metadata
from core.schemas import Upload
from server.config import Settings
from server.database import Database
from server.cache import hash_file
from server.models import AssetListResponse, AssetProbeResponse, AssetResponse
from server.services import (
    ProjectService,
    ResourceNotFound,
    ServiceError,
    _idempotency_key,
    _json_dumps,
    _json_loads,
    _now_text,
)
from server.storage import AtomicFileStore

_UPLOAD_CHUNK = 1024 * 1024


def _micros(value: float) -> int:
    if not isfinite(value):
        raise ValueError("non-finite media time")
    return int(round(value * 1_000_000))


def _optional_micros(value: Any) -> int | None:
    try:
        result = _micros(float(value))
    except (TypeError, ValueError, OverflowError):
        return None
    return result if result > 0 else None


def _optional_positive_int(value: Any) -> int | None:
    try:
        result = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if result > 0 else None


def _display_name(raw: str | None) -> str:
    value = unicodedata.normalize("NFKC", raw or "upload.mp4")
    value = value.replace("\\", "/").split("/")[-1].strip()
    if not value:
        value = "upload.mp4"
    if len(value) > 128 or any(
        unicodedata.category(character).startswith("C") for character in value
    ):
        raise ServiceError(422, "validation_failed", "文件名无效或超过128个字符")
    return value


class AssetService:
    def __init__(
        self, database: Database, settings: Settings, projects: ProjectService,
    ) -> None:
        self.database = database
        self.settings = settings
        self.projects = projects
        self.resources = projects.resources
        self.store = AtomicFileStore(settings.media_root)
        self.proxy_store = AtomicFileStore(settings.proxy_root)

    @staticmethod
    def _response(row: sqlite3.Row | dict[str, Any]) -> AssetResponse:
        try:
            probe = _json_loads(row["probe_json"])
            source_range = _json_loads(row["source_range_json"])
            probe_fields = {
                key: probe[key] for key in AssetProbeResponse.model_fields
            }
            size = int(row["size_bytes"])
            mime_type = str(row["mime_type"])
        except (KeyError, TypeError, ValueError, sqlite3.Error) as exc:
            raise ServiceError(
                409, "asset_metadata_incomplete", "素材元数据不完整，不能读取或分析",
            ) from exc
        return AssetResponse(
            asset_id=row["asset_id"],
            project_id=row["project_id"],
            media_type=row["media_type"],
            origin=row["origin"],
            display_name=row["display_name"],
            content_hash=row["content_hash"],
            size_bytes=size,
            mime_type=mime_type,
            probe=AssetProbeResponse(**probe_fields),
            source_range=source_range,
            media_url=(
                f"/api/projects/{row['project_id']}/assets/{row['asset_id']}/media"
            ),
            created_at=row["created_at"],
        )

    def list(self, owner_id: str, project_id: str) -> AssetListResponse:
        self.resources.get_project(owner_id, project_id)
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT * FROM assets WHERE project_id = ? AND owner_id = ? "
                "ORDER BY created_at ASC, asset_id ASC",
                (project_id, owner_id),
            ).fetchall()
        return AssetListResponse(assets=[self._response(row) for row in rows])

    @staticmethod
    def _idempotent_replay(
        connection: sqlite3.Connection,
        *,
        owner_id: str,
        project_id: str,
        key: str | None,
        request_hash: str,
    ) -> sqlite3.Row | None:
        if key is None:
            return None
        existing = connection.execute(
            "SELECT * FROM assets WHERE project_id = ? AND owner_id = ? "
            "AND idempotency_key = ?",
            (project_id, owner_id, key),
        ).fetchone()
        if existing is not None and existing["request_hash"] != request_hash:
            raise ServiceError(
                409, "idempotency_conflict", "同一幂等键不能用于不同的上传内容",
            )
        return existing

    @staticmethod
    def _probe(path: Path, asset_id: str) -> tuple[dict[str, Any], dict[str, int]]:
        try:
            source, raw = probe_source_metadata(Upload(asset_id, path))
            video = next(
                stream for stream in raw["streams"]
                if int(stream["index"]) == source.video_stream_index
            )
            audio = next(
                (
                    stream for stream in raw["streams"]
                    if int(stream["index"]) == source.audio_stream_index
                ),
                None,
            )
            width = int(video["width"])
            height = int(video["height"])
            video_codec = str(video["codec_name"])
            if width <= 0 or height <= 0 or not video_codec:
                raise ValueError("invalid video dimensions/codec")
            start_us = _micros(source.video_start_s)
            end_us = _micros(source.duration_s)
            if not 0 <= start_us < end_us:
                raise ValueError("invalid trimmable range")
            probe = {
                "video_start_us": start_us,
                "video_end_us": end_us,
                "container_duration_us": _optional_micros(
                    raw.get("format", {}).get("duration")
                ),
                "has_audio": bool(source.has_audio),
                "video_stream_index": int(source.video_stream_index),
                "audio_stream_index": (
                    int(source.audio_stream_index)
                    if source.audio_stream_index is not None else None
                ),
                "video_codec": video_codec,
                "audio_codec": (
                    str(audio["codec_name"]) if audio is not None else None
                ),
                "width": width,
                "height": height,
                "pix_fmt": video.get("pix_fmt"),
                "frame_rate": video.get("r_frame_rate"),
                "audio_sample_rate": (
                    _optional_positive_int(audio.get("sample_rate"))
                    if audio is not None else None
                ),
                "audio_channels": (
                    _optional_positive_int(audio.get("channels"))
                    if audio is not None else None
                ),
            }
            # Validate the public shape before any file is published.
            AssetProbeResponse(**probe)
            return {"schema_version": 1, **probe, "raw": raw}, {
                "start_us": start_us, "end_us": end_us,
            }
        except RuntimeError as exc:
            raise ServiceError(
                503, "media_probe_unavailable", "媒体探测工具暂时不可用，请稍后重试",
                retryable=True,
            ) from exc
        except (KeyError, TypeError, ValueError, StopIteration, AttributeError) as exc:
            raise ServiceError(
                422, "invalid_media", "文件不是可剪辑的有效MP4，或缺少可剪视频轨",
            ) from exc

    @staticmethod
    def _probe_audio(path: Path, asset_id: str) -> tuple[dict[str, Any], dict[str, int], str]:
        try:
            result = subprocess.run(
                [
                    "ffprobe", "-v", "error", "-protocol_whitelist", "file",
                    "-show_entries",
                    "stream=index,codec_type,codec_name,start_time,duration,sample_rate,channels:"
                    "format=start_time,duration,format_name",
                    "-of", "json", str(path),
                ],
                check=True,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                encoding="utf-8",
                timeout=15,
            )
            raw = json.loads(result.stdout)
            audio = next(
                stream for stream in raw["streams"] if stream["codec_type"] == "audio"
            )
            format_name = str(raw.get("format", {}).get("format_name", ""))
            if not any(name in format_name for name in ("mp3", "wav", "mov")):
                raise ValueError("unsupported audio container")
            origin = float(raw.get("format", {}).get("start_time", 0))
            offset = float(audio.get("start_time", origin)) - origin
            duration = float(audio["duration"])
            start = max(0, offset)
            end = offset + duration
            if not isfinite(start) or not isfinite(end) or duration <= 0 or end <= start:
                raise ValueError("invalid audio duration")
            start_us = _micros(start)
            end_us = _micros(end)
            codec = str(audio["codec_name"])
            sample_rate = _optional_positive_int(audio.get("sample_rate"))
            channels = _optional_positive_int(audio.get("channels"))
            if not codec or sample_rate is None or channels is None:
                raise ValueError("incomplete audio metadata")
            probe = {
                "video_start_us": None,
                "video_end_us": None,
                "container_duration_us": _optional_micros(
                    raw.get("format", {}).get("duration")
                ),
                "has_audio": True,
                "video_stream_index": None,
                "audio_stream_index": int(audio["index"]),
                "video_codec": None,
                "audio_codec": codec,
                "width": None,
                "height": None,
                "pix_fmt": None,
                "frame_rate": None,
                "audio_sample_rate": sample_rate,
                "audio_channels": channels,
            }
            AssetProbeResponse(**probe)
            mime_type = (
                "audio/wav" if codec.startswith("pcm") else
                "audio/mpeg" if codec == "mp3" else "audio/mp4"
            )
            return {"schema_version": 1, **probe, "raw": raw}, {
                "start_us": start_us, "end_us": end_us,
            }, mime_type
        except RuntimeError as exc:
            raise ServiceError(
                503, "media_probe_unavailable", "音频探测工具暂时不可用，请稍后重试",
                retryable=True,
            ) from exc
        except (OSError, KeyError, TypeError, ValueError, StopIteration, subprocess.SubprocessError) as exc:
            raise ServiceError(
                422, "invalid_media", "配乐必须是可读取的WAV、MP3或MOV音频",
            ) from exc

    async def upload(
        self,
        *,
        owner_id: str,
        project_id: str,
        upload: UploadFile,
        expected_revision: int,
        idempotency_key: str | None,
        media_type: str = "video",
    ) -> tuple[AssetResponse, bool]:
        """Upload one file with early/final CAS and immutable content storage."""
        if type(expected_revision) is not int or expected_revision < 1:
            raise ServiceError(422, "validation_failed", "expected_revision必须为正整数")
        key = _idempotency_key(idempotency_key)
        if media_type not in {"video", "audio"}:
            raise ServiceError(422, "validation_failed", "素材类型只能是video或audio")
        current = self.projects.get(owner_id, project_id)
        if current.status != "active":
            raise ServiceError(409, "project_deleting", "项目正在删除，不能上传素材")
        if current.project_revision != expected_revision and key is None:
            raise ServiceError(
                409, "revision_conflict", "项目版本已变化，请重新加载后上传",
                current_revision=current.project_revision,
            )
        display_name = _display_name(upload.filename)
        staging_dir = self.settings.work_root / "uploads"
        staging_dir.mkdir(parents=True, exist_ok=True)
        staging = staging_dir / f"{uuid.uuid4().hex}.upload"
        digest = hashlib.sha256()
        size = 0
        published: Path | None = None
        published_created = False
        keep_published = False
        try:
            try:
                with staging.open("xb") as output:
                    while True:
                        chunk = await upload.read(_UPLOAD_CHUNK)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > self.settings.max_upload_bytes:
                            raise ServiceError(
                                413, "upload_too_large", "素材超过单文件大小限制",
                            )
                        digest.update(chunk)
                        output.write(chunk)
                    output.flush()
                    os.fsync(output.fileno())
            except ServiceError:
                raise
            except OSError as exc:
                raise ServiceError(
                    422, "upload_interrupted", "上传没有完整保存，请重新上传",
                ) from exc
            if size == 0:
                raise ServiceError(422, "invalid_media", "不能上传空文件")
            content_hash = digest.hexdigest()
            request_hash = hashlib.sha256(
                _json_dumps({
                    "display_name": display_name,
                    "content_hash": content_hash,
                    "size_bytes": size,
                    "media_type": media_type,
                }).encode("utf-8")
            ).hexdigest()

            # A replay can return after the bytes prove identity, without probing
            # or advancing project revision again.  The final transaction rechecks.
            with self.database.read() as connection:
                replay = self._idempotent_replay(
                    connection,
                    owner_id=owner_id,
                    project_id=project_id,
                    key=key,
                    request_hash=request_hash,
                )
            if replay is not None:
                return self._response(replay), False

            asset_id = uuid.uuid4().hex
            if media_type == "audio":
                probe, source_range, mime_type = self._probe_audio(staging, asset_id)
            else:
                probe, source_range = self._probe(staging, asset_id)
                mime_type = "video/mp4"
            storage_key = (
                f"{project_id}/{asset_id}.mp4" if media_type == "video"
                else f"{project_id}/{asset_id}.audio"
            )
            with staging.open("rb") as source:
                published, published_created = self.store.publish(
                    storage_key,
                    source,
                    expected_sha256=content_hash,
                    expected_size=size,
                )

            now = _now_text()
            with self.database.write(immediate=True) as connection:
                current_row = connection.execute(
                    "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? "
                    "AND status <> 'deleted'",
                    (project_id, owner_id),
                ).fetchone()
                if current_row is None:
                    raise ResourceNotFound("project")
                replay = self._idempotent_replay(
                    connection,
                    owner_id=owner_id,
                    project_id=project_id,
                    key=key,
                    request_hash=request_hash,
                )
                if replay is not None:
                    return self._response(replay), False
                if current_row["status"] != "active":
                    raise ServiceError(
                        409, "project_deleting", "项目正在删除，不能上传素材",
                    )
                if int(current_row["project_revision"]) != expected_revision:
                    raise ServiceError(
                        409, "revision_conflict", "项目版本已变化，请重新加载后上传",
                        current_revision=int(current_row["project_revision"]),
                    )
                connection.execute(
                    "INSERT INTO assets(asset_id, project_id, owner_id, media_type, origin, "
                    "display_name, storage_key, content_hash, probe_json, source_range_json, "
                    "provenance_json, created_at, updated_at, size_bytes, mime_type, "
                    "idempotency_key, request_hash) "
                    "VALUES (?, ?, ?, ?, 'upload', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        asset_id, project_id, owner_id, media_type, display_name, storage_key,
                        content_hash, _json_dumps(probe), _json_dumps(source_range),
                        _json_dumps({"source": "user_upload"}), now, now, size,
                        mime_type, key, request_hash,
                    ),
                )
                try:
                    state = _json_loads(current_row["state_json"])
                    refs = state.get("asset_refs", [])
                    if not isinstance(state, dict) or not isinstance(refs, list):
                        raise ValueError("invalid asset_refs")
                except (ValueError, AttributeError) as exc:
                    raise ServiceError(
                        500, "state_invalid", "项目状态损坏，未上传素材",
                    ) from exc
                self.projects._commit_index_and_state(
                    connection,
                    current_row,
                    name=current_row["name"],
                    active_stage=current_row["active_stage"],
                    status=current_row["status"],
                    now=now,
                    state_changes={"asset_refs": [*refs, asset_id]},
                )
                row = connection.execute(
                    "SELECT * FROM assets WHERE asset_id = ?", (asset_id,),
                ).fetchone()
                response = self._response(row)
            # Only a successfully committed DB row keeps the newly published file.
            keep_published = True
            return response, True
        finally:
            staging.unlink(missing_ok=True)
            if published is not None and published_created and not keep_published:
                published.unlink(missing_ok=True)

    def proxy_path(
        self, owner_id: str, project_id: str, asset_id: str,
    ) -> tuple[Path, sqlite3.Row]:
        """Return a real, immutable H.264/AAC browser fallback for one owned video.

        Generation is explicit via ``?proxy=1`` and cached by Asset ID + content hash.
        The source is hash-checked before use and never overwritten. Concurrent
        callers may do duplicate CPU work, but AtomicFileStore prevents different
        content from replacing the immutable target.
        """
        source, asset = self.media_path(owner_id, project_id, asset_id)
        if asset["media_type"] != "video":
            raise ServiceError(422, "proxy_not_applicable", "只有视频素材需要浏览器代理")
        cache_id = hashlib.sha256(
            f"{asset_id}:{asset['content_hash']}".encode("ascii")
        ).hexdigest()[:32]
        # Keep Windows paths comfortably below MAX_PATH even with AtomicFileStore's
        # unique pending suffix. The full content hash is still verified on publish.
        key = f"{project_id}/{cache_id}.mp4"
        target = self.proxy_store.resolve(key)
        if target.is_file() and target.stat().st_size > 0:
            return target, asset
        probe = _json_loads(asset["probe_json"])
        video_stream = probe.get("video_stream_index")
        if video_stream is None:
            raise ServiceError(422, "asset_not_usable", "素材没有可代理的视频流")
        audio_stream = probe.get("audio_stream_index")
        staging_dir = self.settings.work_root / "proxies"
        staging_dir.mkdir(parents=True, exist_ok=True)
        staging = staging_dir / f"{uuid.uuid4().hex}.mp4"
        try:
            args = [
                "-hide_banner", "-loglevel", "error", "-xerror", "-y",
                "-i", str(source.resolve()), "-map", f"0:{video_stream}",
            ]
            if audio_stream is not None:
                args.extend(["-map", f"0:{audio_stream}"])
            args.extend([
                "-vf", "scale=w=640:h=360:force_original_aspect_ratio=decrease,"
                "pad=640:360:(ow-iw)/2:(oh-ih)/2,fps=30,setsar=1",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            ])
            if audio_stream is not None:
                args.extend(["-c:a", "aac", "-ar", "48000", "-ac", "2"])
            else:
                args.append("-an")
            args.append(str(staging))
            _run("ffmpeg", "生成浏览器代理", args)
            _run("ffmpeg", "完整解码浏览器代理", [
                "-v", "error", "-xerror", "-i", str(staging), "-f", "null", "-",
            ])
            with staging.open("rb") as stream:
                published, _ = self.proxy_store.publish(
                    key, stream, expected_sha256=hash_file(staging),
                    expected_size=staging.stat().st_size,
                )
            return published, asset
        except RuntimeError as exc:
            raise ServiceError(503, "proxy_failed", "浏览器代理暂时生成失败，请重试", retryable=True) from exc
        finally:
            staging.unlink(missing_ok=True)

    def reconcile_files(self, *, now: float | None = None) -> dict[str, int]:
        """Reclaim only stale crash leftovers, never a just-published live upload."""
        current_time = time.time() if now is None else now
        stale_after = max(300.0, float(self.settings.job_lease_seconds) * 2)
        with self.database.read() as connection:
            keep = {
                row["storage_key"] for row in connection.execute(
                    "SELECT storage_key FROM assets"
                ).fetchall()
            }
        removed = {"media_orphans_removed": 0, "upload_staging_removed": 0}

        def is_stale(path: Path) -> bool:
            try:
                return current_time - path.stat().st_mtime >= stale_after
            except OSError:
                return False

        root = self.store.root
        if root.exists():
            for path in root.rglob("*"):
                if not path.is_file():
                    continue
                key = path.relative_to(root).as_posix()
                if key not in keep and is_stale(path):
                    try:
                        path.unlink()
                        removed["media_orphans_removed"] += 1
                    except OSError:
                        pass
        uploads = self.settings.work_root / "uploads"
        if uploads.exists():
            for path in uploads.glob("*.upload"):
                if path.is_file() and is_stale(path):
                    try:
                        path.unlink()
                        removed["upload_staging_removed"] += 1
                    except OSError:
                        pass
        return removed

    def media_path(self, owner_id: str, project_id: str, asset_id: str) -> tuple[Path, sqlite3.Row]:
        row = self.resources.get_asset(owner_id, project_id, asset_id)
        if row["size_bytes"] is None or row["mime_type"] is None:
            raise ServiceError(
                409, "asset_metadata_incomplete", "素材元数据不完整，不能读取",
            )
        path = self.store.resolve(row["storage_key"])
        if not path.is_file():
            raise ServiceError(410, "media_missing", "素材文件不可用，请重新上传")
        try:
            valid = (
                path.stat().st_size == int(row["size_bytes"])
                and hash_file(path) == row["content_hash"]
            )
        except OSError as exc:
            raise ServiceError(
                503, "media_read_failed", "素材暂时无法读取，请稍后重试", retryable=True,
            ) from exc
        if not valid:
            raise ServiceError(410, "media_corrupt", "素材文件校验失败，请重新上传")
        return path, row
