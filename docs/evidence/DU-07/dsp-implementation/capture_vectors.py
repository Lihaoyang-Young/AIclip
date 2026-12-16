"""Capture reproducible real-FFmpeg vector results for DU-07 DSP evidence.

This script lives only in evidence; the production server.audio_dsp module
never imports evidence/test code. Synthetic media stays under gitignored
runtime/du07-dsp-evidence/<run-id>/ and only strict JSON/hashes/commands are
written into this evidence directory. Refuses to overwrite an existing run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parent
ROOT = EVIDENCE.parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server import audio_dsp
from server.audio_dsp import NormalizationConfig, normalize_audio


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def run_checked(argv: list[str]) -> str:
    proc = subprocess.run(argv, capture_output=True, timeout=180)
    if proc.returncode != 0:
        raise RuntimeError(f"command failed {argv[0]} rc={proc.returncode}")
    return proc.stdout.decode("utf-8", "replace")


def make_input(path: Path, left: str, right: str | None, *, rate: int = 48000,
               duration: float, mono: bool = False, silence: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if silence:
        args = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", str(duration)]
    elif mono:
        spec = f"aevalsrc='{left}':s={rate}:d={duration}:c=mono"
        args = ["-f", "lavfi", "-i", spec]
    else:
        spec = f"aevalsrc='{left}|{right}':s={rate}:d={duration}:c=stereo"
        args = ["-f", "lavfi", "-i", spec]
    run_checked([
        "ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
        *args, "-c:a", "pcm_f32le", "-f", "wav", str(path),
    ])


VECTORS = [
    ("N01_normal_low_crest", "0.025*sin(2*PI*440*t)+0.015*sin(2*PI*1000*t)",
     "0.025*sin(2*PI*440*t)+0.015*sin(2*PI*1000*t)", 48000, 20.0, False, "normal"),
    ("N02_original_v12", "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)",
     "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)",
     48000, 20.0, True, "v12"),
    ("N03_strong_stress", "0.005*sin(2*PI*330*t)+0.95*sin(2*PI*13000*t)*gte(t-floor(t),0.5)*lt(t-floor(t),0.5015)",
     "0.005*sin(2*PI*330*t)+0.95*sin(2*PI*13000*t)*gte(t-floor(t),0.5)*lt(t-floor(t),0.5015)",
     48000, 20.0, True, "stress"),
    ("N04a_silence", "", None, 48000, 4.0, False, "silence"),
    ("N04b_below_gate", "0.000031622776602*sin(2*PI*400*t)", "0.000031622776602*sin(2*PI*400*t)",
     48000, 4.0, False, "below_gate"),
    ("N05_fade_silence", "0.8*sin(2*PI*400*t)*if(lt(t,0.5),t/0.5,if(lt(t,4),1,if(lt(t,4.5),(4.5-t)/0.5,if(lt(t,5.5),0,if(lt(t,6),(t-5.5)/0.5,if(lt(t,9.5),1,(10-t)/0.5))))))",
     "0.8*sin(2*PI*400*t)*if(lt(t,0.5),t/0.5,if(lt(t,4),1,if(lt(t,4.5),(4.5-t)/0.5,if(lt(t,5.5),0,if(lt(t,6),(t-5.5)/0.5,if(lt(t,9.5),1,(10-t)/0.5))))))",
     48000, 10.0, False, "fade_silence"),
    ("N06_different_lr", "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)",
     "0.003*sin(2*PI*1000*t)", 48000, 12.0, True, "stereo_diff"),
    ("N07_32k", "0.03*sin(2*PI*440*t)+0.02*sin(2*PI*1000*t)",
     "0.03*sin(2*PI*440*t)+0.02*sin(2*PI*1000*t)", 32000, 8.0, False, "multirate"),
    ("N07_44k1", "0.03*sin(2*PI*440*t)+0.02*sin(2*PI*1000*t)",
     "0.03*sin(2*PI*440*t)+0.02*sin(2*PI*1000*t)", 44100, 8.0, False, "multirate"),
    ("N07_48k", "0.03*sin(2*PI*440*t)+0.02*sin(2*PI*1000*t)",
     "0.03*sin(2*PI*440*t)+0.02*sin(2*PI*1000*t)", 48000, 8.0, False, "multirate"),
    ("N07_96k", "0.03*sin(2*PI*440*t)+0.02*sin(2*PI*1000*t)",
     "0.03*sin(2*PI*440*t)+0.02*sin(2*PI*1000*t)", 96000, 8.0, False, "multirate"),
    ("N07_44k1_high_crest", "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)",
     "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)",
     44100, 12.0, True, "multirate_high_crest"),
    ("MONO_copy", "0.1*sin(2*PI*440*t)", None, 48000, 2.0, True, "mono"),
    ("R01b_ceiling_plateau", "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*6000*t+1.1780972450961724)*gte(mod(t,2),1)*lt(mod(t,2),1.005)",
     "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*6000*t+1.1780972450961724)*gte(mod(t,2),1)*lt(mod(t,2),1.005)",
     48000, 8.0, True, "ceiling_plateau"),
    ("R02b_ceiling_floor", "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*12000*t+0.7853981633974483)*gte(mod(t,2),1)*lt(mod(t,2),1.005)",
     "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*12000*t+0.7853981633974483)*gte(mod(t,2),1)*lt(mod(t,2),1.005)",
     48000, 8.0, True, "ceiling_floor"),
    ("R03b_gain_upper", "0.001*sin(2*PI*997*t)", "0.001*sin(2*PI*997*t)", 48000, 4.0, True, "gain_upper_wav_probe"),
    ("R04_gain_lower", "4.0*sin(2*PI*1000*t)", "4.0*sin(2*PI*1000*t)", 48000, 4.0, True, "gain_lower"),
    ("R05_no_dynamic_permission", "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)",
     "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)",
     48000, 4.0, False, "no_dynamic_permission"),
    ("R06a_short_0p1", "0.5*sin(2*PI*1000*t)", "0.5*sin(2*PI*1000*t)", 48000, 0.1, False, "short_0p1"),
    ("R06a_short_0p25", "0.5*sin(2*PI*1000*t)", "0.5*sin(2*PI*1000*t)", 48000, 0.25, False, "short_0p25"),
    ("R06b_short_0p5", "0.5*sin(2*PI*1000*t)", "0.5*sin(2*PI*1000*t)", 48000, 0.5, False, "short_0p5"),
    ("R07_fade_silence_dynamic",
     "(if(lt(t,0.5),t/0.5,if(lt(t,3),1,if(lt(t,4),0,if(lt(t,4.5),(t-4)/0.5,if(lt(t,6.5),1,(7-t)/0.5))))))*(0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*gte(mod(t,0.5),0.30)*lt(mod(t,0.5),0.302))",
     "(if(lt(t,0.5),t/0.5,if(lt(t,3),1,if(lt(t,4),0,if(lt(t,4.5),(t-4)/0.5,if(lt(t,6.5),1,(7-t)/0.5))))))*(0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*gte(mod(t,0.5),0.30)*lt(mod(t,0.5),0.302))",
     48000, 7.0, True, "fade_silence_dynamic"),
    ("R08_one_sided", "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)",
     "0", 48000, 6.0, True, "one_sided"),
    ("R09_antiphase", "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)",
     "-0.005*sin(2*PI*440*t)-0.8*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)",
     48000, 6.0, True, "antiphase"),
    ("R10_sixth_round_success", "0.003*sin(2*PI*440*t)+0.9*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)",
     "0.003*sin(2*PI*440*t)+0.9*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)",
     48000, 20.0, True, "sixth_round"),
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    if not re_safe(args.run_id):
        raise SystemExit("run-id must be simple [A-Za-z0-9_-]{1,64}")
    if (EVIDENCE / "vector-results.json").exists() or (ROOT / "runtime" / "du07-dsp-evidence" / args.run_id).exists():
        raise SystemExit("refusing to overwrite existing evidence/runtime run")
    runtime = ROOT / "runtime" / "du07-dsp-evidence" / args.run_id
    inputs_dir = runtime / "inputs"
    work_root = runtime / "work"
    inputs_dir.mkdir(parents=True, exist_ok=True)
    work_root.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat()
    results: dict = {
        "run_id": args.run_id,
        "started_utc": started,
        "python": sys.version,
        "platform": platform.platform(),
        "ffmpeg": run_checked(["ffmpeg", "-version"]).splitlines()[0],
        "ffprobe": run_checked(["ffprobe", "-version"]).splitlines()[0],
        "git_head_at_start": run_checked(["git", "rev-parse", "HEAD"]).strip(),
        "vectors": {},
    }
    commands_log = []
    started_perf = __import__("time").perf_counter()
    for vector_id, left, right, rate, duration, allow_dynamic, kind in VECTORS:
        vector_dir = work_root / vector_id
        vector_dir.mkdir(parents=True, exist_ok=False)
        input_path = inputs_dir / f"{vector_id}.wav"
        make_input(
            input_path, left, right, rate=rate, duration=duration,
            mono=kind == "mono", silence=kind == "silence",
        )
        config = NormalizationConfig(mode="normalize", allow_dynamic=allow_dynamic)
        vector_started = __import__("time").perf_counter()
        try:
            result = normalize_audio(input_path, vector_dir, config)
            public = result.to_dict()
            commands = public["diagnostics"].pop("commands")
            for command in commands:
                commands_log.append({"vector": vector_id, **command})
            summary = {
                "status": "completed",
                "kind": kind,
                "spec": {
                    "left_expr": left, "right_expr": right, "sample_rate": rate,
                    "duration_s": duration, "allow_dynamic": allow_dynamic,
                },
                "wall_seconds": round(__import__("time").perf_counter() - vector_started, 3),
                "public_result": public,
            }
        except Exception as exc:
            summary = {
                "status": "exception",
                "kind": kind,
                "error_type": type(exc).__name__,
                "error_code": getattr(exc, "code", None),
                "error_message": getattr(exc, "message", str(exc)),
                "wall_seconds": round(__import__("time").perf_counter() - vector_started, 3),
            }
        results["vectors"][vector_id] = summary
        print(
            vector_id,
            summary.get("status"),
            (summary.get("public_result") or {}).get("status"),
            (summary.get("public_result") or {}).get("failure_reason"),
            flush=True,
        )
    results["total_wall_seconds"] = round(__import__("time").perf_counter() - started_perf, 3)
    results["completed_utc"] = datetime.now(timezone.utc).isoformat()
    (EVIDENCE / "vector-results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    with (EVIDENCE / "vector-commands.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for command in commands_log:
            handle.write(json.dumps(command, ensure_ascii=False, allow_nan=False) + "\n")
    return 0


def re_safe(value: str) -> bool:
    import re
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value))


if __name__ == "__main__":
    raise SystemExit(main())
