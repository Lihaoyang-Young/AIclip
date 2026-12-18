"""Standalone DU-08 feasibility vectors, NOT product acceptance or a renderer.

Only public algorithmic media; use a new output directory on each run.
Run from repository root with the locked Python environment.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time

import numpy as np


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    root = options.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    commands = root / "commands.log"
    results: list[dict] = []
    started = time.monotonic()

    def call(args: list[str], binary: bool = False) -> bytes:
        with commands.open("a", encoding="utf-8") as log:
            log.write(json.dumps(args, ensure_ascii=False) + "\n")
        run = subprocess.run(args, capture_output=True, timeout=120)
        if run.stderr:
            with commands.open("a", encoding="utf-8") as log:
                log.write(run.stderr.decode("utf-8", errors="replace") + "\n")
        run.check_returncode()
        return run.stdout

    common = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-xerror"]
    encode = [
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-threads", "1",
    ]

    def verify(name: str, args: list[str], frames: int, samples: list[float]) -> dict:
        output = root / f"{name}.mp4"
        call(common + ["-filter_complex_threads", "1"] + args + encode + [str(output)])
        info = json.loads(call([
            "ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,nb_read_frames,r_frame_rate,duration",
            "-of", "json", str(output),
        ]))
        stream = info["streams"][0]
        assert int(stream["nb_read_frames"]) == frames, (name, stream)
        call(common + ["-i", str(output), "-f", "null", "-"])
        pixels = []
        for t in samples:
            raw = call(common + [
                "-ss", str(t), "-i", str(output), "-frames:v", "1",
                "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
            ], binary=True)
            image = np.frombuffer(raw, dtype=np.uint8).reshape(180, 320, 3)
            pixels.append({
                "t": t,
                "mean_rgb": np.round(image.mean(axis=(0, 1)), 2).tolist(),
                "center_rgb": image[90, 160].tolist(),
                "corner_rgb": image[5, 5].tolist(),
                "left_rgb": image[90, 20].tolist(),
                "right_rgb": image[90, 299].tolist(),
                "std": round(float(image.std()), 3),
            })
        result = {
            "name": name, "stream": stream, "samples": pixels,
            "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
            "full_decode": True,
        }
        results.append(result)
        (root / "report.json").write_text(
            json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8",
        )
        return result

    red_blue = [
        "-f", "lavfi", "-i", "color=red:s=320x180:r=30:d=2",
        "-f", "lavfi", "-i", "color=blue:s=320x180:r=30:d=2",
    ]
    for name, native in [
        ("fade_white", "fadewhite"), ("slide", "slideleft"), ("wipe", "wipeleft"),
        ("zoom", "zoomin"), ("blur_transition", "hblur"),
    ]:
        result = verify(
            name,
            red_blue + [
                "-filter_complex",
                f"[0:v]settb=AVTB,format=yuv444p[a];"
                f"[1:v]settb=AVTB,format=yuv444p[b];"
                f"[a][b]xfade=transition={native}:duration=0.5:offset=1.5[v]",
                "-map", "[v]",
            ],
            105, [0.1, 1.75, 3.3],
        )
        first, _, last = result["samples"]
        assert first["mean_rgb"][0] > 240 and first["mean_rgb"][2] < 10
        assert last["mean_rgb"][2] > 240 and last["mean_rgb"][0] < 10

    pattern = ["-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=2"]
    for name, filters in [
        ("rotation_dynamic", "rotate=angle='PI/4*t/2':ow=iw:oh=ih:fillcolor=black"),
        ("color_combination", "eq=brightness=0.1:contrast=1.2:saturation=0.5,gblur=sigma=1.5"),
        ("brightness_dynamic", "eq=brightness='0.2*t/2':eval=frame"),
        ("speed_half", "setpts=2*PTS,fps=30"),
        ("speed_double", "setpts=PTS/2,fps=30"),
    ]:
        expected = 120 if name == "speed_half" else 30 if name == "speed_double" else 60
        verify(name, pattern + ["-vf", filters], expected, [0.1, 0.5, 0.9])

    for top_blue in (True, False):
        if top_blue:
            graph = "[1:v]scale=96:54[top];[0:v][top]overlay=224:126:shortest=1[v]"
        else:
            graph = "[0:v]scale=96:54[top];[1:v][top]overlay=224:126:shortest=1[v]"
        verify(
            "pip_blue_top" if top_blue else "pip_red_top",
            red_blue + ["-filter_complex", graph, "-map", "[v]"], 60, [0.5],
        )
    print(json.dumps({
        "vectors": len(results),
        "full_decode_passed": len(results),
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "report": str(root / "report.json"),
        "scope": "native FFmpeg feasibility only; not Timeline/API/GUI/Agent acceptance",
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
