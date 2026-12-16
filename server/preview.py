"""Low-resolution persistent preview jobs; never publish a formal deliverable."""
from __future__ import annotations

import sqlite3
import uuid
from typing import Any

from server.audio_dsp import ALGORITHM_VERSION, PRESET_ID
from server.effects import REGISTRY_VERSION
from server.services import ServiceError, _json_loads
from server.timeline_models import Canvas, Timeline, quantized_duration_us
from server.worker import JobOutcome

CONFIG = {
    "width": 640, "height": 360, "fps": 30, "audio_sample_rate": 48000,
    "codec": "h264", "compiler": "du07.1",
    "normalization": {
        "scope": "full_final_mix", "preset_id": PRESET_ID,
        "algorithm_version": ALGORITHM_VERSION,
    },
}


class PreviewService:
    def __init__(self, timelines: Any) -> None:
        self.timelines = timelines
        self.database = timelines.database
        self.jobs = timelines.jobs

    @staticmethod
    def _frozen_matches(existing: Any, *, timeline: Timeline, ref: dict[str, Any],
                        hashes: dict[str, str]) -> bool:
        frozen = _json_loads(existing["input_json"]) if existing["input_json"] else None
        if not isinstance(frozen, dict):
            return False
        frozen_timeline = frozen.get("timeline") if isinstance(frozen.get("timeline"), dict) else {}
        return (
            frozen.get("timeline_ref") == ref
            and frozen.get("registry_version") == REGISTRY_VERSION
            and frozen.get("config") == CONFIG
            and frozen.get("asset_hashes") == hashes
            and frozen_timeline.get("id") == timeline.id
            and frozen_timeline.get("revision") == timeline.revision
        )

    def create(self, owner_id: str, project_id: str, payload: Any) -> tuple[Any, Any, bool]:
        current = self.timelines.current(owner_id, project_id)
        if current is None:
            raise ServiceError(409, "timeline_not_initialized", "请先打开Timeline")
        timeline, ref, project_revision = current
        if timeline.id != payload.timeline_id or timeline.revision != payload.expected_revision:
            raise ServiceError(409, "revision_conflict", "请渲染当前revision预览",
                               current_revision=timeline.revision)
        if not any(t.kind == "video" and t.clips for t in timeline.tracks):
            raise ServiceError(422, "empty_timeline", "请先加入视频")
        # media_path verifies size/hash even on cache hits; no filename-only cache.
        hashes = {}
        for track in timeline.tracks:
            for clip in track.clips:
                if clip.asset_id:
                    _, row = self.timelines.assets.media_path(owner_id, project_id, clip.asset_id)
                    if clip.source and clip.source.content_hash != row["content_hash"]:
                        raise ServiceError(409, "asset_changed", "预览素材引用已变化")
                    hashes[clip.asset_id] = row["content_hash"]

        # Idempotent replay of the same key must return the original job even if
        # its single-use normalization grant was already consumed by that job.
        with self.database.read() as connection:
            existing = connection.execute(
                "SELECT * FROM jobs WHERE project_id=? AND owner_id=? AND type='timeline_preview' AND idempotency_key=?",
                (project_id, owner_id, payload.idempotency_key),
            ).fetchone()
            if existing is not None:
                if not self._frozen_matches(existing, timeline=timeline, ref=ref, hashes=hashes):
                    raise ServiceError(409, "idempotency_conflict", "同一幂等键不能用于不同预览输入")
                frozen = _json_loads(existing["input_json"])
                permission = frozen.get("normalization_permission")
                requested_auth = getattr(payload, "normalization_authorization_id", None)
                if isinstance(permission, dict):
                    if permission.get("authorization_required"):
                        if requested_auth is None:
                            raise ServiceError(409, "idempotency_conflict", "同一幂等键不能省略原有归一化授权")
                        consumed = connection.execute(
                            "SELECT 1 FROM project_documents WHERE project_id = ? AND owner_id = ? "
                            "AND kind = 'normalization_authorization_consumption' "
                            "AND json_extract(payload_json, '$.job_id') = ? "
                            "AND json_extract(payload_json, '$.authorization_id') = ? LIMIT 1",
                            (project_id, owner_id, existing["job_id"], requested_auth),
                        ).fetchone()
                        if consumed is None:
                            raise ServiceError(409, "idempotency_conflict", "同一幂等键的归一化授权不一致")
                    elif requested_auth is not None:
                        raise ServiceError(409, "idempotency_conflict", "同一幂等键不能附加未使用的归一化授权")
                elif requested_auth is not None:
                    raise ServiceError(409, "idempotency_conflict", "同一幂等键不能附加归一化授权")
                if existing["status"] == "succeeded":
                    result = _json_loads(existing["result_json"])
                    try:
                        self.timelines.renderer().artifacts.download_path(owner_id, project_id, result["artifact_id"])
                    except (ServiceError, KeyError, TypeError) as exc:
                        raise ServiceError(410, "preview_cache_invalid", "旧预览文件已失效，请使用新请求重新渲染") from exc
                return self.jobs._response(existing), self.timelines.projects.get(owner_id, project_id), False

        permission, authorization = self.timelines.normalization_permission_for_request(
            owner_id, project_id, timeline, ref, purpose="preview",
            authorization_id=getattr(payload, "normalization_authorization_id", None),
        )
        input_data = {
            "timeline": self.timelines._timeline_payload(timeline), "timeline_ref": ref,
            "asset_hashes": hashes, "registry_version": REGISTRY_VERSION, "config": CONFIG,
        }
        if permission is not None:
            input_data["normalization_permission"] = permission
            from server.timeline_render import normalization_job_quota_bytes
            input_data["normalization_quota_bytes"] = normalization_job_quota_bytes()
        digest = self.jobs.input_digest("timeline_preview", input_data)
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT * FROM jobs WHERE project_id = ? AND owner_id = ? AND type = 'timeline_preview' "
                "AND input_hash = ? AND status = 'succeeded' ORDER BY created_at DESC",
                (project_id, owner_id, digest),
            ).fetchall()
        for row in rows:
            result = _json_loads(row["result_json"])
            try:
                self.timelines.renderer().artifacts.download_path(owner_id, project_id, result["artifact_id"])
            except (ServiceError, KeyError, TypeError):
                continue
            # A read-only cache hit never consumes a newly submitted grant.
            return self.jobs._response(row), self.timelines.projects.get(owner_id, project_id), False
        if (
            permission is not None and permission["overrides_protected_audio"]
            and authorization is None
        ):
            raise ServiceError(
                409, "normalization_override_authorization_required",
                "本次归一化会改变受保护音频片段；请先查看并确认当前revision的归一化授权范围",
                details={"affected_protected_clips": self.timelines._audio_master_scope(timeline)["affected_protected_clips"]},
            )
        # Failed/corrupt cached results are not reusable. A new key/explicit retry
        # creates a new attempt while preserving the first failure.
        job_id = uuid.uuid4().hex
        before_create = None
        if authorization is not None:
            auth_id = authorization["authorization_id"]

            def before_create(connection: sqlite3.Connection, current_row: sqlite3.Row) -> int:
                state = self.timelines._state(current_row)
                if state.get("active_timeline_ref") != ref:
                    raise ServiceError(
                        409, "revision_conflict", "Timeline已变化，旧归一化预览授权不能用于新状态",
                        current_revision=(state.get("active_timeline_ref") or {}).get("revision"),
                    )
                self.timelines.consume_normalization_authorization_tx(
                    connection, owner_id, project_id,
                    authorization_id=auth_id, purpose="preview", job_id=job_id,
                    timeline=timeline, ref=ref,
                )
                return int(current_row["project_revision"])

        job, created = self.jobs.create(
            owner_id=owner_id, project_id=project_id, job_type="timeline_preview",
            input_data=input_data, expected_revision=project_revision,
            idempotency_key=payload.idempotency_key,
            job_id=job_id, before_create=before_create,
        )
        return job, self.timelines.projects.get(owner_id, project_id), created

    def render(self, claimed: Any, context: Any) -> JobOutcome:
        renderer = self.timelines.renderer()
        timeline = renderer._frozen_timeline(claimed)
        if claimed.input.get("config") != CONFIG or claimed.input.get("registry_version") != REGISTRY_VERSION:
            raise ServiceError(409, "preview_version_stale", "预览配置已更新，请基于当前版本重建")
        # Keep frozen hash intact; only the compiler copy has a low-res canvas.
        lowres = timeline.model_copy(deep=True)
        lowres.canvas = Canvas(width=640, height=360)
        directory = self.database.settings.work_root / f"{claimed.job_id}-{claimed.attempt}" / "preview"
        result = renderer._render(
            lowres, directory, context,
            normalization_permission=claimed.input.get("normalization_permission"),
            normalization_quota_bytes=claimed.input.get("normalization_quota_bytes"),
            purpose="preview", timeline_ref=claimed.input.get("timeline_ref"),
            job_id=claimed.job_id, scope_timeline=timeline,
        )
        details = {"timeline_id": timeline.id, "timeline_revision": timeline.revision,
                   "timeline_ref": claimed.input["timeline_ref"],
                   "registry_version": REGISTRY_VERSION, "config": CONFIG,
                   "preview_mode": "rendered"}
        if result.get("normalization") is not None:
            details["normalization"] = result["normalization"]
        if result.get("audio") is not None:
            details["audio"] = result["audio"]
        artifact = renderer.artifacts.publish(
            claimed, output=result["output"], revision=timeline.revision,
            expected_duration_us=quantized_duration_us(timeline), kind="preview",
            result_details=details, cancel_event=context.cancel_event,
            publish_fence=result.get("publish_fence"),
        )
        return JobOutcome("succeeded", {**details, "artifact_id": artifact.artifact_id,
                                       "download_url": artifact.download_url})
