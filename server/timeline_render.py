"""Deterministic real-FFmpeg compiler for frozen Timeline IR revisions."""
from __future__ import annotations

import json
import sqlite3
from html import escape
from pathlib import Path
from core.filesystem import io_path
from core.editor import _ffmpeg_path, _subtitles_filter
from tempfile import TemporaryDirectory
from typing import Any

from core.editor import _run
from server.artifacts import ArtifactService
from server.assets import AssetService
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
from server.worker import JobContext, JobOutcome


def _seconds(value_us: int) -> str:
    return f"{value_us / 1_000_000:.9f}"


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
        io_path(workdir).mkdir(parents=True, exist_ok=True)
        result = self._render(timeline, workdir, context)
        expected_us = quantized_duration_us(timeline)
        artifact = self.artifacts.publish(
            claimed, output=result["output"], revision=timeline.revision,
            expected_duration_us=expected_us,
            result_details={
                "warnings": result["warnings"], "effects": result["effects"],
                "subtitles_vtt": result["subtitles_vtt"], "timeline_id": timeline.id,
                "timeline_revision": timeline.revision, "expected_duration_us": expected_us,
            },
            cancel_event=context.cancel_event,
        )
        return JobOutcome("succeeded", {
            "artifact_id": artifact.artifact_id, "download_url": artifact.download_url,
            "warnings": result["warnings"], "effects": result["effects"],
            "subtitles_vtt": result["subtitles_vtt"], "timeline_id": timeline.id,
            "timeline_revision": timeline.revision, "expected_duration_us": expected_us,
        })

    def _asset_path(self, claimed_project: str, owner: str, clip: TimelineClip) -> tuple[Path, sqlite3.Row]:
        if not clip.asset_id or not clip.source:
            raise ServiceError(422, "asset_not_usable", "媒体片段缺少冻结Asset引用")
        path, row = self.assets.media_path(owner, claimed_project, clip.asset_id)
        if row["content_hash"] != clip.source.content_hash:
            raise ServiceError(409, "asset_changed", "素材内容与Timeline冻结引用不一致")
        return path, row

    def _render(self, timeline: Timeline, workdir: Path, context: JobContext) -> dict[str, Any]:
        output = workdir / "output.mp4"
        warnings = list(timeline.metadata.get("warnings", []))
        effects: list[str] = []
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
            self._mux(timeline, base, audio_files, vtt_path, pending, temp, context)
            context.check(progress=0.9)
            if io_path(output).exists():
                raise ServiceError(409, "render_output_exists", "当前attempt已有输出，未覆盖")
            io_path(pending).replace(io_path(output))
        return {"output": output, "warnings": warnings, "effects": effects, "subtitles_vtt": subtitles}

    def _video(
        self, timeline: Timeline, temp: Path, context: JobContext,
    ) -> tuple[Path, dict[str, tuple[int, int]], int, str | None]:
        populated = [track for track in timeline.tracks if track.kind == "video" and track.clips]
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
        io_path(manifest).write_text("\n".join(f"file '{name}'" for name in files) + "\n", encoding="ascii")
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
        for direction, first_frame, length in (("in", 0, fade_in), ("out", frames - fade_out - 1, fade_out)):
            if length:
                video_filter += f",fade=t={direction}:s={first_frame}:n={length}"
        _run("ffmpeg", f"渲染Timeline片段 {clip.id}", [
            "-hide_banner", "-loglevel", "error", "-xerror", "-abort_on", "empty_output_stream",
            "-ss", _seconds(seek_us), "-i", str(path.resolve()), "-map", f"0:{stream}", "-an",
            "-map_metadata", "-1", "-map_chapters", "-1", "-vf", video_filter,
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
                "aformat=sample_fmts=s16:channel_layouts=stereo",
                _atempo(clip.playback_rate), f"volume={clip.volume:.9f}",
                f"apad=whole_len={samples}", f"atrim=end_sample={samples}",
            ]
            fade_in, fade_out = fade_map.get(clip.linked_group_id or "", (0, 0))
            frame_samples = sample_rate * timeline.fps.den // timeline.fps.num
            for direction, first_frame, length in (("in", 0, fade_in), ("out", samples // frame_samples - fade_out - 1, fade_out)):
                if length and frame_samples:
                    filters.append(
                        f"afade=t={direction}:ss={first_frame * frame_samples}:ns={length * frame_samples}"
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
                    "aformat=sample_fmts=s16:channel_layouts=stereo,"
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

    def _mux(
        self, timeline: Timeline, base: Path, audio: list[tuple[Path, TimelineClip]],
        vtt: Path | None, output: Path, cwd: Path, context: JobContext,
    ) -> None:
        sample_rate = timeline.audio_sample_rate
        total_samples = max(1, (quantized_duration_us(timeline) * sample_rate + 500_000) // 1_000_000)
        args = ["-hide_banner", "-loglevel", "error", "-xerror", "-i", str(base)]
        if audio:
            for path, _ in audio:
                args.extend(["-i", str(path)])
            filters = []
            labels = []
            for index, (_, clip) in enumerate(audio):
                start_samples = (clip.timeline_start * sample_rate + 500_000) // 1_000_000
                end_samples = min(
                    total_samples,
                    ((clip.timeline_start + clip.duration_us) * sample_rate + 500_000) // 1_000_000,
                )
                label = f"a{index}"
                filters.append(
                    f"[{index + 1}:a]adelay={start_samples}S:all=1,"
                    f"apad=whole_len={end_samples},atrim=end_sample={end_samples},"
                    f"asetpts=PTS-STARTPTS[{label}]"
                )
                labels.append(f"[{label}]")
            filters.append(
                "".join(labels) + f"amix=inputs={len(labels)}:duration=longest:normalize=0,"
                f"atrim=end_sample={total_samples},alimiter=limit=0.95:level=0:latency=1[mix]"
            )
            args.extend(["-filter_complex", ";".join(filters), "-map", "[mix]"])
        else:
            args.extend(["-f", "lavfi", "-i", f"anullsrc=r={sample_rate}:cl=stereo", "-map", "1:a:0"])
        args.extend(["-map", "0:v:0"])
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
