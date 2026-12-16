"""Audit only this review's short-control run, never Developer outputs."""
from __future__ import annotations
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import numpy as np
from tests.p3.test_du04 import _frame, _probe
from tests.p3.test_du05 import _decode


def merged(intervals):
    result = []
    for lo, hi in sorted(intervals):
        if result and lo <= result[-1][1]:
            result[-1][1] = max(result[-1][1], hi)
        else:
            result.append([lo, hi])
    return result


def main():
    result = []
    for ir_path in sorted((ROOT / "runtime/s").rglob("mapping-result.json")):
        ir = json.loads(ir_path.read_text(encoding="utf-8"))
        path = ir_path.parent / "mapped.mp4"
        _decode(path)
        probe = _probe(path)
        duration = float(probe["format"]["duration"])
        expected = ir["final"]["duration_us"] / 1e6
        assert abs(duration - expected) <= 2 / 30, (path, duration, expected)
        streams = {s["codec_type"]: s for s in probe["streams"]}
        video, audio = streams["video"], streams["audio"]
        assert (video["codec_name"], video["pix_fmt"], video["width"], video["height"]) == ("h264", "yuv420p", 1280, 720)
        assert (audio["codec_name"], audio["sample_rate"], audio["channels"]) == ("aac", "48000", 2)
        sample_time = 1.2 if ir["mode"] == "redo" else .2
        image = _frame(path, sample_time)
        rgb = image[:image.shape[0] // 2].mean(axis=(0, 1)).tolist()
        assert rgb[2 if ir["mode"] == "redo" else 0] > 150, rgb
        if ir["mode"] == "redo":
            assert _frame(path, .2).mean() < 10
        frame = ROOT / "runtime/r2review" / f"fresh-root-{ir['mode']}.png"
        assert not frame.exists()
        subprocess.run(["ffmpeg", "-v", "error", "-ss", str(sample_time), "-i", str(path),
                        "-frames:v", "1", str(frame)], check=True, capture_output=True)
        pcm = np.frombuffer(subprocess.check_output([
            "ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "48000",
            "-f", "f32le", "-"
        ]), dtype=np.float32)
        assert len(pcm) and float(np.max(np.abs(pcm))) < .3
        # Read raw successful ASR chunk records, not captions-as-coverage.
        meta_paths = list(ir_path.parent.rglob("transcription_meta.json"))
        calls = []
        for meta_path in meta_paths:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            calls.extend(meta.get("calls", []))
        successes = {}
        for call in calls:
            if call.get("status") == "success":
                successes.setdefault(call["source_id"], []).append([
                    round(call["start"] * 1e6), round(call["end"] * 1e6),
                ])
        cache = ir["final"]["metadata"]["legacy_subtitle_recovery"]
        assert cache["version"] == 1
        for asset, ranges in cache["coverage"].items():
            assert merged(ranges) == merged(successes[asset]), (ir["mode"], ranges, successes)
        for caption in cache["captions"]:
            assert any(lo <= caption["start"] < caption["end"] <= hi
                       for lo, hi in merged(successes[caption["asset_id"]]))
        vtt = ir["export"]["result"]["subtitles_vtt"]
        if ir["mode"] == "move":
            assert "00:00:00.000 --> 00:00:00.900" in vtt
        if ir["mode"] == "redo":
            assert "00:00:01.000 --> 00:00:01.900" in vtt and "00:00:00.000" not in vtt
        row = {
            "origin": "own-root-short-control", "candidate": "4180285ed15f71de72684827aa22ce0e1317ad76",
            "mode": ir["mode"], "path": str(path.relative_to(ROOT)),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "duration": duration, "expected_duration": expected, "rgb": rgb, "sample_time": sample_time,
            "pcm_samples": len(pcm), "pcm_peak": float(np.max(np.abs(pcm))),
            "pcm_rms": float(np.sqrt(np.mean(pcm**2))), "frame": str(frame.relative_to(ROOT)),
            "subtitles_vtt": vtt, "asr_calls": ir["asr_calls"], "raw_calls": calls,
            "transcription_meta_paths": [str(p.relative_to(ROOT)) for p in meta_paths],
            "streams": probe["streams"],
        }
        result.append(row)
        (OUT / f"fresh-root-ir-{ir['mode']}.json").write_text(json.dumps(ir, ensure_ascii=False, indent=2), encoding="utf-8")
    assert {row["mode"] for row in result} == {"move", "trim", "replace", "delete", "redo", "manual", "multi"}
    target = OUT / "fresh-root-media-index.json"
    assert not target.exists()
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps([{"mode": r["mode"], "duration": r["duration"], "rgb": r["rgb"],
                       "asr_calls": r["asr_calls"], "chunk_coverage_verified": True} for r in result], indent=2))


if __name__ == "__main__":
    main()
