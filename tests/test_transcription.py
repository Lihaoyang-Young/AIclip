"""验证选段音频的识别时间正确还原到原片。"""

import base64
import io
import json
import shutil
import wave

import pytest

from core import transcription
from core.schemas import Clip, EditPlan, Source
from core.workflow import PRESET_ID
from test_editor import _media


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="需要 FFmpeg")
def test_selected_audio_is_extracted_once_and_timestamps_use_source_time(tmp_path, monkeypatch):
    video = tmp_path / "source.mp4"
    _media(
        "ffmpeg", "-f", "lavfi", "-i", "color=s=160x90:d=5", "-f", "lavfi",
        "-i", "sine=frequency=500:duration=5", "-c:v", "libx264", "-c:a", "aac", str(video),
    )
    source = Source("video_01", video, 5, True)
    plan = EditPlan(PRESET_ID, (
        Clip("video_01", 2, 4, "第二段画面"),
        Clip("video_01", 1, 3, "第一段画面"),
    ))
    calls = []

    def recognize(payload, key, *, url, timeout_s):
        calls.append(payload)
        content = payload["input"]["messages"][0]["content"][0]
        data = content["input_audio"]["data"].split(",", 1)[1]
        with wave.open(io.BytesIO(base64.b64decode(data))) as recording:
            assert (recording.getframerate(), recording.getnchannels()) == (16_000, 1)
            assert recording.getnframes() == 48_000
        return json.dumps({"output": {"sentences": [
            {"begin_time": 250, "end_time": 800, "text": "实际对白", "sentence_end": True},
            {"begin_time": 850, "end_time": 1200, "text": "尚未确认", "sentence_end": False},
        ]}}), 0.1

    monkeypatch.setattr(transcription, "_request_model", recognize)
    monkeypatch.setattr(
        transcription, "_api_key", lambda *, allow_dotenv=True: "test-key",
    )
    monkeypatch.delenv("AICLIP_API_URL", raising=False)
    monkeypatch.delenv("AICLIP_ASR_API_URL", raising=False)
    rows, warnings = transcription.transcribe_selected(plan, [source], tmp_path)
    assert len(calls) == 1 and not warnings
    assert rows == [{"source_id": "video_01", "start": 1.25, "end": 1.8, "text": "实际对白"}]


def test_transcribe_uses_the_probed_audio_stream_index(tmp_path, monkeypatch):
    source = Source("video_01", tmp_path / "source.mp4", 2, True, 0, 0, 3)
    audio = tmp_path / "audio.wav"
    seen = []

    def fake_run(program, stage, args, *, cancel_event=None):
        seen.extend(args)
        with wave.open(str(audio), "wb") as recording:
            recording.setnchannels(1)
            recording.setsampwidth(2)
            recording.setframerate(16_000)
            recording.writeframes(b"\0\0")
        return ""

    monkeypatch.setattr(transcription, "_run", fake_run)
    monkeypatch.setattr(
        transcription, "_request_model",
        lambda payload, key, *, url, timeout_s: (json.dumps({"output": {"sentences": []}}), 0.1),
    )
    rows, _meta = transcription._transcribe(
        source, 0, 1, audio, "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation",
        api_key="test", allow_dotenv=False,
    )
    assert rows == []
    assert seen[seen.index("-map") + 1] == "0:3"
