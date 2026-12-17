"""Independent DU08 review audit of reviewer-generated local synthetic E2E media."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import subprocess

import numpy as np

ROOT = Path(__file__).resolve().parent
MEDIA = ROOT / "media"
FFMPEG = r"C:\Users\lpp\AppData\Local\Temp\opencode\ffmpeg-gyan-9.0.2\ffmpeg-9.0.2-full_build\bin\ffmpeg.exe"
FFPROBE = r"C:\Users\lpp\AppData\Local\Temp\opencode\ffmpeg-gyan-9.0.2\ffmpeg-9.0.2-full_build\bin\ffprobe.exe"
EXPECTED_SAMPLES = 168_000


def run(args: list[str]) -> bytes:
    return subprocess.run(args, check=True, capture_output=True, timeout=120).stdout


def probe(path: Path) -> dict:
    return json.loads(run([
        FFPROBE, "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", str(path),
    ]))


def pcm(path: Path) -> np.ndarray:
    raw = run([
        FFMPEG, "-nostdin", "-v", "error", "-xerror", "-i", str(path),
        "-map", "0:a:0", "-ac", "2", "-ar", "48000", "-f", "f32le", "pipe:1",
    ])
    return np.frombuffer(raw, dtype="<f4")


def packets(path: Path) -> dict:
    value = json.loads(run([
        FFPROBE, "-v", "error", "-select_streams", "a:0", "-show_packets",
        "-show_entries", "packet=pts,duration:packet_side_data=skip_samples,discard_padding",
        "-of", "json", str(path),
    ]))["packets"]
    data_packets = math.ceil(EXPECTED_SAMPLES / 1024)
    discard = data_packets * 1024 - EXPECTED_SAMPLES
    assert len(value) == data_packets + 1 == 166
    pts = [int(item["pts"]) for item in value]
    durations = [int(item["duration"]) for item in value]
    assert pts[0] == -1024 and pts[-1] == 167_936
    assert pts[1:] == [index * 1024 for index in range(data_packets)]
    assert all(duration == 1024 for duration in durations[:-1])
    first_side = (value[0].get("side_data_list") or [{}])[0]
    last_side = (value[-1].get("side_data_list") or [{}])[0]
    assert int(first_side.get("skip_samples", 0)) == 1024
    assert int(first_side.get("discard_padding", 0)) == 0
    assert int(last_side.get("skip_samples", 0)) == 0
    assert int(last_side.get("discard_padding", 0)) == discard == 960
    for item in value[1:-1]:
        side = (item.get("side_data_list") or [{}])[0]
        assert int(side.get("skip_samples", 0)) == 0
        assert int(side.get("discard_padding", 0)) == 0
    assert durations[-1] in {1024, 1024 - discard}
    presented_end = pts[-1] + durations[-1] - (discard if durations[-1] == 1024 else 0)
    assert presented_end == EXPECTED_SAMPLES
    return {
        "packet_count": len(value), "first_pts": pts[0], "last_pts": pts[-1],
        "first_skip_samples": 1024, "last_discard_padding": discard,
        "last_packet_duration": durations[-1], "presented_end_samples": presented_end,
        "pts_contiguous": True, "interior_skip_or_discard": False,
    }


def pixel(path: Path, seconds: float, x: int, y: int) -> list[int]:
    raw = run([
        FFMPEG, "-nostdin", "-v", "error", "-xerror", "-ss", str(seconds), "-i", str(path),
        "-frames:v", "1", "-vf", f"crop=2:2:{x}:{y},scale=1:1",
        "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
    ])
    assert len(raw) == 3
    return list(raw)


def audit_file(name: str, width: int, height: int, scale: int) -> tuple[dict, np.ndarray]:
    path = MEDIA / name
    facts = probe(path)
    video = next(stream for stream in facts["streams"] if stream["codec_type"] == "video")
    audio = next(stream for stream in facts["streams"] if stream["codec_type"] == "audio")
    assert (video["codec_name"], video["pix_fmt"], video["width"], video["height"]) == (
        "h264", "yuv420p", width, height,
    )
    assert video["avg_frame_rate"] == "30/1"
    assert int(video["nb_read_frames"]) == 105
    assert float(video["duration"]) == float(facts["format"]["duration"]) == 3.5
    assert (audio["codec_name"], audio["sample_rate"], audio["channels"]) == ("aac", "48000", 2)
    samples = pcm(path)
    assert samples.shape == (EXPECTED_SAMPLES * 2,)
    # Full audio/video decode, independent of the official E2E decode.
    run([FFMPEG, "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-"])
    pixels = {
        "t0.5_base": pixel(path, 0.5, 300 // scale, 200 // scale),
        "t0.5_pip": pixel(path, 0.5, 1000 // scale, 540 // scale),
        "t1.0_former_pip": pixel(path, 1.0, 1000 // scale, 540 // scale),
        "t2.0_base": pixel(path, 2.0, 300 // scale, 200 // scale),
        "t2.0_former_pip": pixel(path, 2.0, 1000 // scale, 540 // scale),
        "t3.0_former_pip": pixel(path, 3.0, 1000 // scale, 540 // scale),
    }
    assert pixels["t0.5_base"][0] > 240 and pixels["t0.5_base"][2] < 20
    assert pixels["t0.5_pip"][2] > 240 and pixels["t0.5_pip"][0] < 20
    assert pixels["t1.0_former_pip"][0] > 240 and pixels["t1.0_former_pip"][2] < 20
    for key in ("t2.0_base", "t2.0_former_pip", "t3.0_former_pip"):
        assert pixels[key][1] > 100 and pixels[key][0] < 20 and pixels[key][2] < 20
    return {
        "path": str(path), "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "video": {key: video[key] for key in (
            "codec_name", "pix_fmt", "width", "height", "avg_frame_rate", "duration", "nb_read_frames",
        )},
        "audio": {key: audio[key] for key in (
            "codec_name", "sample_rate", "channels", "duration", "duration_ts", "initial_padding",
        )},
        "decoded_sample_frames": len(samples) // 2,
        "packets": packets(path), "pixels": pixels, "full_decode": True,
    }, samples


def main() -> None:
    preview, preview_pcm = audit_file("du08-preview.mp4", 640, 360, 2)
    final, final_pcm = audit_file("du08-final.mp4", 1280, 720, 1)
    max_difference = float(np.max(np.abs(preview_pcm - final_pcm)))
    assert max_difference == 0.0
    metrics = json.loads((MEDIA / "du08-metrics.json").read_text(encoding="utf-8"))
    timeline = metrics["timeline"]
    overlay_track = next(track for track in timeline["tracks"] if track["id"] == "video-v2")
    overlay = overlay_track["clips"][0]
    original = next(track for track in timeline["tracks"] if track["role"] == "original")
    overlay_audio = next(clip for clip in original["clips"] if clip["asset_id"] == overlay["asset_id"])
    assert timeline["duration_us"] == 3_500_000
    assert [track["z_order"] for track in timeline["tracks"] if track["kind"] == "video"] == [0, 1]
    assert overlay["duration_us"] == 1_000_000 and overlay["playback_rate"] == {"num": 2, "den": 1}
    assert [effect["registry_id"] for effect in overlay["effects"]] == ["transform", "rotate", "color", "blur"]
    rotate = next(effect for effect in overlay["effects"] if effect["registry_id"] == "rotate")
    assert [point["time_us"] for point in rotate["keyframes"]] == [0, 500_000, 1_000_000]
    assert [point["value"] for point in rotate["keyframes"]] == [0, 45, 0]
    assert next(effect for effect in overlay["effects"] if effect["registry_id"] == "color")["params"]["preset"] == "vivid"
    assert next(effect for effect in overlay["effects"] if effect["registry_id"] == "blur")["params"]["sigma"] == 4
    assert overlay_audio["muted"] is True
    original_media = ROOT.parent / "main-integration-20261217" / "media"
    original_hashes = {
        name: hashlib.sha256((original_media / name).read_bytes()).hexdigest()
        for name in ("du08-preview.mp4", "du08-final.mp4")
    }
    assert original_hashes["du08-preview.mp4"] == preview["sha256"]
    assert original_hashes["du08-final.mp4"] == final["sha256"] == metrics["finalSha"]
    report = {
        "result": "PASS", "preview": preview, "final": final,
        "preview_final_pcm_max_abs_difference": max_difference,
        "timeline_assertions": {
            "duration_us": timeline["duration_us"], "video_z_orders": [0, 1],
            "overlay_duration_us": overlay["duration_us"], "overlay_playback_rate": overlay["playback_rate"],
            "overlay_effects": [effect["registry_id"] for effect in overlay["effects"]],
            "rotate_keyframe_times_us": [0, 500_000, 1_000_000],
            "rotate_keyframe_values": [0, 45, 0], "overlay_audio_muted": True,
        },
        "fixed_developer_media_sha256": original_hashes,
        "reviewer_media_byte_identical_to_fixed_developer_media": True,
        "contact_sheets_viewed": ["media/du08-preview-contact.png", "media/du08-final-contact.png"],
        "screenshots_viewed": ["media/du08-preflight.png", "media/du08-editor.png"],
    }
    (ROOT / "raw" / "media-audit-01.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
