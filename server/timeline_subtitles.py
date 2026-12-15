"""One-time, approved restoration of subtitles absent from DU-03 snapshots.

GET migration never calls a Provider. A persisted job restores source captions,
commits a new IR revision under CAS, then queues a render of that frozen IR.
"""
from __future__ import annotations

from typing import Any

from core.schemas import Clip, EditPlan, Source, validate_captions
from core.transcription import transcribe_selected
from server.jobs import ClaimedJob
from server.services import ServiceError, _json_loads, _now_text
from server.timeline import TimelineService, _stable_id
from server.timeline_models import Timeline, TimelineClip
from server.worker import JobContext, JobOutcome


class LegacySubtitleRestorer:
    def __init__(self, analysis: Any) -> None:
        self.analysis = analysis
        self.timelines: TimelineService = analysis.timelines
        self.database = analysis.database

    def _current(self, claimed: ClaimedJob) -> tuple[Any, dict[str, Any], Timeline]:
        with self.database.read() as connection:
            project = self.timelines._project(connection, claimed.owner_id, claimed.project_id)
            state = self.timelines._state(project)
            timeline = self.timelines._load_ref(connection, claimed.project_id, state["active_timeline_ref"])
        if (
            state.get("edit_plan_ref") != claimed.input["edit_plan_ref"]
            or state.get("subtitle_input_hash") != claimed.input_hash
        ):
            raise ServiceError(409, "stale_job", "旧计划或字幕恢复输入已变化，未覆盖当前项目")
        return project, state, timeline

    @staticmethod
    def _already_restored(timeline: Timeline, claimed: ClaimedJob) -> bool:
        return (
            timeline.metadata.get("legacy_subtitle_input_hash") == claimed.input_hash
            and timeline.metadata.get("legacy_subtitle_revision") == timeline.revision
            and timeline.metadata.get("legacy_subtitles_pending") is False
        )

    def restore(self, claimed: ClaimedJob, context: JobContext) -> JobOutcome:
        _, state, current = self._current(claimed)
        settings = claimed.input["analysis_settings"]
        if not self.analysis._has_approval(
            claimed.owner_id, claimed.project_id, "cut",
            claimed.input["edit_plan_ref"], settings["mode"],
        ):
            raise ServiceError(409, "approval_required", "旧计划字幕恢复需要当前开剪批准")
        # A crash after the IR commit and before the continuation can be retried
        # without another ASR call. A later manual edit is never that replay.
        if self._already_restored(current, claimed):
            ref = state["active_timeline_ref"]
        else:
            if state.get("active_timeline_ref") != claimed.input["timeline_ref"]:
                raise ServiceError(409, "timeline_conflict", "字幕恢复前Timeline已变化，请使用当前版本")
            frozen = Timeline.model_validate(claimed.input["timeline"])
            if TimelineService._ref(frozen.revision, frozen) != claimed.input["timeline_ref"]:
                raise ServiceError(422, "invalid_render_input", "字幕恢复的冻结Timeline校验失败")
            with self.database.read() as connection:
                self.timelines.validate(
                    frozen, self.timelines._assets(connection, claimed.owner_id, claimed.project_id),
                )
            videos = [clip for track in frozen.tracks if track.kind == "video" for clip in track.clips]
            sources: list[Source] = []
            for asset_id in dict.fromkeys(clip.asset_id for clip in videos):
                path, asset = self.analysis.assets.media_path(claimed.owner_id, claimed.project_id, asset_id)
                probe = _json_loads(asset["probe_json"])
                sources.append(Source(
                    asset_id, path, duration_s=probe["video_end_us"] / 1_000_000,
                    has_audio=bool(probe["has_audio"]),
                    video_start_s=probe["video_start_us"] / 1_000_000,
                    video_stream_index=probe["video_stream_index"],
                    audio_stream_index=probe.get("audio_stream_index"),
                ))
            plan = EditPlan("campus_vlog_v1", tuple(
                Clip(clip.asset_id, clip.source_in / 1_000_000, clip.source_out / 1_000_000, clip.reason)
                for clip in videos
            ))
            directory = self.analysis.settings.work_root / f"{claimed.job_id}-{claimed.attempt}" / "restore-subtitles"
            directory.mkdir(parents=True, exist_ok=True)
            context.check(progress=0.1)
            self.analysis._validate_provider_url(self.analysis.settings.asr_api_url)
            rows, warnings = transcribe_selected(
                plan, sources, directory, cancel_event=context.cancel_event,
                api_key=self.analysis.settings.dashscope_api_key,
                api_url=self.analysis.settings.asr_api_url, allow_dotenv=False,
            )
            captions, discarded = validate_captions(rows, sources)
            if discarded:
                warnings = (*warnings, f"已丢弃 {discarded} 条无效识别字幕。")
            context.check(progress=0.8)
            candidate = frozen.model_copy(deep=True)
            subtitle_track = next(track for track in candidate.tracks if track.role == "subtitle")
            for video in videos:
                for index, caption in enumerate(captions):
                    if caption.source_id != video.asset_id:
                        continue
                    start = max(video.source_in, round(caption.start * 1_000_000))
                    end = min(video.source_out, round(caption.end * 1_000_000))
                    if start >= end:
                        continue
                    rate = video.playback_rate
                    local_start = ((start - video.source_in) * rate.den + rate.num // 2) // rate.num
                    local_end = ((end - video.source_in) * rate.den + rate.num // 2) // rate.num
                    duration = local_end - local_start
                    if duration <= 0:
                        continue
                    subtitle_track.clips.append(TimelineClip(
                        id=_stable_id("clip", f"{claimed.input_hash}:{video.id}:{index}"),
                        asset_id=video.asset_id, source=video.source, track_id=subtitle_track.id,
                        source_in=start, source_out=end,
                        timeline_start=video.timeline_start + local_start, duration_us=duration,
                        playback_rate=rate, linked_group_id=video.linked_group_id,
                        text=caption.text, provenance="asr",
                    ))
            with self.database.write(immediate=True) as connection:
                project = self.timelines._project(connection, claimed.owner_id, claimed.project_id)
                latest = self.timelines._state(project)
                if (
                    latest.get("active_timeline_ref") != claimed.input["timeline_ref"]
                    or latest.get("edit_plan_ref") != claimed.input["edit_plan_ref"]
                    or latest.get("subtitle_input_hash") != claimed.input_hash
                ):
                    raise ServiceError(409, "timeline_conflict", "字幕恢复期间已有编辑，识别结果未覆盖")
                candidate.revision = self.timelines._next_revision(connection, claimed.project_id)
                candidate.metadata.update({
                    "legacy_subtitles_pending": False,
                    "legacy_subtitle_input_hash": claimed.input_hash,
                    "legacy_subtitle_revision": candidate.revision,
                    "asr_subtitles_imported": bool(captions),
                    "warnings": list(dict.fromkeys([*candidate.metadata.get("warnings", []), *warnings])),
                })
                candidate = Timeline.model_validate(candidate.model_dump(mode="json"))
                ref = self.timelines._store(connection, claimed.owner_id, candidate)
                self.analysis.projects._commit_index_and_state(
                    connection, project, name=project["name"], active_stage=project["active_stage"],
                    status=project["status"], now=_now_text(),
                    state_changes={"active_timeline_ref": ref, "render_input_hash": None, "render_job_id": None},
                )
        context.check(progress=0.9)
        self.analysis.plans._queue_next(
            owner_id=claimed.owner_id, project_id=claimed.project_id,
            milestone="cut", approval_id=claimed.input["approval_id"],
            expected_ref=claimed.input["edit_plan_ref"], expected_timeline_ref=ref,
        )
        return JobOutcome("succeeded", {"timeline_ref": ref, "kind": "legacy_subtitle_restoration"})
