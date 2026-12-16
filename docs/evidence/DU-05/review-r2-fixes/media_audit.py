"""Audit only synthetic outputs of this worktree's final targeted regression."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from tests.p3.test_du04 import _frame, _probe, _decode

OUT = Path(__file__).resolve().parent


def main() -> None:
    records = []
    external = len(sys.argv) > 1
    runtime = Path(sys.argv[1]) if external else ROOT / "runtime/r2-targeted-final"
    results = OUT / ("root-results" if external else "results")
    results.mkdir(exist_ok=True)
    product_commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
    ).strip()
    for path in sorted(runtime.glob("*/mapping-result.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        mode = data["mode"]
        media = path.parent / "mapped.mp4"
        _decode(media)
        probe = _probe(media)
        target = data["final"]["duration_us"] / 1_000_000
        measured = float(probe["format"]["duration"])
        assert abs(target - measured) <= 2 / 30
        sample_time = 1.2 if mode == "redo" else 0.2
        frame = _frame(media, sample_time)
        rgb = frame[:360].mean(axis=(0, 1)).tolist()
        assert rgb[2 if mode == "redo" else 0] > 150
        if mode == "redo":
            assert _frame(media, 0.2).mean() < 10
        record = {
            "mode": mode, "path": str(media.relative_to(ROOT)) if media.is_relative_to(ROOT) else str(media),
            "product_commit": product_commit,
            "sha256": hashlib.sha256(media.read_bytes()).hexdigest(),
            "duration_expected": target, "duration_actual": measured,
            "sample_time": sample_time, "upper_half_rgb": rgb,
            "subtitles_vtt": data["export"]["result"]["subtitles_vtt"],
            "asr_calls": data["asr_calls"], "streams": probe["streams"],
        }
        (results / f"{mode}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8",
        )
        records.append(record)
    assert len(records) == 7, records
    (OUT / ("media-index-root.json" if external else "media-index.json")).write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    print(json.dumps(records, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
