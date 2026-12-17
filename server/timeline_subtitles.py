"""One-time, approved restoration of subtitles absent from DU-03 snapshots.

GET migration never calls a Provider. A persisted job restores source captions,
commits a new IR revision under CAS, then queues a render of that frozen IR.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from core.filesystem import io_path
from core.schemas import Clip, EditPlan, Source, validate_captions
from core.transcription import transcribe_selected
from server.jobs import ClaimedJob
from server.services import ServiceError, _idempotency_key, _json_loads, _now_text
from server.timeline import TimelineService
from server.timeline_models import Timeline
from server.timeline_recovery import project_recovery
from server.worker import JobCancelled, JobContext, JobOutcome


class LegacySubtitleRestorer:
    def __init__(self, analysis: Any) -> None:
        self.analysis = analysis
        self.timelines: TimelineService = analysis.timelines
        self.database = analysis.database

    def request_recovery(
        self, owner_id: str, project_id: str, *, timeline_id: str,
        expected_revision: int, idempotency_key: str,
    ) -> tuple[Any, Any, bool]:
        """Explicitly recover the current edit after a conflict or cancellation.

        Approval replay stays idempotent. This separate user action receives a
        fresh key and freezes the current IR rather than retrying stale input.
        """
        key = _idempotency_key(idempotency_key)
        assert key is not None
        job_key = "subtitle-recovery:" + hashlib.sha256(key.encode("utf-8")).hexdigest()
        self.analysis.projects.get(owner_id, project_id)
        with self.database.read() as connection:
            previous = connection.execute(
                "SELECT * FROM jobs WHERE project_id = ? AND owner_id = ? "
                "AND type = 'timeline_subtitles' AND idempotency_key = ?",
                (project_id, owner_id, job_key),
            ).fetchone()
            if previous is not None:
                frozen = _json_loads(previous["input_json"])
                if (
                    frozen["timeline"]["id"] != timeline_id
                    or frozen["timeline_ref"]["revision"] != expected_revision
                ):
                    raise ServiceError(409, "idempotency_conflict", "同一幂等键不能用于不同字幕恢复")
                return self.analysis.jobs._response(previous), self.analysis.projects.get(owner_id, project_id), False
            project = self.timelines._project(connection, owner_id, project_id)
            state = self.timelines._state(project)
            ref = state.get("active_timeline_ref")
            if not ref:
                raise ServiceError(409, "timeline_not_initialized", "请先打开当前Timeline")
            timeline = self.timelines._load_ref(connection, project_id, ref)
            if timeline.id != timeline_id or timeline.revision != expected_revision:
                raise ServiceError(
                    409, "revision_conflict", "Timeline已变化，请载入最新后恢复字幕",
                    current_revision=timeline.revision,
                )
            if not timeline.metadata.get("legacy_subtitles_pending"):
                raise ServiceError(409, "subtitles_already_restored", "当前Timeline无需恢复旧字幕")
            edit_ref = state.get("edit_plan_ref")
            mode = state.get("workflow_mode", "collaborative")
            approval = connection.execute(
                "SELECT approval_id FROM plan_approvals WHERE project_id = ? AND owner_id = ? "
                "AND milestone = 'cut' AND plan_revision = ? AND plan_hash = ? AND mode = ?",
                (project_id, owner_id, (edit_ref or {}).get("revision"), (edit_ref or {}).get("hash"), mode),
            ).fetchone()
            if approval is None:
                raise ServiceError(409, "approval_required", "请先在素材准备确认开剪，再恢复旧计划字幕")
            input_data = {
                "edit_plan_ref": edit_ref, "analysis_settings": state.get("analysis_settings", {}),
                "timeline_ref": ref, "timeline": self.timelines._timeline_payload(timeline),
                "approval_id": approval["approval_id"],
            }
            project_revision = project["project_revision"]
        job_id = uuid.uuid4().hex
        job, created = self.analysis.jobs.create(
            owner_id=owner_id, project_id=project_id, job_type="timeline_subtitles",
            input_data=input_data, expected_revision=project_revision, idempotency_key=job_key,
            state_changes={
                "subtitle_job_id": job_id,
                "subtitle_input_hash": self.analysis.jobs.input_digest("timeline_subtitles", input_data),
                "workflow_stage": "prepare_subtitles",
            },
            job_id=job_id,
        )
        return job, self.analysis.projects.get(owner_id, project_id), created

    def _current(self, claimed: ClaimedJob) -> tuple[Any, dict[str, Any], Timeline]:
        with self.database.read() as connection:
            project = self.timelines._project(connection, claimed.owner_id, claimed.project_id)
            state = self.timelines._state(project)
            timeline = self.timelines._load_ref(connection, claimed.project_id, state["active_timeline_ref"])
        if (
            state.get("edit_plan_ref") != claimed.input["edit_plan_ref"]
            or state.get("subtitle_input_hash") != claimed.input_hash
            or state.get("subtitle_job_id") != claimed.job_id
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
        already_restored = self._already_restored(current, claimed)
        if already_restored:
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
            io_path(directory).mkdir(parents=True, exist_ok=True)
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
            # Coverage comes from actual successful chunks, never from the
            # presence/absence of text or merely the requested selection.
            coverage: dict[str, list[list[int]]] = {}
            meta_path = io_path(directory / "transcription_meta.json")
            calls = json.loads(meta_path.read_text(encoding="utf-8"))["calls"] if meta_path.exists() else []
            for call in calls:
                if call.get("status") == "success":
                    coverage.setdefault(call["source_id"], []).append([
                        round(call["start"] * 1_000_000), round(call["end"] * 1_000_000),
                    ])
            for source in sources:
                if not source.has_audio:
                    coverage[source.source_id] = [[
                        round(source.video_start_s * 1_000_000), round(source.duration_s * 1_000_000),
                    ]]
            candidate = project_recovery(frozen, {
                "version": 1, "coverage": coverage,
                "captions": [{
                    "asset_id": caption.source_id, "start": round(caption.start * 1_000_000),
                    "end": round(caption.end * 1_000_000), "text": caption.text,
                } for caption in captions],
            }, {"warnings": list(warnings)})
            with self.database.write(immediate=True) as connection:
                running = self.analysis.jobs._owned_running(connection, claimed)
                if running["cancel_requested"]:
                    raise JobCancelled("subtitle restoration cancelled")
                project = self.timelines._project(connection, claimed.owner_id, claimed.project_id)
                latest = self.timelines._state(project)
                if (
                    latest.get("active_timeline_ref") != claimed.input["timeline_ref"]
                    or latest.get("edit_plan_ref") != claimed.input["edit_plan_ref"]
                    or latest.get("subtitle_input_hash") != claimed.input_hash
                    or latest.get("subtitle_job_id") != claimed.job_id
                ):
                    raise ServiceError(409, "timeline_conflict", "字幕恢复期间已有编辑，识别结果未覆盖")
                candidate.revision = self.timelines._next_revision(connection, claimed.project_id)
                candidate.metadata.update({
                    "legacy_subtitle_input_hash": claimed.input_hash,
                    "legacy_subtitle_revision": candidate.revision,
                    "warnings": list(dict.fromkeys([*candidate.metadata.get("warnings", []), *warnings])),
                })
                candidate = Timeline.model_validate(candidate.model_dump(mode="json"))
                now = _now_text()
                self.timelines._invalidate_waiting_proposals(
                    connection, claimed.owner_id, claimed.project_id,
                    now, candidate.revision,
                )
                before_ref = claimed.input["timeline_ref"]
                ref = self.timelines._store(connection, claimed.owner_id, candidate)
                transaction_id = uuid.uuid4().hex
                actor_id = f"agent:job:{claimed.job_id}"
                subtitle_ids = [
                    clip.id for track in candidate.tracks if track.kind == "subtitle"
                    for clip in track.clips
                ]
                summary = "已恢复旧计划字幕为正式Timeline字幕"
                # Rebase retained history snapshots onto the recovered baseline so undoing
                # an unrelated edit keeps correctly mapped captions. Historical
                # source gaps remain pending rather than claiming false coverage.
                new_undo, new_redo = self.timelines.rebase_history_for_recovery(
                    connection, owner_id=claimed.owner_id, project_id=claimed.project_id,
                    state=latest, recovered=candidate,
                    now=now,
                )
                state_changes = {
                    "active_timeline_id": candidate.id, "active_timeline_ref": ref,
                    "render_input_hash": None, "render_job_id": None,
                    "timeline_undo_stack": new_undo, "timeline_redo_stack": new_redo,
                    "last_timeline_transaction_id": transaction_id,
                    "last_timeline_actor_id": actor_id,
                }
                # Recovery is a system baseline transaction audited in history receipts;
                # it is not itself an undo step, but rebases retained user history so
                # unrelated undo/redo never crosses it or drops restored subtitles.
                receipt = {
                    "schema_version": 2, "transaction_id": transaction_id,
                    "kind": "recovery", "origin": "system",
                    "actor_id": actor_id, "owner_id": claimed.owner_id,
                    "idempotency_key": f"recovery:{claimed.job_id}",
                    "request_hash": claimed.input_hash,
                    "expected_revision": before_ref["revision"],
                    "new_revision": candidate.revision,
                    "commands": [], "command_payloads": [],
                    "changes": [{
                        "command": "recovery", "clip_ids": subtitle_ids, "summary": summary,
                    }],
                    "summary": summary, "before_ref": before_ref, "after_ref": ref,
                    "authorization_refs": [], "job_id": claimed.job_id,
                    "created_at": now,
                }
                self.timelines._insert_document(
                    connection, claimed.owner_id, claimed.project_id,
                    "timeline_command", candidate.revision, receipt, now,
                )
                self.analysis.projects._commit_index_and_state(
                    connection, project, name=project["name"], active_stage=project["active_stage"],
                    status=project["status"], now=now, state_changes=state_changes,
                )
        context.check(progress=0.9)
        if not already_restored and candidate.metadata.get("legacy_subtitles_pending"):
            # A failed ASR chunk remains explicit and recoverable. Do not queue
            # a render that would silently claim subtitles are fully recovered.
            return JobOutcome("succeeded", {
                "timeline_ref": ref, "kind": "legacy_subtitle_restoration",
                "pending": True, "gaps": candidate.metadata["legacy_subtitle_recovery_gaps"],
            })
        self.analysis.plans._queue_next(
            owner_id=claimed.owner_id, project_id=claimed.project_id,
            milestone="cut", approval_id=claimed.input["approval_id"],
            expected_ref=claimed.input["edit_plan_ref"], expected_timeline_ref=ref,
        )
        return JobOutcome("succeeded", {"timeline_ref": ref, "kind": "legacy_subtitle_restoration"})
