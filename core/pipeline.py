"""探测上传素材，并编排分析、方案校验和渲染。"""

import json
import subprocess
import threading
from collections.abc import Callable, Sequence
from dataclasses import replace
from math import isfinite
from pathlib import Path

from .analyzer import analyze
from .filesystem import io_path
from .editor import render, render_with_options
from .schemas import EditPlan, JobResult, RenderOptions, Source, Upload, Workflow, validate_captions, validate_plan
from .transcription import transcribe_selected
from .workflow import load_workflow

PlanAnalyzer = Callable[[list[Source], Workflow, Path], str]


def probe_source_metadata(upload: Upload) -> tuple[Source, dict]:
    """Return the legacy Source plus sanitized FFprobe metadata for persistence.

    ``Source.duration_s`` remains the absolute trimmable end, not container
    duration.  The same selected stream indexes are later used by analysis, ASR
    and rendering.  No model or network request is involved.
    """
    path = upload.path.resolve()
    label = f"素材 {upload.source_id}"
    if not io_path(path).is_file():
        raise ValueError(f"{label} 的文件不存在或无法读取")

    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error", "-f", "mov", "-protocol_whitelist", "file",
                "-show_entries",
                "stream=index,codec_type,codec_name,start_time,duration,width,height,"
                "pix_fmt,r_frame_rate,sample_rate,channels:stream_disposition="
                "attached_pic:format=start_time,duration",
                "-of", "json", str(path),
            ],
            check=True,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("找不到 FFprobe，请检查 FFmpeg 安装和 PATH") from exc
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"{label} 已损坏或无法作为 MP4 读取") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{label} 的 FFprobe 探测超时") from exc

    metadata = json.loads(result.stdout)
    streams = metadata.get("streams", [])
    video = next((
        stream for stream in streams
        if stream["codec_type"] == "video" and not stream.get("disposition", {}).get("attached_pic")
    ), None)
    if video is None:
        raise ValueError(f"{label} 没有可剪辑的视频轨")
    try:
        origin = float(metadata.get("format", {}).get("start_time", 0))
        offset = float(video.get("start_time", origin)) - origin
        duration = float(video["duration"])
        end = offset + duration
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"{label} 没有可用的视频轨时长") from exc
    if not isfinite(end) or not isfinite(offset) or duration <= 0 or end <= 0:
        raise ValueError(f"{label} 没有可用的视频轨时长")
    audio = next((stream for stream in streams if stream["codec_type"] == "audio"), None)
    source = Source(
        upload.source_id, path, end, audio is not None, max(0, offset),
        video["index"], audio["index"] if audio is not None else None,
    )
    return source, metadata


def _probe_source(upload: Upload) -> Source:
    """Compatibility wrapper for existing P2 callers and regression tests."""
    return probe_source_metadata(upload)[0]


def probe_uploads(uploads: Sequence[Upload]) -> list[Source]:
    if not uploads:
        raise ValueError("请先上传至少一个 MP4 文件")
    if len({upload.source_id for upload in uploads}) != len(uploads):
        raise ValueError("上传素材的 source_id 重复")
    return [_probe_source(upload) for upload in uploads]


def publish_plan(
    plan: EditPlan, sources: list[Source], job_dir: Path, options: RenderOptions | None,
    *, transcribe: bool,
    cancel_event: threading.Event | None = None,
    asr_config: dict | None = None,
) -> JobResult:
    warnings = ()
    if transcribe:
        rows, warnings = transcribe_selected(
            plan, sources, job_dir, cancel_event=cancel_event,
            **(asr_config or {}),
        )
        captions, discarded = validate_captions(rows, sources)
        plan = replace(plan, captions=captions, discarded_captions=discarded)
    media = render_with_options(
        plan, sources, job_dir, options, cancel_event=cancel_event,
    ) if options is not None else None
    output = media.path if media else render(plan, sources, job_dir)
    if not io_path(output).is_file() or io_path(output).stat().st_size == 0:
        raise RuntimeError("没有生成可用的 MP4 文件")
    return JobResult(
        status="success", output_path=output, plan=plan, sources=tuple(sources),
        subtitles_vtt=media.subtitles_vtt if media else None,
        warnings=warnings + (media.warnings if media else ()),
        effects=media.effects if media else (),
    )


def run_pipeline(
    uploads: Sequence[Upload],
    workflow_id: str,
    job_dir: Path,
    *,
    analyze_plan: PlanAnalyzer | None = None,
    prompt_override: str | None = None,
    allow_reorder: bool = False,
    options: RenderOptions | None = None,
    target_total_s: float | None = None,
) -> JobResult:
    """在独立任务目录执行；可传入固定方案提供者做离线联调。

    prompt_override 仅作用于真实分析器；固定方案/模拟模式忽略自定义提示词。
    """
    stage = "探测素材" if uploads else "检查上传素材"
    sources: list[Source] = []
    include_captions = options is not None and options.subtitles
    try:
        sources = probe_uploads(uploads)

        stage = "加载工作流"
        workflow = load_workflow(workflow_id)

        stage = "分析素材"
        io_path(job_dir).mkdir(parents=True, exist_ok=True)
        if analyze_plan is not None:
            raw = analyze_plan(sources, workflow, job_dir)
        else:
            analysis_options = {}
            if prompt_override:
                analysis_options["prompt_override"] = prompt_override
            if allow_reorder:
                analysis_options["allow_reorder"] = True
            if target_total_s is not None:
                analysis_options["target_total_s"] = target_total_s
            raw = analyze(sources, workflow, job_dir, **analysis_options)
        if not isinstance(raw, str):
            raise ValueError("方案提供者未返回 JSON 文本")

        stage = "校验剪辑方案"
        plan = validate_plan(
            raw, sources, workflow.workflow_id, allow_reorder=allow_reorder,
            include_captions=include_captions and analyze_plan is not None,
        )

        stage = "渲染成片"
        return publish_plan(
            plan, sources, job_dir, options, transcribe=include_captions and analyze_plan is None,
        )
    except (TimeoutError, subprocess.TimeoutExpired):
        return JobResult(
            status="error", error=f"{stage}失败：等待结果超时，请重试", sources=tuple(sources),
        )
    except (OSError, RuntimeError, ValueError) as exc:
        return JobResult(status="error", error=f"{stage}失败：{exc}", sources=tuple(sources))
