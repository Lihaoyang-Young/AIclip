"""Spatial feasibility supplement; no product API/Timeline acceptance claim."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import time

import numpy as np


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    root = parser.parse_args().output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    log = root / "commands.log"
    results: dict[str, dict] = {}

    def run(args: list[str]) -> bytes:
        with log.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(args) + "\n")
        completed = subprocess.run(args, capture_output=True, timeout=90)
        if completed.stderr:
            with log.open("a", encoding="utf-8") as stream:
                stream.write(completed.stderr.decode("utf-8", errors="replace") + "\n")
        completed.check_returncode()
        return completed.stdout

    ffmpeg = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-xerror"]
    first = "color=red:s=320x180:r=30:d=2,drawbox=x=160:y=0:w=160:h=180:c=lime:t=fill"
    second = "color=blue:s=320x180:r=30:d=2,drawbox=x=160:y=0:w=160:h=180:c=yellow:t=fill"
    for transition in ("slideleft", "wipeleft", "zoomin", "hblur", "fade"):
        output = root / f"{transition}.mp4"
        run(ffmpeg + [
            "-filter_complex_threads", "1", "-f", "lavfi", "-i", first,
            "-f", "lavfi", "-i", second, "-filter_complex",
            "[0:v]settb=AVTB,format=yuv444p[a];[1:v]settb=AVTB,format=yuv444p[b];"
            f"[a][b]xfade=transition={transition}:duration=0.5:offset=1.5[v]",
            "-map", "[v]", "-an", "-c:v", "libx264", "-crf", "18",
            "-preset", "veryfast", "-pix_fmt", "yuv420p", "-threads", "1", str(output),
        ])
        run(ffmpeg + ["-i", str(output), "-f", "null", "-"])
        # Exact frame 52 (=1.733333...s), never an imprecise -ss midpoint.
        raw = run(ffmpeg + [
            "-i", str(output), "-vf", "select=eq(n\\,52)",
            "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        ])
        image = np.frombuffer(raw, dtype=np.uint8).reshape(180, 320, 3)
        results[transition] = {
            "frame_index": 52,
            "left_rgb": image[90, 20].tolist(),
            "right_rgb": image[90, 299].tolist(),
            "horizontal_absolute_gradient": float(np.abs(np.diff(image.astype(float), axis=1)).mean()),
            "red_maximum_adjacent_step": float(np.abs(np.diff(image[90, :, 0].astype(float))).max()),
            "full_decode": True,
        }
    (root / "report.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    # Spatially distinguish slide from wipe: slide moves outgoing right-hand
    # green to the left; wipe preserves outgoing left-hand red.
    assert results["slideleft"]["left_rgb"][1] > 220, results["slideleft"]
    assert results["wipeleft"]["left_rgb"][0] > 220, results["wipeleft"]
    assert results["slideleft"]["left_rgb"][0] < 20
    assert results["wipeleft"]["left_rgb"][1] < 20
    # Blur attenuates the sharp edge, not necessarily total image variation:
    # the native transition and lossy RGB conversion can add low-amplitude
    # gradients over a wider area. Compare the maximum adjacent red-channel
    # step to the sharp crossfade control using the same frame and encoding.
    assert results["hblur"]["red_maximum_adjacent_step"] < results["fade"]["red_maximum_adjacent_step"]

    for blue_top in (True, False):
        top = "blue" if blue_top else "red"
        background = "red" if blue_top else "blue"
        raw = run(ffmpeg + [
            "-filter_complex_threads", "1",
            "-f", "lavfi", "-i", f"color={background}:s=320x180:r=30:d=1",
            "-f", "lavfi", "-i", f"color={top}:s=96x54:r=30:d=1",
            "-filter_complex", "[0:v][1:v]overlay=224:126:shortest=1[v]",
            "-map", "[v]", "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        ])
        image = np.frombuffer(raw, dtype=np.uint8).reshape(180, 320, 3)
        assert image[153, 272, 2 if blue_top else 0] > 240
        assert image[20, 20, 0 if blue_top else 2] > 240
        results[f"pip_{top}_top"] = {
            "window_center_rgb": image[153, 272].tolist(),
            "background_rgb": image[20, 20].tolist(),
        }
    (root / "report.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps({
        "spatial_vectors": len(results), "assertions": "passed",
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "scope": "native feasibility only, not product acceptance",
    }))


if __name__ == "__main__":
    main()
