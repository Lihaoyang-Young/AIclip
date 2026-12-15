"""DU-03 diagnostic same-approved-plan Core/FFmpeg contrast; no network/database writes."""
from __future__ import annotations

import hashlib
import json
import math
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

RUN = Path(__file__).resolve().parent
REPO = RUN.parents[2]
sys.path.insert(0, str(REPO))

from core.pipeline import probe_uploads  # noqa: E402
from core.schemas import RenderOptions, Upload  # noqa: E402
from core.editor import render_with_options  # noqa: E402
from server.analysis import _validation  # noqa: E402
from server.services import _json_dumps  # noqa: E402

SOURCE_ROOT = Path(r"D:\dev\projects\AIclip\samples\public-acceptance\S1")
WORKSPACE_PATH = REPO / "runtime/du03-real-acceptance/s1-20261215-04/s1-rendered.json"
BASELINE = REPO / "runtime/du03-real-acceptance/s1-20261215-04/S1-real.mp4"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(command: list[str], log: str, *, binary: bool = False):
    result = subprocess.run(command, cwd=REPO, stdin=subprocess.DEVNULL, capture_output=True, timeout=600)
    (RUN / f"{log}.stdout").write_bytes(result.stdout)
    (RUN / f"{log}.stderr").write_bytes(result.stderr)
    (RUN / f"{log}.command.json").write_text(json.dumps(command, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"{command[0]} failed; see {log}.stderr")
    return result.stdout if binary else result.stdout.decode("utf-8", "replace")


def gray_mean(media: Path, seconds: float, label: str) -> float:
    raw = run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-ss", f"{seconds:.3f}",
        "-i", str(media), "-frames:v", "1", "-vf", "scale=64:36,format=gray",
        "-f", "rawvideo", "-",
    ], label, binary=True)
    assert len(raw) == 64 * 36, len(raw)
    return float(np.frombuffer(raw, dtype=np.uint8).mean())


def tone(media: Path, label: str) -> dict[str, float]:
    raw = run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-ss", "10", "-t", "1",
        "-i", str(media), "-map", "0:a:0", "-ac", "1", "-f", "f32le", "-",
    ], label, binary=True)
    samples = np.frombuffer(raw, dtype=np.float32)
    assert samples.size == 48000, samples.size
    spectrum = np.abs(np.fft.rfft(samples))
    frequencies = np.fft.rfftfreq(samples.size, 1 / 48000)

    def amplitude(frequency: float) -> float:
        return float(spectrum[np.argmin(np.abs(frequencies - frequency))])

    return {str(key): amplitude(key) for key in (300, 310, 320, 330, 340, 1000)}


def inspect(media: Path, label: str) -> dict:
    probe_text = run([
        "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", str(media),
    ], f"{label}-ffprobe")
    probe = json.loads(probe_text)
    run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(media), "-f", "null", "-"], f"{label}-decode")
    video = next(stream for stream in probe["streams"] if stream["codec_type"] == "video")
    audio = next(stream for stream in probe["streams"] if stream["codec_type"] == "audio")
    assert int(video["nb_read_frames"]) == 1141
    assert abs(float(probe["format"]["duration"]) - 38.033333) <= 2 / 30
    assert (video["codec_name"], video["pix_fmt"], video["width"], video["height"], video["r_frame_rate"]) == (
        "h264", "yuv420p", 1280, 720, "30/1",
    )
    assert (audio["codec_name"], audio["sample_rate"], audio["channels"]) == ("aac", "48000", 2)
    return {
        "sha256": sha256(media), "bytes": media.stat().st_size,
        "duration_s": float(probe["format"]["duration"]), "decoded_frames": int(video["nb_read_frames"]),
        "full_decode": "passed",
    }


def main() -> None:
    workspace = json.loads(WORKSPACE_PATH.read_text(encoding="utf-8"))
    plan_payload = workspace["edit_plan"]
    artifact = next(item for item in workspace["artifacts"] if item["artifact_id"] == workspace["last_success_artifact_id"])
    source_paths = [SOURCE_ROOT / name for name in ("01-context.mp4", "02-match.mp4", "03-result.mp4")]
    source_hashes_before = {path.name: sha256(path) for path in source_paths}
    baseline_hash_before = sha256(BASELINE)
    assert baseline_hash_before == artifact["content_hash"]
    uploads = [Upload(f"video_{index:02d}", path) for index, path in enumerate(source_paths, 1)]
    sources = probe_uploads(uploads)
    for binding, path in zip(plan_payload["asset_bindings"], source_paths):
        assert binding["content_hash"] == sha256(path)
    validation = _validation(plan_payload, sources, plan_payload["workflow_id"])
    assert validation.plan is not None and validation.revision == plan_payload["revision"]
    approved_clips = json.loads(_json_dumps(plan_payload["clips"]))
    assert [
        {"source_id": clip.source_id, "start_us": round(clip.start * 1_000_000), "end_us": round(clip.end * 1_000_000), "reason": clip.reason}
        for clip in validation.plan.clips
    ] == approved_clips

    music = RUN / "tone-320hz-0.25s.wav"
    with wave.open(str(music), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(48000)
        samples = np.arange(12000, dtype=np.float64) / 48000
        pcm = np.round(np.sin(2 * math.pi * 320 * samples) * 0.45 * 32767).astype("<i2")
        output.writeframes(pcm.tobytes())

    music_result = render_with_options(
        validation.plan, sources, RUN / "music-fade",
        RenderOptions(keep_original=True, subtitles=False, fade=True, music=music),
    )
    missing_result = render_with_options(
        validation.plan, sources, RUN / "missing-music",
        RenderOptions(keep_original=True, subtitles=False, fade=False, music=RUN / "not-present.wav"),
    )
    music_media = inspect(music_result.path, "music-fade")
    missing_media = inspect(missing_result.path, "missing-music")
    baseline_tone = tone(BASELINE, "baseline-tone")
    music_tone = tone(music_result.path, "music-fade-tone")
    assert music_tone["320"] > baseline_tone["320"] * 2
    assert music_tone["320"] > max(music_tone[key] for key in ("300", "310", "330", "340")) * 5
    fade = {
        "first_before_s": 4.5, "first_boundary_s": 5.033, "first_after_s": 5.5,
        "second_before_s": 25.5, "second_boundary_s": 26.033, "second_after_s": 26.5,
    }
    fade_means = {
        key: gray_mean(music_result.path, seconds, f"fade-{key}")
        for key, seconds in fade.items()
    }
    assert fade_means["first_boundary_s"] < min(fade_means["first_before_s"], fade_means["first_after_s"]) * 0.2
    assert fade_means["second_boundary_s"] < min(fade_means["second_before_s"], fade_means["second_after_s"]) * 0.2
    assert "已加入背景配乐" in music_result.effects
    assert "淡黑转场 2 处" in music_result.effects
    assert any("配乐不存在或无法读取" in warning for warning in missing_result.warnings)
    assert sha256(BASELINE) == baseline_hash_before
    assert {path.name: sha256(path) for path in source_paths} == source_hashes_before
    report = {
        "verdict": "diagnostic_same_plan_contrast_passed_not_a_browser_or_artifact_publish",
        "source_workspace": "s1-20261215-04/s1-rendered.json",
        "edit_plan_revision": plan_payload["revision"], "edit_plan_hash": workspace["edit_plan_ref"]["hash"],
        "approved_clips_unchanged": True, "provider_calls": 0, "asr_calls": 0, "database_writes": 0,
        "subtitles_in_contrasts": False,
        "baseline_artifact": {"artifact_id": artifact["artifact_id"], "sha256_before_after": baseline_hash_before, "unchanged": True},
        "source_hashes_before_after": source_hashes_before,
        "music_fade": {**music_media, "effects": list(music_result.effects), "warnings": list(music_result.warnings),
                       "baseline_tone_fft": baseline_tone, "music_tone_fft": music_tone,
                       "fade_times_s": fade, "fade_gray_means": fade_means},
        "missing_music": {**missing_media, "effects": list(missing_result.effects), "warnings": list(missing_result.warnings)},
    }
    (RUN / "contrast-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
