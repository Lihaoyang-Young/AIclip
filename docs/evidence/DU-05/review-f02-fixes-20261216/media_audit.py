"""Actual synthetic F02 media/IR audit, no paid provider or private media."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from tests.p3.test_du04 import _decode, _frame, _probe

OUT = Path(__file__).resolve().parent


def main() -> None:
    run_root = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "runtime/f02-green2"
    records = []
    copies = OUT / ("root-ir" if len(sys.argv) > 1 else "targeted-ir")
    copies.mkdir(exist_ok=True)
    inputs = sorted(run_root.rglob("f02-*.json"))
    for source in inputs:
        data = json.loads(source.read_text(encoding="utf-8"))
        (copies / f"{source.parent.name}-{source.name}").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8",
        )
        for media in source.parent.glob("*.mp4"):
            if media.name in {"blue.mp4", "green.mp4", "legacy-source.mp4", "baseline.mp4"}:
                continue
            if any(item["path"] == str(media) for item in records):
                continue
            _decode(media)
            probe = _probe(media)
            samples = {}
            for time in [.2, 1.2]:
                if time < float(probe["format"]["duration"]):
                    rgb = _frame(media, time)
                    samples[str(time)] = {"upper_rgb": rgb[:360].mean(axis=(0, 1)).tolist(),
                                          "frame_max": int(rgb.max())}
            pcm = np.frombuffer(subprocess.check_output([
                "ffmpeg", "-v", "error", "-i", str(media), "-vn", "-ac", "1", "-ar", "48000",
                "-f", "f32le", "-",
            ]), dtype=np.float32)
            records.append({
                "path": str(media), "sha256": hashlib.sha256(media.read_bytes()).hexdigest(),
                "duration": probe["format"]["duration"], "streams": probe["streams"], "frames": samples,
                "pcm_samples": len(pcm), "pcm_rms": float(np.sqrt(np.mean(pcm ** 2))),
                "pcm_peak": float(np.abs(pcm).max()),
            })
    # Original Reviewer script must independently pass linked move/delete.
    original = json.loads((OUT / "detached-raw.json").read_text(encoding="utf-8"))
    assert original["export"]["job_status"] == "succeeded"
    vtt = original["export"]["result"]["subtitles_vtt"]
    assert "00:00:01.000 --> 00:00:01.900" in vtt
    media = ROOT / original["export"]["path"]
    _decode(media)
    assert _frame(media, .2).max() < 5
    assert _frame(media, 1.2)[:360].mean(axis=(0, 1))[2] > 150
    assert len(records) >= 7, records
    filename = "root-media-index.json" if len(sys.argv) > 1 else "media-index.json"
    (OUT / filename).write_text(json.dumps({
        "runtime": str(run_root), "original_vtt": vtt, "original_media": str(media), "media": records,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"media_count": len(records), "index": filename, "original_vtt": vtt}))


if __name__ == "__main__":
    main()
