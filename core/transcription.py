"""从实际入选区间提取音频，取得原片时间轴上的对白。"""

import base64
import json
import os
import subprocess
import threading
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit, urlunsplit

from .analyzer import DEFAULT_API_URL, _api_key, _is_secure_url, _request_model
from .editor import _run
from .filesystem import io_path
from .schemas import EditPlan, Source


class TranscriptionCancelled(RuntimeError):
    """Cancellation must escape the normal per-chunk ASR warning fallback."""

_MODEL = "qwen-audio-3.1-asr-flash"
_ENDPOINT = "/api/v1/services/aigc/multimodal-generation/generation"
_MAX_CHUNK_S = 120


def _selected_intervals(plan: EditPlan, source_id: str) -> list[tuple[float, float]]:
    intervals = []
    for start, end in sorted((c.start, c.end) for c in plan.clips if c.source_id == source_id):
        if intervals and start <= intervals[-1][1]:
            intervals[-1] = (intervals[-1][0], max(end, intervals[-1][1]))
        else:
            intervals.append((start, end))
    return intervals


def _transcribe(
    source: Source,
    start: float,
    end: float,
    audio: Path,
    url: str,
    *,
    api_key: str | None = None,
    allow_dotenv: bool = True,
    cancel_event: threading.Event | None = None,
) -> tuple[list, dict]:
    audio_stream = source.audio_stream_index if source.audio_stream_index is not None else "a:0"
    _run("ffmpeg", "提取识别音频", [
        "-v", "error", "-y", "-xerror", "-ss", f"{start:.9f}",
        "-i", str(source.path.resolve()), "-map", f"0:{audio_stream}",
        "-t", f"{end-start:.9f}", "-af", "aresample=16000:async=1:first_pts=0",
        "-ac", "1", "-c:a", "pcm_s16le", str(audio),
    ], cancel_event=cancel_event)
    with wave.open(str(io_path(audio))) as recording:
        if recording.getnframes() == 0:
            return [], {}
    data = "data:audio/wav;base64," + base64.b64encode(io_path(audio).read_bytes()).decode("ascii")
    payload = {
        "model": _MODEL,
        "input": {"messages": [{"role": "user", "content": [
            {"type": "input_audio", "input_audio": {"data": data}},
        ]}]},
        "parameters": {"format": "wav", "sample_rate": "16000", "speaker_diarization_enabled": True},
    }
    key = (api_key or "").strip() or _api_key(allow_dotenv=allow_dotenv)
    raw, elapsed = _request_model(payload, key, url=url, timeout_s=60)
    if cancel_event is not None and cancel_event.is_set():
        raise TranscriptionCancelled("任务已取消，识别结果不发布")
    reply = json.loads(raw)
    if not isinstance(reply, dict) or not isinstance(reply.get("output"), dict):
        raise ValueError("语音识别响应无输出")
    output = reply["output"]
    sentences = output.get("sentences")
    if not isinstance(sentences, list):
        sentences = [output["sentence"]] if isinstance(output.get("sentence"), dict) else []
    rows = []
    for sentence in sentences:
        if not isinstance(sentence, dict) or sentence.get("sentence_end") is not True:
            continue
        begin, finish = sentence.get("begin_time"), sentence.get("end_time")
        if type(begin) is int and type(finish) is int and 0 <= begin < finish:
            rows.append({
                "source_id": source.source_id, "start": start + begin / 1000,
                "end": min(end, start + finish / 1000), "text": sentence.get("text"),
            })
    return rows, {"elapsed_s": round(elapsed, 3), "usage": reply.get("usage")}


def transcribe_selected(
    plan: EditPlan,
    sources: list[Source],
    job_dir: Path,
    *,
    cancel_event: threading.Event | None = None,
    api_key: str | None = None,
    api_url: str | None = None,
    allow_dotenv: bool = True,
) -> tuple[list[dict], tuple[str, ...]]:
    selected = [(source, _selected_intervals(plan, source.source_id)) for source in sources if source.has_audio]
    if not any(intervals for _, intervals in selected):
        return [], ()
    origin = urlsplit(os.environ.get("AICLIP_API_URL") or DEFAULT_API_URL)
    url = api_url or os.environ.get("AICLIP_ASR_API_URL") or urlunsplit(
        (origin.scheme, origin.netloc, _ENDPOINT, "", "")
    )
    if not _is_secure_url(url):
        return [], ("语音识别地址配置无效，已跳过字幕。",)
    if not allow_dotenv and not api_key:
        return [], ("语音识别服务未配置，已跳过字幕；不会读取仓库旧配置。",)
    rows, calls, failed = [], [], set()
    with TemporaryDirectory(prefix=".asr-", dir=io_path(job_dir, force_extended=True)) as directory:
        audio = Path(directory) / "selected.wav"
        for source, intervals in selected:
            for start, finish in intervals:
                while start < finish:
                    if cancel_event is not None and cancel_event.is_set():
                        raise TranscriptionCancelled("任务已取消，识别结果不发布")
                    end = min(finish, start + _MAX_CHUNK_S)
                    record = {"source_id": source.source_id, "start": start, "end": end}
                    try:
                        captions, meta = _transcribe(
                            source, start, end, audio, url,
                            api_key=api_key, allow_dotenv=allow_dotenv,
                            cancel_event=cancel_event,
                        )
                    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, wave.Error) as exc:
                        if cancel_event is not None and cancel_event.is_set():
                            raise TranscriptionCancelled("任务已取消，识别结果不发布") from exc
                        failed.add(source.source_id)
                        record["status"] = "error"
                    else:
                        rows.extend(captions)
                        record.update(meta, status="success")
                    calls.append(record)
                    start = end
    io_path(job_dir / "transcription_meta.json").write_text(
        json.dumps({"model": _MODEL, "calls": calls}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    warning = (f"{'、'.join(sorted(failed))} 的部分音频识别失败，对应字幕已跳过。",) if failed else ()
    return rows, warning
