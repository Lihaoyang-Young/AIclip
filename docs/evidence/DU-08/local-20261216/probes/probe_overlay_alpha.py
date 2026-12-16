"""DU-08 transparent qtrle + runtime alpha feasibility probe; not product acceptance."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    commands = root / "commands.jsonl"

    def run(argv: list[str], *, capture: bool = False) -> bytes:
        with commands.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(argv) + "\n")
        result = subprocess.run(argv, capture_output=True, timeout=60)
        with commands.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"exit": result.returncode, "stderr": result.stderr.decode("utf-8", errors="replace")}) + "\n")
        result.check_returncode()
        return result.stdout if capture else b""

    command_file = root / "alpha.cmd"
    command_file.write_text(
        "0.000000000 colorchannelmixer@du08opacity aa 0.5;\n"
        "1.000000000 colorchannelmixer@du08opacity aa 1.0;\n",
        encoding="ascii",
    )
    overlay = root / "overlay.mov"
    escaped = str(command_file).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    run([
        "ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-xerror",
        "-f", "lavfi", "-i", "color=c=blue:s=80x60:r=30:d=2",
        "-f", "lavfi", "-i", "color=c=black@0.0:s=320x180:r=30:d=2",
        "-filter_complex_threads", "1", "-filter_complex",
        f"[0:v]format=rgba[fg];[1:v]format=rgba,colorchannelmixer=aa=0[bg];"
        f"[bg][fg]overlay=x=120:y=60:format=auto:shortest=1[placed];"
        f"[placed]sendcmd=f='{escaped}',colorchannelmixer@du08opacity=aa=1,format=rgba[out]",
        "-map", "[out]", "-frames:v", "60", "-an", "-c:v", "qtrle", "-pix_fmt", "rgba", str(overlay),
    ])
    raw = run([
        "ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-xerror",
        "-i", str(overlay), "-map", "0:v:0", "-pix_fmt", "rgba", "-f", "rawvideo", "-",
    ], capture=True)
    assert len(raw) == 320 * 180 * 4 * 60, len(raw)
    frame_size = 320 * 180 * 4
    center = (90 * 320 + 160) * 4
    corner = (5 * 320 + 5) * 4
    alpha = []
    for frame in (0, 30, 45):
        offset = frame * frame_size
        alpha.append({"frame": frame, "center_rgba": list(raw[offset + center:offset + center + 4]),
                      "corner_rgba": list(raw[offset + corner:offset + corner + 4])})
    assert alpha[0]["center_rgba"][3] in range(126, 130), alpha
    assert alpha[1]["center_rgba"][3] == 255 and alpha[2]["center_rgba"][3] == 255, alpha
    assert all(item["corner_rgba"][3] == 0 for item in alpha), alpha

    composite = root / "composite.mp4"
    run([
        "ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-xerror",
        "-f", "lavfi", "-i", "color=c=red:s=320x180:r=30:d=2", "-i", str(overlay),
        "-filter_complex_threads", "1", "-filter_complex",
        "[0:v][1:v]overlay=x=0:y=0:format=auto:shortest=1,format=yuv420p[out]",
        "-map", "[out]", "-frames:v", "60", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", str(composite),
    ])
    run(["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-xerror", "-i", str(composite), "-f", "null", "-"])
    report = {
        "scope": "native transparent intermediate feasibility only; not DU08 product/AT032-034 approval",
        "frames": 60,
        "alpha_samples": alpha,
        "files": {path.name: {"bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
                  for path in (overlay, composite)},
    }
    (root / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
