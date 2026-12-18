"""从原片裁切、归一化并发布成片。"""

import json
import subprocess
import threading
import time
from dataclasses import dataclass
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from .schemas import Clip, EditPlan, RenderOptions, Source
from .filesystem import comparison_path, io_path

_WIDTH, _HEIGHT = 1280, 720
_FPS, _SAMPLE_RATE = 30, 48_000
_FADE_FRAMES = 6


def _ffmpeg_path(path: Path) -> str:
    """FFmpeg URL/concat syntax needs normal absolute slash-separated names."""
    return comparison_path(path.absolute()).as_posix()


def _subtitles_filter(path: Path) -> str:
    """Escape filename option and filtergraph separately; argv has no shell."""
    value = _ffmpeg_path(path)
    value = value.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")
    for character in ("\\", "'", "[", "]", ",", ";"):
        value = value.replace(character, "\\" + character)
    return "subtitles=filename=" + value


@dataclass(frozen=True)
class RenderedMedia:
    path: Path
    subtitles_vtt: str | None
    warnings: tuple[str, ...]
    effects: tuple[str, ...]


def _run(
    program: str,
    stage: str,
    args: list[str],
    *,
    cwd: Path | None = None,
    cancel_event: threading.Event | None = None,
) -> str:
    # CreateProcess cwd rejects extended syntax. Renderers use absolute inputs.
    cwd = comparison_path(cwd) if cwd is not None else None
    if cancel_event is None:
        # Preserve the exact legacy path for existing callers and fault injection.
        try:
            result = subprocess.run(
                [program, *args], check=True, stdin=subprocess.DEVNULL,
                capture_output=True, encoding="utf-8", errors="replace", timeout=900, cwd=cwd,
            )
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or "").strip()
            raise RuntimeError(f"{stage}失败（{program} 退出码 {exc.returncode}）\n{detail}") from exc
        except FileNotFoundError as exc:
            raise RuntimeError(f"{stage}失败，找不到 {program}，请检查 FFmpeg 安装和 PATH") from exc
        except OSError as exc:
            raise RuntimeError(f"{stage}失败，无法运行 {program}（{exc}）") from exc
        return result.stdout

    process: subprocess.Popen[str] | None = None
    started = time.monotonic()
    try:
        process = subprocess.Popen(
            [program, *args], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            encoding="utf-8", errors="replace", cwd=cwd,
        )
        while True:
            if cancel_event.is_set():
                process.kill()
                process.communicate()
                raise RuntimeError("任务已取消，当前渲染未发布")
            try:
                stdout, stderr = process.communicate(timeout=0.1)
                break
            except subprocess.TimeoutExpired:
                if time.monotonic() - started > 900:
                    process.kill()
                    process.communicate()
                    raise subprocess.TimeoutExpired([program, *args], 900)
        if process.returncode:
            detail = (stderr or "").strip()
            raise RuntimeError(f"{stage}失败（{program} 退出码 {process.returncode}）\n{detail}")
        return stdout
    except FileNotFoundError as exc:
        raise RuntimeError(f"{stage}失败，找不到 {program}，请检查 FFmpeg 安装和 PATH") from exc
    except OSError as exc:
        raise RuntimeError(f"{stage}失败，无法运行 {program}（{exc}）") from exc
    finally:
        if process is not None and process.poll() is None:
            process.kill()
            process.communicate()


def _streams(
    source: Source, *, cancel_event: threading.Event | None = None,
) -> tuple[int, int | None]:
    if source.video_stream_index is not None:
        return source.video_stream_index, source.audio_stream_index
    stage = f"探测素材 {source.source_id}"
    result = _run("ffprobe", stage, [
        "-v", "error", "-show_entries", "stream=index,codec_type:stream_disposition=attached_pic",
        "-of", "json", str(source.path.resolve()),
    ], cancel_event=cancel_event)
    streams = json.loads(result).get("streams", [])
    video = next((
        stream["index"] for stream in streams
        if stream["codec_type"] == "video" and not stream.get("disposition", {}).get("attached_pic")
    ), None)
    audio = next((stream["index"] for stream in streams if stream["codec_type"] == "audio"), None)
    if video is None:
        raise RuntimeError(f"{stage}失败，找不到可剪辑的视频轨")
    return video, audio


def _render_segment(
    clip: Clip, source: Source, streams: tuple[int, int | None], frames: int, output: Path,
    *, keep_original: bool, fade_in: int, fade_out: int,
    cancel_event: threading.Event | None = None,
) -> None:
    video, audio = streams
    # 保留剪切点前的解码帧，才能截取落在相邻两帧之间的短片段。
    seek = max(0, clip.start - 1)
    start, end = clip.start - seek, clip.end - seek
    sample_count = frames * (_SAMPLE_RATE // _FPS)
    args = [
        "-hide_banner", "-loglevel", "error", "-xerror", "-abort_on", "empty_output_stream",
        "-ss", f"{seek:.9f}", "-i", str(source.path.resolve()),
    ]
    if audio is None or not keep_original:
        args.extend(["-f", "lavfi", "-i", f"anullsrc=r={_SAMPLE_RATE}:cl=stereo"])
        audio_map = "1:a:0"
        audio_filter = f"atrim=end_sample={sample_count}"
    else:
        audio_map = f"0:{audio}"
        audio_filter = (
            f"atrim=start={start:.9f}:end={end:.9f},asetpts=PTS-{start:.9f}/TB,"
            f"aresample={_SAMPLE_RATE}:async=1:first_pts=0,"
            f"aformat=channel_layouts=stereo,apad=whole_len={sample_count},"
            f"atrim=end_sample={sample_count}"
        )

    # 输出帧数由 trim 限定，末帧可补齐取整后的段长。
    # 缩放使用显示宽高比，兼容带旋转元数据或非方形像素的输入。
    video_filter = (
        f"trim=end={end:.9f},tpad=stop_mode=clone:stop=-1,setpts=PTS-{start:.9f}/TB,"
        f"fps={_FPS}:start_time=0,trim=end_frame={frames},"
        f"scale=w='max(2,trunc(min({_WIDTH},{_HEIGHT}*dar)/2)*2)'"
        f":h='max(2,trunc(min({_HEIGHT},{_WIDTH}/dar)/2)*2)',"
        f"setsar=1,pad={_WIDTH}:{_HEIGHT}:(ow-iw)/2:(oh-ih)/2"
    )
    for direction, first_frame, length in (
        ("in", 0, fade_in), ("out", frames - fade_out - 1, fade_out),
    ):
        if length:
            video_filter += f",fade=t={direction}:s={first_frame}:n={length}"
            first_sample = first_frame * (_SAMPLE_RATE // _FPS)
            samples = length * (_SAMPLE_RATE // _FPS)
            audio_filter += f",afade=t={direction}:ss={first_sample}:ns={samples}"
    # 中间段使用 PCM，避免每段 AAC 编码在接缝引入填充或静音。
    args.extend([
        "-map", f"0:{video}", "-map", audio_map, "-map_metadata", "-1", "-map_chapters", "-1",
        "-vf", video_filter, "-af", audio_filter,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-bf", "0",
        "-pix_fmt", "yuv420p", "-video_track_timescale", str(_FPS * 1000),
        "-c:a", "pcm_s16le", "-ar", str(_SAMPLE_RATE), "-ac", "2", "-movie_timescale", str(_FPS * 1000),
        str(output),
    ])
    _run(
        "ffmpeg", f"裁切片段 {output.stem}（素材 {source.source_id}）",
        args, cancel_event=cancel_event,
    )


def _segment_lengths(clips: tuple[Clip, ...]) -> list[int]:
    lengths = []
    elapsed = 0.0
    rendered_frames = 0
    for clip in clips:
        elapsed += clip.end - clip.start
        end_frame = max(rendered_frames + 1, round(elapsed * _FPS))
        lengths.append(end_frame - rendered_frames)
        rendered_frames = end_frame
    return lengths


def _timestamp(milliseconds: int) -> str:
    seconds, millis = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


def _subtitles(plan: EditPlan, lengths: list[int]) -> str | None:
    by_source = {}
    for cue in sorted(plan.captions, key=lambda caption: caption.start):
        by_source.setdefault(cue.source_id, []).append(cue)
    entries = []
    offset = 0
    previous_end = 0
    for clip, frames in zip(plan.clips, lengths):
        begin_ms = round(offset * 1000 / _FPS)
        offset += frames
        end_ms = round(offset * 1000 / _FPS)
        for cue in by_source.get(clip.source_id, ()):
            if cue.end <= clip.start or cue.start >= clip.end:
                continue
            start = max(previous_end, begin_ms + round((max(cue.start, clip.start) - clip.start) * 1000))
            end = min(end_ms, begin_ms + round((min(cue.end, clip.end) - clip.start) * 1000))
            if start < end:
                previous_end = end
                entries.append(f"{_timestamp(start)} --> {_timestamp(end)}\n{escape(cue.text, quote=False)}")
    return "WEBVTT\n\n" + "\n\n".join(entries) + "\n" if entries else None


def _prepare_music(
    source: Path, target: Path, duration: float,
    *, cancel_event: threading.Event | None = None,
) -> bool:
    if not io_path(source).is_file():
        return False
    try:
        _run("ffmpeg", "读取配乐", [
            "-v", "error", "-xerror", "-abort_on", "empty_output_stream",
            "-protocol_whitelist", "file", "-format_whitelist", "mp3,wav,mov",
            "-i", str(source.resolve()), "-map", "0:a:0", "-t", f"{duration:.6f}",
            "-c:a", "pcm_s16le", "-ar", str(_SAMPLE_RATE), "-ac", "2", str(target),
        ], cancel_event=cancel_event)
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        if cancel_event is not None and cancel_event.is_set():
            raise exc
        return False
    return True


def _mux(
    manifest: Path, pending: Path, music: Path | None, vtt: Path | None, duration: float,
    *, cancel_event: threading.Event | None = None,
) -> None:
    # A hash in the directory is parsed as a URL fragment by concat.
    relative = "#" in _ffmpeg_path(manifest)
    args = [
        "-hide_banner", "-loglevel", "error", "-xerror", "-f", "concat", "-i",
        manifest.name if relative else _ffmpeg_path(manifest),
    ]
    audio = ["-map", "0:a:0"]
    video = ["-c:v", "copy"]
    if music is not None:
        args.extend(["-stream_loop", "-1", "-i", str(music)])
        audio = [
            "-filter_complex",
            "[1:a]volume=0.2[bg];[0:a][bg]amix=inputs=2:duration=first:normalize=0,"
            "alimiter=limit=0.95:level=0:latency=1[a]",
            "-map", "[a]", "-t", f"{duration:.6f}",
        ]
    if vtt is not None:
        # 使用内部文件名，避免 Windows 盘符及目录名进入 FFmpeg 滤镜表达式。
        video = ["-vf", _subtitles_filter(vtt), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
    _run("ffmpeg", "拼接成片", [
        *args, "-map", "0:v:0", *audio, *video,
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(pending.absolute()),
    ], cwd=manifest.parent if relative else None, cancel_event=cancel_event)


def _check_output(
    path: Path, duration: float, *, cancel_event: threading.Event | None = None,
) -> None:
    metadata = json.loads(_run("ffprobe", "检查成片", [
        "-v", "error", "-show_entries", "stream=codec_type:format=duration", "-of", "json", str(path),
    ], cancel_event=cancel_event))
    if not {"video", "audio"}.issubset(stream["codec_type"] for stream in metadata["streams"]):
        raise RuntimeError("成片缺少必要的媒体轨道")
    if abs(float(metadata["format"]["duration"]) - duration) > 2 / _FPS:
        raise RuntimeError("成片时长与剪辑方案不符")


def render_with_options(
    plan: EditPlan, sources: list[Source], job_dir: Path, options: RenderOptions,
    *, cancel_event: threading.Event | None = None,
) -> RenderedMedia:
    """按已校验的顺序渲染，在探测通过后发布 MP4。"""
    if cancel_event is not None and cancel_event.is_set():
        raise RuntimeError("任务已取消，当前渲染未发布")
    io_path(job_dir).mkdir(parents=True, exist_ok=True)
    output = job_dir / "output.mp4"
    output_path = output.resolve()
    if any(source.path.resolve() == output_path for source in sources) or (
        options.music is not None and options.music.resolve() == output_path
    ):
        raise RuntimeError("成片路径与原片冲突，请将原片保存到不同路径")

    sources_by_id = {source.source_id: source for source in sources}
    streams_by_id: dict[str, tuple[int, int | None]] = {}
    lengths = _segment_lengths(plan.clips)
    duration = sum(lengths) / _FPS
    fades = [
        min(_FADE_FRAMES, (first - 1) // 2, (second - 1) // 2) if options.fade else 0
        for first, second in zip(lengths, lengths[1:])
    ]
    warnings = []
    effects = []
    if options.fade:
        if any(fades):
            effects.append(f"淡黑转场 {sum(value > 0 for value in fades)} 处")
        if not fades:
            warnings.append("只有一个片段，无需转场。")
        elif 0 in fades:
            warnings.append("部分相邻片段太短，已使用硬切。")
    if not options.keep_original:
        effects.append("已静音原声")
    subtitles = _subtitles(plan, lengths) if options.subtitles else None
    if options.subtitles:
        if plan.discarded_captions:
            warnings.append(f"已跳过 {plan.discarded_captions} 条无效字幕。")
        if subtitles is None:
            warnings.append("所选片段未得到可用对白字幕，已继续导出。")
        else:
            effects.append("字幕已写入画面，播放时直接显示")

    boundaries = [0, *fades, 0]
    with TemporaryDirectory(prefix=".render-", dir=io_path(job_dir.resolve(), force_extended=True)) as directory:
        temp = Path(directory)
        files = []
        for index, (clip, frames) in enumerate(zip(plan.clips, lengths)):
            source = sources_by_id[clip.source_id]
            if clip.source_id not in streams_by_id:
                streams_by_id[clip.source_id] = _streams(
                    source, cancel_event=cancel_event,
                )
            name = f"{index + 1:04d}.mov"
            _render_segment(
                clip, source, streams_by_id[clip.source_id], frames, temp / name,
                keep_original=options.keep_original, fade_in=boundaries[index], fade_out=boundaries[index + 1],
                cancel_event=cancel_event,
            )
            files.append(f"file '{name}'")

        manifest = temp / "clips.ffconcat"
        io_path(manifest).write_text("\n".join(files) + "\n", encoding="ascii")
        music = None
        if options.music is not None:
            if _prepare_music(
                options.music, temp / "music.wav", duration, cancel_event=cancel_event,
            ):
                music = temp / "music.wav"
                effects.append("已加入背景配乐")
            else:
                warnings.append("配乐不存在或无法读取，已按原声设置继续导出。")
        vtt = None
        if subtitles is not None:
            vtt = temp / "subtitles.vtt"
            io_path(vtt).write_text(subtitles, encoding="utf-8")
        pending = temp / "pending.mp4"
        _mux(manifest, pending, music, vtt, duration, cancel_event=cancel_event)
        _check_output(pending, duration, cancel_event=cancel_event)
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("任务已取消，当前渲染未发布")
        io_path(pending).replace(io_path(output))
    return RenderedMedia(output, subtitles, tuple(warnings), tuple(effects))


def render(plan: EditPlan, sources: list[Source], job_dir: Path) -> Path:
    """使用默认设置渲染，兼容现有管线和调用方。"""
    return render_with_options(plan, sources, job_dir, RenderOptions()).path
