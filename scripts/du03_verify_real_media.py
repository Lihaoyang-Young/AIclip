"""Independently verify one DU-03 real-provider Artifact; no network or credentials."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path


def run(command: list[str], log: Path, *, private_paths: tuple[Path, ...] = ()) -> str:
    result = subprocess.run(
        command, stdin=subprocess.DEVNULL, capture_output=True,
        encoding="utf-8", errors="replace", timeout=600,
    )
    safe_command = [Path(argument).name if Path(argument).is_absolute() else argument for argument in command]
    safe_stdout, safe_stderr = result.stdout, result.stderr
    for private in private_paths:
        resolved = str(private.resolve())
        variants = {
            resolved, resolved.replace("\\", "/"),
            json.dumps(resolved, ensure_ascii=False)[1:-1],
            json.dumps(resolved.replace("\\", "/"), ensure_ascii=False)[1:-1],
        }
        for variant in variants:
            safe_stdout = safe_stdout.replace(variant, private.name)
            safe_stderr = safe_stderr.replace(variant, private.name)
    log.write_text(
        f"command={json.dumps(safe_command, ensure_ascii=False)}\nexit={result.returncode}\n"
        f"stdout:\n{safe_stdout}\nstderr:\n{safe_stderr}",
        encoding="utf-8",
    )
    if result.returncode != 0:
        raise RuntimeError(f"Command failed; see {log.name}")
    return result.stdout


def quantized_frames(clips: list[dict]) -> list[int]:
    lengths: list[int] = []
    elapsed = 0.0
    rendered = 0
    for clip in clips:
        elapsed += (clip["end_us"] - clip["start_us"]) / 1_000_000
        end = max(rendered + 1, round(elapsed * 30))
        lengths.append(end - rendered)
        rendered = end
    return lengths


def timestamp(seconds: float) -> str:
    return f"{seconds:.3f}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--target-seconds", type=float, required=True)
    args = parser.parse_args()
    media = args.media.resolve()
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    workspace = json.loads(args.workspace.read_text(encoding="utf-8"))
    plan = workspace.get("edit_plan")
    if not plan:
        raise SystemExit("Workspace must contain the approved edit plan from before any later assessment")
    clips = plan["clips"]
    artifact = next(
        item for item in workspace["artifacts"]
        if item["artifact_id"] == workspace["last_success_artifact_id"]
    )
    render_job = next(
        (job for job in workspace["jobs"] if job["job_id"] == artifact["job_id"]),
        None,
    )
    if (
        render_job is None or render_job["type"] != "render"
        or render_job["status"] != "succeeded" or artifact["revision"] != plan["revision"]
    ):
        raise SystemExit("Artifact, succeeded render Job and approved edit plan revisions do not match")
    render_result = render_job.get("result") or {}
    render_warnings = list(render_result.get("warnings") or [])
    frames = quantized_frames(clips)
    expected_us = round(sum(frames) / 30 * 1_000_000)
    digest = hashlib.sha256(media.read_bytes()).hexdigest()
    probe_text = run([
        "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format",
        "-of", "json", str(media),
    ], output / "ffprobe.log", private_paths=(media,))
    probe = json.loads(probe_text)
    probe.get("format", {}).pop("filename", None)
    (output / "ffprobe.json").write_text(
        json.dumps(probe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(media),
        "-f", "null", "-",
    ], output / "full-decode.log", private_paths=(media,))
    videos = [stream for stream in probe["streams"] if stream.get("codec_type") == "video"]
    audios = [stream for stream in probe["streams"] if stream.get("codec_type") == "audio"]
    if len(videos) != 1 or len(audios) != 1:
        raise AssertionError("Expected exactly one video and one audio stream")
    video, audio = videos[0], audios[0]
    actual_us = round(float(probe["format"]["duration"]) * 1_000_000)
    tolerance_us = round(2 / 30 * 1_000_000)
    assert digest == artifact["content_hash"], "Downloaded hash differs from Artifact"
    assert media.stat().st_size == artifact["size_bytes"], "Downloaded size differs from Artifact"
    assert abs(actual_us - expected_us) <= tolerance_us, "Artifact differs from approved plan"
    assert abs(actual_us - round(args.target_seconds * 1_000_000)) <= tolerance_us, "Artifact misses frozen target"
    assert video["codec_name"] == "h264" and video["pix_fmt"] == "yuv420p"
    assert (video["width"], video["height"], video["r_frame_rate"]) == (1280, 720, "30/1")
    assert audio["codec_name"] == "aac" and audio["sample_rate"] == "48000" and audio["channels"] == 2
    assert int(video.get("nb_read_frames", 0)) == sum(frames), "Decoded video frame count differs from plan"

    vtt = render_result.get("subtitles_vtt")
    require_subtitles = workspace["render_options"]["subtitles"] is True
    if require_subtitles and not vtt:
        raise SystemExit(f"Frozen options require subtitles, but none were produced; warnings={render_warnings}")
    cues = []
    if vtt:
        pattern = re.compile(
            r"(?P<start>\d{2}:\d{2}:\d{2}\.\d{3}) --> "
            r"(?P<end>\d{2}:\d{2}:\d{2}\.\d{3})\n(?P<text>[^\n]+)",
        )
        def seconds(value: str) -> float:
            hours, minutes, rest = value.split(":")
            return int(hours) * 3600 + int(minutes) * 60 + float(rest)
        cues = [
            {"start_s": seconds(match["start"]), "end_s": seconds(match["end"]), "text": match["text"]}
            for match in pattern.finditer(vtt)
        ]
        assert cues, "Non-empty WEBVTT contains no parseable cues"
        assert all(0 <= cue["start_s"] < cue["end_s"] <= actual_us / 1_000_000 + 1 / 30 for cue in cues)
        assert all(cues[index]["start_s"] >= cues[index - 1]["start_s"] for index in range(1, len(cues)))
        (output / "subtitles.vtt").write_text(vtt, encoding="utf-8")

    # A fixed time grid plus every clip midpoint is for actual visual review;
    # extraction success is not itself a creative-quality verdict.
    duration_s = actual_us / 1_000_000
    times = {round(value, 3) for value in [0, duration_s / 2, max(0, duration_s - 0.1)]}
    for index in range(int(duration_s // 5) + 1):
        times.add(round(min(index * 5.0, max(0, duration_s - 0.1)), 3))
    offset = 0.0
    for clip, length in zip(clips, frames):
        times.add(round(offset + length / 60, 3))
        offset += length / 30
    frame_rows = []
    for index, seconds_value in enumerate(sorted(times)):
        target = output / f"frame-{index:02d}-{timestamp(seconds_value)}.png"
        run([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
            "-ss", timestamp(seconds_value), "-i", str(media), "-frames:v", "1",
            "-vf", "scale=640:360", str(target),
        ], output / f"frame-{index:02d}.log", private_paths=(media, target))
        frame_rows.append({"time_s": seconds_value, "file": target.name})
    report = {
        "verdict": "technical_media_passed_creative_and_audio_review_pending",
        "media": media.name, "sha256": digest, "bytes": media.stat().st_size,
        "artifact_id": artifact["artifact_id"], "edit_plan_revision": plan["revision"],
        "target_seconds": args.target_seconds, "actual_duration_us": actual_us,
        "expected_plan_duration_us": expected_us, "tolerance_us": tolerance_us,
        "decoded_video_frames": int(video["nb_read_frames"]), "expected_frames": sum(frames),
        "video": {key: video.get(key) for key in ("codec_name", "pix_fmt", "width", "height", "r_frame_rate")},
        "audio": {key: audio.get(key) for key in ("codec_name", "sample_rate", "channels")},
        "full_decode": "passed", "render_job_id": render_job["job_id"],
        "render_warnings": render_warnings, "subtitles_required": require_subtitles,
        "subtitle_cue_count": len(cues), "subtitle_cues": cues, "frames": frame_rows,
    }
    (output / "media-validation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
