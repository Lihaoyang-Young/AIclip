"""Low-resolution persistent preview jobs; never publish a formal deliverable."""
from __future__ import annotations

from typing import Any

from core.filesystem import io_path
from server.effects import REGISTRY_VERSION
from server.services import ServiceError, _json_loads
from server.timeline_models import Canvas, quantized_duration_us
from server.worker import JobOutcome

CONFIG = {"width": 640, "height": 360, "fps": 30, "audio_sample_rate": 48000,
          "codec": "h264", "compiler": "du06.1"}


class PreviewService:
    def __init__(self, timelines: Any) -> None:
        self.timelines = timelines
        self.database = timelines.database
        self.jobs = timelines.jobs

    def create(self, owner_id: str, project_id: str, payload: Any) -> tuple[Any, Any, bool]:
        current = self.timelines.current(owner_id, project_id)
        if current is None:
            raise ServiceError(409, "timeline_not_initialized", "请先打开Timeline")
        timeline, ref, revision = current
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
        input_data = {"timeline": timeline.model_dump(mode="json"), "timeline_ref": ref,
                      "asset_hashes": hashes, "registry_version": REGISTRY_VERSION, "config": CONFIG}
        digest = self.jobs.input_digest("timeline_preview", input_data)
        with self.database.read() as connection:
            existing = connection.execute(
                "SELECT * FROM jobs WHERE project_id=? AND owner_id=? AND type='timeline_preview' AND idempotency_key=?",
                (project_id, owner_id, payload.idempotency_key),
            ).fetchone()
            if existing is not None:
                if existing["input_hash"] != digest:
                    raise ServiceError(409, "idempotency_conflict", "同一幂等键不能用于不同预览输入")
                if existing["status"] == "succeeded":
                    result = _json_loads(existing["result_json"])
                    try:
                        self.timelines.renderer().artifacts.download_path(owner_id, project_id, result["artifact_id"])
                    except (ServiceError, KeyError, TypeError) as exc:
                        raise ServiceError(410, "preview_cache_invalid", "旧预览文件已失效，请使用新请求重新渲染") from exc
                return self.jobs._response(existing), self.timelines.projects.get(owner_id, project_id), False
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
            return self.jobs._response(row), self.timelines.projects.get(owner_id, project_id), False
        # Failed/corrupt cached results are not reusable. A new key/explicit retry
        # creates a new attempt while preserving the first failure.
        job, created = self.jobs.create(
            owner_id=owner_id, project_id=project_id, job_type="timeline_preview",
            input_data=input_data, expected_revision=revision, idempotency_key=payload.idempotency_key,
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
        io_path(directory).mkdir(parents=True, exist_ok=True)
        result = renderer._render(lowres, directory, context)
        details = {"timeline_id": timeline.id, "timeline_revision": timeline.revision,
                   "timeline_ref": claimed.input["timeline_ref"],
                   "registry_version": REGISTRY_VERSION, "config": CONFIG, "preview_mode": "rendered"}
        artifact = renderer.artifacts.publish(
            claimed, output=result["output"], revision=timeline.revision,
            expected_duration_us=quantized_duration_us(timeline), kind="preview",
            result_details=details, cancel_event=context.cancel_event,
        )
        return JobOutcome("succeeded", {**details, "artifact_id": artifact.artifact_id,
                                       "download_url": artifact.download_url})
