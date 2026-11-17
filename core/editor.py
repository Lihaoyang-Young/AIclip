"""从原片裁切、归一化并发布成片。"""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .schemas import Clip, EditPlan, Source

_WIDTH, _HEIGHT = 1280, 720
_FPS, _SAMPLE_RATE = 30, 48_000


def _run(program: str, stage: str, args: list[str]) -> str:
    try:
        result = subprocess.run(
            [program, *args], check=True, stdin=subprocess.DEVNULL,
            capture_output=True, encoding="utf-8", errors="replace",
        )
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip()
        raise RuntimeError(f"{stage}失败（{program} 退出码 {exc.returncode}）\n{detail}") from exc
    except FileNotFoundError as exc:
        raise RuntimeError(f"{stage}失败，找不到 {program}，请检查 FFmpeg 安装和 PATH") from exc
    except OSError as exc:
        raise RuntimeError(f"{stage}失败，无法运行 {program}（{exc}）") from exc
    return result.stdout


def _streams(source: Source) -> tuple[int, int | None]:
    stage = f"探测素材 {source.source_id}"
    result = _run("ffprobe", stage, [
        "-v", "error", "-show_entries", "stream=index,codec_type:stream_disposition=attached_pic",
        "-of", "json", str(source.path.resolve()),
    ])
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
    if audio is None:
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
    # 中间段使用 PCM，避免每段 AAC 编码在接缝引入填充或静音。
    args.extend([
        "-map", f"0:{video}", "-map", audio_map, "-map_metadata", "-1", "-map_chapters", "-1",
        "-vf", video_filter, "-af", audio_filter,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-bf", "0",
        "-pix_fmt", "yuv420p", "-video_track_timescale", str(_FPS * 1000),
        "-c:a", "pcm_s16le", "-ar", str(_SAMPLE_RATE), "-ac", "2", "-movie_timescale", str(_FPS * 1000),
        str(output),
    ])
    _run("ffmpeg", f"裁切片段 {output.stem}（素材 {source.source_id}）", args)


def render(plan: EditPlan, sources: list[Source], job_dir: Path) -> Path:
    """按已校验的 clips 顺序渲染，在独立任务目录内发布 MP4。"""
    job_dir.mkdir(parents=True, exist_ok=True)
    output = job_dir / "output.mp4"
    output_path = output.resolve()
    if any(source.path.resolve() == output_path for source in sources):
        raise RuntimeError("成片路径与原片冲突，请将原片保存到不同路径")
    # 重试同一个任务时，失败也不会暴露上一次的成片。
    output.unlink(missing_ok=True)

    sources_by_id = {source.source_id: source for source in sources}
    streams_by_id: dict[str, tuple[int, int | None]] = {}
    with TemporaryDirectory(prefix=".render-", dir=job_dir.resolve()) as directory:
        temp = Path(directory)
        files = []
        elapsed = 0.0
        rendered_frames = 0
        for index, clip in enumerate(plan.clips, 1):
            source = sources_by_id[clip.source_id]
            if clip.source_id not in streams_by_id:
                streams_by_id[clip.source_id] = _streams(source)
            elapsed += clip.end - clip.start
            # 用累计时长确定各段的帧数，避免逐段取整让总时长持续偏移。
            end_frame = max(rendered_frames + 1, round(elapsed * _FPS))
            name = f"{index:04d}.mov"
            _render_segment(clip, source, streams_by_id[clip.source_id], end_frame - rendered_frames, temp / name)
            files.append(f"file '{name}'")
            rendered_frames = end_frame

        manifest = temp / "clips.ffconcat"
        manifest.write_text("\n".join(files) + "\n", encoding="ascii")
        pending = temp / "pending.mp4"
        _run("ffmpeg", "拼接成片", [
            "-hide_banner", "-loglevel", "error", "-xerror", "-f", "concat", "-i", str(manifest),
            "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", str(pending),
        ])
        pending.replace(output)
    return output
