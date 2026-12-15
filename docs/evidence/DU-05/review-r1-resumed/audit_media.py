"""Inspect only the synthetic outputs from this reviewer's targeted pytest run."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "server/app.py").exists())
sys.path.insert(0, str(ROOT))
from tests.p3.test_du05 import _decode, _frame_rgb, _probe, _tone_amplitude

OUT = Path(__file__).resolve().parent
MEDIA = ROOT / "runtime/du05-review-resumed/pt1/test_du05_vertical_manual_volu0"
results = []
for filename, frames in (("agent-trimmed-r10.mp4", 15), ("manual-full-r12.mp4", 60)):
    path = MEDIA / filename
    _decode(path)
    probe = _probe(path)
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    a = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    rgb = _frame_rgb(path, 0.1).mean(axis=(0, 1)).tolist()
    amplitude = _tone_amplitude(path, start_s=0.1, duration_s=0.15, frequency=1000)
    record = {
        "path": str(path.relative_to(ROOT)), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "size": path.stat().st_size, "video": {k: v[k] for k in (
            "codec_name", "pix_fmt", "width", "height", "avg_frame_rate", "nb_read_frames")},
        "audio": {k: a[k] for k in ("codec_name", "sample_rate", "channels")},
        "duration": probe["format"]["duration"], "decode": "passed", "rgb_0.1s": rgb,
        "amplitude_1khz": amplitude,
    }
    assert int(v["nb_read_frames"]) == frames
    assert [v[k] for k in ("codec_name", "pix_fmt", "width", "height", "avg_frame_rate")] == [
        "h264", "yuv420p", 1280, 720, "30/1"]
    assert [a[k] for k in ("codec_name", "sample_rate", "channels")] == ["aac", "48000", 2]
    assert rgb[0] > 180 and rgb[2] < 20 and amplitude > 300
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "0.1", "-i", str(path),
                    "-frames:v", "1", str(OUT / (path.stem + ".png"))], check=True, capture_output=True)
    results.append(record)
ratio = results[0]["amplitude_1khz"] / results[1]["amplitude_1khz"]
assert 0.32 < ratio < 0.48, ratio
output = {"media": results, "gain_ratio": ratio,
          "scope": "real synthetic FFmpeg measurements; no human listening or creative-quality acceptance"}
(OUT / "media.json").write_text(json.dumps(output, indent=2), encoding="utf-8")
print(json.dumps(output, indent=2))
