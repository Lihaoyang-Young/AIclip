"""Reproduce AAC default-decode tail behavior with real FFmpeg from PATH.

Usage: python aac_tail_probe.py <repository-root> <new-output-directory>
No private media, network, Provider or product DSP processing is used.
"""
from __future__ import annotations
import io
import json
from pathlib import Path
import subprocess
import sys

repo = Path(sys.argv[1]).resolve()
root = Path(sys.argv[2])
root.mkdir(parents=True, exist_ok=False)
sys.path.insert(0, str(repo))
from server.audio_dsp_mux import package_aac  # noqa: E402


def run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, check=True, capture_output=True, timeout=120)


source = root / "input.wav"
run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y", "-f", "lavfi", "-i",
     "sine=frequency=440:sample_rate=48000:duration=2", "-ac", "2", "-c:a", "pcm_f32le", str(source)])
adts = run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-f", "wav", "-i", str(source),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-profile:a", "aac_low",
            "-f", "adts", "pipe:1"]).stdout
custom = root / "custom.m4a"
with custom.open("wb") as handle:
    package_aac(io.BytesIO(adts), handle, 96000, lambda f, data: f.write(data))
native = root / "native.m4a"
run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y", "-i", str(source), "-c:a", "aac",
     "-b:a", "192k", "-ar", "48000", "-ac", "2", "-t", "2", str(native)])
report = {"expected": 96000, "files": {}}
for path in (custom, native):
    decoded = run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-vn",
                   "-ac", "2", "-ar", "48000", "-f", "f32le", "pipe:1"]).stdout
    streams = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]).stdout)
    packets = json.loads(run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_packets",
                              "-show_entries", "packet=pts,duration:packet_side_data=skip_samples,discard_padding",
                              "-of", "json", str(path)]).stdout)["packets"]
    report["files"][path.name] = {
        "decoded_samples": len(decoded) // 8,
        "packet_count": len(packets),
        "first": packets[0], "last": packets[-1], "packets": packets,
        "streams": streams,
    }
(root / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print(json.dumps({name: {key: data[key] for key in ("decoded_samples", "packet_count", "first", "last")}
                  for name, data in report["files"].items()}, indent=2))
