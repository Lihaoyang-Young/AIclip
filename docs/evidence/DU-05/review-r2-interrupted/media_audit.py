"""Actual E6 variant exports: full decode, probe, RGB/PCM and visible cue frames."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from tests.p3.test_du05 import _decode, _probe, _tone_amplitude
OUT = Path(__file__).resolve().parent
records = json.loads((OUT / "rebase-variants.json").read_text(encoding="utf-8"))
result = []
for r in records:
    if "export" not in r or "path" not in r["export"]:
        continue
    path = ROOT / r["export"]["path"]
    _decode(path)
    probe = _probe(path)
    samples = []
    for t in ([0.2, 1.2] if r["mode"] in ("move", "redo") else [0.2]):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path),
            "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
            check=True, capture_output=True).stdout
        rgb = np.frombuffer(raw, dtype=np.uint8).reshape(720, 1280, 3)
        png = OUT / f'e6-{r["mode"]}-{t}.png'
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(path),
            "-frames:v", "1", str(png)], check=True, capture_output=True)
        samples.append({"seconds": t, "center_rgb": rgb[200:400, 300:900].mean(axis=(0, 1)).tolist(),
                        "white_subtitle_pixels_bottom": int(np.all(rgb[550:, :, :] > 200, axis=2).sum()),
                        "frame": png.name})
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    a = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    result.append({"mode": r["mode"], "path": r["export"]["path"],
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "format_duration": probe["format"]["duration"], "video": {k: v[k] for k in
            ("codec_name", "pix_fmt", "width", "height", "avg_frame_rate", "nb_read_frames")},
        "audio": {k: a[k] for k in ("codec_name", "sample_rate", "channels")},
        "samples": samples, "decode": "passed",
        "amplitude_1khz_0.1s": _tone_amplitude(path, start_s=0.1, duration_s=0.15, frequency=1000)})
(OUT / "media-audit.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
print(json.dumps(result, indent=2))
