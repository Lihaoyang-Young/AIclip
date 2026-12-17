"""Standalone default PCM decode + raw AAC packet audit for R030 endpoints."""
from __future__ import annotations
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys


def audit(path: Path, expected: int) -> dict:
    raw = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-vn",
        "-ac", "2", "-ar", "48000", "-f", "f32le", "pipe:1",
    ], check=True, capture_output=True, timeout=120).stdout
    samples = len(raw) // 8
    probe = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format",
        "-of", "json", str(path),
    ]))
    audio = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    packets = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "a:0", "-show_packets",
        "-show_entries", "packet=pts,duration:packet_side_data=skip_samples,discard_padding",
        "-of", "json", str(path),
    ]))["packets"]
    pts = [int(p["pts"]) for p in packets]
    gaps = [(i, pts[i-1], pts[i], pts[i]-pts[i-1]) for i in range(1, len(pts)) if pts[i]-pts[i-1] != 1024]
    data_packets = math.ceil(expected / 1024)
    expected_discard = data_packets * 1024 - expected
    side_last = (packets[-1].get("side_data_list") or [{}])[0]
    first_side = (packets[0].get("side_data_list") or [{}])[0]
    valid = (
        samples == expected and len(packets) == data_packets + 1
        and int(audio.get("initial_padding", -1)) == 1024
        and int(audio.get("duration_ts", -1)) == expected
        and pts[0] == -1024 and not gaps
        and all(int(p["duration"]) == 1024 for p in packets)
        and int(first_side.get("skip_samples", 0)) == 1024
        and int(side_last.get("discard_padding", 0)) == expected_discard
    )
    return dict(
        path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        bytes=path.stat().st_size, valid=valid, expected_samples=expected,
        decoded_samples=samples, audio_codec=audio.get("codec_name"),
        audio_sample_rate=audio.get("sample_rate"), audio_channels=audio.get("channels"),
        audio_initial_padding=audio.get("initial_padding"), audio_duration_ts=audio.get("duration_ts"),
        audio_nb_frames=audio.get("nb_frames"), audio_nb_read_frames=audio.get("nb_read_frames"),
        video_codec=video.get("codec_name"), video_size=[video.get("width"), video.get("height")],
        video_nb_read_frames=video.get("nb_read_frames"), duration_s=probe["format"]["duration"],
        packet_count=len(packets), expected_packets=data_packets + 1,
        first_pts=pts[0] if pts else None, last_pts=pts[-1] if pts else None,
        all_packet_duration_1024=all(int(p["duration"]) == 1024 for p in packets),
        pts_gaps=gaps, first_skip_samples=int(first_side.get("skip_samples", 0)),
        first_discard_padding=int(first_side.get("discard_padding", 0)),
        last_skip_samples=int(side_last.get("skip_samples", 0)),
        last_discard_padding=int(side_last.get("discard_padding", 0)),
        expected_discard_padding=expected_discard,
        packets=packets,
    )


def main(argv: list[str]) -> int:
    if len(argv) % 2 != 0:
        raise SystemExit("usage: audit_media.py path expected_samples ...")
    rows = [audit(Path(argv[i]), int(argv[i + 1])) for i in range(0, len(argv), 2)]
    node = Path(sys.argv[0]) if False else None
    print(json.dumps(rows, indent=2))
    return 0 if all(r["valid"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
