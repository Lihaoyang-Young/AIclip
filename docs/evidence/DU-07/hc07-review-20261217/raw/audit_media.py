"""Independent HC07 media audit; reads only this review's synthetic E2E outputs."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess

ROOT = Path(__file__).resolve().parent
MEDIA = ROOT / "e2e-hc07-media"
EXPECTED_SAMPLES = 576_000
EXPECTED_DATA_PACKETS = math.ceil(EXPECTED_SAMPLES / 1024)
EXPECTED_DISCARD = EXPECTED_DATA_PACKETS * 1024 - EXPECTED_SAMPLES


def run_json(args: list[str]) -> dict:
    return json.loads(subprocess.run(
        args, check=True, capture_output=True, timeout=120,
    ).stdout)


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1_048_576), b""):
            digest.update(chunk)
    return digest.hexdigest()


def audit(label: str, path: Path, expected_size: tuple[int, int]) -> tuple[dict, bytes]:
    probe = run_json([
        "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format",
        "-of", "json", str(path),
    ])
    packet_payload = run_json([
        "ffprobe", "-v", "error", "-select_streams", "a:0", "-show_packets",
        "-show_entries", "packet=pts,duration:packet_side_data=skip_samples,discard_padding",
        "-of", "json", str(path),
    ])
    (ROOT / f"media-probe-{label}.json").write_text(
        json.dumps(probe, indent=2), encoding="utf-8")
    (ROOT / f"media-packets-{label}.json").write_text(
        json.dumps(packet_payload, indent=2), encoding="utf-8")
    packets = packet_payload["packets"]
    audio = next(stream for stream in probe["streams"] if stream["codec_type"] == "audio")
    video = next(stream for stream in probe["streams"] if stream["codec_type"] == "video")
    assert len(packets) == EXPECTED_DATA_PACKETS + 1
    pts = [int(packet["pts"]) for packet in packets]
    durations = [int(packet["duration"]) for packet in packets]
    assert pts[0] == -1024
    assert pts[1:] == [index * 1024 for index in range(EXPECTED_DATA_PACKETS)]
    assert all(duration == 1024 for duration in durations[:-1])
    first_side = (packets[0].get("side_data_list") or [{}])[0]
    assert int(first_side.get("skip_samples", 0)) == 1024
    assert int(first_side.get("discard_padding", 0)) == 0
    for index, packet in enumerate(packets[1:], start=1):
        side = (packet.get("side_data_list") or [{}])[0]
        assert int(side.get("skip_samples", 0)) == 0
        assert int(side.get("discard_padding", 0)) == (
            EXPECTED_DISCARD if index == len(packets) - 1 else 0)
    assert durations[-1] in {1024, 1024 - EXPECTED_DISCARD}
    presented_end = (
        pts[-1] + durations[-1] - EXPECTED_DISCARD
        if durations[-1] == 1024 else pts[-1] + durations[-1])
    assert presented_end == EXPECTED_SAMPLES
    # This Windows 9.0.2 run must exercise the shortened-tail branch, not merely
    # pass through the already-supported full-packet branch.
    assert durations[-1] == 512
    assert audio["codec_name"] == "aac"
    assert int(audio["sample_rate"]) == 48_000 and int(audio["channels"]) == 2
    assert int(audio["initial_padding"]) == 1024
    assert int(audio["duration_ts"]) == EXPECTED_SAMPLES
    assert (int(video["width"]), int(video["height"])) == expected_size
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-",
    ], check=True, capture_output=True, timeout=120)
    pcm = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", path.as_posix(),
        "-vn", "-ac", "2", "-ar", "48000", "-f", "f32le", "pipe:1",
    ], check=True, capture_output=True, timeout=120).stdout
    assert len(pcm) == EXPECTED_SAMPLES * 2 * 4
    facts = {
        "label": label,
        "file": path.name,
        "file_bytes": path.stat().st_size,
        "file_sha256": sha_file(path),
        "codec": audio["codec_name"],
        "sample_rate": int(audio["sample_rate"]),
        "channels": int(audio["channels"]),
        "video_size": list(expected_size),
        "initial_padding": int(audio["initial_padding"]),
        "audio_duration_ts": int(audio["duration_ts"]),
        "packet_count": len(packets),
        "first_pts": pts[0],
        "last_pts": pts[-1],
        "pts_contiguous": True,
        "all_nonfinal_durations_1024": True,
        "last_packet_duration": durations[-1],
        "last_discard_padding": EXPECTED_DISCARD,
        "presented_end_samples": presented_end,
        "decoded_samples_per_channel": len(pcm) // 8,
        "decoded_pcm_sha256": sha_bytes(pcm),
        "full_av_decode": "passed",
    }
    return facts, pcm


preview, preview_pcm = audit("preview", MEDIA / "du07-hc07-dynamic-preview.mp4", (640, 360))
export, export_pcm = audit("export", MEDIA / "du07-hc07-dynamic-final.mp4", (1280, 720))
assert preview_pcm == export_pcm

screenshots = []
for path in sorted(MEDIA.glob("*.png")):
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (360, 640)
    screenshots.append({
        "file": path.name, "width": width, "height": height,
        "bytes": len(data), "sha256": sha_bytes(data),
    })
assert len(screenshots) == 4

result = {
    "ffmpeg": subprocess.run(["ffmpeg", "-version"], check=True, capture_output=True, text=True).stdout.splitlines()[0],
    "expected_samples_per_channel": EXPECTED_SAMPLES,
    "expected_data_packets": EXPECTED_DATA_PACKETS,
    "expected_discard": EXPECTED_DISCARD,
    "preview": preview,
    "export": export,
    "pcm_byte_identical": True,
    "screenshots": screenshots,
}
(ROOT / "media-audit.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
print(json.dumps(result, indent=2))
