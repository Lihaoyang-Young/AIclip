"""Authoritative Timeline snapshots, legacy import and atomic manual commands."""
from __future__ import annotations

import hashlib
import sqlite3
import uuid
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from pydantic import ValidationError

from core.schemas import Source, validate_captions
from server.assets import AssetService
from server.database import Database
from server.jobs import JobService
from server.services import (
    ProjectService,
    ResourceNotFound,
    ServiceError,
    _idempotency_key,
    _json_dumps,
    _json_loads,
    _now_text,
)
from server.timeline_models import (
    MAX_CLIPS,
    MAX_TIMELINE_US,
    PROTECTED_PROPERTIES,
    AddClipCommand,
    AgentContext,
    DeleteClipCommand,
    MoveClipCommand,
    Rational,
    ReorderClipCommand,
    ReplaceClipCommand,
    SetAudioCommand,
    SetEffectCommand, RemoveEffectCommand, SetKeyframesCommand, SetTransitionCommand,
    Transition, TimelineCommandPreview,
    SourceReference,
    SubtitleCommand,
    Timeline,
    TimelineChange,
    TimelineClip,
    TimelineCommandRequest,
    TimelineCommandResponse,
    TimelineEnvelope,
    TimelineHistoryEntry,
    TimelineHistoryResponse,
    TimelineTrack,
    TrimClipCommand,
    default_tracks,
    frame_index,
    frame_time_bounds,
    legacy_frame_boundaries,
    quantized_clip_frames,
    source_duration_to_timeline_us,
)
from server.effects import Effect, Keyframe, DEFAULTS, defaults, remap_effects

_REMOVED_VALUE: dict[str, bool] = {"removed": True}
_HISTORY_LIMIT = 100
_EXPORT_KINDS = {"manual", "agent", "undo", "redo", "recovery"}


def _value_digest(value: Any) -> str:
    return hashlib.sha256(_json_dumps({"value": value}).encode("utf-8")).hexdigest()


def _is_audio_clip(clip: TimelineClip, timeline: Timeline | None) -> bool:
    if timeline is not None:
        return any(track.id == clip.track_id and track.kind == "audio" for track in timeline.tracks)
    return clip.track_id in {"audio-original", "audio-music"}


def _clip_field(clip: TimelineClip, name: str, timeline: Timeline | None = None) -> Any:
    if name.startswith("effective.transform."):
        prop = name.split(".")[-1]
        return {"value": _clip_field(clip, f"effects.transform.{prop}", timeline),
                "keyframes": _clip_field(clip, f"keyframes.transform.{prop}", timeline)}
    if name == "audio_gain_policy":
        policy = {"volume": clip.volume, "muted": clip.muted,
                  "effects": [e.model_dump(mode="json") for e in clip.effects if e.registry_id == "volume"],
                  "linked_transitions": [
                      transition.model_dump(mode="json") for transition in (timeline.transitions if timeline else [])
                      if clip.linked_group_id and any(
                          video.id in {transition.from_clip_id, transition.to_clip_id}
                          and video.linked_group_id == clip.linked_group_id
                          for track in timeline.tracks if track.kind == "video" for video in track.clips
                      )
                  ]}
        if _is_audio_clip(clip, timeline):
            policy["audio_fades"] = [e.model_dump(mode="json") for e in clip.effects
                                     if e.registry_id in {"fade_in", "fade_out"}]
        return policy
    if name == "visual_opacity_policy":
        return {"opacity": _clip_field(clip, "effects.transform.opacity", timeline),
                "keyframes": _clip_field(clip, "keyframes.transform.opacity", timeline),
                "fades": [e.model_dump(mode="json") for e in clip.effects
                          if e.registry_id in {"fade_in", "fade_out"}],
                "transitions": [t.model_dump(mode="json") for t in (timeline.transitions if timeline else [])
                                if clip.id in {t.from_clip_id, t.to_clip_id}]}
    if name == "transition":
        return [t.model_dump(mode="json") for t in timeline.transitions
                if t.from_clip_id == clip.id] if timeline else []
    if name.startswith(("effects.", "keyframes.")):
        prefix, registry_id, prop = name.split(".")
        effect = next((e for e in clip.effects if e.registry_id == registry_id), None)
        if prefix == "keyframes":
            return [p.model_dump(mode="json") for p in effect.keyframes if p.property == prop] if effect else []
        if effect:
            return defaults(effect)[prop]
        return DEFAULTS.get(registry_id, {}).get(prop)
    return getattr(clip, name)


@dataclass
class TimelineCommit:
    response: TimelineCommandResponse
    timeline: Timeline
    ref: dict[str, Any]
    transaction_id: str
    before_ref: dict[str, Any]
    summary: str
    project_revision: int


def _clip_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:24]}"


def _stable_id(prefix: str, seed: str) -> str:
    return f"{prefix}-{hashlib.sha256(seed.encode('utf-8')).hexdigest()[:24]}"


class _LegacyRawCaptions(list):
    """Marker for untrusted DU-03 raw_plan captions.

    Raw rows must pass ``validate_captions`` against the bound Assets before
    they can become Timeline subtitle clips.  The marker also distinguishes a
    legacy migration from an already-cleaned selection caption list.
    """


def _asset_range(asset: sqlite3.Row | dict[str, Any]) -> tuple[int, int]:
    value = _json_loads(asset["source_range_json"])
    return int(value["start_us"]), int(value["end_us"])


def _asset_probe(asset: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    value = _json_loads(asset["probe_json"])
    if not isinstance(value, dict):
        raise ServiceError(500, "asset_metadata_invalid", "素材元数据损坏")
    return value


def _source(asset: sqlite3.Row | dict[str, Any]) -> SourceReference:
    return SourceReference(
        asset_id=asset["asset_id"], content_hash=asset["content_hash"],
        media_type=asset["media_type"],
    )


def _new_media_clip(
    *,
    track: TimelineTrack,
    asset: sqlite3.Row | dict[str, Any],
    source_in: int,
    source_out: int,
    timeline_start: int,
    clip_id: str | None = None,
    linked_group_id: str | None = None,
    reason: str = "",
    provenance: str = "user",
    volume: float = 1.0,
    muted: bool = False,
    loop: bool = False,
    duration_us: int | None = None,
) -> TimelineClip:
    from server.timeline_models import Rational
    rate = Rational(num=1, den=1)
    return TimelineClip(
        id=clip_id or _clip_id("clip"), asset_id=asset["asset_id"], track_id=track.id,
        source_in=source_in, source_out=source_out, timeline_start=timeline_start,
        duration_us=duration_us or source_duration_to_timeline_us(source_in, source_out, rate),
        playback_rate=rate, linked_group_id=linked_group_id, reason=reason,
        source=_source(asset), provenance=provenance, volume=volume, muted=muted, loop=loop,
    )


def _legacy_caption_sources(
    edit_payload: dict[str, Any], assets: dict[str, sqlite3.Row],
) -> list[Source]:
    """Build the legacy caption validation context from bound Asset probes."""
    sources: list[Source] = []
    seen: set[str] = set()
    bindings = edit_payload.get("asset_bindings", [])
    if not isinstance(bindings, list):
        return sources
    for binding in bindings:
        if not isinstance(binding, dict):
            continue
        source_id = binding.get("source_id")
        if not isinstance(source_id, str) or not source_id or source_id in seen:
            continue
        asset_id = binding.get("asset_id")
        asset = assets.get(asset_id) if isinstance(asset_id, str) else None
        if asset is None or asset["media_type"] != "video":
            continue
        if asset["content_hash"] != binding.get("content_hash"):
            continue
        try:
            probe = _asset_probe(asset)
            range_start, range_end = _asset_range(asset)
            start_us = (
                int(probe["video_start_us"])
                if probe.get("video_start_us") is not None else int(range_start)
            )
            end_us = (
                int(probe["video_end_us"])
                if probe.get("video_end_us") is not None else int(range_end)
            )
            if end_us <= start_us:
                continue
            storage_key = str(asset["storage_key"]) if asset["storage_key"] else "legacy-source"
            sources.append(Source(
                source_id,
                Path(storage_key),
                duration_s=end_us / 1_000_000,
                has_audio=bool(probe.get("has_audio")),
                video_start_s=start_us / 1_000_000,
                video_stream_index=probe.get("video_stream_index"),
                audio_stream_index=probe.get("audio_stream_index"),
            ))
            seen.add(source_id)
        except (KeyError, TypeError, ValueError):
            continue
    return sources


_LEGACY_FPS = Rational(num=30, den=1)


def _legacy_timing_allocations(
    durations: list[int], fps: Rational,
) -> tuple[tuple[int, ...], list[dict[str, int]]]:
    """Reproduce the legacy renderer's frame allocation once and place clips.

    Source ranges are not changed.  For normal frame-aligned plans the
    original contiguous source cursor is kept; a clip forced to at least one
    frame shifts only as much as needed so new IR validation/renderer absolute
    frame quantization yields the same cumulative frame ranges without
    cumulatively rounding each segment's length.
    """
    legacy = legacy_frame_boundaries(durations, fps)
    allocations: list[dict[str, int]] = []
    start_frame = 0
    previous_end_us = 0
    for index, duration in enumerate(durations):
        low_bound, high_bound = frame_time_bounds(start_frame, fps)
        low = max(previous_end_us, low_bound, 0)
        high = high_bound
        if low > high:
            # Defensive fallback for a forced previous frame: advance to the
            # frame that owns ``low`` and recompute its microsecond bounds.
            start_frame = frame_index(low, fps)
            low_bound, high = frame_time_bounds(start_frame, fps)
            low = max(low, low_bound, 0)
        target_end = legacy[index + 1]
        if target_end <= start_frame:
            chosen = low
        elif target_end == start_frame + 1:
            chosen = low
        else:
            desired_low, desired_high = frame_time_bounds(target_end, fps)
            feasible_low = max(low, desired_low - duration)
            feasible_high = min(high, desired_high - duration)
            if feasible_low <= feasible_high:
                chosen = feasible_low
            elif desired_high - duration < low:
                chosen = low
            elif desired_low - duration > high:
                chosen = high
            else:
                chosen = low
        if chosen + duration > MAX_TIMELINE_US:
            raise ServiceError(413, "timeline_limit", "Timeline超过两小时限制")
        if frame_index(chosen, fps) != start_frame:
            raise ServiceError(500, "legacy_timing_invalid", "旧计划帧分配迁移失败")
        end_frame = max(start_frame + 1, frame_index(chosen + duration, fps))
        allocations.append({
            "timeline_start_us": chosen,
            "legacy_frames": legacy[index + 1] - legacy[index],
            "migrated_frames": end_frame - start_frame,
            "start_frame": start_frame,
            "end_frame": end_frame,
        })
        start_frame = end_frame
        previous_end_us = chosen + duration
    return legacy, allocations


def _is_timeline_resource_limit_error(exc: ValidationError) -> bool:
    for error in exc.errors():
        error_type = error.get("type")
        context = error.get("ctx") or {}
        if error_type == "too_long" and context.get("max_length") == MAX_CLIPS:
            return True
        if error_type == "less_than_equal" and context.get("le") == MAX_TIMELINE_US:
            return True
        if error_type == "value_error" and "two-hour Timeline limit" in str(error.get("msg", "")):
            return True
    return False


class TimelineService:
    def __init__(
        self,
        database: Database,
        projects: ProjectService,
        assets: AssetService,
        jobs: JobService,
    ) -> None:
        self.database = database
        self.projects = projects
        self.assets = assets
        self.jobs = jobs

    @staticmethod
    def _ref(revision: int, timeline: Timeline) -> dict[str, Any]:
        payload = _json_dumps(timeline.model_dump(mode="json"))
        return {
            "kind": "timeline", "revision": revision,
            "hash": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        }

    @staticmethod
    def _project(
        connection: sqlite3.Connection, owner_id: str, project_id: str,
    ) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? AND status = 'active'",
            (project_id, owner_id),
        ).fetchone()
        if row is None:
            raise ResourceNotFound("project")
        return row

    @staticmethod
    def _state(row: sqlite3.Row) -> dict[str, Any]:
        state = _json_loads(row["state_json"])
        if not isinstance(state, dict):
            raise ServiceError(500, "state_invalid", "项目状态损坏")
        return state

    @staticmethod
    def _next_revision(connection: sqlite3.Connection, project_id: str) -> int:
        return int(connection.execute(
            "SELECT COALESCE(MAX(revision), 0) + 1 FROM project_documents "
            "WHERE project_id = ? AND kind = 'timeline'", (project_id,),
        ).fetchone()[0])

    @staticmethod
    def _assets(
        connection: sqlite3.Connection, owner_id: str, project_id: str,
    ) -> dict[str, sqlite3.Row]:
        rows = connection.execute(
            "SELECT * FROM assets WHERE project_id = ? AND owner_id = ?",
            (project_id, owner_id),
        ).fetchall()
        return {row["asset_id"]: row for row in rows}

    @staticmethod
    def _load_ref(connection: sqlite3.Connection, project_id: str, ref: dict[str, Any]) -> Timeline:
        kind = ref.get("kind", "timeline")
        if kind not in {"timeline", "timeline_history"}:
            raise ServiceError(500, "timeline_invalid", "Timeline引用类型无效")
        row = connection.execute(
            "SELECT * FROM project_documents WHERE project_id = ? AND kind = ? AND revision = ?",
            (project_id, kind, ref["revision"]),
        ).fetchone()
        if row is None or row["payload_hash"] != ref["hash"]:
            raise ServiceError(500, "timeline_invalid", "Timeline快照缺失或校验失败")
        try:
            return Timeline.model_validate(_json_loads(row["payload_json"]))
        except ValueError as exc:
            raise ServiceError(500, "timeline_invalid", "Timeline快照损坏") from exc

    def _store_history_snapshot(
        self, connection: sqlite3.Connection, owner_id: str, project_id: str,
        timeline: Timeline, now: str,
    ) -> dict[str, Any]:
        """Store an immutable rebased snapshot for undo/redo refs (not a Timeline revision)."""
        revision = self._next_kind_revision(connection, project_id, "timeline_history")
        payload = timeline.model_dump(mode="json")
        self._insert_document(
            connection, owner_id, project_id, "timeline_history", revision, payload, now,
        )
        digest = hashlib.sha256(_json_dumps(payload).encode("utf-8")).hexdigest()
        return {"kind": "timeline_history", "revision": revision, "hash": digest}

    def rebase_history_for_recovery(
        self, connection: sqlite3.Connection, *,
        owner_id: str, project_id: str, state: dict[str, Any], recovered: Timeline,
        now: str,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Apply a system recovery baseline to retained undo/redo snapshots.

        Each pending snapshot receives a source-space projection, not copies of
        current output cues. Missing historical transcript remains recoverable.
        """
        from server.timeline_recovery import CACHE_KEY, project_recovery

        assets = self._assets(connection, owner_id, project_id)
        def rebased_stack(key: str) -> list[dict[str, Any]]:
            raw = state.get(key)
            items = [deepcopy(item) for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []
            for entry in items:
                for ref_key in ("before_ref", "after_ref"):
                    ref = entry.get(ref_key)
                    if not isinstance(ref, dict) or "revision" not in ref or "hash" not in ref:
                        raise ServiceError(500, "history_invalid", "撤销历史快照损坏")
                    snapshot = self._load_ref(connection, project_id, ref).model_copy(deep=True)
                    if snapshot.metadata.get("legacy_subtitles_pending"):
                        snapshot = project_recovery(
                            snapshot, recovered.metadata[CACHE_KEY], recovered.metadata,
                        )
                    self.validate(snapshot, assets)
                    entry[ref_key] = self._store_history_snapshot(
                        connection, owner_id, project_id, snapshot, now,
                    )
            return items

        return rebased_stack("timeline_undo_stack"), rebased_stack("timeline_redo_stack")

    def current(self, owner_id: str, project_id: str) -> tuple[Timeline, dict[str, Any], int] | None:
        with self.database.read() as connection:
            project = self._project(connection, owner_id, project_id)
            state = self._state(project)
            ref = state.get("active_timeline_ref")
            if not ref:
                return None
            return self._load_ref(connection, project_id, ref), ref, int(project["project_revision"])

    def _store(
        self, connection: sqlite3.Connection, owner_id: str, timeline: Timeline,
    ) -> dict[str, Any]:
        self.validate(timeline, self._assets(connection, owner_id, timeline.project_id))
        payload = _json_dumps(timeline.model_dump(mode="json"))
        ref = self._ref(timeline.revision, timeline)
        now = _now_text()
        connection.execute(
            "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, "
            "payload_json, payload_hash, created_at, updated_at) "
            "VALUES (?, ?, 'timeline', ?, 1, ?, ?, ?, ?)",
            (timeline.project_id, owner_id, timeline.revision, payload, ref["hash"], now, now),
        )
        return ref

    def get_or_create(self, owner_id: str, project_id: str) -> TimelineEnvelope:
        """Perform the one-time active EditPlan conversion exactly once under CAS."""
        with self.database.write(immediate=True) as connection:
            project = self._project(connection, owner_id, project_id)
            state = self._state(project)
            active = state.get("active_timeline_ref")
            if active:
                timeline = self._load_ref(connection, project_id, active)
                return TimelineEnvelope(
                    timeline=timeline, project_revision=project["project_revision"], migrated=False,
                    history=self._history(connection, project_id, timeline, state),
                )
            revision = self._next_revision(connection, project_id)
            timeline_id = state.get("active_timeline_id") or f"timeline-{uuid.uuid4().hex[:24]}"
            edit_ref = state.get("edit_plan_ref")
            migrated = edit_ref is not None
            if edit_ref:
                payload = self._legacy_document(connection, project_id, edit_ref)
                timeline = self._convert_legacy(
                    project_id=project_id, timeline_id=timeline_id, revision=revision,
                    edit_payload=payload, edit_ref=edit_ref,
                    options=state.get("export_settings", {}),
                    assets=self._assets(connection, owner_id, project_id),
                    captions=self._raw_legacy_captions(payload), warnings=(),
                )
                # DU-03 persisted the selector reply before ASR ran. Do not
                # silently turn its requested subtitles into an empty final IR.
                # Recognition is deferred to a persisted job after cut approval.
                timeline.metadata["legacy_subtitles_pending"] = bool(
                    state.get("export_settings", {}).get("subtitles")
                    and not any(track.kind == "subtitle" and track.clips for track in timeline.tracks)
                )
            else:
                timeline = Timeline(
                    id=timeline_id, project_id=project_id, revision=revision,
                    tracks=default_tracks(), metadata={"origin": "user"},
                )
            ref = self._store(connection, owner_id, timeline)
            updated = self.projects._commit_index_and_state(
                connection, project, name=project["name"], active_stage=project["active_stage"],
                status=project["status"], now=_now_text(),
                state_changes={"active_timeline_id": timeline_id, "active_timeline_ref": ref},
            )
            return TimelineEnvelope(
                timeline=timeline, project_revision=updated.project_revision, migrated=migrated,
                history=self._history(connection, project_id, timeline, state),
            )

    @staticmethod
    def _legacy_document(
        connection: sqlite3.Connection, project_id: str, ref: dict[str, Any],
    ) -> dict[str, Any]:
        row = connection.execute(
            "SELECT * FROM project_documents WHERE project_id = ? AND kind = 'edit_plan' "
            "AND revision = ?", (project_id, ref["revision"]),
        ).fetchone()
        if row is None or row["payload_hash"] != ref["hash"]:
            raise ServiceError(500, "plan_invalid", "旧剪辑计划缺失或校验失败")
        payload = _json_loads(row["payload_json"])
        if not isinstance(payload, dict):
            raise ServiceError(500, "plan_invalid", "旧剪辑计划损坏")
        return payload

    @staticmethod
    def _raw_legacy_captions(payload: dict[str, Any]) -> _LegacyRawCaptions:
        raw = payload.get("raw_plan")
        if not isinstance(raw, str) or not raw.strip():
            return _LegacyRawCaptions()
        try:
            parsed = json_loads_captions(raw)
        except ValueError:
            return _LegacyRawCaptions()
        return _LegacyRawCaptions(parsed)

    def import_legacy(
        self,
        connection: sqlite3.Connection,
        current: sqlite3.Row,
        *,
        edit_payload: dict[str, Any],
        edit_ref: dict[str, Any],
        base_timeline_ref: dict[str, Any] | None,
        captions: Iterable[Any] = (),
        warnings: Iterable[str] = (),
    ) -> dict[str, Any]:
        """Insert the converted IR in the caller's transaction; caller commits state."""
        state = self._state(current)
        if not self.selection_base_matches(
            connection, current["owner_id"], current["project_id"], base_timeline_ref,
        ):
            raise ServiceError(
                409, "timeline_conflict", "选段期间Timeline已有手动修改，旧结果未覆盖",
                current_revision=(state.get("active_timeline_ref") or {}).get("revision"),
            )
        timeline_id = state.get("active_timeline_id") or f"timeline-{uuid.uuid4().hex[:24]}"
        timeline = self._convert_legacy(
            project_id=current["project_id"], timeline_id=timeline_id,
            revision=self._next_revision(connection, current["project_id"]),
            edit_payload=edit_payload, edit_ref=edit_ref,
            options=state.get("export_settings", {}),
            assets=self._assets(connection, current["owner_id"], current["project_id"]),
            captions=captions, warnings=warnings,
        )
        ref = self._store(connection, current["owner_id"], timeline)
        self._invalidate_waiting_proposals(
            connection, current["owner_id"], current["project_id"],
            _now_text(), timeline.revision,
        )
        return {
            "active_timeline_id": timeline_id, "active_timeline_ref": ref,
            "render_input_hash": None, "render_job_id": None,
            "timeline_undo_stack": [], "timeline_redo_stack": [],
        }

    def selection_base_matches(
        self, connection: sqlite3.Connection, owner_id: str, project_id: str,
        base_timeline_ref: dict[str, Any] | None,
    ) -> bool:
        """An untouched lazy empty revision is compatible with pre-IR jobs.

        A manually emptied Timeline is an edit and must never receive this
        exception. Check the complete revision/command history, not just clips.
        """
        project = self._project(connection, owner_id, project_id)
        active = self._state(project).get("active_timeline_ref")
        if active == base_timeline_ref:
            return True
        if base_timeline_ref is not None or not active or active.get("revision") != 1:
            return False
        timeline = self._load_ref(connection, project_id, active)
        if timeline.metadata.get("origin") != "user" or any(track.clips for track in timeline.tracks):
            return False
        rows = connection.execute(
            "SELECT kind, MAX(revision) AS revision FROM project_documents "
            "WHERE project_id = ? AND kind IN ('timeline', 'timeline_command') GROUP BY kind",
            (project_id,),
        ).fetchall()
        history = {row["kind"]: row["revision"] for row in rows}
        return history == {"timeline": 1}

    def _convert_legacy(
        self,
        *,
        project_id: str,
        timeline_id: str,
        revision: int,
        edit_payload: dict[str, Any],
        edit_ref: dict[str, Any],
        options: dict[str, Any],
        assets: dict[str, sqlite3.Row],
        captions: Iterable[Any],
        warnings: Iterable[str],
    ) -> Timeline:
        bindings = {
            row["source_id"]: row for row in edit_payload.get("asset_bindings", [])
        }
        tracks = default_tracks()
        by_role = {track.role: track for track in tracks}
        legacy_raw_captions = isinstance(captions, _LegacyRawCaptions)
        caption_items = list(captions)
        subtitles_requested = bool(options.get("subtitles", False))
        metadata_warnings = list(warnings)
        caption_rows: list[Any] = []
        if legacy_raw_captions:
            if subtitles_requested:
                sources = _legacy_caption_sources(edit_payload, assets)
                validated_captions, discarded_captions = validate_captions(
                    caption_items, sources,
                )
                caption_rows = list(validated_captions)
                if discarded_captions:
                    warning = f"已跳过 {discarded_captions} 条无效字幕。"
                    if warning not in metadata_warnings:
                        metadata_warnings.append(warning)
        elif "subtitles" not in options or subtitles_requested:
            # Selection captions are already validated by the caller.  An
            # explicit subtitles=false switch still suppresses them; projects
            # with no legacy switch key retain direct-import compatibility.
            # Raw dict rows (direct callers/back-compat fixtures) still get the
            # caption contract validation; clean Caption objects are trusted.
            raw_dict_items = [item for item in caption_items if isinstance(item, dict)]
            cleaned_items = [item for item in caption_items if not isinstance(item, dict)]
            if raw_dict_items:
                sources = _legacy_caption_sources(edit_payload, assets)
                validated_captions, discarded_captions = validate_captions(
                    raw_dict_items, sources,
                )
                caption_rows.extend(validated_captions)
                if discarded_captions:
                    warning = f"已跳过 {discarded_captions} 条无效字幕。"
                    if warning not in metadata_warnings:
                        metadata_warnings.append(warning)
            caption_rows.extend(cleaned_items)
        raw_rows = list(edit_payload.get("clips", []))
        if len(raw_rows) > MAX_CLIPS:
            raise ServiceError(413, "timeline_limit", "Timeline片段数量超过限制")
        clip_ranges: list[tuple[int, int]] = []
        for row in raw_rows:
            start_us, end_us = int(row["start_us"]), int(row["end_us"])
            if start_us < 0 or end_us > MAX_TIMELINE_US:
                raise ServiceError(413, "timeline_limit", "Timeline超过两小时限制")
            if end_us <= start_us:
                raise ServiceError(422, "invalid_legacy_plan", "旧计划片段区间无效")
            clip_ranges.append((start_us, end_us))
        durations = [end_us - start_us for start_us, end_us in clip_ranges]
        legacy_boundaries, allocations = _legacy_timing_allocations(durations, _LEGACY_FPS)
        time_changes: list[dict[str, Any]] = []
        raw_cursor = 0
        for index, (row, (start_us, end_us), allocation) in enumerate(
            zip(raw_rows, clip_ranges, allocations)
        ):
            binding = bindings.get(row["source_id"])
            asset = assets.get(binding["asset_id"]) if binding else None
            if (
                asset is None or asset["media_type"] != "video"
                or asset["content_hash"] != binding["content_hash"]
            ):
                raise ServiceError(422, "invalid_legacy_plan", "旧计划引用的素材不存在或内容已变化")
            group = _stable_id("link", f"{edit_ref['hash']}:{index}")
            video_id = _stable_id("clip", f"{edit_ref['hash']}:{index}:video")
            migrated_start = allocation["timeline_start_us"]
            video = _new_media_clip(
                track=by_role["video"], asset=asset, source_in=start_us, source_out=end_us,
                timeline_start=migrated_start, clip_id=video_id, linked_group_id=group,
                reason=row.get("reason", ""), provenance="legacy_edit_plan",
            )
            by_role["video"].clips.append(video)
            if (
                migrated_start != raw_cursor
                or allocation["legacy_frames"] != allocation["migrated_frames"]
            ):
                time_changes.append({
                    "clip_id": video_id, "track_id": "video-v1",
                    "source_id": row["source_id"],
                    "source_in": start_us, "source_out": end_us,
                    "legacy_timeline_start_us": raw_cursor,
                    "timeline_start_us": migrated_start,
                    "delta_us": migrated_start - raw_cursor,
                    "legacy_frames": allocation["legacy_frames"],
                    "migrated_frames": allocation["migrated_frames"],
                })
            if _asset_probe(asset).get("has_audio"):
                audio_id = _stable_id("clip", f"{edit_ref['hash']}:{index}:audio")
                by_role["original"].clips.append(_new_media_clip(
                    track=by_role["original"], asset=asset, source_in=start_us, source_out=end_us,
                    timeline_start=migrated_start, clip_id=audio_id,
                    linked_group_id=group, provenance="legacy_edit_plan",
                    muted=not bool(options.get("keep_original", True)),
                ))
                if (
                    migrated_start != raw_cursor
                    or allocation["legacy_frames"] != allocation["migrated_frames"]
                ):
                    time_changes.append({
                        "clip_id": audio_id, "track_id": "audio-original",
                        "source_id": row["source_id"],
                        "source_in": start_us, "source_out": end_us,
                        "legacy_timeline_start_us": raw_cursor,
                        "timeline_start_us": migrated_start,
                        "delta_us": migrated_start - raw_cursor,
                        "legacy_frames": allocation["legacy_frames"],
                        "migrated_frames": allocation["migrated_frames"],
                    })
            for caption_index, caption in enumerate(caption_rows):
                caption_source = caption.get("source_id") if isinstance(caption, dict) else getattr(caption, "source_id", None)
                if caption_source != row["source_id"]:
                    continue
                raw_start = caption.get("start") if isinstance(caption, dict) else getattr(caption, "start")
                raw_end = caption.get("end") if isinstance(caption, dict) else getattr(caption, "end")
                text = caption.get("text") if isinstance(caption, dict) else getattr(caption, "text")
                source_start = int(round(float(raw_start) * 1_000_000))
                source_end = int(round(float(raw_end) * 1_000_000))
                intersection_start, intersection_end = max(start_us, source_start), min(end_us, source_end)
                if intersection_start >= intersection_end:
                    continue
                legacy_cue_start = raw_cursor + intersection_start - start_us
                cue_start = migrated_start + intersection_start - start_us
                cue_id = _stable_id("clip", f"{edit_ref['hash']}:{index}:caption:{caption_index}")
                cue = TimelineClip(
                    id=cue_id,
                    asset_id=asset["asset_id"], track_id=by_role["subtitle"].id,
                    source_in=intersection_start, source_out=intersection_end,
                    timeline_start=cue_start, duration_us=intersection_end - intersection_start,
                    linked_group_id=group, source=_source(asset), provenance="asr",
                    text=" ".join(str(text).split()),
                )
                by_role["subtitle"].clips.append(cue)
                if cue_start != legacy_cue_start:
                    time_changes.append({
                        "clip_id": cue_id, "track_id": "subtitle-s1",
                        "source_id": row["source_id"],
                        "source_in": intersection_start, "source_out": intersection_end,
                        "legacy_timeline_start_us": legacy_cue_start,
                        "timeline_start_us": cue_start,
                        "delta_us": cue_start - legacy_cue_start,
                    })
            raw_cursor += end_us - start_us

        timeline_end_us = max(
            (clip.timeline_start + clip.duration_us for track in tracks for clip in track.clips),
            default=0,
        )
        music_asset_id = options.get("music_asset_id")
        if music_asset_id:
            music = assets.get(music_asset_id)
            if music is None or music["media_type"] != "audio":
                raise ServiceError(422, "invalid_legacy_plan", "旧计划配乐引用无效")
            source_in, source_out = _asset_range(music)
            if timeline_end_us > 0:
                by_role["music"].clips.append(_new_media_clip(
                    track=by_role["music"], asset=music, source_in=source_in, source_out=source_out,
                    timeline_start=0, clip_id=_stable_id("clip", f"{edit_ref['hash']}:music"),
                    provenance="legacy_edit_plan", volume=0.2, loop=True, duration_us=timeline_end_us,
                ))
        if sum(len(track.clips) for track in tracks) > MAX_CLIPS:
            raise ServiceError(413, "timeline_limit", "Timeline片段数量超过限制")
        has_subtitle_clips = any(track.role == "subtitle" and track.clips for track in tracks)
        metadata = {
            "origin": "legacy_edit_plan", "legacy_edit_plan_ref": edit_ref,
            "fade": bool(options.get("fade", False)),
            "subtitles_requested": subtitles_requested,
            "warnings": metadata_warnings,
            "asr_subtitles_imported": has_subtitle_clips,
            "legacy_frame_allocation": {
                "fps": {"num": _LEGACY_FPS.num, "den": _LEGACY_FPS.den},
                "source_total_us": raw_cursor,
                "legacy_total_frames": legacy_boundaries[-1],
                "migrated_total_frames": allocations[-1]["end_frame"] if allocations else 0,
                "timeline_end_us": timeline_end_us,
            },
            "legacy_time_changes": time_changes,
        }
        if legacy_raw_captions:
            metadata["legacy_subtitles_pending"] = bool(
                subtitles_requested and not has_subtitle_clips
            )
        return Timeline(
            id=timeline_id, project_id=project_id, revision=revision,
            tracks=tracks, metadata=metadata,
        )

    @staticmethod
    def _find_track(timeline: Timeline, track_id: str) -> TimelineTrack:
        track = next((item for item in timeline.tracks if item.id == track_id), None)
        if track is None:
            raise ServiceError(422, "track_not_found", "目标轨道不存在")
        return track

    @staticmethod
    def _find_clip(timeline: Timeline, clip_id: str) -> tuple[TimelineTrack, TimelineClip]:
        for track in timeline.tracks:
            clip = next((item for item in track.clips if item.id == clip_id), None)
            if clip is not None:
                return track, clip
        raise ServiceError(422, "clip_not_found", "片段不存在，请重新选择")

    @staticmethod
    def _editable(clip: TimelineClip) -> None:
        if clip.locked:
            raise ServiceError(409, "clip_locked", "片段已锁定，请先解锁")

    def _linked(
        self, timeline: Timeline, clip: TimelineClip, mode: str,
    ) -> list[TimelineClip]:
        if mode == "current" or not clip.linked_group_id:
            return [clip]
        return [
            item for track in timeline.tracks for item in track.clips
            if item.linked_group_id == clip.linked_group_id
        ]

    def _apply(self, timeline: Timeline, command: Any, assets: dict[str, sqlite3.Row]) -> TimelineChange:
        if isinstance(command, AddClipCommand):
            return self._add(timeline, command, assets)
        track, clip = self._find_clip(timeline, command.clip_id) if command.clip_id else (None, None)
        if isinstance(command, SubtitleCommand):
            return self._subtitle(timeline, command)
        assert track is not None and clip is not None
        self._editable(clip)
        if isinstance(command, TrimClipCommand):
            return self._trim(timeline, track, clip, command)
        if isinstance(command, MoveClipCommand):
            return self._move(timeline, clip, command)
        if isinstance(command, ReorderClipCommand):
            return self._reorder(timeline, track, clip, command)
        if isinstance(command, DeleteClipCommand):
            return self._delete(timeline, clip, command)
        if isinstance(command, ReplaceClipCommand):
            return self._replace(timeline, track, clip, command, assets)
        if isinstance(command, SetAudioCommand):
            return self._set_audio(track, clip, command)
        if isinstance(command, (SetEffectCommand, RemoveEffectCommand, SetKeyframesCommand)):
            return self._effect(track, clip, command)
        if isinstance(command, SetTransitionCommand):
            return self._transition(timeline, track, clip, command)
        raise ServiceError(422, "unsupported_command", "不支持此编辑命令")

    def _add(
        self, timeline: Timeline, command: AddClipCommand, assets: dict[str, sqlite3.Row],
    ) -> TimelineChange:
        track = self._find_track(timeline, command.track_id)
        asset = assets.get(command.asset_id)
        if asset is None:
            raise ServiceError(422, "asset_not_usable", "素材不存在或不属于当前项目")
        if track.role == "video" and asset["media_type"] != "video":
            raise ServiceError(422, "track_asset_mismatch", "视频轨只能加入视频素材")
        if track.role == "music" and asset["media_type"] != "audio":
            raise ServiceError(422, "track_asset_mismatch", "音乐轨只能加入音频素材")
        if track.role not in {"video", "music"}:
            raise ServiceError(422, "track_read_only", "请通过视频联动或字幕命令修改此轨")
        if command.loop and track.role != "music":
            raise ServiceError(422, "invalid_loop", "只有音乐轨片段支持循环")
        default_in, default_out = _asset_range(asset)
        source_in = default_in if command.source_in is None else command.source_in
        source_out = default_out if command.source_out is None else command.source_out
        start = command.timeline_start
        if start is None:
            start = max((item.timeline_start + item.duration_us for item in track.clips), default=0)
        group = _clip_id("link") if track.role == "video" else None
        clip = _new_media_clip(
            track=track, asset=asset, source_in=source_in, source_out=source_out,
            timeline_start=start, linked_group_id=group, loop=command.loop,
        )
        track.clips.append(clip)
        ids = [clip.id]
        if track.role == "video" and _asset_probe(asset).get("has_audio"):
            original = self._find_track(timeline, "audio-original")
            audio = _new_media_clip(
                track=original, asset=asset, source_in=source_in, source_out=source_out,
                timeline_start=start, linked_group_id=group,
            )
            original.clips.append(audio)
            ids.append(audio.id)
        return TimelineChange(command=command.type, clip_ids=ids, summary=f"已加入{track.name}")

    def _trim(
        self, timeline: Timeline, track: TimelineTrack, clip: TimelineClip, command: TrimClipCommand,
    ) -> TimelineChange:
        if track.kind == "subtitle":
            raise ServiceError(422, "invalid_track_command", "字幕裁切必须使用带文字和成片时间的字幕命令")
        source_in = clip.source_in if command.source_in is None else command.source_in
        source_out = clip.source_out if command.source_out is None else command.source_out
        if command.source_in is None and command.source_out is None and command.timeline_end_us is None:
            raise ServiceError(422, "empty_command", "裁切命令没有实际变化")
        linked = self._linked(timeline, clip, command.link_mode)
        for item in linked:
            self._editable(item)
        # Remap source-referenced ASR subtitles against the new selected source range.
        for item in linked:
            if item.track_id == "subtitle-s1":
                continue
            offset = source_duration_to_timeline_us(
                min(item.source_in, source_in), max(item.source_in, source_in), item.playback_rate,
            ) if source_in != item.source_in else 0
            if source_in < item.source_in:
                offset = -offset
            duration = source_duration_to_timeline_us(source_in, source_out, item.playback_rate)
            if item.loop:
                offset = 0  # selected loop source changes, output-local clock does not
                duration = (command.timeline_end_us - item.timeline_start
                            if command.timeline_end_us is not None else item.duration_us)
                if duration <= 0:
                    raise ServiceError(422, "invalid_time_range", "循环片段结束必须晚于开始")
            item.effects = remap_effects(item.effects, offset, duration)
            item.source_in, item.source_out = source_in, source_out
            if not item.loop:
                item.duration_us = source_duration_to_timeline_us(
                    source_in, source_out, item.playback_rate,
                )
        if track.kind == "subtitle" and command.timeline_end_us is not None:
            if command.timeline_end_us <= clip.timeline_start:
                raise ServiceError(422, "invalid_time_range", "字幕结束时间必须晚于开始时间")
            clip.duration_us = command.timeline_end_us - clip.timeline_start
            clip.source_in, clip.source_out = 0, clip.duration_us
            clip.source = clip.asset_id = None
            clip.linked_group_id = None
        elif command.timeline_end_us is not None:
            if not clip.loop or track.role != "music":
                raise ServiceError(422, "invalid_time_range", "只有循环音乐片段可以调整输出长度")
            if command.timeline_end_us <= clip.timeline_start:
                raise ServiceError(422, "invalid_time_range", "结束时间必须晚于开始时间")
            clip.duration_us = command.timeline_end_us - clip.timeline_start
        if command.link_mode == "linked" and clip.linked_group_id:
            group = clip.linked_group_id
            video = next((item for item in linked if item.track_id == "video-v1"), None)
            for cue in list(linked):
                if cue.track_id != "subtitle-s1" or cue.source is None:
                    continue
                new_start = max(source_in, cue.source_in)
                new_end = min(source_out, cue.source_out)
                if new_start >= new_end:
                    for owner in timeline.tracks:
                        owner.clips = [item for item in owner.clips if item.id != cue.id]
                    continue
                cue.timeline_start = clip.timeline_start + new_start - source_in
                cue.source_in, cue.source_out = new_start, new_end
                cue.duration_us = new_end - new_start
        return TimelineChange(
            command=command.type, clip_ids=[item.id for item in linked],
            summary="已裁切片段及其联动轨" if len(linked) > 1 else "已裁切当前片段",
        )

    def _move(self, timeline: Timeline, clip: TimelineClip, command: MoveClipCommand) -> TimelineChange:
        linked = self._linked(timeline, clip, command.link_mode)
        delta = command.timeline_start - clip.timeline_start
        for item in linked:
            self._editable(item)
            if item.timeline_start + delta < 0:
                raise ServiceError(422, "invalid_time_range", "联动片段不能移动到负时间")
        for item in linked:
            item.timeline_start += delta
        return TimelineChange(
            command=command.type, clip_ids=[item.id for item in linked],
            summary="已移动片段；未联动音乐与字幕保持原位",
        )

    def _reorder(
        self, timeline: Timeline, track: TimelineTrack, clip: TimelineClip, command: ReorderClipCommand,
    ) -> TimelineChange:
        if track.kind != "video":
            raise ServiceError(422, "invalid_track_command", "只有视频轨支持排序命令")
        ordered = sorted(track.clips, key=lambda item: (item.timeline_start, item.id))
        ordered = [item for item in ordered if item.id != clip.id]
        index = min(command.target_index, len(ordered))
        ordered.insert(index, clip)
        cursor = 0
        plan: list[tuple[TimelineClip, list[TimelineClip], int]] = []
        for video in ordered:
            delta = cursor - video.timeline_start
            linked = self._linked(timeline, video, "linked")
            if delta != 0:
                for item in linked:
                    self._editable(item)
            plan.append((video, linked, delta))
            cursor += video.duration_us
        changed: list[str] = []
        for video, linked, delta in plan:
            for item in linked:
                item.timeline_start += delta
                changed.append(item.id)
        return TimelineChange(
            command=command.type, clip_ids=list(dict.fromkeys(changed)),
            summary="已按新顺序紧密排列；独立音乐和字幕未移动",
        )

    def _delete(self, timeline: Timeline, clip: TimelineClip, command: DeleteClipCommand) -> TimelineChange:
        linked = self._linked(timeline, clip, command.link_mode)
        for item in linked:
            self._editable(item)
        ids = {item.id for item in linked}
        for track in timeline.tracks:
            track.clips = [item for item in track.clips if item.id not in ids]
        timeline.transitions = [t for t in timeline.transitions
                                if t.from_clip_id not in ids and t.to_clip_id not in ids]
        return TimelineChange(
            command=command.type, clip_ids=list(ids), summary="已删除片段及其联动轨" if len(ids) > 1 else "已删除当前片段",
        )

    def _replace(
        self, timeline: Timeline, track: TimelineTrack, clip: TimelineClip,
        command: ReplaceClipCommand, assets: dict[str, sqlite3.Row],
    ) -> TimelineChange:
        asset = assets.get(command.asset_id)
        if asset is None:
            raise ServiceError(422, "asset_not_usable", "替换素材不存在或不属于当前项目")
        if track.role == "video" and asset["media_type"] != "video":
            raise ServiceError(422, "track_asset_mismatch", "视频片段只能替换为视频")
        if track.role == "music" and asset["media_type"] != "audio":
            raise ServiceError(422, "track_asset_mismatch", "音乐片段只能替换为音频")
        if track.role not in {"video", "music"}:
            raise ServiceError(422, "invalid_track_command", "此轨请使用裁切或替换其联动视频")
        old_duration = clip.source_out - clip.source_in
        default_in, default_out = _asset_range(asset)
        source_in = default_in if command.source_in is None else command.source_in
        source_out = min(default_out, source_in + old_duration) if command.source_out is None else command.source_out
        linked = self._linked(timeline, clip, command.link_mode)
        for item in linked:
            self._editable(item)
        clip.asset_id = asset["asset_id"]
        clip.source = _source(asset)
        clip.source_in, clip.source_out = source_in, source_out
        clip.duration_us = clip.duration_us if clip.loop else source_duration_to_timeline_us(source_in, source_out, clip.playback_rate)
        clip.effects = remap_effects(clip.effects, 0, clip.duration_us)
        clip.provenance = "user"
        detached = False
        if command.link_mode == "current" and track.role == "video" and clip.linked_group_id:
            # A current-only replacement breaks the target's old-source link so
            # later linked trims/moves cannot rewrite the untouched old source
            # audio/subtitle clips.  Other clips keep every field unchanged.
            clip.linked_group_id = None
            detached = True
        ids = [clip.id]
        if command.link_mode == "linked":
            if track.role == "video" and not clip.linked_group_id:
                clip.linked_group_id = _clip_id("link")
            if clip.linked_group_id:
                # Old source subtitles/original audio cannot silently follow different media.
                for owner in timeline.tracks:
                    owner.clips = [item for item in owner.clips if item.id == clip.id or item.linked_group_id != clip.linked_group_id]
            if track.role == "video" and _asset_probe(asset).get("has_audio"):
                original_track = self._find_track(timeline, "audio-original")
                audio = _new_media_clip(
                    track=original_track, asset=asset, source_in=source_in, source_out=source_out,
                    timeline_start=clip.timeline_start, linked_group_id=clip.linked_group_id,
                )
                original_track.clips.append(audio)
                ids.append(audio.id)
        summary = (
            "已仅替换当前片段并解除旧源联动；其他轨保持不变"
            if command.link_mode == "current" and detached
            else "已替换素材；旧源联动字幕/原声未静默沿用"
        )
        return TimelineChange(command=command.type, clip_ids=ids, summary=summary)

    def _subtitle(self, timeline: Timeline, command: SubtitleCommand) -> TimelineChange:
        text = " ".join(command.text.split())
        if not text:
            raise ServiceError(422, "invalid_subtitle", "字幕文字不能为空")
        track = self._find_track(timeline, "subtitle-s1")
        timing_changed = command.timeline_start is not None or command.timeline_end is not None
        if command.clip_id is None:
            if command.timeline_start is None or command.timeline_end is None:
                raise ServiceError(422, "invalid_subtitle", "新字幕需要开始和结束时间")
            start, end = command.timeline_start, command.timeline_end
            if end <= start:
                raise ServiceError(422, "invalid_time_range", "字幕结束时间必须晚于开始时间")
            clip = TimelineClip(
                id=_clip_id("clip"), track_id=track.id, source_in=0, source_out=end - start,
                timeline_start=start, duration_us=end - start, text=text, provenance="user",
                protected_properties=["text", "timeline_start", "source_in", "source_out"],
            )
            track.clips.append(clip)
            return TimelineChange(command=command.type, clip_ids=[clip.id], summary="已添加独立字幕")
        _, clip = self._find_clip(timeline, command.clip_id)
        self._editable(clip)
        if clip.track_id != track.id:
            raise ServiceError(422, "invalid_track_command", "目标不是字幕片段")
        clip.text = text
        if timing_changed:
            if command.timeline_start is None or command.timeline_end is None:
                raise ServiceError(422, "invalid_subtitle", "调整字幕时间必须同时提供开始和结束")
            if command.timeline_end <= command.timeline_start:
                raise ServiceError(422, "invalid_time_range", "字幕结束时间必须晚于开始时间")
            clip.timeline_start = command.timeline_start
            clip.duration_us = command.timeline_end - command.timeline_start
            clip.source_in, clip.source_out = 0, clip.duration_us
            clip.asset_id = clip.source = None
            clip.linked_group_id = None
        return TimelineChange(
            command=command.type, clip_ids=[clip.id],
            summary="字幕改时已解除源联动；改字仍随片段联动" if timing_changed else "已修改字幕文字，保留源联动",
        )

    def _set_audio(
        self, track: TimelineTrack, clip: TimelineClip, command: SetAudioCommand,
    ) -> TimelineChange:
        if track.kind != "audio":
            raise ServiceError(422, "invalid_track_command", "音量命令只接受音频片段")
        if command.volume is not None:
            clip.volume = command.volume
        if command.muted is not None:
            clip.muted = command.muted
        return TimelineChange(command=command.type, clip_ids=[clip.id], summary="已更新音量/静音设置")

    def _effect(self, track: TimelineTrack, clip: TimelineClip, command: Any) -> TimelineChange:
        registry_id = command.effect.registry_id if isinstance(command, SetEffectCommand) else command.registry_id
        old = next((e for e in clip.effects if e.registry_id == registry_id), None)
        if isinstance(command, RemoveEffectCommand):
            clip.effects = [e for e in clip.effects if e.registry_id != registry_id]
        elif isinstance(command, SetEffectCommand):
            # set_effect patches provided static fields; it cannot silently erase
            # existing keyframes (use set_keyframes with [] to explicitly clear).
            effect = command.effect.model_copy(deep=True)
            if old:
                effect.params = {**old.params, **effect.params}
                effect.keyframes = old.keyframes if not effect.keyframes else effect.keyframes
            clip.effects = [e for e in clip.effects if e.registry_id != registry_id] + [effect]
        else:
            if command.property not in DEFAULTS.get(registry_id, {}):
                raise ServiceError(422, "unsupported_dynamic_property", "Registry不支持此动态属性")
            effect = old.model_copy(deep=True) if old else Effect(registry_id=registry_id)
            effect.keyframes = [p for p in effect.keyframes if p.property != command.property] + [
                Keyframe(property=command.property, **p.model_dump()) for p in command.keyframes
            ]
            clip.effects = [e for e in clip.effects if e.registry_id != registry_id] + [effect]
        return TimelineChange(command=command.type, clip_ids=[clip.id],
                              summary=f"已更新 {registry_id}；关键帧使用片段局部播放时间")

    def _transition(
        self, timeline: Timeline, track: TimelineTrack, clip: TimelineClip,
        command: SetTransitionCommand,
    ) -> TimelineChange:
        if track.kind != "video":
            raise ServiceError(422, "invalid_track_command", "画面转场只接受视频片段")
        if command.transition_type in {"fade_in", "fade_out"}:
            if command.to_clip_id is not None:
                raise ServiceError(422, "invalid_transition", "单片渐变不能指定第二片段")
            start = command.start_us
            if start is None:
                start = 0 if command.transition_type == "fade_in" else clip.duration_us - command.duration_us
            if start < 0 or command.duration_us == 0:
                raise ServiceError(422, "invalid_transition", "渐变时长必须大于零且在片段内")
            return self._effect(track, clip, SetEffectCommand(
                type="set_effect", clip_id=clip.id,
                effect=Effect(registry_id=command.transition_type, params={
                    "start_us": start, "duration_us": command.duration_us,
                }),
            ))
        ordered = sorted(track.clips, key=lambda c: (c.timeline_start, c.id))
        index = ordered.index(clip)
        if index + 1 >= len(ordered) or ordered[index + 1].id != command.to_clip_id:
            raise ServiceError(422, "invalid_transition", "请选择紧邻的下一个视频片段")
        second = ordered[index + 1]
        old = next((t for t in timeline.transitions if t.from_clip_id == clip.id), None)
        old_overlap = old.duration_us if old and old.type == "cross_dissolve" else 0
        if second.timeline_start != clip.timeline_start + clip.duration_us - old_overlap:
            raise ServiceError(422, "transition_gap", "转场接缝不能有未声明空隙或重叠")
        if command.transition_type == "hard_cut" and command.duration_us != 0:
            raise ServiceError(422, "invalid_transition", "硬切时长必须为零")
        overlap = command.duration_us if command.transition_type == "cross_dissolve" else 0
        expected_start = clip.duration_us - overlap
        if command.start_us is not None and command.start_us != expected_start:
            raise ServiceError(422, "invalid_transition_position", "相邻转场位置必须位于指定接缝")
        delta = old_overlap - overlap
        old_boundary = second.timeline_start
        affected = {item.id: item for video in ordered[index + 1:]
                    for item in self._linked(timeline, video, "linked")}
        if command.ripple_mode == "all_downstream":
            affected.update({item.id: item for owner in timeline.tracks for item in owner.clips
                             if item.timeline_start >= old_boundary})
        time_changes = []
        self._editable(second)
        for item in affected.values():
            if delta:
                self._editable(item)
                time_changes.append({"clip_id": item.id, "before_us": item.timeline_start,
                                     "after_us": item.timeline_start + delta})
                item.timeline_start += delta
        timeline.transitions = [t for t in timeline.transitions if t.from_clip_id != clip.id]
        timeline.transitions.append(Transition(
            id=old.id if old else _stable_id("transition", f"{clip.id}:{second.id}"), from_clip_id=clip.id,
            to_clip_id=second.id, type=command.transition_type, duration_us=command.duration_us,
        ))
        return TimelineChange(
            command=command.type, clip_ids=[clip.id, *affected],
            summary=f"{command.transition_type}；下游位移 {delta / 1e6:+.3f}s；"
                    + ("独立音频/字幕保持原位" if command.ripple_mode == "linked" else "包含下游独立音频/字幕"),
            time_changes=time_changes,
        )

    def preview_commands(
        self, owner_id: str, project_id: str, request: TimelineCommandRequest,
    ) -> TimelineCommandPreview:
        with self.database.read() as connection:
            project = self._project(connection, owner_id, project_id)
            state = self._state(project)
            if not state.get("active_timeline_ref"):
                raise ServiceError(409, "timeline_not_initialized", "请先打开Timeline")
            timeline = self._load_ref(connection, project_id, state["active_timeline_ref"])
            if timeline.id != request.timeline_id or timeline.revision != request.expected_revision:
                raise ServiceError(409, "revision_conflict", "预览命令已过期", current_revision=timeline.revision)
            if request.authorization_refs or any(c.type in {"undo", "redo"} for c in request.commands):
                raise ServiceError(422, "invalid_preview", "预检不执行历史或消费授权")
            candidate, changes, _ = self._prepare_candidate(
                timeline, request.commands, self._assets(connection, owner_id, project_id),
                origin="manual", actor_id=f"user:{owner_id}",
            )
            return TimelineCommandPreview(base_revision=timeline.revision, timeline=candidate, changes=changes)

    def validate(self, timeline: Timeline, assets: dict[str, sqlite3.Row]) -> None:
        track_ids = [track.id for track in timeline.tracks]
        if len(track_ids) != len(set(track_ids)):
            raise ServiceError(422, "invalid_timeline", "轨道ID必须唯一")
        clips = [(track, clip) for track in timeline.tracks for clip in track.clips]
        if len(clips) > MAX_CLIPS:
            raise ServiceError(413, "timeline_limit", "Timeline片段数量超过限制")
        if sum(len(e.keyframes) for _, c in clips for e in c.effects) > 4096:
            raise ServiceError(413, "keyframe_limit", "Timeline关键帧总数最多4096")
        ids = [clip.id for _, clip in clips]
        if len(ids) != len(set(ids)):
            raise ServiceError(422, "invalid_timeline", "Clip ID必须全局唯一")
        for track, clip in clips:
            for effect in clip.effects:
                allowed = (
                    (effect.registry_id == "volume" and track.kind == "audio")
                    or (effect.registry_id == "transform" and track.kind == "video")
                    or (effect.registry_id in {"fade_in", "fade_out"} and track.kind in {"audio", "video"})
                )
                if not allowed:
                    raise ServiceError(422, "effect_track_mismatch", "效果与轨道类型不匹配")
                if effect.registry_id.startswith("fade_"):
                    params = defaults(effect)
                    duration = int(params["duration_us"])
                    if params["start_us"] + duration > clip.duration_us:
                        raise ServiceError(422, "invalid_fade", "渐变需位于片段内部")
                    if track.kind == "video" and frame_index(duration, timeline.fps) < 1:
                        raise ServiceError(422, "invalid_fade", "视频渐变须至少一帧")
                    if track.kind == "audio" and duration * timeline.audio_sample_rate < 1_000_000:
                        raise ServiceError(422, "invalid_fade", "音频渐变须至少覆盖一个采样间隔")
            if clip.track_id != track.id:
                raise ServiceError(422, "invalid_timeline", "Clip track_id与所属轨道不一致")
            if clip.loop and track.role != "music":
                raise ServiceError(422, "invalid_loop", "只有音乐轨片段支持循环")
            if clip.timeline_start + clip.duration_us > MAX_TIMELINE_US:
                raise ServiceError(413, "timeline_limit", "Timeline超过两小时限制")
            if track.kind == "subtitle":
                if not clip.text or not clip.text.strip():
                    raise ServiceError(422, "invalid_subtitle", "字幕必须有文字")
                if clip.source is not None:
                    asset = assets.get(clip.asset_id or "")
                    if asset is None or asset["content_hash"] != clip.source.content_hash:
                        raise ServiceError(422, "asset_not_usable", "字幕源引用无效")
                continue
            if clip.text is not None:
                raise ServiceError(422, "invalid_timeline", "非字幕轨不能包含字幕文字")
            asset = assets.get(clip.asset_id or "")
            if asset is None or clip.source is None:
                raise ServiceError(422, "asset_not_usable", "媒体片段必须引用项目内Asset")
            if clip.source.content_hash != asset["content_hash"] or clip.source.asset_id != asset["asset_id"]:
                raise ServiceError(422, "asset_changed", "素材内容与冻结引用不一致")
            source_start, source_end = _asset_range(asset)
            if not source_start <= clip.source_in < clip.source_out <= source_end:
                raise ServiceError(422, "source_out_of_range", "片段源区间超出素材可剪范围")
            if track.role == "video" and asset["media_type"] != "video":
                raise ServiceError(422, "track_asset_mismatch", "视频轨引用了非视频素材")
            if track.role == "music" and asset["media_type"] != "audio":
                raise ServiceError(422, "track_asset_mismatch", "音乐轨引用了非音频素材")
            if track.role == "original" and (
                asset["media_type"] != "video" or not _asset_probe(asset).get("has_audio")
            ):
                raise ServiceError(422, "track_asset_mismatch", "原声轨需要含音频的视频Asset")
        transition_pairs: dict[tuple[str, str], Transition] = {}
        consumed: dict[str, int] = {}
        transition_ids: set[str] = set()
        for transition in timeline.transitions:
            if transition.id in transition_ids or transition.parameters:
                raise ServiceError(422, "invalid_transition", "转场ID重复或包含未知参数")
            transition_ids.add(transition.id)
            pair = (transition.from_clip_id, transition.to_clip_id)
            if pair in transition_pairs:
                raise ServiceError(422, "invalid_transition", "同一接缝只能有一个转场")
            transition_pairs[pair] = transition
            first_track, first = self._find_clip(timeline, pair[0])
            second_track, second = self._find_clip(timeline, pair[1])
            ordered = sorted(first_track.clips, key=lambda c: (c.timeline_start, c.id))
            if first_track.kind != "video" or first_track.id != second_track.id or (
                ordered.index(first) + 1 >= len(ordered)
                or ordered[ordered.index(first) + 1].id != second.id
            ):
                raise ServiceError(422, "invalid_transition", "转场只支持同一视频轨相邻片段")
            duration = transition.duration_us
            if transition.type == "hard_cut":
                if duration:
                    raise ServiceError(422, "invalid_transition", "硬切时长必须为零")
            elif duration <= 0 or frame_index(duration, timeline.fps) < 1:
                raise ServiceError(422, "invalid_transition", "转场须至少一帧")
            overlap = duration if transition.type == "cross_dissolve" else 0
            if second.timeline_start != first.timeline_start + first.duration_us - overlap:
                raise ServiceError(422, "transition_timing", "转场位置与显式重叠不一致")
            for item in (first, second):
                consumed[item.id] = consumed.get(item.id, 0) + duration
                if duration and consumed[item.id] >= item.duration_us:
                    raise ServiceError(422, "transition_too_long", "相邻转场总长必须短于片段")
        for track in timeline.tracks:
            if track.kind != "video":
                continue
            ordered = sorted(track.clips, key=lambda item: (item.timeline_start, item.id))
            for previous, current in zip(ordered, ordered[1:]):
                transition = transition_pairs.get((previous.id, current.id))
                if transition and transition.type == "cross_dissolve":
                    continue
                if current.timeline_start < previous.timeline_start + previous.duration_us:
                    raise ServiceError(422, "clip_overlap", "同一视频轨不允许重叠；多层合成属于后续单元")
                _, previous_frame_end = quantized_clip_frames(previous, timeline.fps)
                current_frame_start, _ = quantized_clip_frames(current, timeline.fps)
                if current_frame_start < previous_frame_end:
                    raise ServiceError(422, "frame_overlap", "片段按目标帧率量化后会重叠，请调整边界")

    # ------------------------------------------------------------------
    # DU-05 unified command engine helpers
    # ------------------------------------------------------------------

    @staticmethod
    def authorization_fingerprint(
        timeline_id: str, base_revision: int, job_id: str, commands: list[Any],
    ) -> str:
        payloads = [
            command.model_dump(mode="json") if hasattr(command, "model_dump") else command
            for command in commands
        ]
        return hashlib.sha256(_json_dumps({
            "timeline_id": timeline_id, "base_revision": base_revision,
            "job_id": job_id, "commands": payloads,
        }).encode("utf-8")).hexdigest()

    @staticmethod
    def _public_history_entry(item: dict[str, Any]) -> TimelineHistoryEntry | None:
        try:
            return TimelineHistoryEntry.model_validate({
                key: item[key] for key in (
                    "transaction_id", "kind", "actor_id", "summary", "commands",
                    "revision_before", "revision_after", "created_at",
                ) if key in item
            })
        except (ValidationError, KeyError, TypeError, ValueError):
            return None

    def _history(
        self, connection: sqlite3.Connection, project_id: str,
        timeline: Timeline, state: dict[str, Any],
    ) -> TimelineHistoryResponse:
        undo_raw = state.get("timeline_undo_stack")
        redo_raw = state.get("timeline_redo_stack")
        undo = [
            entry for entry in (
                self._public_history_entry(item) for item in (
                    undo_raw if isinstance(undo_raw, list) else []
                ) if isinstance(item, dict)
            ) if entry is not None
        ]
        redo = [
            entry for entry in (
                self._public_history_entry(item) for item in (
                    redo_raw if isinstance(redo_raw, list) else []
                ) if isinstance(item, dict)
            ) if entry is not None
        ]
        rows = connection.execute(
            "SELECT payload_json, created_at FROM project_documents "
            "WHERE project_id = ? AND kind = 'timeline_command' "
            "ORDER BY revision DESC LIMIT 50", (project_id,),
        ).fetchall()
        transactions: list[TimelineHistoryEntry] = []
        for row in rows:
            try:
                payload = _json_loads(row["payload_json"])
            except (ValueError, TypeError):
                continue
            if not isinstance(payload, dict):
                continue
            kind = payload.get("kind")
            if kind not in _EXPORT_KINDS:
                kind = "manual"
            response = payload.get("response") if isinstance(payload.get("response"), dict) else {}
            changes = response.get("changes") if isinstance(response.get("changes"), list) else []
            fallback_summary = "；".join(
                str(change.get("summary", "")) for change in changes
                if isinstance(change, dict) and change.get("summary")
            )
            commands = payload.get("commands")
            if not isinstance(commands, list) or not all(isinstance(item, str) for item in commands):
                commands = []
            created_at = payload.get("created_at") or row["created_at"]
            try:
                transactions.append(TimelineHistoryEntry(
                    transaction_id=str(payload.get("transaction_id") or f"tx-{row['revision']}"),
                    kind=kind,
                    actor_id=str(payload.get("actor_id") or ""),
                    summary=str(payload.get("summary") or fallback_summary),
                    commands=commands,
                    revision_before=int(payload.get("expected_revision") or max(1, int(payload.get("new_revision") or 2) - 1)),
                    revision_after=int(payload.get("new_revision") or max(1, int(payload.get("expected_revision") or 1) + 1)),
                    created_at=created_at,
                ))
            except (ValidationError, TypeError, ValueError):
                continue
        return TimelineHistoryResponse(
            timeline_id=timeline.id, revision=timeline.revision,
            can_undo=bool(undo), can_redo=bool(redo),
            undo_stack=undo, redo_stack=redo, transactions=transactions,
        )

    def history(self, owner_id: str, project_id: str) -> TimelineHistoryResponse:
        with self.database.read() as connection:
            project = self._project(connection, owner_id, project_id)
            state = self._state(project)
            ref = state.get("active_timeline_ref")
            if not ref:
                raise ServiceError(409, "timeline_not_initialized", "请先打开并初始化Timeline")
            timeline = self._load_ref(connection, project_id, ref)
            return self._history(connection, project_id, timeline, state)

    def _invalidate_waiting_proposals(
        self, connection: sqlite3.Connection, owner_id: str, project_id: str,
        now: str, current_revision: int, *, exclude_job_id: str | None = None,
    ) -> None:
        rows = connection.execute(
            "SELECT * FROM jobs WHERE project_id = ? AND owner_id = ? "
            "AND type = 'agent_edit' AND status = 'waiting_approval'",
            (project_id, owner_id),
        ).fetchall()
        for row in rows:
            if exclude_job_id is not None and row["job_id"] == exclude_job_id:
                continue
            connection.execute(
                "UPDATE jobs SET status = 'cancelled', cancel_requested = 1, "
                "result_json = NULL, error_code = 'proposal_stale', error_message = ?, "
                "finished_at = ?, lease_owner = NULL, lease_expires_at = NULL, "
                "heartbeat_at = NULL, updated_at = ? "
                "WHERE job_id = ? AND status = 'waiting_approval'",
                ("时间轴已变化，待批准的Agent提案已失效", now, now, row["job_id"]),
            )
            updated = connection.execute(
                "SELECT * FROM jobs WHERE job_id = ?", (row["job_id"],),
            ).fetchone()
            self.jobs._event(
                connection, updated, stage="agent_edit", action="invalidated",
                status="cancelled",
                payload={"reason": "timeline_changed", "current_revision": current_revision},
            )

    def validate_context(
        self, connection: sqlite3.Connection, owner_id: str, project: sqlite3.Row,
        timeline: Timeline, context: AgentContext,
    ) -> None:
        project_id = project["project_id"]
        if context.project_id != project_id:
            raise ServiceError(422, "context_invalid", "上下文项目与当前项目不一致")
        server_stage = project["active_stage"]
        if context.active_stage != server_stage:
            raise ServiceError(
                409, "context_stale", "项目阶段已变化，请重新确认 AI 上下文",
                details={"field": "active_stage", "current": server_stage},
            )
        if context.timeline_revision != timeline.revision:
            raise ServiceError(
                409, "context_stale", "Timeline已变化，请重新选择 AI 上下文",
                current_revision=timeline.revision,
                details={"field": "timeline_revision", "current_revision": timeline.revision},
            )
        tracks = {track.id: track for track in timeline.tracks}
        clips = {clip.id: clip for track in timeline.tracks for clip in track.clips}
        if context.selected_track_id is not None and context.selected_track_id not in tracks:
            raise ServiceError(
                409, "context_stale", "选中的轨道已不存在，请重新选择",
                details={"field": "selected_track_id", "missing": [context.selected_track_id]},
            )
        missing_clips = [clip_id for clip_id in context.selected_clip_ids if clip_id not in clips]
        if missing_clips:
            raise ServiceError(
                409, "context_stale", "选中的片段已不存在，请重新选择",
                details={"field": "selected_clip_ids", "missing": missing_clips},
            )
        if context.explicit_references:
            asset_ids = set(self._assets(connection, owner_id, project_id))
            missing_refs = [
                ref for ref in context.explicit_references
                if ref not in clips and ref not in tracks and ref not in asset_ids
            ]
            if missing_refs:
                raise ServiceError(
                    409, "context_stale", "上下文引用的对象已不存在，请移除或重选",
                    details={"field": "explicit_references", "missing": missing_refs},
                )

    def _prepare_candidate(
        self, timeline: Timeline, commands: list[Any],
        assets: dict[str, sqlite3.Row], *, origin: str, actor_id: str,
    ) -> tuple[Timeline, list[TimelineChange], list[dict[str, Any]]]:
        before_by_id = {
            clip.id: clip for track in timeline.tracks for clip in track.clips
        }
        candidate = timeline.model_copy(deep=True)
        changes: list[TimelineChange] = []
        try:
            for command in commands:
                command_before = {c.id: c.model_copy(deep=True) for t in candidate.tracks for c in t.clips}
                change = self._apply(candidate, command, assets)
                for owner in candidate.tracks:
                    for changed in owner.clips:
                        old = command_before.get(changed.id)
                        if old is not None and old.effects != changed.effects:
                            change.property_changes.append({
                                "clip_id": changed.id, "property": "effects",
                                "before": [e.model_dump(mode="json") for e in old.effects],
                                "after": [e.model_dump(mode="json") for e in changed.effects],
                            })
                changes.append(change)
            candidate.revision = timeline.revision + 1
            if origin == "agent":
                for track in candidate.tracks:
                    for clip in track.clips:
                        if clip.id not in before_by_id:
                            clip.protected_properties = []
            candidate.metadata = {
                **deepcopy(candidate.metadata), "last_actor_id": actor_id,
                "last_command_count": len(commands),
            }
            # Revalidate the complete candidate; no earlier command can leak if a later one fails.
            candidate = Timeline.model_validate(candidate.model_dump(mode="json"))
            after_by_id = {
                clip.id: clip for track in candidate.tracks for clip in track.clips
            }
            conflicts: list[dict[str, Any]] = []
            if origin == "manual":
                for track in candidate.tracks:
                    for clip in track.clips:
                        before = before_by_id.get(clip.id)
                        new_clip = before is None
                        if before is None:
                            # Explicit manual effects on an object created in
                            # this same batch are user work too. Do not blanket
                            # protect new media source/time fields.
                            before = clip.model_copy(deep=True)
                            before.effects = []
                        protected = list(clip.protected_properties)
                        added: list[str] = []
                        for prop in PROTECTED_PROPERTIES:
                            if prop in {"audio_gain_policy", "visual_opacity_policy"} or prop.startswith("effective."):
                                continue  # policies are derived, not blanket manual field locks
                            if new_clip and not prop.startswith(("effects.", "keyframes.")) and prop != "transition":
                                continue
                            if _clip_field(before, prop, timeline) == _clip_field(clip, prop, candidate):
                                continue
                            # For ordinary clips duration is derived from the source
                            # range; only looping music has an independent output
                            # duration that must be protected whenever it changes.
                            if (
                                prop == "duration_us"
                                and not clip.loop
                                and (
                                    before.source_in != clip.source_in
                                    or before.source_out != clip.source_out
                                )
                            ):
                                continue
                            if prop not in protected and prop not in added:
                                added.append(prop)
                        if added:
                            clip.protected_properties = sorted(set(protected).union(added))
                candidate = Timeline.model_validate(candidate.model_dump(mode="json"))
            else:
                for before in before_by_id.values():
                    after = after_by_id.get(before.id)
                    protected = set(before.protected_properties)
                    # Physical equivalence: an alternate gain/fade representation
                    # must not bypass a manually protected scalar or curve.
                    if after is not None:
                        gain_fields = {"effects.volume.gain", "keyframes.volume.gain"}
                        changed_gain = any(_clip_field(before, p, timeline) != _clip_field(after, p, candidate)
                                           for p in gain_fields)
                        changed_static = before.volume != after.volume or before.muted != after.muted
                        if (protected & {"volume", "muted"} and changed_gain) or (
                            protected & gain_fields and changed_static
                        ):
                            protected.add("audio_gain_policy")
                        if protected & ({"volume", "muted"} | gain_fields):
                            old_policy = _clip_field(before, "audio_gain_policy", timeline)
                            new_policy = _clip_field(after, "audio_gain_policy", candidate)
                            if old_policy["linked_transitions"] != new_policy["linked_transitions"]:
                                protected.add("audio_gain_policy")
                        if ("effects.volume.gain" in protected and
                            _clip_field(before, "keyframes.volume.gain", timeline) != _clip_field(after, "keyframes.volume.gain", candidate)
                        ) or ("keyframes.volume.gain" in protected and
                            _clip_field(before, "effects.volume.gain", timeline) != _clip_field(after, "effects.volume.gain", candidate)
                        ):
                            protected.add("audio_gain_policy")
                        audio_fade_fields = {f"effects.{name}.{field}" for name in ("fade_in", "fade_out")
                                             for field in ("start_us", "duration_us")}
                        audio_static_gain = {"volume", "muted"} | gain_fields
                        if protected & (audio_static_gain | audio_fade_fields) and (
                            _is_audio_clip(before, timeline) or _is_audio_clip(after, candidate)
                        ):
                            changed_fade_field = {field for field in audio_fade_fields
                                                  if _clip_field(before, field, timeline) != _clip_field(after, field, candidate)}
                            changed_audio_fade = bool(changed_fade_field)
                            changed_static_gain = changed_static or changed_gain
                            cross_gain_fade = (
                                (changed_audio_fade and bool(protected & audio_static_gain))
                                or (changed_static_gain and bool(protected & audio_fade_fields))
                            )
                            unprotected_fade_change = bool(changed_fade_field - protected) and bool(protected & audio_fade_fields)
                            if cross_gain_fade or unprotected_fade_change:
                                protected.add("audio_gain_policy")
                        for field in DEFAULTS["transform"]:
                            static, animated = f"effects.transform.{field}", f"keyframes.transform.{field}"
                            if (static in protected and _clip_field(before, animated, timeline) != _clip_field(after, animated, candidate)) or (
                                animated in protected and _clip_field(before, static, timeline) != _clip_field(after, static, candidate)
                            ):
                                protected.add(f"effective.transform.{field}")
                        opacity_fields = {"effects.transform.opacity", "keyframes.transform.opacity"}
                        fade_fields = {f"effects.{e}.{p}" for e in ("fade_in", "fade_out")
                                       for p in ("start_us", "duration_us")}
                        changed_fade = any(_clip_field(before, p, timeline) != _clip_field(after, p, candidate)
                                           for p in fade_fields)
                        changed_opacity = any(_clip_field(before, p, timeline) != _clip_field(after, p, candidate)
                                              for p in opacity_fields)
                        if (protected & opacity_fields and changed_fade) or (
                            protected & fade_fields and changed_opacity
                        ):
                            protected.add("visual_opacity_policy")
                        if protected & (opacity_fields | fade_fields | {"transition"}):
                            old_visual = _clip_field(before, "visual_opacity_policy", timeline)
                            new_visual = _clip_field(after, "visual_opacity_policy", candidate)
                            if old_visual != new_visual and (
                                old_visual["transitions"] != new_visual["transitions"]
                                or ("transition" in protected and (changed_opacity or changed_fade))
                            ):
                                protected.add("visual_opacity_policy")
                    for prop in sorted(protected):
                        if prop not in PROTECTED_PROPERTIES:
                            continue
                        old_value = _clip_field(before, prop, timeline)
                        new_value = _REMOVED_VALUE if after is None else _clip_field(after, prop, candidate)
                        if old_value == new_value:
                            continue
                        conflicts.append({
                            "clip_id": before.id, "property": prop,
                            "old_value": old_value, "new_value": new_value,
                            "old_digest": _value_digest(old_value),
                            "new_digest": _value_digest(new_value),
                        })
            self.validate(candidate, assets)
        except ServiceError:
            raise
        except ValidationError as exc:
            if _is_timeline_resource_limit_error(exc):
                raise ServiceError(413, "timeline_limit", "Timeline超过资源上限") from exc
            raise ServiceError(422, "invalid_edit", "编辑参数或结果不合法") from exc
        except ValueError as exc:
            raise ServiceError(422, "invalid_edit", "编辑参数或结果不合法") from exc
        return candidate, changes, conflicts

    def _next_kind_revision(
        self, connection: sqlite3.Connection, project_id: str, kind: str,
    ) -> int:
        return int(connection.execute(
            "SELECT COALESCE(MAX(revision), 0) + 1 FROM project_documents "
            "WHERE project_id = ? AND kind = ?", (project_id, kind),
        ).fetchone()[0])

    def _insert_document(
        self, connection: sqlite3.Connection, owner_id: str, project_id: str,
        kind: str, revision: int, payload: dict[str, Any], now: str,
    ) -> str:
        serialized = _json_dumps(payload)
        payload_hash = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        connection.execute(
            "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, "
            "payload_json, payload_hash, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?)",
            (project_id, owner_id, kind, revision, serialized, payload_hash, now, now),
        )
        return payload_hash

    def _verify_and_consume_authorizations(
        self, connection: sqlite3.Connection, owner_id: str, project_id: str,
        timeline: Timeline, commands: list[Any], job_id: str,
        authorization_refs: list[str], conflicts: list[dict[str, Any]],
        transaction_id: str, actor_id: str, now: str,
    ) -> None:
        if not conflicts:
            if authorization_refs:
                raise ServiceError(409, "authorization_invalid", "没有受保护的变更，不需要也不能消费授权")
            return
        fingerprint = self.authorization_fingerprint(
            timeline.id, timeline.revision, job_id, commands,
        )
        if not authorization_refs:
            raise ServiceError(
                409, "property_protected", "Agent修改了受保护的手动属性，需要逐字段授权",
                details={"conflicts": conflicts},
            )
        if len(authorization_refs) != len(conflicts):
            raise ServiceError(
                409, "authorization_invalid", "授权数量与受保护变更不一致",
                details={"reason": "scope_mismatch", "conflicts": conflicts},
            )
        expected_by_key = {
            (conflict["clip_id"], conflict["property"]): conflict for conflict in conflicts
        }
        matched: set[tuple[str, str]] = set()
        consumption_revision = self._next_kind_revision(connection, project_id, "authorization_consumption")
        for authorization_id in authorization_refs:
            row = connection.execute(
                "SELECT * FROM project_documents WHERE project_id = ? AND owner_id = ? "
                "AND kind = 'authorization' AND json_extract(payload_json, '$.authorization_id') = ? "
                "ORDER BY revision DESC LIMIT 1",
                (project_id, owner_id, authorization_id),
            ).fetchone()
            if row is None:
                raise ServiceError(
                    409, "authorization_invalid", "授权不存在或不属于当前项目",
                    details={"reason": "not_found"},
                )
            record = _json_loads(row["payload_json"])
            if not isinstance(record, dict):
                raise ServiceError(409, "authorization_invalid", "授权记录损坏", details={"reason": "corrupt"})
            key = (record.get("clip_id"), record.get("property"))
            if key in matched:
                raise ServiceError(409, "authorization_invalid", "同一授权不能重复消费", details={"reason": "duplicate"})
            consumed = connection.execute(
                "SELECT 1 FROM project_documents WHERE project_id = ? AND owner_id = ? "
                "AND kind = 'authorization_consumption' "
                "AND json_extract(payload_json, '$.authorization_id') = ? LIMIT 1",
                (project_id, owner_id, authorization_id),
            ).fetchone()
            if consumed is not None:
                raise ServiceError(409, "authorization_invalid", "授权已被消费", details={"reason": "already_consumed"})
            if (
                record.get("owner_id") != owner_id
                or record.get("project_id") != project_id
                or record.get("timeline_id") != timeline.id
                or record.get("base_revision") != timeline.revision
                or record.get("job_id") != job_id
                or record.get("candidate_fingerprint") != fingerprint
                or record.get("status") != "active"
            ):
                raise ServiceError(
                    409, "authorization_invalid", "授权与当前revision、候选或对象不匹配",
                    details={"reason": "binding_mismatch", "authorization_id": authorization_id},
                )
            conflict = expected_by_key.get(key)  # type: ignore[arg-type]
            if conflict is None:
                raise ServiceError(
                    409, "authorization_invalid", "授权覆盖了未列明的对象或属性",
                    details={"reason": "scope_mismatch", "authorization_id": authorization_id},
                )
            if (
                record.get("old_digest") != conflict["old_digest"]
                or record.get("new_digest") != conflict["new_digest"]
            ):
                raise ServiceError(
                    409, "authorization_invalid", "授权的旧/新值摘要与当前变更不一致",
                    details={"reason": "digest_mismatch", "authorization_id": authorization_id},
                )
            matched.add(key)  # type: ignore[arg-type]
            consumption = {
                "schema_version": 1,
                "authorization_id": authorization_id,
                "owner_id": owner_id, "project_id": project_id,
                "timeline_id": timeline.id, "job_id": job_id,
                "clip_id": record.get("clip_id"), "property": record.get("property"),
                "base_revision": timeline.revision,
                "candidate_fingerprint": fingerprint,
                "transaction_id": transaction_id,
                "consumed_revision": timeline.revision + 1,
                "consumed_at": now, "actor_id": actor_id,
            }
            self._insert_document(
                connection, owner_id, project_id, "authorization_consumption",
                consumption_revision, consumption, now,
            )
            consumption_revision += 1
        if matched != set(expected_by_key):
            raise ServiceError(
                409, "authorization_invalid", "授权未覆盖全部受保护变更",
                details={"reason": "incomplete_scope", "conflicts": conflicts},
            )

    def _commit_candidate(
        self, connection: sqlite3.Connection, *, owner_id: str, project_id: str,
        project: sqlite3.Row, state: dict[str, Any], timeline: Timeline,
        before_ref: dict[str, Any], candidate: Timeline, changes: list[TimelineChange],
        kind: str, actor_id: str, idempotency_key: str, request_hash: str,
        command_types: list[str], command_payloads: list[dict[str, Any]],
        authorization_refs: list[str] | None = None, job_id: str | None = None,
        transaction_id: str | None = None,
    ) -> TimelineCommit:
        now = _now_text()
        transaction_id = transaction_id or uuid.uuid4().hex
        project_revision = int(project["project_revision"]) + 1
        self._invalidate_waiting_proposals(
            connection, owner_id, project_id, now, candidate.revision,
            exclude_job_id=job_id,
        )
        new_ref = self._store(connection, owner_id, candidate)
        summary = "；".join(change.summary for change in changes)[:600]
        response = TimelineCommandResponse(
            transaction_id=transaction_id, timeline_id=candidate.id,
            new_revision=candidate.revision, project_revision=project_revision,
            changes=changes, notices=[], timeline=candidate,
        )
        undo_stack = list(state.get("timeline_undo_stack") or [])
        if not isinstance(undo_stack, list):
            undo_stack = []
        entry = {
            "transaction_id": transaction_id, "kind": kind, "actor_id": actor_id,
            "summary": summary, "commands": list(command_types),
            "revision_before": timeline.revision, "revision_after": candidate.revision,
            "created_at": now, "before_ref": before_ref, "after_ref": new_ref,
        }
        undo_stack = [*(item for item in undo_stack if isinstance(item, dict)), entry][-_HISTORY_LIMIT:]
        redo_stack: list[dict[str, Any]] = []
        receipt: dict[str, Any] = {
            "schema_version": 2, "transaction_id": transaction_id, "kind": kind,
            "origin": "agent" if kind == "agent" else "gui",
            "actor_id": actor_id, "owner_id": owner_id,
            "idempotency_key": idempotency_key, "request_hash": request_hash,
            "expected_revision": timeline.revision, "new_revision": candidate.revision,
            "commands": list(command_types), "command_payloads": list(command_payloads),
            "changes": [change.model_dump(mode="json") for change in changes],
            "summary": summary, "before_ref": before_ref, "after_ref": new_ref,
            "authorization_refs": list(authorization_refs or []),
            "job_id": job_id, "created_at": now,
            "response": response.model_dump(mode="json"),
        }
        receipt_revision = candidate.revision
        self._insert_document(
            connection, owner_id, project_id, "timeline_command",
            receipt_revision, receipt, now,
        )
        state_changes = {
            "active_timeline_id": candidate.id, "active_timeline_ref": new_ref,
            "render_input_hash": None, "render_job_id": None,
            "timeline_undo_stack": undo_stack, "timeline_redo_stack": redo_stack,
            "last_timeline_transaction_id": transaction_id,
            "last_timeline_actor_id": actor_id,
        }
        updated = self.projects._commit_index_and_state(
            connection, project, name=project["name"], active_stage=project["active_stage"],
            status=project["status"], now=now, state_changes=state_changes,
        )
        assert updated.project_revision == project_revision
        new_state = {**state, **state_changes, "project_revision": project_revision}
        history = self._history(connection, project_id, candidate, new_state)
        final_response = response.model_copy(update={"history": history})
        receipt["response"] = final_response.model_dump(mode="json")
        serialized = _json_dumps(receipt)
        connection.execute(
            "UPDATE project_documents SET payload_json = ?, payload_hash = ?, updated_at = ? "
            "WHERE project_id = ? AND owner_id = ? AND kind = 'timeline_command' AND revision = ?",
            (
                serialized, hashlib.sha256(serialized.encode("utf-8")).hexdigest(),
                now, project_id, owner_id, receipt_revision,
            ),
        )
        return TimelineCommit(
            response=final_response, timeline=candidate, ref=new_ref,
            transaction_id=transaction_id, before_ref=before_ref,
            summary=summary, project_revision=project_revision,
        )

    def prepare_agent_batch(
        self, timeline: Timeline, commands: list[Any], assets: dict[str, sqlite3.Row],
        job_id: str,
    ) -> tuple[Timeline, list[TimelineChange], list[dict[str, Any]], str]:
        actor_id = f"agent:job:{job_id}"
        candidate, changes, conflicts = self._prepare_candidate(
            timeline, commands, assets, origin="agent", actor_id=actor_id,
        )
        fingerprint = self.authorization_fingerprint(
            timeline.id, timeline.revision, job_id, commands,
        )
        return candidate, changes, conflicts, fingerprint

    def commit_agent_in_transaction(
        self, connection: sqlite3.Connection, *, owner_id: str, project_id: str,
        job_id: str, timeline_id: str, expected_revision: int,
        commands: list[Any], authorization_refs: list[str] | None = None,
        request_hash: str | None = None, transaction_id: str | None = None,
    ) -> TimelineCommit:
        """Commit one complete Agent task batch in the caller's write transaction."""
        project = self._project(connection, owner_id, project_id)
        state = self._state(project)
        ref = state.get("active_timeline_ref")
        if not ref:
            raise ServiceError(409, "timeline_not_initialized", "Timeline尚未初始化")
        timeline = self._load_ref(connection, project_id, ref)
        if timeline.id != timeline_id:
            raise ServiceError(409, "timeline_changed", "当前Timeline已更换，请重新加载",
                               current_revision=timeline.revision)
        if timeline.revision != expected_revision:
            raise ServiceError(
                409, "revision_conflict", "Timeline已在Agent运行期间更新，迟到结果未覆盖",
                current_revision=timeline.revision,
                details={"expected_revision": expected_revision, "current_revision": timeline.revision},
            )
        assets = self._assets(connection, owner_id, project_id)
        actor_id = f"agent:job:{job_id}"
        candidate, changes, conflicts = self._prepare_candidate(
            timeline, commands, assets, origin="agent", actor_id=actor_id,
        )
        now = _now_text()
        transaction_id = transaction_id or uuid.uuid4().hex
        refs = list(authorization_refs or [])
        self._verify_and_consume_authorizations(
            connection, owner_id, project_id, timeline, commands, job_id,
            refs, conflicts, transaction_id, actor_id, now,
        )
        return self._commit_candidate(
            connection, owner_id=owner_id, project_id=project_id, project=project,
            state=state, timeline=timeline, before_ref=ref, candidate=candidate,
            changes=changes, kind="agent", actor_id=actor_id,
            idempotency_key=f"agent-task:{job_id}", request_hash=request_hash or "",
            command_types=[command.type for command in commands],
            command_payloads=[command.model_dump(mode="json") for command in commands],
            authorization_refs=refs, job_id=job_id, transaction_id=transaction_id,
        )

    def _execute_history(
        self, connection: sqlite3.Connection, *, owner_id: str, project_id: str,
        project: sqlite3.Row, state: dict[str, Any], timeline: Timeline,
        direction: str, key: str, request_hash: str,
    ) -> TimelineCommit:
        stack_key = "timeline_undo_stack" if direction == "undo" else "timeline_redo_stack"
        other_key = "timeline_redo_stack" if direction == "undo" else "timeline_undo_stack"
        raw_stack = state.get(stack_key)
        stack = [item for item in raw_stack if isinstance(item, dict)] if isinstance(raw_stack, list) else []
        if not stack:
            code = "nothing_to_undo" if direction == "undo" else "nothing_to_redo"
            message = "没有可撤销的编辑" if direction == "undo" else "没有可重做的编辑"
            raise ServiceError(409, code, message)
        entry = stack[-1]
        source_ref = entry.get("before_ref" if direction == "undo" else "after_ref")
        if not isinstance(source_ref, dict) or "revision" not in source_ref or "hash" not in source_ref:
            raise ServiceError(500, "history_invalid", "撤销历史损坏，未执行修改")
        restored = self._load_ref(connection, project_id, source_ref)
        candidate = restored.model_copy(deep=True)
        candidate.revision = timeline.revision + 1
        actor_id = f"user:{owner_id}"
        now = _now_text()
        summary = (
            "已撤销：" if direction == "undo" else "已重做："
        ) + str(entry.get("summary") or entry.get("kind") or "编辑")[:300]
        candidate.metadata = {
            **deepcopy(candidate.metadata), "last_actor_id": actor_id,
            "last_command_count": 1, "last_history_action": direction,
        }
        try:
            candidate = Timeline.model_validate(candidate.model_dump(mode="json"))
            self.validate(candidate, self._assets(connection, owner_id, project_id))
        except ValidationError as exc:
            raise ServiceError(422, "invalid_edit", "撤销/重做结果不合法") from exc
        before_ref = state["active_timeline_ref"]
        transaction_id = uuid.uuid4().hex
        project_revision = int(project["project_revision"]) + 1
        self._invalidate_waiting_proposals(
            connection, owner_id, project_id, now, candidate.revision,
        )
        new_ref = self._store(connection, owner_id, candidate)
        other_raw = state.get(other_key)
        other_stack = [item for item in other_raw if isinstance(item, dict)] if isinstance(other_raw, list) else []
        if direction == "undo":
            new_undo = stack[:-1]
            new_redo = [*other_stack, entry][-_HISTORY_LIMIT:]
        else:
            new_redo = stack[:-1]
            new_undo = [*other_stack, entry][-_HISTORY_LIMIT:]
        changes = [TimelineChange(command=direction, clip_ids=[], summary=summary)]
        response = TimelineCommandResponse(
            transaction_id=transaction_id, timeline_id=candidate.id,
            new_revision=candidate.revision, project_revision=project_revision,
            changes=changes, notices=[], timeline=candidate,
        )
        receipt = {
            "schema_version": 2, "transaction_id": transaction_id, "kind": direction,
            "origin": "gui", "actor_id": actor_id, "owner_id": owner_id,
            "idempotency_key": key, "request_hash": request_hash,
            "expected_revision": timeline.revision, "new_revision": candidate.revision,
            "commands": [direction], "command_payloads": [{"type": direction}],
            "changes": [change.model_dump(mode="json") for change in changes],
            "summary": summary, "before_ref": before_ref, "after_ref": new_ref,
            "authorization_refs": [], "job_id": None, "created_at": now,
            "history_of": entry.get("transaction_id"),
            "response": response.model_dump(mode="json"),
        }
        self._insert_document(
            connection, owner_id, project_id, "timeline_command",
            candidate.revision, receipt, now,
        )
        state_changes = {
            "active_timeline_id": candidate.id, "active_timeline_ref": new_ref,
            "render_input_hash": None, "render_job_id": None,
            "timeline_undo_stack": new_undo, "timeline_redo_stack": new_redo,
            "last_timeline_transaction_id": transaction_id,
            "last_timeline_actor_id": actor_id,
        }
        updated = self.projects._commit_index_and_state(
            connection, project, name=project["name"], active_stage=project["active_stage"],
            status=project["status"], now=now, state_changes=state_changes,
        )
        assert updated.project_revision == project_revision
        new_state = {**state, **state_changes, "project_revision": project_revision}
        history = self._history(connection, project_id, candidate, new_state)
        final_response = response.model_copy(update={"history": history})
        receipt["response"] = final_response.model_dump(mode="json")
        serialized = _json_dumps(receipt)
        connection.execute(
            "UPDATE project_documents SET payload_json = ?, payload_hash = ?, updated_at = ? "
            "WHERE project_id = ? AND owner_id = ? AND kind = 'timeline_command' AND revision = ?",
            (
                serialized, hashlib.sha256(serialized.encode("utf-8")).hexdigest(),
                now, project_id, owner_id, candidate.revision,
            ),
        )
        return TimelineCommit(
            response=final_response, timeline=candidate, ref=new_ref,
            transaction_id=transaction_id, before_ref=before_ref,
            summary=summary, project_revision=project_revision,
        )

    def execute(
        self, owner_id: str, project_id: str, request: TimelineCommandRequest,
    ) -> TimelineCommandResponse:
        key = _idempotency_key(request.idempotency_key)
        assert key is not None
        request_hash = hashlib.sha256(_json_dumps({
            "owner_id": owner_id, "project_id": project_id,
            "request": request.model_dump(mode="json"),
        }).encode("utf-8")).hexdigest()
        with self.database.write(immediate=True) as connection:
            project = self._project(connection, owner_id, project_id)
            existing = connection.execute(
                "SELECT * FROM project_documents WHERE project_id = ? AND owner_id = ? "
                "AND kind = 'timeline_command' AND json_extract(payload_json, '$.idempotency_key') = ? "
                "ORDER BY revision DESC LIMIT 1", (project_id, owner_id, key),
            ).fetchone()
            if existing is not None:
                receipt = _json_loads(existing["payload_json"])
                if receipt.get("request_hash") != request_hash:
                    raise ServiceError(409, "idempotency_conflict", "同一幂等键不能用于不同编辑")
                return TimelineCommandResponse.model_validate(receipt["response"])
            state = self._state(project)
            ref = state.get("active_timeline_ref")
            if not ref:
                raise ServiceError(409, "timeline_not_initialized", "请先打开并初始化Timeline")
            timeline = self._load_ref(connection, project_id, ref)
            if timeline.id != request.timeline_id:
                raise ServiceError(409, "timeline_changed", "当前Timeline已更换，请重新加载")
            if timeline.revision != request.expected_revision:
                raise ServiceError(
                    409, "revision_conflict", "Timeline已在其他请求中更新，草稿未覆盖服务器版本",
                    current_revision=timeline.revision,
                )
            if request.context is not None:
                self.validate_context(connection, owner_id, project, timeline, request.context)
            command_types = [command.type for command in request.commands]
            history_direction = (
                "undo" if "undo" in command_types else "redo" if "redo" in command_types else None
            )
            if history_direction is not None:
                if len(request.commands) != 1:
                    raise ServiceError(422, "undo_exclusive", "撤销/重做必须作为单独命令提交")
                if request.authorization_refs:
                    raise ServiceError(422, "authorization_not_applicable", "撤销/重做不能消费Agent授权")
                result = self._execute_history(
                    connection, owner_id=owner_id, project_id=project_id, project=project,
                    state=state, timeline=timeline, direction=history_direction,
                    key=key, request_hash=request_hash,
                )
                return result.response
            if request.authorization_refs:
                raise ServiceError(422, "authorization_not_applicable", "手动编辑不能消费Agent授权")
            assets = self._assets(connection, owner_id, project_id)
            actor_id = f"user:{owner_id}"
            candidate, changes, _ = self._prepare_candidate(
                timeline, request.commands, assets, origin="manual", actor_id=actor_id,
            )
            result = self._commit_candidate(
                connection, owner_id=owner_id, project_id=project_id, project=project,
                state=state, timeline=timeline, before_ref=ref, candidate=candidate,
                changes=changes, kind="manual", actor_id=actor_id,
                idempotency_key=key, request_hash=request_hash,
                command_types=command_types,
                command_payloads=[command.model_dump(mode="json") for command in request.commands],
            )
            return result.response

    def create_export(
        self, owner_id: str, project_id: str, *, timeline_id: str,
        expected_revision: int, idempotency_key: str,
    ) -> tuple[Any, Any, bool]:
        key = _idempotency_key(idempotency_key)
        assert key is not None
        self.projects.get(owner_id, project_id)
        with self.database.read() as connection:
            existing = connection.execute(
                "SELECT * FROM jobs WHERE project_id = ? AND owner_id = ? "
                "AND type = 'timeline_export' AND idempotency_key = ?",
                (project_id, owner_id, key),
            ).fetchone()
        if existing is not None:
            frozen = _json_loads(existing["input_json"]) if existing["input_json"] else {}
            frozen_timeline = frozen.get("timeline", {}) if isinstance(frozen, dict) else {}
            frozen_ref = frozen.get("timeline_ref", {}) if isinstance(frozen, dict) else {}
            if (
                frozen_timeline.get("id") != timeline_id
                or frozen_ref.get("revision") != expected_revision
            ):
                raise ServiceError(409, "idempotency_conflict", "同一幂等键不能用于不同Timeline导出")
            return self.jobs._response(existing), self.projects.get(owner_id, project_id), False
        current = self.current(owner_id, project_id)
        if current is None:
            raise ServiceError(409, "timeline_not_initialized", "请先创建Timeline")
        timeline, ref, project_revision = current
        if timeline.id != timeline_id:
            raise ServiceError(409, "timeline_changed", "当前Timeline已更换")
        if timeline.revision != expected_revision:
            raise ServiceError(
                409, "revision_conflict", "Timeline已更新，请预览最新版本后导出",
                current_revision=timeline.revision,
            )
        if timeline.metadata.get("legacy_subtitles_pending"):
            raise ServiceError(
                409, "legacy_subtitles_pending",
                "旧计划字幕尚待恢复，请先在素材准备确认开剪，后台会先保存字幕再导出",
            )
        if not any(track.kind == "video" and track.clips for track in timeline.tracks):
            raise ServiceError(422, "empty_timeline", "请先加入至少一个视频片段")
        job_id = uuid.uuid4().hex
        input_data = {
            "timeline_ref": ref,
            "timeline": timeline.model_dump(mode="json"),
            "export_kind": "manual",
        }
        digest = self.jobs.input_digest("timeline_export", input_data)
        job, created = self.jobs.create(
            owner_id=owner_id, project_id=project_id, job_type="timeline_export",
            input_data=input_data, expected_revision=project_revision,
            idempotency_key=idempotency_key,
            state_changes={"render_job_id": job_id, "render_input_hash": digest},
            job_id=job_id,
        )
        return job, self.projects.get(owner_id, project_id), created

    def handlers(self) -> dict[str, Any]:
        from server.timeline_render import TimelineRenderer
        from server.preview import PreviewService
        renderer = TimelineRenderer(self.database, self.projects, self.assets, self.jobs)
        return {"timeline_export": renderer.render, "timeline_preview": PreviewService(self).render}

    def renderer(self) -> Any:
        from server.timeline_render import TimelineRenderer
        return TimelineRenderer(self.database, self.projects, self.assets, self.jobs)


def json_loads_captions(raw: str) -> list[Any]:
    """Read raw caption rows from an immutable legacy plan for validation.

    Malformed rows are intentionally kept so ``validate_captions`` can count
    them as discarded and produce an accurate warning.
    """
    import json
    try:
        payload = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ValueError("invalid raw plan") from exc
    rows = payload.get("captions", []) if isinstance(payload, dict) else []
    if not isinstance(rows, list):
        return []
    return list(rows)
