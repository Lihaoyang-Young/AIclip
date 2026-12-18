"""Versioned Timeline IR v1 and validated manual-edit command contracts.

All persisted/API times are strict integer microseconds. Ranges are half-open;
render-only frame/sample quantization lives in pure functions below so API state
never silently alternates between seconds, milliseconds and frames.
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from server.effects import (
    Effect, CurvePoint, EFFECT_PROPERTIES, POLICY_PROPERTIES, GLOBAL_POLICY_PROPERTIES,
)

TIMEBASE = 1_000_000
MAX_TIMELINE_US = 2 * 60 * 60 * TIMEBASE
MAX_CLIPS = 1_000
StrictMicros = Annotated[int, Field(strict=True, ge=0, le=MAX_TIMELINE_US)]
StrictPositiveMicros = Annotated[int, Field(strict=True, ge=1, le=MAX_TIMELINE_US)]
ObjectId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")]
ContextStage = Literal["planning", "assets", "editing", "delivery"]
ProtectedProperty = Literal[
    "asset_id", "source_in", "source_out", "timeline_start",
    "duration_us", "volume", "muted", "text", "playback_rate", "z_order",
    "effects.transform.scale", "keyframes.transform.scale",
    "effects.transform.position_x", "keyframes.transform.position_x",
    "effects.transform.position_y", "keyframes.transform.position_y",
    "effects.transform.opacity", "keyframes.transform.opacity",
    "effects.transform.crop_left", "keyframes.transform.crop_left",
    "effects.transform.crop_right", "keyframes.transform.crop_right",
    "effects.transform.crop_top", "keyframes.transform.crop_top",
    "effects.transform.crop_bottom", "keyframes.transform.crop_bottom",
    "effects.volume.gain", "keyframes.volume.gain",
    "effects.fade_in.start_us", "effects.fade_in.duration_us",
    "effects.fade_out.start_us", "effects.fade_out.duration_us",
    "effects.ducking.enabled", "effects.ducking.threshold_db", "effects.ducking.ratio",
    "effects.ducking.attack_ms", "effects.ducking.release_ms", "effects.ducking.amount_db",
    "effects.rotate.angle_deg", "keyframes.rotate.angle_deg",
    "effects.color.brightness", "effects.color.contrast", "effects.color.saturation", "effects.color.preset",
    "keyframes.color.brightness", "effects.blur.sigma",
    "transition",
    "audio_gain_policy", "visual_opacity_policy", "audio_master_policy",
    "effective.rotate.angle_deg", "effective.color.brightness",
    "effective.transform.scale", "effective.transform.position_x", "effective.transform.position_y",
    "effective.transform.opacity", "effective.transform.crop_left", "effective.transform.crop_right",
    "effective.transform.crop_top", "effective.transform.crop_bottom",
]
PROTECTED_PROPERTIES: tuple[str, ...] = (
    "asset_id", "source_in", "source_out", "timeline_start",
    "duration_us", "volume", "muted", "text", "playback_rate", "z_order",
) + EFFECT_PROPERTIES + POLICY_PROPERTIES + GLOBAL_POLICY_PROPERTIES
# Exact-scope approval must be able to cover every protected field on every
# clip (MAX_CLIPS * len(PROTECTED_PROPERTIES)); never a blanket grant.
MAX_AUTHORIZATION_GRANTS = MAX_CLIPS * len(PROTECTED_PROPERTIES)


class IRModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Rational(IRModel):
    num: int = Field(strict=True, gt=0)
    den: int = Field(strict=True, gt=0)

    @model_validator(mode="after")
    def _reasonable_rate(self) -> "Rational":
        if self.num > self.den * 100 or self.den > self.num * 100:
            raise ValueError("rational rate must be between 0.01 and 100")
        return self


class Canvas(IRModel):
    width: int = Field(default=1280, strict=True, gt=0, le=3840)
    height: int = Field(default=720, strict=True, gt=0, le=2160)


class SourceReference(IRModel):
    asset_id: ObjectId
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    media_type: Literal["video", "audio"]


class TimelineClip(IRModel):
    id: ObjectId
    asset_id: ObjectId | None = None
    track_id: ObjectId
    source_in: StrictMicros
    source_out: StrictPositiveMicros
    timeline_start: StrictMicros
    duration_us: StrictPositiveMicros
    playback_rate: Rational = Field(default_factory=lambda: Rational(num=1, den=1))
    effects: list[Effect] = Field(default_factory=list, max_length=4)
    linked_group_id: ObjectId | None = None
    protected_properties: list[str] = Field(default_factory=list, max_length=64)
    locked: bool = False
    reason: str = Field(default="", max_length=2000)
    source: SourceReference | None = None
    provenance: Literal["legacy_edit_plan", "asr", "user"] = "user"
    text: str | None = Field(default=None, max_length=2000)
    volume: float = Field(default=1.0, strict=True, ge=0, le=4)
    muted: bool = False
    loop: bool = False

    @model_validator(mode="after")
    def _valid_ranges_and_rate_mapping(self) -> "TimelineClip":
        if self.source_out <= self.source_in:
            raise ValueError("source range must be non-empty and half-open")
        if self.text is not None and ("\x00" in self.text or not self.text.strip()):
            raise ValueError("subtitle text must be non-empty and contain no NUL")
        if self.source is not None and self.asset_id != self.source.asset_id:
            raise ValueError("asset_id and source reference must match")
        expected = source_duration_to_timeline_us(
            self.source_in, self.source_out, self.playback_rate,
        )
        if not self.loop and self.duration_us != expected:
            raise ValueError("duration_us does not match source range and playback_rate")
        if self.loop and self.duration_us < 1:
            raise ValueError("looping clip duration must be positive")
        if self.timeline_start + self.duration_us > MAX_TIMELINE_US:
            raise ValueError("clip exceeds the two-hour Timeline limit")
        if len(set(self.protected_properties)) != len(self.protected_properties):
            raise ValueError("protected_properties must be unique")
        if len({e.registry_id for e in self.effects}) != len(self.effects):
            raise ValueError("effect registry ids must be unique per clip")
        for effect in self.effects:
            if any(point.time_us > self.duration_us for point in effect.keyframes):
                raise ValueError("keyframe time exceeds Clip local duration")
        return self


TrackKind = Literal["video", "audio", "subtitle"]
TrackRole = Literal["video", "original", "music", "subtitle"]
LinkMode = Literal["linked", "current"]


class TimelineTrack(IRModel):
    id: ObjectId
    kind: TrackKind
    role: TrackRole
    name: str = Field(min_length=1, max_length=80)
    z_order: int = Field(default=0, strict=True, ge=0, le=100)
    clips: list[TimelineClip] = Field(default_factory=list, max_length=MAX_CLIPS)

    @model_validator(mode="after")
    def _role_matches_kind(self) -> "TimelineTrack":
        expected = {"video": "video", "original": "audio", "music": "audio", "subtitle": "subtitle"}
        if expected[self.role] != self.kind:
            raise ValueError("track role and kind do not match")
        return self


class Transition(IRModel):

    id: ObjectId
    from_clip_id: ObjectId
    to_clip_id: ObjectId
    type: Literal[
        "hard_cut", "fade_black", "cross_dissolve", "fade_white", "slide_left",
        "wipe_left", "zoom_in", "blur",
    ]
    duration_us: StrictMicros
    parameters: dict[str, Any] = Field(default_factory=dict)


class AudioMaster(IRModel):
    normalization: Literal["off", "normalize"] = "off"


class Timeline(IRModel):
    schema_version: Literal[1] = 1
    id: ObjectId
    project_id: ObjectId
    revision: int = Field(strict=True, ge=1)
    timebase: Literal[1_000_000] = TIMEBASE
    fps: Rational = Field(default_factory=lambda: Rational(num=30, den=1))
    canvas: Canvas = Field(default_factory=Canvas)
    audio_sample_rate: int = Field(default=48_000, strict=True, ge=8_000, le=192_000)
    tracks: list[TimelineTrack] = Field(min_length=4, max_length=16)
    transitions: list[Transition] = Field(default_factory=list)
    duration_us: StrictMicros = 0
    metadata: dict[str, Any] = Field(default_factory=dict)
    audio_master: AudioMaster = Field(default_factory=AudioMaster)
    protected_properties: list[Literal["audio_master_policy"]] = Field(default_factory=list, max_length=1)

    @model_validator(mode="after")
    def _duration_is_derived(self) -> "Timeline":
        self.duration_us = max(
            (clip.timeline_start + clip.duration_us for track in self.tracks for clip in track.clips),
            default=0,
        )
        if len(set(self.protected_properties)) != len(self.protected_properties):
            raise ValueError("timeline protected_properties must be unique")
        return self


class TimeRange(IRModel):
    start_us: StrictMicros
    end_us: StrictPositiveMicros

    @model_validator(mode="after")
    def _non_empty(self) -> "TimeRange":
        if self.end_us <= self.start_us:
            raise ValueError("time range must be non-empty and half-open")
        return self


class AgentContext(IRModel):
    """Visible, removable context chips frozen into an Agent task.

    Server re-reads ownership/stage/revision/object existence and rejects a
    stale or removed reference instead of guessing a replacement.
    """

    project_id: ObjectId
    active_stage: ContextStage
    timeline_revision: int = Field(strict=True, ge=1)
    playhead_us: StrictMicros = 0
    selected_clip_ids: list[ObjectId] = Field(default_factory=list, max_length=50)
    selected_track_id: ObjectId | None = None
    selected_time_range: TimeRange | None = None
    explicit_references: list[ObjectId] = Field(default_factory=list, max_length=50)

    @field_validator("selected_clip_ids", "explicit_references")
    @classmethod
    def _unique_ids(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("context ids must be unique")
        return value


class TimelineHistoryEntry(IRModel):
    transaction_id: str
    kind: Literal["manual", "agent", "undo", "redo", "recovery"]
    actor_id: str
    summary: str = ""
    commands: list[str] = Field(default_factory=list)
    revision_before: int = Field(strict=True, ge=1)
    revision_after: int = Field(strict=True, ge=1)
    created_at: datetime


class TimelineHistoryResponse(IRModel):
    timeline_id: ObjectId
    revision: int = Field(strict=True, ge=1)
    can_undo: bool
    can_redo: bool
    undo_stack: list[TimelineHistoryEntry] = Field(default_factory=list)
    redo_stack: list[TimelineHistoryEntry] = Field(default_factory=list)
    transactions: list[TimelineHistoryEntry] = Field(default_factory=list)


class TimelineEnvelope(IRModel):
    timeline: Timeline
    project_revision: int = Field(strict=True, ge=1)
    migrated: bool = False
    history: TimelineHistoryResponse | None = None


class TrimClipCommand(IRModel):
    type: Literal["trim_clip"]
    clip_id: ObjectId
    source_in: StrictMicros | None = None
    source_out: StrictPositiveMicros | None = None
    timeline_end_us: StrictPositiveMicros | None = None
    link_mode: LinkMode = "linked"


class MoveClipCommand(IRModel):
    type: Literal["move_clip"]
    clip_id: ObjectId
    timeline_start: StrictMicros
    link_mode: LinkMode = "linked"


class ReorderClipCommand(IRModel):
    type: Literal["reorder_clip"]
    clip_id: ObjectId
    target_index: int = Field(strict=True, ge=0, le=MAX_CLIPS - 1)


class DeleteClipCommand(IRModel):
    type: Literal["delete_clip"]
    clip_id: ObjectId
    link_mode: LinkMode = "linked"


class ReplaceClipCommand(IRModel):
    type: Literal["replace_clip"]
    clip_id: ObjectId
    asset_id: ObjectId
    source_in: StrictMicros | None = None
    source_out: StrictPositiveMicros | None = None
    link_mode: LinkMode = "linked"


class AddClipCommand(IRModel):
    type: Literal["add_clip"]
    track_id: ObjectId
    asset_id: ObjectId
    source_in: StrictMicros | None = None
    source_out: StrictPositiveMicros | None = None
    timeline_start: StrictMicros | None = None
    loop: bool = False
    audio_mode: Literal["linked", "muted", "none"] = "linked"


class SubtitleCommand(IRModel):
    type: Literal["subtitle"]
    clip_id: ObjectId | None = None
    text: str = Field(min_length=1, max_length=2000)
    timeline_start: StrictMicros | None = None
    timeline_end: StrictPositiveMicros | None = None


class SetAudioCommand(IRModel):
    type: Literal["set_audio"]
    clip_id: ObjectId
    volume: float | None = Field(default=None, strict=True, ge=0, le=4)
    muted: bool | None = None

    @model_validator(mode="after")
    def _one_change(self) -> "SetAudioCommand":
        if self.volume is None and self.muted is None:
            raise ValueError("set_audio requires volume or muted")
        return self


class SetAudioMasterCommand(IRModel):
    type: Literal["set_audio_master"]
    normalization: Literal["off", "normalize"]


class UndoCommand(IRModel):
    type: Literal["undo"]


class RedoCommand(IRModel):
    type: Literal["redo"]


class SetEffectCommand(IRModel):
    type: Literal["set_effect"]
    clip_id: ObjectId
    effect: Effect


class RemoveEffectCommand(IRModel):
    type: Literal["remove_effect"]
    clip_id: ObjectId
    registry_id: Literal["transform", "volume", "fade_in", "fade_out", "ducking", "rotate", "color", "blur"]


class SetKeyframesCommand(IRModel):
    type: Literal["set_keyframes"]
    clip_id: ObjectId
    registry_id: Literal["transform", "volume", "rotate", "color"]
    property: str = Field(min_length=1, max_length=40)
    keyframes: list[CurvePoint] = Field(max_length=100)


class SetTransitionCommand(IRModel):
    type: Literal["set_transition"]
    clip_id: ObjectId
    to_clip_id: ObjectId | None = None
    transition_type: Literal[
        "hard_cut", "fade_in", "fade_out", "fade_black", "cross_dissolve",
        "fade_white", "slide_left", "wipe_left", "zoom_in", "blur",
    ]
    duration_us: StrictMicros
    start_us: StrictMicros | None = None
    ripple_mode: Literal["linked", "all_downstream"] = "linked"


class SetPlaybackRateCommand(IRModel):
    type: Literal["set_playback_rate"]
    clip_id: ObjectId
    playback_rate: Rational
    link_mode: LinkMode = "linked"

    @model_validator(mode="after")
    def supported_rate(self) -> "SetPlaybackRateCommand":
        num, den = self.playback_rate.num, self.playback_rate.den
        if 4 * num < den or num > 4 * den:
            raise ValueError("DU08 playback rate must be between 0.25 and 4")
        return self


class AddVideoTrackCommand(IRModel):
    type: Literal["add_video_track"]
    name: str | None = Field(default=None, min_length=1, max_length=80)
    z_order: int | None = Field(default=None, strict=True, ge=0, le=100)


class SetTrackLayerCommand(IRModel):
    type: Literal["set_track_layer"]
    clip_id: ObjectId
    z_order: int = Field(strict=True, ge=0, le=100)


AgentCommand = Annotated[
    TrimClipCommand | MoveClipCommand | ReorderClipCommand | DeleteClipCommand
    | ReplaceClipCommand | AddClipCommand | SubtitleCommand | SetAudioCommand
    | SetEffectCommand | RemoveEffectCommand | SetKeyframesCommand | SetTransitionCommand
    | SetAudioMasterCommand | SetPlaybackRateCommand | SetTrackLayerCommand,
    Field(discriminator="type"),
]
TimelineCommand = Annotated[
    TrimClipCommand | MoveClipCommand | ReorderClipCommand | DeleteClipCommand
    | ReplaceClipCommand | AddClipCommand | SubtitleCommand | SetAudioCommand
    | SetEffectCommand | RemoveEffectCommand | SetKeyframesCommand | SetTransitionCommand
    | SetAudioMasterCommand | SetPlaybackRateCommand | SetTrackLayerCommand
    | AddVideoTrackCommand | UndoCommand | RedoCommand,
    Field(discriminator="type"),
]


class TimelineCommandRequest(IRModel):
    timeline_id: ObjectId
    expected_revision: int = Field(strict=True, ge=1)
    idempotency_key: str = Field(min_length=1, max_length=128)
    commands: list[TimelineCommand] = Field(min_length=1, max_length=50)
    context: AgentContext | None = None
    authorization_refs: list[ObjectId] = Field(default_factory=list, max_length=20)

    @field_validator("idempotency_key")
    @classmethod
    def _key_has_no_controls(cls, value: str) -> str:
        key = value.strip()
        if not key or any(ord(character) < 32 or ord(character) == 127 for character in key):
            raise ValueError("idempotency_key must be printable and non-empty")
        return key

    @field_validator("authorization_refs")
    @classmethod
    def _unique_authorization_refs(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("authorization_refs must be unique")
        return value


class TimelineChange(IRModel):
    command: str
    clip_ids: list[ObjectId]
    summary: str
    time_changes: list[dict[str, Any]] = Field(default_factory=list)
    property_changes: list[dict[str, Any]] = Field(default_factory=list)


class TimelineCommandPreview(IRModel):
    base_revision: int
    timeline: Timeline
    changes: list[TimelineChange]


class TimelineCommandResponse(IRModel):
    transaction_id: ObjectId
    timeline_id: ObjectId
    new_revision: int = Field(strict=True, ge=1)
    project_revision: int = Field(strict=True, ge=1)
    changes: list[TimelineChange]
    notices: list[str]
    timeline: Timeline
    history: TimelineHistoryResponse | None = None


class TimelineExportRequest(IRModel):
    timeline_id: ObjectId
    expected_revision: int = Field(strict=True, ge=1)
    idempotency_key: str = Field(min_length=1, max_length=128)
    normalization_authorization_id: ObjectId | None = None


def source_offset_to_timeline_us(source_in: int, source_out: int, rate: Rational) -> int:
    """Map a non-negative source offset to output time; zero remains exactly zero."""
    if source_out < source_in:
        raise ValueError("source offset must be non-negative")
    offset = (source_out - source_in) * rate.den
    return (offset + rate.num // 2) // rate.num


def source_duration_to_timeline_us(source_in: int, source_out: int, rate: Rational) -> int:
    """Map a half-open source range to a non-empty output duration."""
    return max(1, source_offset_to_timeline_us(source_in, source_out, rate))


def source_time_at(clip: TimelineClip, output_time_us: int) -> int | None:
    """Map output time to source time; the clip/output ends remain exclusive."""
    if output_time_us < clip.timeline_start or output_time_us >= clip.timeline_start + clip.duration_us:
        return None
    local = output_time_us - clip.timeline_start
    offset = local * clip.playback_rate.num // clip.playback_rate.den
    if clip.loop:
        source_span = clip.source_out - clip.source_in
        offset %= source_span
    return min(clip.source_out - 1, clip.source_in + offset)


def frame_index(time_us: int, fps: Rational) -> int:
    """Round an absolute output timestamp once, avoiding per-segment drift."""
    numerator = time_us * fps.num
    denominator = TIMEBASE * fps.den
    return (numerator + denominator // 2) // denominator


def frame_time_bounds(frame: int, fps: Rational) -> tuple[int, int]:
    """Return the inclusive integer-microsecond interval mapping to ``frame``.

    ``frame_index(t, fps) == frame`` exactly for every integer ``t`` in
    ``[low, high]``.  The returned bounds can be negative for frame 0; callers
    clamp timeline times to zero.
    """
    if frame < 0:
        raise ValueError("frame must be non-negative")
    denominator = TIMEBASE * fps.den
    half = denominator // 2
    low = -((-(frame * denominator - half)) // fps.num)
    high = ((frame + 1) * denominator - half - 1) // fps.num
    return low, high


def legacy_frame_boundaries(durations_us: list[int], fps: Rational) -> tuple[int, ...]:
    """Recompute the legacy renderer's cumulative frame allocation once.

    The old DU-03 renderer rounded each cumulative elapsed time (with a
    one-frame minimum per segment) instead of summing independently rounded
    segment lengths.  This integer version uses the current absolute
    ``frame_index`` rounding consistently and returns cumulative frame ends
    ``[0, F1, F2, ...]`` in one deterministic pass.
    """
    boundaries = [0]
    elapsed = 0
    for duration in durations_us:
        if duration <= 0:
            raise ValueError("legacy clip duration must be positive")
        elapsed += duration
        boundaries.append(max(boundaries[-1] + 1, frame_index(elapsed, fps)))
    return tuple(boundaries)


def quantized_clip_frames(clip: TimelineClip, fps: Rational) -> tuple[int, int]:
    start = frame_index(clip.timeline_start, fps)
    end = max(start + 1, frame_index(clip.timeline_start + clip.duration_us, fps))
    return start, end


def quantized_duration_us(timeline: Timeline) -> int:
    frames = max(
        (quantized_clip_frames(clip, timeline.fps)[1] for track in timeline.tracks for clip in track.clips),
        default=0,
    )
    return frame_index_to_us(frames, timeline.fps)


def frame_index_to_us(frame: int, fps: Rational) -> int:
    return (frame * TIMEBASE * fps.den + fps.num // 2) // fps.num


def default_tracks() -> list[TimelineTrack]:
    return [
        TimelineTrack(id="video-v1", kind="video", role="video", name="视频 V1", z_order=0),
        TimelineTrack(id="audio-original", kind="audio", role="original", name="原声 A1", z_order=0),
        TimelineTrack(id="audio-music", kind="audio", role="music", name="音乐 M1", z_order=1),
        TimelineTrack(id="subtitle-s1", kind="subtitle", role="subtitle", name="字幕 S1", z_order=0),
    ]
