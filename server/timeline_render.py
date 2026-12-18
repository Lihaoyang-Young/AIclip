"""Deterministic real-FFmpeg compiler for frozen Timeline IR revisions."""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import sqlite3
import subprocess
from dataclasses import dataclass
from html import escape
from pathlib import Path
from core.filesystem import io_path
from core.editor import _ffmpeg_path, _subtitles_filter
from tempfile import TemporaryDirectory, gettempdir
from typing import Any

from core.editor import _run
from server.artifacts import ArtifactService
from server.assets import AssetService
from server.audio_dsp import (
    AudioDspCancelled,
    AudioDspError,
    AudioDspResourceError,
    AudioDspTimeout,
    AudioDspValidationError,
    DISK_RESERVE_BYTES,
    MAX_QUOTA_BYTES,
    NormalizationConfig,
    estimate_work_bytes,
    normalize_audio,
    resolve_audio_pair,
)
from server.jobs import ClaimedJob, JobService
from server.services import ProjectService, ServiceError, _json_loads
from server.timeline import TimelineService
from server.timeline_models import (
    Rational,
    Timeline,
    TimelineClip,
    TimelineTrack,
    quantized_clip_frames,
    quantized_duration_us,
)
from server.worker import JobCancelled, JobContext, JobOutcome
from server.effects import REGISTRY_VERSION, Effect, defaults, expression, value_at


WAV_CONTAINER_ALLOWANCE_BYTES = 1024
VIDEO_SCRATCH_MULTIPLIER = 3
VIDEO_MIN_SOURCE_BYTES = 2 * 1024 * 1024
VIDEO_CLIP_OVERHEAD_BYTES = 1 * 1024 * 1024
RENDER_OVERHEAD_BYTES = 1 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class NormalizationResourceBudget:
    total_samples: int
    effective_audio_clips: int
    loop_audio_clips: int
    stems_bytes: int
    mix_bytes: int
    dsp_estimate_bytes: int
    video_estimate_bytes: int
    overhead_bytes: int
    existing_bytes: int
    render_bytes: int
    peak_growth_bytes: int
    peak_total_bytes: int


def normalization_job_quota_bytes() -> int:
    """Server-owned per-job normalization quota frozen into new Job input."""
    return MAX_QUOTA_BYTES


def estimate_normalization_budget(
    timeline: Timeline,
    *,
    existing_bytes: int = 0,
    source_sizes: dict[str, int] | None = None,
) -> NormalizationResourceBudget:
    """Conservative pre-write budget for the whole normalized render attempt.

    Counts every effective audio stem (s16 stereo at Timeline rate, including
    loop source copies), the exact-length f32 stereo mix, the audited DSP's
    immutable pair/frozen-source estimate, and a bounded video scratch
    allowance derived from frozen video asset sizes.  It deliberately uses
    upper bounds so no media is written before quota/disk admission.
    """
    sample_rate = timeline.audio_sample_rate
    total_samples = max(
        1, (quantized_duration_us(timeline) * sample_rate + 500_000) // 1_000_000,
    )
    stems_bytes = 0
    effective_audio_clips = 0
    loop_audio_clips = 0
    for track in timeline.tracks:
        if track.kind != "audio":
            continue
        for clip in track.clips:
            if clip.muted or clip.volume <= 0:
                continue
            effective_audio_clips += 1
            start_sample = (clip.timeline_start * sample_rate + 500_000) // 1_000_000
            end_sample = (
                (clip.timeline_start + clip.duration_us) * sample_rate + 500_000
            ) // 1_000_000
            clip_samples = max(1, end_sample - start_sample)
            stems_bytes += WAV_CONTAINER_ALLOWANCE_BYTES + clip_samples * 4
            if clip.loop:
                loop_audio_clips += 1
                source_samples = max(
                    1, ((clip.source_out - clip.source_in) * sample_rate + 500_000) // 1_000_000,
                )
                stems_bytes += WAV_CONTAINER_ALLOWANCE_BYTES + source_samples * 4
    mix_bytes = WAV_CONTAINER_ALLOWANCE_BYTES + total_samples * 8
    dsp_estimate_bytes = int(estimate_work_bytes(total_samples, input_bytes=mix_bytes))
    video_estimate_bytes = 0
    sizes = source_sizes or {}
    for track in timeline.tracks:
        if track.kind != "video":
            continue
        for clip in track.clips:
            source_bytes = max(0, int(sizes.get(clip.asset_id or "", 0) or 0))
            video_estimate_bytes += (
                max(source_bytes, VIDEO_MIN_SOURCE_BYTES) * VIDEO_SCRATCH_MULTIPLIER
                + VIDEO_CLIP_OVERHEAD_BYTES
            )
    render_bytes = stems_bytes + mix_bytes + video_estimate_bytes + RENDER_OVERHEAD_BYTES
    peak_growth_bytes = render_bytes + dsp_estimate_bytes
    return NormalizationResourceBudget(
        total_samples=total_samples,
        effective_audio_clips=effective_audio_clips,
        loop_audio_clips=loop_audio_clips,
        stems_bytes=stems_bytes,
        mix_bytes=mix_bytes,
        dsp_estimate_bytes=dsp_estimate_bytes,
        video_estimate_bytes=video_estimate_bytes,
        overhead_bytes=RENDER_OVERHEAD_BYTES,
        existing_bytes=existing_bytes,
        render_bytes=render_bytes,
        peak_growth_bytes=peak_growth_bytes,
        peak_total_bytes=existing_bytes + peak_growth_bytes,
    )


def _validate_normalization_quota(value: int | None) -> int:
    if value is None:
        # Jobs frozen before this field existed still get the fixed upper bound.
        return MAX_QUOTA_BYTES
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_QUOTA_BYTES:
        raise ServiceError(422, "invalid_render_input", "归一化冻结配额无效")
    return value


def _existing_io_path(path: Path) -> Path:
    candidate = Path(path)
    while True:
        adapted = io_path(candidate)
        if adapted.exists():
            return adapted
        if candidate.parent == candidate:
            return adapted
        candidate = candidate.parent


def _directory_bytes(path: Path) -> int:
    probe = io_path(path)
    if not probe.exists():
        return 0
    root = io_path(path, force_extended=True)
    total = 0
    if root.is_file():
        return int(root.stat().st_size)
    for item in root.rglob("*"):
        if item.is_file():
            total += int(item.stat().st_size)
    return total


def _disk_free_bytes(path: Path) -> int:
    probe = _existing_io_path(path)
    return int(shutil.disk_usage(str(probe)).free)


def _same_volume(first: Path, second: Path) -> bool:
    try:
        return os.stat(_existing_io_path(first)).st_dev == os.stat(_existing_io_path(second)).st_dev
    except OSError:
        return True


def _preflight_normalization_resources(
    budget: NormalizationResourceBudget, workdir: Path, quota: int,
) -> None:
    """Reject quota/disk shortages before creating any render files or FFmpeg work."""
    if budget.peak_total_bytes > quota:
        raise ServiceError(413, "normalization_resource_limit", "音频归一化临时空间超过资源上限")
    temp_root = Path(gettempdir())
    work_free = _disk_free_bytes(workdir)
    temp_free = _disk_free_bytes(temp_root)
    if _same_volume(workdir, temp_root):
        needed = budget.peak_growth_bytes
        if work_free < needed + DISK_RESERVE_BYTES or temp_free < needed + DISK_RESERVE_BYTES:
            raise ServiceError(413, "normalization_resource_limit", "磁盘剩余空间不足以完成响度归一化")
    else:
        if work_free < budget.render_bytes + DISK_RESERVE_BYTES:
            raise ServiceError(413, "normalization_resource_limit", "磁盘剩余空间不足以完成响度归一化")
        if temp_free < budget.mix_bytes + budget.dsp_estimate_bytes + DISK_RESERVE_BYTES:
            raise ServiceError(413, "normalization_resource_limit", "临时盘剩余空间不足以完成响度归一化")


def _seconds(value_us: int) -> str:
    return f"{value_us / 1_000_000:.9f}"


def _sendcmd_filter(path: Path) -> str:
    """Use the same filename/filtergraph escaping as subtitle file operands."""
    return "sendcmd=f=" + _subtitles_filter(path).removeprefix("subtitles=filename=")


def _timestamp(value_us: int) -> str:
    milliseconds = (value_us + 500) // 1000
    seconds, millis = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


def _vtt(timeline: Timeline) -> str | None:
    cues = []
    for track in timeline.tracks:
        if track.kind != "subtitle":
            continue
        for clip in sorted(track.clips, key=lambda item: (item.timeline_start, item.id)):
            start = clip.timeline_start
            end = min(timeline.duration_us, clip.timeline_start + clip.duration_us)
            if start < end and clip.text:
                cues.append(f"{_timestamp(start)} --> {_timestamp(end)}\n{escape(clip.text, quote=False)}")
    return "WEBVTT\n\n" + "\n\n".join(cues) + "\n" if cues else None


def _atempo(rate: Rational) -> str:
    value = rate.num / rate.den
    filters = []
    while value > 2.0:
        filters.append("atempo=2.0")
        value /= 2.0
    while value < 0.5:
        filters.append("atempo=0.5")
        value /= 0.5
    filters.append(f"atempo={value:.12f}")
    return ",".join(filters)


def _extended_visual_filters(clip: TimelineClip, *, transparent: bool = False) -> str:
    """Compile bounded DU08 numeric effects in one frozen order."""
    effects = {effect.registry_id: effect for effect in clip.effects}
    filters: list[str] = []
    rotate = effects.get("rotate")
    if rotate and (float(defaults(rotate)["angle_deg"]) != 0 or rotate.keyframes):
        angle = expression(rotate, "angle_deg", "t")
        fill = "black@0" if transparent else "black"
        filters.append(f"rotate=angle='({angle})*PI/180':ow=iw:oh=ih:fillcolor={fill}")
    color = effects.get("color")
    if color:
        params = defaults(color)
        preset = str(params["preset"])
        base = {
            "custom": (1.0, 1.0), "vivid": (1.15, 1.4),
            "mono": (1.0, 0.0), "soft": (0.9, 0.85),
        }[preset]
        brightness = expression(color, "brightness", "t")
        contrast = float(params["contrast"]) * base[0]
        saturation = float(params["saturation"]) * base[1]
        if preset != "custom" or brightness != "0" or contrast != 1 or saturation != 1:
            filters.append(
                f"eq=brightness='{brightness}':contrast={contrast:.12g}:"
                f"saturation={saturation:.12g}:eval=frame"
            )
    blur = effects.get("blur")
    if blur and float(defaults(blur)["sigma"]) > 0:
        filters.append(f"gblur=sigma={float(defaults(blur)['sigma']):.12g}")
    return ("," + ",".join(filters)) if filters else ""


class TimelineRenderer:
    def __init__(
        self, database: Any, projects: ProjectService, assets: AssetService, jobs: JobService,
    ) -> None:
        self.database = database
        self.settings = database.settings
        self.projects = projects
        self.assets = assets
        self.jobs = jobs
        self.artifacts = ArtifactService(database, self.settings, projects, jobs)

    def _frozen_timeline(self, claimed: ClaimedJob) -> Timeline:
        raw = claimed.input.get("timeline")
        ref = claimed.input.get("timeline_ref")
        if not isinstance(ref, dict):
            raise ServiceError(422, "invalid_render_input", "渲染任务缺少冻结Timeline引用")
        if raw is not None:
            try:
                timeline = Timeline.model_validate(raw)
            except ValueError as exc:
                raise ServiceError(422, "invalid_render_input", "冻结Timeline无效") from exc
            if TimelineService._ref(timeline.revision, timeline) != ref:
                raise ServiceError(422, "invalid_render_input", "冻结Timeline hash与引用不一致")
            return timeline
        with self.database.read() as connection:
            return TimelineService._load_ref(connection, claimed.project_id, ref)

    def render(self, claimed: ClaimedJob, context: JobContext) -> JobOutcome:
        with self.database.read() as connection:
            project = connection.execute(
                "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? AND status = 'active'",
                (claimed.project_id, claimed.owner_id),
            ).fetchone()
        if project is None:
            raise ServiceError(409, "stale_job", "项目不可执行旧Timeline渲染")
        state = _json_loads(project["state_json"])
        if state.get("render_input_hash") != claimed.input_hash:
            raise ServiceError(409, "stale_job", "已有新的编辑或渲染输入，旧任务未发布")
        timeline = self._frozen_timeline(claimed)
        if not any(track.kind == "video" and track.clips for track in timeline.tracks):
            raise ServiceError(422, "empty_timeline", "Timeline没有可渲染的视频片段")
        context.check(progress=0.05)
        workdir = self.settings.work_root / f"{claimed.job_id}-{claimed.attempt}" / "timeline-render"
        result = self._render(
            timeline, workdir, context,
            normalization_permission=claimed.input.get("normalization_permission"),
            normalization_quota_bytes=claimed.input.get("normalization_quota_bytes"),
            purpose="export", timeline_ref=claimed.input.get("timeline_ref"),
            job_id=claimed.job_id,
        )
        expected_us = quantized_duration_us(timeline)
        details = {
            "warnings": result["warnings"], "effects": result["effects"],
            "subtitles_vtt": result["subtitles_vtt"], "timeline_id": timeline.id,
            "timeline_revision": timeline.revision, "expected_duration_us": expected_us,
        }
        if result.get("normalization") is not None:
            details["normalization"] = result["normalization"]
        if result.get("audio") is not None:
            details["audio"] = result["audio"]
        artifact = self.artifacts.publish(
            claimed, output=result["output"], revision=timeline.revision,
            expected_duration_us=expected_us,
            result_details=details,
            cancel_event=context.cancel_event,
            publish_fence=result.get("publish_fence"),
        )
        outcome = {
            "artifact_id": artifact.artifact_id, "download_url": artifact.download_url,
            "warnings": result["warnings"], "effects": result["effects"],
            "subtitles_vtt": result["subtitles_vtt"], "timeline_id": timeline.id,
            "timeline_revision": timeline.revision, "expected_duration_us": expected_us,
        }
        if result.get("normalization") is not None:
            outcome["normalization"] = result["normalization"]
        if result.get("audio") is not None:
            outcome["audio"] = result["audio"]
        return JobOutcome("succeeded", outcome)

    def _asset_path(self, claimed_project: str, owner: str, clip: TimelineClip) -> tuple[Path, sqlite3.Row]:
        if not clip.asset_id or not clip.source:
            raise ServiceError(422, "asset_not_usable", "媒体片段缺少冻结Asset引用")
        path, row = self.assets.media_path(owner, claimed_project, clip.asset_id)
        if row["content_hash"] != clip.source.content_hash:
            raise ServiceError(409, "asset_changed", "素材内容与Timeline冻结引用不一致")
        return path, row

    def _source_size_map(self, timeline: Timeline) -> dict[str, int]:
        asset_ids = {
            clip.asset_id for track in timeline.tracks for clip in track.clips if clip.asset_id
        }
        if not asset_ids:
            return {}
        owner_id = self._owner(timeline.project_id)
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT asset_id, size_bytes FROM assets WHERE project_id = ? AND owner_id = ?",
                (timeline.project_id, owner_id),
            ).fetchall()
        return {
            str(row["asset_id"]): int(row["size_bytes"] or 0)
            for row in rows if row["asset_id"] in asset_ids
        }

    def _render(
        self, timeline: Timeline, workdir: Path, context: JobContext, *,
        normalization_permission: dict[str, Any] | None = None,
        normalization_quota_bytes: int | None = None,
        purpose: str = "export", timeline_ref: dict[str, Any] | None = None,
        job_id: str | None = None, scope_timeline: Timeline | None = None,
    ) -> dict[str, Any]:
        frozen_quota: int | None = None
        if timeline.audio_master.normalization == "normalize":
            if timeline.audio_sample_rate != 48_000:
                raise ServiceError(422, "normalization_requires_48k", "响度归一化仅支持48kHz Timeline")
            frozen_quota = _validate_normalization_quota(normalization_quota_bytes)
            budget = estimate_normalization_budget(
                timeline,
                existing_bytes=_directory_bytes(workdir),
                source_sizes=self._source_size_map(timeline),
            )
            _preflight_normalization_resources(budget, workdir, frozen_quota)
        io_path(workdir).mkdir(parents=True, exist_ok=True)
        output = workdir / "output.mp4"
        warnings = list(timeline.metadata.get("warnings", []))
        effects: list[str] = []
        overlap_types = {"cross_dissolve", "fade_white", "slide_left", "wipe_left", "zoom_in", "blur"}
        overlap_count = sum(t.type in overlap_types for t in timeline.transitions)
        if overlap_count:
            effects.append(f"显式重叠画面转场 {overlap_count} 处（含交叉溶解/DU08扩展）")
        if any(c.effects for t in timeline.tracks if t.kind == "video" for c in t.clips):
            effects.append("已应用正式 IR 画面效果/关键帧")
        if any(e.registry_id == "volume" for t in timeline.tracks if t.kind == "audio"
               for c in t.clips for e in c.effects):
            effects.append("已应用逐样本音量关键帧（左右声道独立）")
        if any(e.registry_id in {"fade_in", "fade_out"} for t in timeline.tracks if t.kind == "audio"
               for c in t.clips for e in c.effects):
            effects.append("已应用音频淡入淡出（逐样本线性曲线）")
        ducking_active = any(
            e.registry_id == "ducking" and bool(defaults(e)["enabled"])
            for t in timeline.tracks if t.role == "music"
            for c in t.clips for e in c.effects
        )
        if ducking_active:
            effects.append("已应用音乐自动避让（基于原声轨处理后包络，仅影响音乐）")
        if timeline.audio_master.normalization == "normalize":
            effects.append("已对完整最终混音执行响度归一化（FFmpeg/已审 DSP）")
        subtitles = _vtt(timeline)
        if timeline.metadata.get("subtitles_requested"):
            if subtitles:
                effects.append("字幕已写入画面，播放时直接显示")
            else:
                warnings.append("所选片段未得到可用对白字幕，已继续导出。")
        originals = [clip for track in timeline.tracks if track.role == "original" for clip in track.clips]
        if originals and all(clip.muted or clip.volume == 0 for clip in originals):
            effects.append("已静音原声")
        if any(clip for track in timeline.tracks if track.role == "music" for clip in track.clips if not clip.muted):
            effects.append("已加入背景配乐")
        with TemporaryDirectory(prefix=".timeline-", dir=io_path(workdir.resolve(), force_extended=True)) as directory:
            temp = Path(directory)
            context.check(progress=0.1)
            base, fade_map, fade_count, fade_warning = self._video(timeline, temp, context)
            if fade_count:
                effects.append(f"淡黑转场 {fade_count} 处")
            if fade_warning:
                warnings.append(fade_warning)
            context.check(progress=0.55)
            audio_files = self._audio(timeline, temp, fade_map, context, warnings, effects)
            vtt_path = None
            if subtitles:
                vtt_path = temp / "captions.vtt"
                io_path(vtt_path).write_text(subtitles, encoding="utf-8")
            pending = temp / "pending.mp4"
            mux_info = self._mux(
                timeline, base, audio_files, vtt_path, pending, temp, context,
                normalization_permission=normalization_permission,
                normalization_quota_bytes=frozen_quota,
                purpose=purpose, timeline_ref=timeline_ref, job_id=job_id,
                warnings=warnings, effects=effects,
                scope_timeline=scope_timeline,
            )
            context.check(progress=0.9)
            if io_path(output).exists():
                raise ServiceError(409, "render_output_exists", "当前attempt已有输出，未覆盖")
            io_path(pending).replace(io_path(output))
        result = {
            "output": output, "warnings": warnings, "effects": effects,
            "subtitles_vtt": subtitles,
        }
        if mux_info.get("normalization") is not None:
            result["normalization"] = mux_info["normalization"]
        if mux_info.get("audio") is not None:
            result["audio"] = mux_info["audio"]
        if mux_info.get("publish_fence") is not None:
            result["publish_fence"] = mux_info["publish_fence"]
        return result

    def _video(
        self, timeline: Timeline, temp: Path, context: JobContext,
    ) -> tuple[Path, dict[str, tuple[int, int]], int, str | None]:
        populated = [track for track in timeline.tracks if track.kind == "video" and track.clips]
        if len(populated) > 1:
            return self._multilayer_video(timeline, temp, context, populated)
        if timeline.transitions or any(c.effects for t in timeline.tracks if t.kind == "video" for c in t.clips):
            return self._effects_video(timeline, temp, context)
        if len(populated) != 1:
            raise ServiceError(422, "unsupported_timeline", "DU-04正式渲染支持一个基础视频轨；多层合成属于DU-08")
        track = populated[0]
        clips = sorted(track.clips, key=lambda item: (item.timeline_start, item.id))
        quantized = {clip.id: quantized_clip_frames(clip, timeline.fps) for clip in clips}
        lengths = [end - start for start, end in (quantized[clip.id] for clip in clips)]
        fades = [
            min(6, (first - 1) // 2, (second - 1) // 2) if timeline.metadata.get("fade") else 0
            for first, second in zip(lengths, lengths[1:])
        ]
        fade_map: dict[str, tuple[int, int]] = {}
        files: list[str] = []
        previous_end = 0
        # Quantize absolute Timeline boundaries once, including trailing audio/subtitle time.
        total_frames = max(1, max(
            quantized_clip_frames(clip, timeline.fps)[1]
            for owner in timeline.tracks for clip in owner.clips
        ))
        segment_index = 0
        for index, clip in enumerate(clips):
            start, end = quantized[clip.id]
            if start < previous_end:
                raise ServiceError(422, "frame_overlap", "片段帧量化后发生重叠，请调整裁切边界")
            if start > previous_end:
                segment_index += 1
                name = f"{segment_index:04d}.mov"
                self._black(timeline, start - previous_end, temp / name, context)
                files.append(name)
            fade_in = fades[index - 1] if index > 0 else 0
            fade_out = fades[index] if index < len(fades) else 0
            if clip.linked_group_id:
                fade_map[clip.linked_group_id] = (fade_in, fade_out)
            segment_index += 1
            name = f"{segment_index:04d}.mov"
            self._video_clip(timeline, clip, end - start, fade_in, fade_out, temp / name, context)
            files.append(name)
            previous_end = end
            context.check(progress=0.1 + 0.4 * (index + 1) / len(clips))
        if previous_end < total_frames:
            segment_index += 1
            name = f"{segment_index:04d}.mov"
            self._black(timeline, total_frames - previous_end, temp / name, context)
            files.append(name)
        manifest = temp / "video.ffconcat"
        # FFmpeg resolves relative concat entries as URLs, truncating directories
        # containing '#'. Use explicit local file URLs without changing process cwd.
        entries = []
        for name in files:
            path = _ffmpeg_path(temp / name)
            if "\n" in path or "\r" in path:
                raise ValueError("Invalid newline in render path")
            escaped = path.replace("'", "'\\''")
            entries.append(f"file 'file:{escaped}'")
        io_path(manifest).write_text("\n".join(entries) + "\n", encoding="utf-8")
        base = temp / "base.mov"
        _run("ffmpeg", "合成Timeline画面", [
            "-hide_banner", "-loglevel", "error", "-xerror", "-f", "concat", "-safe", "0",
            "-i", _ffmpeg_path(manifest), "-map", "0:v:0", "-c", "copy", str(base),
        ], cancel_event=context.cancel_event)
        fade_warning = None
        if timeline.metadata.get("fade"):
            if len(clips) > 1 and any(value == 0 for value in fades):
                fade_warning = "部分相邻片段太短，已使用硬切。"
            elif not any(fades):
                fade_warning = "只有一个片段，无需转场。"
        return base, fade_map, sum(value > 0 for value in fades), fade_warning

    def _effects_video(
        self, timeline: Timeline, temp: Path, context: JobContext,
        track: TimelineTrack | None = None,
    ) -> tuple[Path, dict[str, tuple[int, int]], int, str | None]:
        from server.timeline_models import frame_index
        tracks = [track] if track is not None else [
            t for t in timeline.tracks if t.kind == "video" and t.clips
        ]
        if len(tracks) != 1:
            raise ServiceError(422, "unsupported_timeline", "基础效果只支持一个顺序视频轨")
        clips = sorted(tracks[0].clips, key=lambda c: (c.timeline_start, c.id))
        transitions = {(t.from_clip_id, t.to_clip_id): t for t in timeline.transitions}
        fade_map: dict[str, tuple[int, int]] = {}
        args = ["-hide_banner", "-loglevel", "error", "-xerror", "-filter_complex_threads", "1"]
        pieces: list[tuple[Path, int, int, str | None]] = []
        previous_end = 0
        for index, clip in enumerate(clips):
            start, end = quantized_clip_frames(clip, timeline.fps)
            if start > previous_end:
                gap = temp / f"gap-{index}.mov"
                self._black(timeline, start - previous_end, gap, context)
                pieces.append((gap, start - previous_end, 0, None))
            incoming = transitions.get((clips[index - 1].id, clip.id)) if index else None
            outgoing = transitions.get((clip.id, clips[index + 1].id)) if index + 1 < len(clips) else None
            fi = frame_index(incoming.duration_us, timeline.fps) if incoming and incoming.type != "hard_cut" else 0
            fo = frame_index(outgoing.duration_us, timeline.fps) if outgoing and outgoing.type != "hard_cut" else 0
            if clip.linked_group_id:
                fade_map[clip.linked_group_id] = (fi, fo)
            path = temp / f"effect-{index}.mov"
            self._video_clip(timeline, clip, end - start,
                             fi if incoming and incoming.type == "fade_black" else 0,
                             fo if outgoing and outgoing.type == "fade_black" else 0, path, context,
                             explicit_fades=True)
            overlap = previous_end - start if incoming and incoming.type in {
                "cross_dissolve", "fade_white", "slide_left", "wipe_left", "zoom_in", "blur",
            } else 0
            if start < previous_end and not overlap:
                raise ServiceError(422, "frame_overlap", "重叠缺少显式重叠转场声明")
            native = ({
                "cross_dissolve": "fade", "fade_white": "fadewhite", "slide_left": "slideleft",
                "wipe_left": "wipeleft", "zoom_in": "zoomin", "blur": "hblur",
            }[incoming.type] if overlap and incoming else None)
            pieces.append((path, end - start, overlap, native))
            previous_end = end
        total = frame_index(quantized_duration_us(timeline), timeline.fps)
        if previous_end < total:
            tail = temp / "tail.mov"
            self._black(timeline, total - previous_end, tail, context)
            pieces.append((tail, total - previous_end, 0, None))
        filters = []
        for index, (path, _, _, _) in enumerate(pieces):
            args += ["-i", str(path)]
            filters.append(f"[{index}:v]settb=AVTB,setpts=PTS-STARTPTS,format=yuv420p[v{index}]")
        label, length = "v0", pieces[0][1]
        fps = timeline.fps.num / timeline.fps.den
        for index, (_, count, overlap, native) in enumerate(pieces[1:], 1):
            result = f"chain{index}"
            if overlap:
                filters.append(f"[{label}][v{index}]xfade=transition={native}:duration={overlap/fps:.9f}:"
                               f"offset={(length-overlap)/fps:.9f}[{result}]")
            else:
                filters.append(f"[{label}][v{index}]concat=n=2:v=1:a=0[{result}]")
            label, length = result, length + count - overlap
        output = temp / "base.mov"
        args += ["-filter_complex", ";".join(filters), "-map", f"[{label}]", "-frames:v", str(total),
                 "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-bf", "0",
                 "-pix_fmt", "yuv420p", str(output)]
        _run("ffmpeg", "合成效果与显式转场", args, cancel_event=context.cancel_event)
        return output, fade_map, sum(t.type == "fade_black" for t in timeline.transitions), None

    def _multilayer_video(
        self, timeline: Timeline, temp: Path, context: JobContext,
        populated: list[TimelineTrack],
    ) -> tuple[Path, dict[str, tuple[int, int]], int, str | None]:
        tracks = sorted(populated, key=lambda track: (track.z_order, track.id))
        base, fade_map, fade_count, warning = self._effects_video(
            timeline, temp, context, track=tracks[0],
        )
        args = ["-hide_banner", "-loglevel", "error", "-xerror", "-filter_complex_threads", "1", "-i", str(base)]
        filters = ["[0:v]settb=AVTB,setpts=PTS-STARTPTS[base]"]
        label = "base"
        fps = timeline.fps.num / timeline.fps.den
        input_index = 1
        for track in tracks[1:]:
            for clip in sorted(track.clips, key=lambda item: (item.timeline_start, item.id)):
                start, end = quantized_clip_frames(clip, timeline.fps)
                overlay = temp / f"overlay-{input_index:04d}.mov"
                self._overlay_video_clip(timeline, clip, end - start, overlay, context)
                args += ["-i", str(overlay)]
                source = f"layer{input_index}"
                result = f"composited{input_index}"
                start_s, end_s = start / fps, end / fps
                filters.append(
                    f"[{input_index}:v]settb=AVTB,setpts=PTS-STARTPTS+{start_s:.9f}/TB,"
                    f"format=rgba[{source}]"
                )
                filters.append(
                    f"[{label}][{source}]overlay=x=0:y=0:format=auto:eof_action=pass:shortest=0:"
                    f"enable='gte(t,{start_s:.9f})*lt(t,{end_s:.9f})'[{result}]"
                )
                label = result
                input_index += 1
                context.check(progress=0.15 + 0.35 * input_index / (1 + sum(len(t.clips) for t in tracks)))
        from server.timeline_models import frame_index
        total = max(1, frame_index(quantized_duration_us(timeline), timeline.fps))
        output = temp / "multilayer.mov"
        args += [
            "-filter_complex", ";".join(filters), "-map", f"[{label}]", "-frames:v", str(total),
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-bf", "0",
            "-pix_fmt", "yuv420p", "-video_track_timescale", str(timeline.fps.num * 1000), str(output),
        ]
        _run("ffmpeg", "合成有限透明视频层", args, cancel_event=context.cancel_event)
        return output, fade_map, fade_count, warning

    def _overlay_video_clip(
        self, timeline: Timeline, clip: TimelineClip, frames: int,
        output: Path, context: JobContext,
    ) -> None:
        path, asset = self._asset_path(timeline.project_id, self._owner(timeline.project_id), clip)
        probe = _json_loads(asset["probe_json"])
        stream = probe.get("video_stream_index")
        if stream is None:
            raise ServiceError(422, "asset_not_usable", "视频Asset缺少可渲染流")
        seek_us = max(0, clip.source_in - 1_000_000)
        start_us, end_us = clip.source_in - seek_us, clip.source_out - seek_us
        fps = timeline.fps.num / timeline.fps.den
        rate = clip.playback_rate
        width, height = timeline.canvas.width, timeline.canvas.height
        seconds = frames / fps
        fit = (
            f"trim=end={_seconds(end_us)},tpad=stop_mode=clone:stop=-1,"
            f"setpts=(PTS-{_seconds(start_us)}/TB)*{rate.den}/{rate.num},"
            f"fps={fps}:start_time=0,trim=end_frame={frames},"
            f"scale=w='max(2,trunc(min({width},{height}*dar)/2)*2)'"
            f":h='max(2,trunc(min({height},{width}/dar)/2)*2)',setsar=1,format=rgba"
        )
        clear = (
            f"color=c=black:s={width}x{height}:r={fps}:d={seconds:.9f},"
            "format=rgba,colorchannelmixer=aa=0"
        )
        graph = [
            f"[0:{stream}]{fit}[fit]", f"{clear}[clear0]",
            "[clear0][fit]overlay=x=(W-w)/2:y=(H-h)/2:format=auto:shortest=1[canvas]",
        ]
        extended = _extended_visual_filters(clip, transparent=True).removeprefix(",") or "null"
        graph.append(f"[canvas]{extended}[styled]")
        transform = next((effect for effect in clip.effects if effect.registry_id == "transform"), None)
        if transform is None:
            transform = Effect(registry_id="transform")
        scale = expression(transform, "scale", "t")
        graph.append(
            f"[styled]scale=w='max(2,trunc({width}*({scale})/2)*2)'"
            f":h='max(2,trunc({height}*({scale})/2)*2)':eval=frame,format=rgba[scaled]"
        )
        graph.append(f"{clear}[clear1]")
        px, py = expression(transform, "position_x", "t"), expression(transform, "position_y", "t")
        graph.append(
            f"[clear1][scaled]overlay=x='(W-w)/2+W*({px})':y='(H-h)/2+H*({py})':"
            "format=auto:shortest=1[placed]"
        )
        if float(defaults(transform)["opacity"]) != 1 or any(
            point.property == "opacity" for point in transform.keyframes
        ):
            from server.timeline_models import frame_index_to_us
            commands = output.parent / f"overlay-alpha-{clip.id}.cmd"
            io_path(commands).write_text("\n".join(
                f"{max(0, frame / fps - 0.0000001):.9f} colorchannelmixer@du08opacity aa "
                f"{value_at(transform, 'opacity', frame_index_to_us(frame, timeline.fps)):.12g};"
                for frame in range(frames)
            ) + "\n", encoding="ascii")
            graph.append(
                f"[placed]{_sendcmd_filter(commands)},colorchannelmixer@du08opacity=aa=1,format=rgba[out]"
            )
        else:
            graph.append("[placed]format=rgba[out]")
        _run("ffmpeg", f"渲染透明叠加片段 {clip.id}", [
            "-hide_banner", "-loglevel", "error", "-xerror", "-filter_threads", "1",
            "-filter_complex_threads", "1", "-abort_on", "empty_output_stream",
            "-ss", _seconds(seek_us), "-i", str(path.resolve()), "-an",
            "-map_metadata", "-1", "-map_chapters", "-1",
            "-filter_complex", ";".join(graph), "-map", "[out]", "-frames:v", str(frames),
            "-c:v", "qtrle", "-pix_fmt", "rgba", "-video_track_timescale", str(timeline.fps.num * 1000),
            str(output),
        ], cancel_event=context.cancel_event)

    def _black(
        self, timeline: Timeline, frames: int, output: Path, context: JobContext,
    ) -> None:
        fps = timeline.fps.num / timeline.fps.den
        _run("ffmpeg", "生成无片段背景", [
            "-hide_banner", "-loglevel", "error", "-xerror", "-f", "lavfi",
            "-i", f"color=c=black:s={timeline.canvas.width}x{timeline.canvas.height}:r={fps}:d={frames / fps:.9f}",
            "-vf", f"fps={fps}:start_time=0,trim=end_frame={frames}", "-frames:v", str(frames),
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-bf", "0",
            "-pix_fmt", "yuv420p", "-video_track_timescale", str(timeline.fps.num * 1000), str(output),
        ], cancel_event=context.cancel_event)

    def _video_clip(
        self, timeline: Timeline, clip: TimelineClip, frames: int,
        fade_in: int, fade_out: int, output: Path, context: JobContext,
        *, explicit_fades: bool = False,
    ) -> None:
        path, asset = self._asset_path(timeline.project_id, self._owner(timeline.project_id), clip)
        probe = _json_loads(asset["probe_json"])
        stream = probe.get("video_stream_index")
        if stream is None:
            raise ServiceError(422, "asset_not_usable", "视频Asset缺少可渲染流")
        seek_us = max(0, clip.source_in - 1_000_000)
        start_us, end_us = clip.source_in - seek_us, clip.source_out - seek_us
        fps = timeline.fps.num / timeline.fps.den
        rate = clip.playback_rate
        video_filter = (
            f"trim=end={_seconds(end_us)},tpad=stop_mode=clone:stop=-1,"
            f"setpts=(PTS-{_seconds(start_us)}/TB)*{rate.den}/{rate.num},"
            f"fps={fps}:start_time=0,trim=end_frame={frames},"
            f"scale=w='max(2,trunc(min({timeline.canvas.width},{timeline.canvas.height}*dar)/2)*2)'"
            f":h='max(2,trunc(min({timeline.canvas.height},{timeline.canvas.width}/dar)/2)*2)',"
            f"setsar=1,pad={timeline.canvas.width}:{timeline.canvas.height}:(ow-iw)/2:(oh-ih)/2"
        )
        for direction, first_frame, length in (("in", 0, fade_in), ("out", frames - fade_out - (0 if explicit_fades else 1), fade_out)):
            if length:
                video_filter += f",fade=t={direction}:s={first_frame}:n={length}"
        transform = None
        for effect in clip.effects:
            if effect.registry_id in {"fade_in", "fade_out"}:
                p = defaults(effect)
                video_filter += f",fade=t={'in' if effect.registry_id == 'fade_in' else 'out'}:" \
                                f"st={p['start_us']/1e6:.9f}:d={p['duration_us']/1e6:.9f}"
            elif effect.registry_id == "transform":
                transform = effect
        video_filter += _extended_visual_filters(clip)
        filter_args = ["-vf", video_filter, "-map", f"0:{stream}"]
        if transform:
            # Evaluate curves once per target frame. Runtime commands avoid
            # re-evaluating nested easing expressions for millions of pixels.
            width, height = timeline.canvas.width, timeline.canvas.height
            graph = []
            if any(transform.params.get(p, 0) or any(k.property == p for k in transform.keyframes)
                   for p in ("crop_left", "crop_right", "crop_top", "crop_bottom")):
                from server.timeline_models import frame_index_to_us
                crop_file = output.parent / f"crop-{clip.id}.cmd"
                sides = ("crop_left", "crop_right", "crop_top", "crop_bottom")
                with io_path(crop_file).open("w", encoding="ascii") as stream_file:
                    for frame in range(frames):
                        time_us = frame_index_to_us(frame, timeline.fps)
                        for side in sides:
                            n = round(value_at(transform, side, time_us) *
                                      (width if side in {"crop_left", "crop_right"} else height))
                            box = {"x": width - n if side == "crop_right" else 0,
                                   "y": height - n if side == "crop_bottom" else 0,
                                   "w": max(1, n) if side in {"crop_left", "crop_right"} else width,
                                   "h": max(1, n) if side in {"crop_top", "crop_bottom"} else height}
                            for field, value in box.items():
                                stream_file.write(f"{max(0,frame/fps-0.0000001):.9f} drawbox@{side} {field} {value};\n")
                video_filter += "," + _sendcmd_filter(crop_file)
                for side in sides:
                    enabled = expression(transform, side, "t")
                    video_filter += f",drawbox@{side}=x=0:y=0:w=1:h=1:color=black:t=fill:enable='gt({enabled},0)'"
            scale = expression(transform, "scale", "t")
            graph.append(f"[0:{stream}]{video_filter},scale=w='max(2,trunc({width}*({scale})/2)*2)'"
                         f":h='max(2,trunc({height}*({scale})/2)*2)':eval=frame[scaled]")
            seconds = frames / fps
            graph.append(f"color=c=black:s={width}x{height}:r={fps}:d={seconds:.9f}[bg]")
            px, py = expression(transform, "position_x", "t"), expression(transform, "position_y", "t")
            graph.append(f"[bg][scaled]overlay=x='(W-w)/2+W*({px})':"
                         f"y='(H-h)/2+H*({py})':eval=frame:shortest=1[placed]")
            if transform.params.get("opacity", 1) != 1 or any(k.property == "opacity" for k in transform.keyframes):
                from server.timeline_models import frame_index_to_us
                commands_file = output.parent / f"opacity-{clip.id}.cmd"
                io_path(commands_file).write_text("\n".join(
                    f"{max(0, frame / fps - 0.0000001):.9f} blend@opacity all_opacity "
                    f"{value_at(transform, 'opacity', frame_index_to_us(frame, timeline.fps)):.12g};"
                    for frame in range(frames)
                ), encoding="ascii")
                graph.append(f"[placed]{_sendcmd_filter(commands_file)}[opacity-input]")
                graph.append(f"color=c=black:s={width}x{height}:r={fps}:d={seconds:.9f}[black]")
                # Limited-range YUV needs the black offset retained; blend with
                # actual black rather than multiplying code values by zero.
                graph.append(f"[opacity-input][black]blend@opacity=all_mode=normal:all_opacity="
                             f"{value_at(transform, 'opacity', 0):.12g}:shortest=1[out]")
                label = "[out]"
            else:
                label = "[placed]"
            filter_args = ["-filter_complex_threads", "1", "-filter_complex", ";".join(graph), "-map", label]
        _run("ffmpeg", f"渲染Timeline片段 {clip.id}", [
            "-hide_banner", "-loglevel", "error", "-xerror", "-filter_threads", "1", "-abort_on", "empty_output_stream",
            "-ss", _seconds(seek_us), "-i", str(path.resolve()), "-an",
            "-map_metadata", "-1", "-map_chapters", "-1", *filter_args,
            "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-bf", "0", "-pix_fmt", "yuv420p", "-video_track_timescale", str(timeline.fps.num * 1000),
            str(output),
        ], cancel_event=context.cancel_event)

    def _owner(self, project_id: str) -> str:
        with self.database.read() as connection:
            row = connection.execute("SELECT owner_id FROM projects WHERE project_id = ?", (project_id,)).fetchone()
        if row is None:
            raise ServiceError(404, "project_not_found", "项目不存在")
        return str(row["owner_id"])

    def _audio(
        self, timeline: Timeline, temp: Path, fade_map: dict[str, tuple[int, int]], context: JobContext,
        warnings: list[str], effects: list[str],
    ) -> list[tuple[Path, TimelineClip]]:
        rendered: list[tuple[Path, TimelineClip]] = []
        clips = [
            (track, clip) for track in timeline.tracks if track.kind == "audio" for clip in track.clips
            if not clip.muted and clip.volume > 0
        ]
        clips.sort(key=lambda pair: (pair[0].z_order, pair[1].timeline_start, pair[1].id))
        sample_rate = timeline.audio_sample_rate
        for index, (track, clip) in enumerate(clips):
            try:
                path, asset = self._asset_path(timeline.project_id, self._owner(timeline.project_id), clip)
            except ServiceError as exc:
                legacy_music = track.role == "music" and timeline.metadata.get("origin") == "legacy_edit_plan"
                if legacy_music and exc.code in {"media_missing", "media_corrupt"}:
                    warning = "配乐不存在或无法读取，已按原声设置继续导出。"
                    if warning not in warnings:
                        warnings.append(warning)
                    if "已加入背景配乐" in effects:
                        effects.remove("已加入背景配乐")
                    continue
                raise
            probe = _json_loads(asset["probe_json"])
            stream = probe.get("audio_stream_index")
            if stream is None:
                warning = f"素材 {clip.asset_id} 没有可用音轨，已跳过。"
                if warning not in warnings:
                    warnings.append(warning)
                continue
            start_sample = (clip.timeline_start * sample_rate + 500_000) // 1_000_000
            end_sample = ((clip.timeline_start + clip.duration_us) * sample_rate + 500_000) // 1_000_000
            samples = max(1, end_sample - start_sample)
            filters = [
                f"aresample={sample_rate}:async=1:first_pts=0",
                "pan=stereo|c0=c0|c1=c0" if int(probe.get("audio_channels", 2)) == 1 else
                "aformat=sample_fmts=fltp:channel_layouts=stereo",
                *([_atempo(clip.playback_rate)] if clip.playback_rate.num != clip.playback_rate.den else []),
                f"volume={clip.volume:.9f}:precision=double",
                f"apad=whole_len={samples}", f"atrim=end_sample={samples}",
            ]
            volume_effect = next((e for e in clip.effects if e.registry_id == "volume"), None)
            gain_factors: list[str] = []
            if volume_effect:
                gain_factors.append(f"({expression(volume_effect, 'gain', 't')})")
            for effect in clip.effects:
                if effect.registry_id not in {"fade_in", "fade_out"}:
                    continue
                params = defaults(effect)
                start_s = int(params["start_us"]) / 1_000_000.0
                duration_s = int(params["duration_us"]) / 1_000_000.0
                u = f"clip((t-{start_s:.12g})/{duration_s:.12g},0,1)"
                gain_factors.append(f"({u})" if effect.registry_id == "fade_in" else f"(1-({u}))")
            if gain_factors:
                gain = "*".join(gain_factors)
                filters.append(f"aeval=exprs='val(0)*({gain})|val(1)*({gain})':c=stereo")
            fade_in, fade_out = fade_map.get(clip.linked_group_id or "", (0, 0))
            frame_samples = sample_rate * timeline.fps.den // timeline.fps.num
            for direction, first_frame, length in (("in", 0, fade_in), ("out", samples // frame_samples - fade_out - 1, fade_out)):
                if length and frame_samples:
                    first_sample = first_frame * frame_samples
                    if direction == "out" and timeline.transitions:
                        first_sample = samples - length * frame_samples
                    filters.append(
                        f"afade=t={direction}:ss={first_sample}:ns={length * frame_samples}"
                    )
            output = temp / f"audio-{index:04d}.wav"
            args = ["-hide_banner", "-loglevel", "error", "-xerror"]
            if clip.loop:
                # Loop an immutable PCM copy of precisely the selected interval.
                # Looping the Asset itself also plays its unselected head/tail.
                loop_source = temp / f"loop-source-{index:04d}.wav"
                source_samples = max(1, ((clip.source_out - clip.source_in) * sample_rate + 500_000) // 1_000_000)
                _run("ffmpeg", f"准备循环音频区间 {clip.id}", [
                    "-hide_banner", "-loglevel", "error", "-xerror",
                    "-ss", _seconds(clip.source_in), "-i", str(path.resolve()),
                    "-map", f"0:{stream}", "-af",
                    f"aresample={sample_rate}:async=1:first_pts=0,"
                    + ("pan=stereo|c0=c0|c1=c0," if int(probe.get("audio_channels", 2)) == 1 else
                       "aformat=sample_fmts=fltp:channel_layouts=stereo,")
                    +
                    f"apad=whole_len={source_samples},atrim=end_sample={source_samples},asetpts=PTS-STARTPTS",
                    "-c:a", "pcm_s16le", "-ar", str(sample_rate), "-ac", "2", str(loop_source),
                ], cancel_event=context.cancel_event)
                args.extend(["-stream_loop", "-1"])
                args.extend(["-i", str(loop_source), "-map", "0:a:0"])
            else:
                args.extend(["-ss", _seconds(clip.source_in), "-i", str(path.resolve()), "-map", f"0:{stream}"])
            args.extend([
                "-af", ",".join(filters), "-c:a", "pcm_s16le", "-ar", str(sample_rate), "-ac", "2",
                str(output),
            ])
            _run("ffmpeg", f"渲染音频片段 {clip.id}", args, cancel_event=context.cancel_event)
            rendered.append((output, clip))
            context.check(progress=0.55 + 0.25 * (index + 1) / max(1, len(clips)))
        return rendered

    @staticmethod
    def _sha256_file(path: Path) -> str:
        digest = hashlib.sha256()
        with io_path(path).open("rb") as handle:
            for chunk in iter(lambda: handle.read(1_048_576), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _decode_stream_facts(path: Path, cancel_event: Any) -> tuple[int, str]:
        argv = [
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
            "-vn", "-ac", "2", "-ar", "48000", "-f", "f32le", "pipe:1",
        ]
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        digest = hashlib.sha256()
        total_bytes = 0
        try:
            assert proc.stdout is not None
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    proc.kill()
                    raise JobCancelled("final audio validation cancelled")
                chunk = proc.stdout.read(1_048_576)
                if not chunk:
                    break
                digest.update(chunk)
                total_bytes += len(chunk)
            stderr = proc.stderr.read(8192) if proc.stderr is not None else b""
            returncode = proc.wait(timeout=60)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)
        if returncode != 0 or total_bytes % 8 != 0:
            raise ServiceError(422, "invalid_artifact", "最终成片音频完整解码失败")
        return total_bytes // 8, digest.hexdigest()

    def _audit_normalized_output(
        self, final_path: Path, source_aac: Path, expected_samples: int, context: JobContext,
    ) -> dict[str, Any]:
        cancel = getattr(context, "cancel_event", None)
        final_samples, final_hash = self._decode_stream_facts(final_path, cancel)
        source_samples, source_hash = self._decode_stream_facts(source_aac, cancel)
        if final_samples != expected_samples or source_samples != expected_samples or final_hash != source_hash:
            raise ServiceError(422, "invalid_artifact", "归一化成品音频样本或已测AAC解码一致校验失败")
        probe_meta = json.loads(_run("ffprobe", "核验归一化音频包", [
            "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", str(final_path),
        ], cancel_event=cancel))
        streams = probe_meta.get("streams", [])
        audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
        if audio is None or (
            audio.get("codec_name") != "aac"
            or int(audio.get("sample_rate", 0)) != 48_000
            or int(audio.get("channels", 0)) != 2
        ):
            raise ServiceError(422, "invalid_artifact", "归一化成片音频流规格不符合要求")
        if int(audio.get("initial_padding", -1)) != 1024:
            raise ServiceError(422, "invalid_artifact", "归一化成片AAC priming不符合要求")
        if "duration_ts" in audio and int(audio["duration_ts"]) != expected_samples:
            raise ServiceError(422, "invalid_artifact", "归一化成片AAC时长样本数不符合要求")
        packet_meta = json.loads(_run("ffprobe", "核验归一化AAC包时序", [
            "-v", "error", "-select_streams", "a:0", "-show_packets",
            "-show_entries", "packet=pts,duration:packet_side_data=skip_samples,discard_padding",
            "-of", "json", str(final_path),
        ], cancel_event=cancel))
        packets = packet_meta.get("packets", [])
        data_packets = math.ceil(expected_samples / 1024)
        expected_discard = data_packets * 1024 - expected_samples
        if len(packets) != data_packets + 1:
            raise ServiceError(422, "invalid_artifact", "归一化成片AAC包数不符合精确样本约束")
        pts = [int(packet.get("pts")) for packet in packets]
        durations = [int(packet.get("duration", 0)) for packet in packets]
        # MP4/muxer versions expose an AAC tail either as a full 1024-sample
        # packet plus discard_padding, or as an already-shortened final packet
        # with the same discard_padding.  Both are exact only when the presented
        # endpoint is the frozen Timeline sample count; every earlier packet is
        # still required to be a full, contiguous AAC frame.
        if pts[0] != -1024 or any(duration != 1024 for duration in durations[:-1]):
            raise ServiceError(422, "invalid_artifact", "归一化成片AAC包时长/起始pts不符合要求")
        trimmed_duration = 1024 - expected_discard
        if durations[-1] == 1024:
            presented_end = pts[-1] + durations[-1] - expected_discard
            tail_mode = "full_with_discard"
        elif durations[-1] == trimmed_duration:
            presented_end = pts[-1] + durations[-1]
            tail_mode = "trimmed"
        else:
            raise ServiceError(422, "invalid_artifact", "归一化成片AAC末包时长不符合精确尾裁剪约束")
        if presented_end != expected_samples:
            raise ServiceError(422, "invalid_artifact", "归一化成片AAC末包呈现终点不符合预期样本数")
        for index in range(1, len(pts)):
            if pts[index] - pts[index - 1] != 1024:
                raise ServiceError(422, "invalid_artifact", "归一化成片AAC包PTS存在跳变")
        first_side = (packets[0].get("side_data_list") or [{}])[0]
        last_side = (packets[-1].get("side_data_list") or [{}])[0]
        if int(first_side.get("skip_samples", 0)) != 1024:
            raise ServiceError(422, "invalid_artifact", "归一化成片AAC首包skip_samples不符合要求")
        if int(last_side.get("discard_padding", 0)) != expected_discard:
            raise ServiceError(422, "invalid_artifact", "归一化成片AAC尾包discard_padding不符合要求")
        for packet in packets[1:-1]:
            side = (packet.get("side_data_list") or [{}])[0]
            if int(side.get("skip_samples", 0)) != 0 or int(side.get("discard_padding", 0)) != 0:
                raise ServiceError(422, "invalid_artifact", "归一化成片中间AAC包出现意外裁剪")
        return {
            "decoded_samples": final_samples,
            "decoded_pcm_sha256": final_hash,
            "matches_dsp_aac_decoded_sha256": source_hash,
            "packet_count": len(packets),
            "data_packets": data_packets,
            "first_pts": pts[0],
            "last_pts": pts[-1],
            "last_discard_padding": expected_discard,
            "last_packet_duration": durations[-1],
            "last_packet_duration_mode": tail_mode,
            "presented_end_samples": presented_end,
            "initial_padding": 1024,
            "pts_contiguous": True,
            "all_packets_duration_1024": all(duration == 1024 for duration in durations),
        }

    def _build_mix(
        self, timeline: Timeline, audio: list[tuple[Path, TimelineClip]], mix_path: Path,
        cwd: Path, context: JobContext,
    ) -> None:
        sample_rate = timeline.audio_sample_rate
        total_samples = max(1, (quantized_duration_us(timeline) * sample_rate + 500_000) // 1_000_000)
        roles = {track.id: track.role for track in timeline.tracks}
        ducking: dict[int, dict[str, Any]] = {}
        originals: set[int] = set()
        for index, (_, clip) in enumerate(audio):
            if roles.get(clip.track_id) == "original":
                originals.add(index)
            if roles.get(clip.track_id) == "music":
                effect = next((
                    item for item in clip.effects
                    if item.registry_id == "ducking" and bool(defaults(item)["enabled"])
                ), None)
                if effect is not None:
                    ducking[index] = defaults(effect)
        mix_args = ["-hide_banner", "-loglevel", "error", "-xerror", "-y"]
        for path, _ in audio:
            mix_args.extend(["-i", str(path)])
        filters: list[str] = []
        final_labels: list[str] = []
        sidechain_labels: list[str] = []
        for index, (_, clip) in enumerate(audio):
            start_samples = (clip.timeline_start * sample_rate + 500_000) // 1_000_000
            end_samples = min(
                total_samples,
                ((clip.timeline_start + clip.duration_us) * sample_rate + 500_000) // 1_000_000,
            )
            base_in = f"[{index}:a]aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS"
            if index in originals and ducking:
                # Process original stems once, then split into mix and sidechain
                # control so neither consumes the other's input pad.
                if index in ducking:
                    raise ServiceError(422, "effect_track_mismatch", "原声轨片段不能设置music自动避让")
                filters.append(
                    f"{base_in},adelay={start_samples}S:all=1,apad=whole_len={total_samples},"
                    f"atrim=end_sample={total_samples},asetpts=PTS-STARTPTS[origbase{index}];"
                    f"[origbase{index}]asplit=2[origmix{index}][origsc{index}]"
                )
                final_labels.append(f"[origmix{index}]")
                sidechain_labels.append(f"[origsc{index}]")
            elif index in ducking:
                continue  # built after the sidechain bus in the bounded ducking pass
            else:
                label = f"a{index}"
                filters.append(
                    f"[{index}:a]adelay={start_samples}S:all=1,"
                    f"apad=whole_len={end_samples},atrim=end_sample={end_samples},"
                    f"asetpts=PTS-STARTPTS[{label}]"
                )
                final_labels.append(f"[{label}]")
        if ducking:
            if sidechain_labels:
                if len(sidechain_labels) == 1:
                    sc_join = f"{sidechain_labels[0]}anull"
                else:
                    sc_join = (
                        "".join(sidechain_labels)
                        + f"amix=inputs={len(sidechain_labels)}:duration=longest:normalize=0"
                    )
                filters.append(
                    f"{sc_join},apad=whole_len={total_samples},atrim=end_sample={total_samples},"
                    "asetpts=PTS-STARTPTS[sc]"
                )
            else:
                filters.append(
                    f"anullsrc=r={sample_rate}:cl=stereo,atrim=end_sample={total_samples},"
                    "asetpts=PTS-STARTPTS[sc]"
                )
            duck_indexes = sorted(ducking)
            if len(duck_indexes) == 1:
                filters.append("[sc]anull[sc0]")
            else:
                filters.append("[sc]asplit=" + str(len(duck_indexes)) + "".join(
                    f"[sc{k}]" for k in range(len(duck_indexes))
                ))
            guard = sample_rate  # 1 second protection tail on both compressor inputs
            padded = total_samples + guard
            for k, index in enumerate(duck_indexes):
                clip = audio[index][1]
                params = ducking[index]
                start_samples = (clip.timeline_start * sample_rate + 500_000) // 1_000_000
                threshold = 10.0 ** (float(params["threshold_db"]) / 20.0)
                mix_amount = 1.0 - 10.0 ** (-float(params["amount_db"]) / 20.0)
                filters.append(
                    f"[{index}:a]aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS,"
                    f"adelay={start_samples}S:all=1,apad=whole_len={padded},"
                    f"atrim=end_sample={padded},asetpts=PTS-STARTPTS[duckmain{k}];"
                    f"[sc{k}]apad=whole_len={padded},atrim=end_sample={padded},"
                    f"asetpts=PTS-STARTPTS[scguard{k}];"
                    f"[duckmain{k}][scguard{k}]sidechaincompress="
                    f"threshold={threshold:.12g}:ratio={float(params['ratio']):.12g}:"
                    f"attack={float(params['attack_ms']):.12g}:release={float(params['release_ms']):.12g}:"
                    "makeup=1:knee=1:link=maximum:detection=rms:level_sc=1:"
                    f"mix={mix_amount:.12g},atrim=end_sample={total_samples},"
                    f"asetpts=PTS-STARTPTS[duck{k}]"
                )
                final_labels.append(f"[duck{k}]")
        if len(final_labels) != len(audio):
            raise ServiceError(422, "invalid_render_input", "音频混音分支数量不一致")
        filters.append(
            "".join(final_labels) + f"amix=inputs={len(final_labels)}:duration=longest:normalize=0,"
            f"apad=whole_len={total_samples},atrim=end_sample={total_samples},"
            "alimiter=limit=0.95:level=0:latency=1[mix]"
        )
        mix_args.extend([
            "-filter_complex", ";".join(filters), "-map", "[mix]",
            "-c:a", "pcm_f32le", "-ar", str(sample_rate), "-ac", "2", str(mix_path),
        ])
        # R030 P001: always render exact mixed PCM before any AAC packaging.
        _run("ffmpeg", "混合Timeline音频", mix_args, cancel_event=context.cancel_event)
        context.check(progress=0.85)

    def _mux(
        self, timeline: Timeline, base: Path, audio: list[tuple[Path, TimelineClip]],
        vtt: Path | None, output: Path, cwd: Path, context: JobContext, *,
        normalization_permission: dict[str, Any] | None = None,
        normalization_quota_bytes: int | None = None,
        purpose: str = "export", timeline_ref: dict[str, Any] | None = None,
        job_id: str | None = None, warnings: list[str] | None = None,
        effects: list[str] | None = None, scope_timeline: Timeline | None = None,
    ) -> dict[str, Any]:
        sample_rate = timeline.audio_sample_rate
        total_samples = max(1, (quantized_duration_us(timeline) * sample_rate + 500_000) // 1_000_000)
        normalize = timeline.audio_master.normalization == "normalize"
        quota = _validate_normalization_quota(normalization_quota_bytes) if normalize else MAX_QUOTA_BYTES
        mix_path = cwd / "audio-mix.wav"
        permission: dict[str, Any] | None = None
        allow_dynamic = False
        overrides = False
        fingerprint: str | None = None
        scope_digest: str | None = None
        scope_source = scope_timeline if scope_timeline is not None else timeline
        if normalize:
            if sample_rate != 48_000:
                raise ServiceError(422, "normalization_requires_48k", "响度归一化仅支持48kHz Timeline")
            canonical_ref = TimelineService._ref(scope_source.revision, scope_source)
            stored_ref = timeline_ref if isinstance(timeline_ref, dict) else canonical_ref
            if (
                stored_ref.get("revision") != scope_source.revision
                or stored_ref.get("hash") != canonical_ref["hash"]
            ):
                raise ServiceError(409, "stale_job", "冻结Timeline引用与当前内容不一致")
            service = TimelineService(self.database, self.projects, self.assets, self.jobs)
            raw_permission = normalization_permission if isinstance(normalization_permission, dict) else None
            if job_id is not None and raw_permission is None:
                raise ServiceError(409, "normalization_authorization_invalid", "归一化任务缺少服务端冻结权限")
            if raw_permission is not None:
                if type(raw_permission.get("allow_dynamic")) is not bool:
                    raise ServiceError(422, "normalization_authorization_invalid", "归一化权限格式无效")
                allow_dynamic = raw_permission["allow_dynamic"]
            scope = service.build_normalization_scope(
                scope_source.project_id, scope_source, stored_ref, purpose=purpose,
                allow_dynamic=allow_dynamic,
            )
            scope_digest = service.normalization_scope_digest(scope)
            fingerprint = service.normalization_candidate_fingerprint(
                self._owner(scope_source.project_id), scope_source.project_id, scope_digest,
            )
            overrides = bool(scope["overrides_protected_audio"])
            if raw_permission is not None:
                if (
                    raw_permission.get("scope_digest") != scope_digest
                    or raw_permission.get("candidate_fingerprint") != fingerprint
                    or bool(raw_permission.get("overrides_protected_audio")) != overrides
                ):
                    raise ServiceError(
                        409, "normalization_authorization_scope_mismatch",
                        "归一化冻结权限与当前保存的重建候选不一致",
                    )
                permission = raw_permission
            elif overrides:
                raise ServiceError(
                    409, "normalization_override_authorization_required",
                    "本次归一化会影响受保护音频片段，缺少当前revision的单次授权",
                )
            authorization_required = bool(overrides or allow_dynamic)
            if job_id is not None and authorization_required:
                owner_id = self._owner(scope_source.project_id)
                with self.database.read() as connection:
                    consumption = TimelineService.normalization_consumption_for_job(
                        connection, owner_id, scope_source.project_id, job_id,
                    )
                if (
                    consumption is None
                    or consumption.get("candidate_fingerprint") != fingerprint
                    or consumption.get("purpose") != purpose
                ):
                    raise ServiceError(
                        409, "normalization_authorization_invalid",
                        "归一化单次授权未消费或与当前job/candidate不一致",
                    )
        if audio:
            self._build_mix(timeline, audio, mix_path, cwd, context)
        elif normalize:
            mix_args = [
                "-hide_banner", "-loglevel", "error", "-xerror", "-y", "-f", "lavfi",
                "-i", f"anullsrc=r={sample_rate}:cl=stereo", "-map", "0:a:0",
                "-af", f"apad=whole_len={total_samples},atrim=end_sample={total_samples},asetpts=PTS-STARTPTS",
                "-c:a", "pcm_f32le", "-ar", str(sample_rate), "-ac", "2", str(mix_path),
            ]
            _run("ffmpeg", "生成静音混音PCM", mix_args, cancel_event=context.cancel_event)
            context.check(progress=0.85)

        if normalize:
            mix_size = io_path(mix_path).stat().st_size
            estimated = estimate_work_bytes(total_samples, input_bytes=mix_size)
            existing_job_bytes = _directory_bytes(cwd.parent)
            if existing_job_bytes + estimated > quota:
                raise ServiceError(
                    413, "normalization_resource_limit", "音频归一化临时空间超过资源上限"
                )
            free = _disk_free_bytes(cwd.parent)
            if free < max(0, estimated - mix_size) + DISK_RESERVE_BYTES:
                raise ServiceError(
                    413, "normalization_resource_limit", "磁盘剩余空间不足以完成响度归一化"
                )
            dsp_quota = quota
            # The audited DSP module intentionally normalizes ordinary Windows
            # paths and cannot operate inside an extended \\?\ deep job path.
            # Use a private short system temp workspace; copy/hardlink the exact
            # mixed PCM, then clean it up on every return/failure.
            with TemporaryDirectory(prefix="aiclip-dsp-") as dsp_temp:
                dsp_dir = Path(dsp_temp)
                short_mix = dsp_dir / "mix.wav"
                try:
                    os.link(io_path(mix_path), short_mix)
                except OSError:
                    free_short = _disk_free_bytes(dsp_dir)
                    if free_short < mix_size + DISK_RESERVE_BYTES:
                        raise ServiceError(
                            413, "normalization_resource_limit",
                            "临时盘剩余空间不足以复制混音到归一化工作区",
                        )
                    shutil.copyfile(io_path(mix_path), short_mix)
                free_dsp = _disk_free_bytes(dsp_dir)
                if free_dsp < max(0, estimated - mix_size) + DISK_RESERVE_BYTES:
                    raise ServiceError(
                        413, "normalization_resource_limit", "归一化临时盘剩余空间不足"
                    )
                try:
                    result = normalize_audio(
                        short_mix, dsp_dir,
                        NormalizationConfig(mode="normalize", allow_dynamic=allow_dynamic),
                        expected_samples=total_samples,
                        cancel_event=getattr(context, "cancel_event", None),
                        timeout_s=3600.0, quota_bytes=dsp_quota,
                    )
                except AudioDspCancelled as exc:
                    raise JobCancelled("响度归一化已取消") from exc
                except AudioDspTimeout as exc:
                    raise ServiceError(422, "normalization_timeout", "响度归一化超过时间上限，未发布") from exc
                except AudioDspResourceError as exc:
                    raise ServiceError(
                        413, "normalization_resource_limit", f"响度归一化资源失败（{exc.code}），未发布"
                    ) from exc
                except AudioDspValidationError as exc:
                    raise ServiceError(
                        422, "normalization_failed", f"响度归一化输入校验失败（{exc.code}），未发布"
                    ) from exc
                except AudioDspError as exc:
                    raise ServiceError(
                        422, "normalization_failed", f"响度归一化失败（{exc.code}），未发布"
                    ) from exc
                context.check(progress=0.88)
                if result.status == "authorization_required":
                    if not allow_dynamic:
                        raise ServiceError(
                            409, "normalization_dynamic_authorization_required",
                            "线性增益不足以达到登记响度/峰值目标，未开启动态限幅；请显式查看风险并单次授权后重试",
                        )
                    raise ServiceError(422, "normalization_failed", "动态归一化仍返回需要授权，未发布")
                if result.status in {"normalization_target_unmet", "unmeasurable_too_short"}:
                    code = (
                        "normalization_unmeasurable_too_short"
                        if result.status == "unmeasurable_too_short"
                        else "normalization_target_unmet"
                    )
                    reason = result.failure_reason or result.status
                    raise ServiceError(
                        422, code, f"响度归一化未达登记目标（{reason}），未发布"
                    )
                if result.status not in {"target_met", "silence_or_below_gate"} or not result.outputs_published:
                    raise ServiceError(422, "normalization_failed", "响度归一化未返回可发布结果")
                if (
                    result.output_pcm_samples != total_samples
                    or result.output_aac_decoded_samples != total_samples
                    or result.pair_manifest is None
                    or result.pcm_output is None or result.aac_output is None
                ):
                    raise ServiceError(422, "normalization_failed", "响度归一化输出样本或不可变pair不完整")
                try:
                    pair_pcm, pair_aac = resolve_audio_pair(
                        result.pair_manifest, workdir=dsp_dir,
                        cancel_event=getattr(context, "cancel_event", None), timeout_s=120.0,
                    )
                except AudioDspCancelled as exc:
                    raise JobCancelled("响度归一化pair校验已取消") from exc
                except AudioDspValidationError as exc:
                    raise ServiceError(
                        422, "normalization_failed", f"归一化不可变pair读取校验失败（{exc.code}）"
                    ) from exc
                if (
                    self._sha256_file(pair_pcm) != result.output_pcm_sha256
                    or self._sha256_file(pair_aac) != result.output_aac_sha256
                ):
                    raise ServiceError(422, "normalization_failed", "归一化pair摘要与结果不一致")
                if result.status == "silence_or_below_gate" and warnings is not None:
                    warnings.append(
                        f"响度归一化已旁路：静音或低于测量门限（未达到-16 LUFS目标；{result.bypass_reason}）"
                    )
                args = [
                    "-hide_banner", "-loglevel", "error", "-xerror", "-y",
                    "-i", str(base), "-i", str(pair_aac), "-map", "0:v:0", "-map", "1:a:0",
                ]
                if vtt is not None:
                    args.extend(["-vf", _subtitles_filter(vtt), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20"])
                else:
                    args.extend(["-c:v", "copy"])
                # Reuse the DSP-measured AAC bitstream as-is; never re-encode PCM/AAC.
                args.extend([
                    "-c:a", "copy", "-t", _seconds(quantized_duration_us(timeline)),
                    "-movflags", "+faststart",
                    "-video_track_timescale", str(timeline.fps.num * 1000), str(output),
                ])
                _run("ffmpeg", "封装Timeline成片", args, cancel_event=context.cancel_event)
                final_audit = self._audit_normalized_output(output, pair_aac, total_samples, context)
                mix_sha = self._sha256_file(mix_path)
                final_sha = self._sha256_file(output)
                norm_report = {
                    "requested": True,
                    "status": result.status,
                    "mode": result.mode,
                    "target_met": result.target_met,
                    "failure_reason": result.failure_reason,
                    "bypass_reason": result.bypass_reason,
                    "preset_id": result.preset.get("preset_id"),
                    "algorithm_version": result.algorithm_version,
                    "attempts_used": result.attempts_used,
                    "input_samples": result.input_samples,
                    "output_pcm_samples": result.output_pcm_samples,
                    "output_aac_decoded_samples": result.output_aac_decoded_samples,
                    "output_pcm_sha256": result.output_pcm_sha256,
                    "output_aac_sha256": result.output_aac_sha256,
                    "input_measurement": result.input_measurement,
                    "pcm_measurement": (result.final_output or {}).get("pcm_measurement"),
                    "aac_measurement": (result.final_output or {}).get("aac_measurement"),
                    "dynamic_processing": result.dynamic_processing,
                    "final_validation": final_audit,
                    "allow_dynamic": allow_dynamic,
                    "overrides_protected_audio": overrides,
                }
                audio_report = {
                    "audio_mix_sha256": mix_sha,
                    "output_pcm_sha256": result.output_pcm_sha256,
                    "output_aac_sha256": result.output_aac_sha256,
                    "final_artifact_sha256": final_sha,
                    "final_validation": final_audit,
                }
                fence = {
                    "required": True,
                    "normalized": True,
                    "timeline_id": scope_source.id,
                    "timeline_ref": stored_ref,
                    "base_revision": scope_source.revision,
                    "purpose": purpose,
                    "allow_dynamic": allow_dynamic,
                    "overrides_protected_audio": overrides,
                    "authorization_required": bool(overrides or allow_dynamic),
                    "scope_digest": scope_digest,
                    "candidate_fingerprint": fingerprint,
                    "registry_version": REGISTRY_VERSION,
                    "preset_id": result.preset.get("preset_id"),
                    "algorithm_version": result.algorithm_version,
                    "output_pcm_sha256": result.output_pcm_sha256,
                    "output_aac_sha256": result.output_aac_sha256,
                    "final_artifact_sha256": final_sha,
                    "audio_mix_sha256": mix_sha,
                    "normalization": norm_report,
                }
                return {"normalization": norm_report, "audio": audio_report, "publish_fence": fence}
        else:
            if audio:
                args = ["-hide_banner", "-loglevel", "error", "-xerror", "-y",
                        "-i", str(base), "-i", str(mix_path), "-map", "0:v:0", "-map", "1:a:0"]
            else:
                args = ["-hide_banner", "-loglevel", "error", "-xerror", "-y", "-i", str(base),
                        "-f", "lavfi", "-i", f"anullsrc=r={sample_rate}:cl=stereo",
                        "-map", "1:a:0", "-map", "0:v:0"]
            if vtt is not None:
                args.extend(["-vf", _subtitles_filter(vtt), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20"])
            else:
                args.extend(["-c:v", "copy"])
            args.extend([
                "-c:a", "aac", "-b:a", "192k", "-ar", str(sample_rate), "-ac", "2",
                "-t", _seconds(quantized_duration_us(timeline)), "-movflags", "+faststart",
                "-video_track_timescale", str(timeline.fps.num * 1000), str(output),
            ])
            _run("ffmpeg", "封装Timeline成片", args, cancel_event=context.cancel_event)
            return {}
