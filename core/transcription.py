"""从实际入选区间提取音频，取得原片时间轴上的对白。"""

import base64
import json
import os
import subprocess
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit, urlunsplit

from .analyzer import DEFAULT_API_URL, _api_key, _is_secure_url, _request_model
from .schemas import EditPlan, Source

_MODEL = "qwen-audio-3.1-asr-flash"
_ENDPOINT = "/api/v1/services/aigc/multimodal-generation/generation"
_MAX_CHUNK_S = 120


def _selected_intervals(plan: EditPlan, source_id: str) -> list[tuple[float, float]]:
    intervals = []
    for start, end in sorted(
        (c.start, c.end if c.audio_end is None else c.audio_end) for c in plan.clips if c.source_id == source_id
    ):
        if intervals and start <= intervals[-1][1]:
            intervals[-1] = (intervals[-1][0], max(end, intervals[-1][1]))
        else:
            intervals.append((start, end))
    return intervals


def _transcribe(source: Source, start: float, end: float, audio: Path, url: str) -> tuple[list, dict]:
    subprocess.run([
        "ffmpeg", "-v", "error", "-y", "-xerror", "-ss", f"{start:.9f}",
        "-i", str(source.path.resolve()), "-map",
        "0:a:0" if source.audio_stream_index is None else f"0:{source.audio_stream_index}",
        "-t", f"{end-start:.9f}",
        "-af", "aresample=16000:async=1:first_pts=0", "-ac", "1", "-c:a", "pcm_s16le", str(audio),
    ], check=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    with wave.open(str(audio)) as recording:
        if recording.getnframes() == 0:
            return [], {}
    data = "data:audio/wav;base64," + base64.b64encode(audio.read_bytes()).decode("ascii")
    payload = {
        "model": _MODEL,
        "input": {"messages": [{"role": "user", "content": [
            {"type": "input_audio", "input_audio": {"data": data}},
        ]}]},
        "parameters": {"format": "wav", "sample_rate": "16000", "speaker_diarization_enabled": True},
    }
    raw, elapsed = _request_model(payload, _api_key(), url=url, timeout_s=60)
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
            words = sentence.get("words")
            words = [word for word in words if isinstance(word, dict)] if isinstance(words, list) else []
            gaps = {}
            next_word = finish
            for word in reversed(words):
                stop = word.get("end_time")
                punctuation = word.get("punctuation")
                if type(stop) is int and begin <= stop <= finish and isinstance(punctuation, str):
                    stop_s = start + stop / 1000
                    if stop_s < end - 0.1 and punctuation.strip().endswith((".", "!", "?", "。", "！", "？")):
                        gaps[stop_s] = max(0, min(end, start + next_word / 1000) - stop_s)
                if type(word.get("begin_time")) is int and str(word.get("text", "")).strip():
                    next_word = word["begin_time"]
            row = {
                "source_id": source.source_id, "start": start + begin / 1000,
                "end": min(end, start + finish / 1000), "text": sentence.get("text"),
            }
            if gaps:
                row["sentence_stops"] = sorted(gaps)
                row["sentence_gaps"] = gaps
            rows.append(row)
    return rows, {"elapsed_s": round(elapsed, 3), "usage": reply.get("usage")}


def transcribe_selected(
    plan: EditPlan, sources: list[Source], job_dir: Path,
    *, context_s: float = 0,
) -> tuple[list[dict], tuple[str, ...]]:
    selected = [(source, _selected_intervals(plan, source.source_id)) for source in sources if source.has_audio]
    if not any(intervals for _, intervals in selected):
        return [], ()
    origin = urlsplit(os.environ.get("AICLIP_API_URL") or DEFAULT_API_URL)
    url = os.environ.get("AICLIP_ASR_API_URL") or urlunsplit((origin.scheme, origin.netloc, _ENDPOINT, "", ""))
    if not _is_secure_url(url):
        return [], ("语音识别地址配置无效，已跳过字幕。",)
    rows, calls, failed = [], [], set()
    with TemporaryDirectory(prefix=".asr-", dir=job_dir) as directory:
        audio = Path(directory) / "selected.wav"
        for source, intervals in selected:
            for start, finish in intervals:
                if context_s:
                    start = max(source.video_start_s, start - context_s)
                    finish = min(source.duration_s, finish + context_s)
                while start < finish:
                    end = min(finish, start + _MAX_CHUNK_S)
                    record = {"source_id": source.source_id, "start": start, "end": end}
                    try:
                        captions, meta = _transcribe(source, start, end, audio, url)
                    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, wave.Error):
                        failed.add(source.source_id)
                        record["status"] = "error"
                    else:
                        rows.extend(captions)
                        record.update(meta, status="success")
                    calls.append(record)
                    start = end
    (job_dir / "transcription_meta.json").write_text(
        json.dumps({"model": _MODEL, "calls": calls}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    warning = (f"{'、'.join(sorted(failed))} 的部分音频识别失败，对应字幕已跳过。",) if failed else ()
    return rows, warning
