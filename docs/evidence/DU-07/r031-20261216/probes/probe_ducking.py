"""R031 D1 minimal synthetic FFmpeg probe for proposed music-only ducking.

Uses no production code. All media and logs stay in runtime/ (gitignored).
Run with a fresh --run-dir; existing directories are never overwritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

SR = 48_000
SECONDS = 6.0
SAMPLES = int(SECONDS * SR)
MUSIC_EXPR = "0.20*sin(2*PI*440*t)|0.20*sin(2*PI*440*t)"
DIALOGUE_EXPR = (
    "0.80*sin(2*PI*1000*t)*gte(t,0.5)*lt(t,1.5)"
    "+0.80*sin(2*PI*1000*t)*gte(t,3.0)*lt(t,4.0)"
)
DIALOGUE_EXPR = DIALOGUE_EXPR + "|" + DIALOGUE_EXPR
# Strict proposed probe parameters (all inside the proposed Registry ranges).
THRESHOLD_DB = -45.0
RATIO = 8.0
ATTACK_MS = 20.0
RELEASE_MS = 250.0
AMOUNT_DB = 12.0


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1_048_576), b""):
            h.update(chunk)
    return h.hexdigest()


def run(argv: list[str], log: list[dict], cwd: Path) -> None:
    entry = {"argv": argv, "cwd": str(cwd)}
    proc = subprocess.run(argv, cwd=cwd, capture_output=True, timeout=120)
    entry.update(returncode=proc.returncode,
                 stdout=proc.stdout.decode("utf-8", "replace")[-4000:],
                 stderr=proc.stderr.decode("utf-8", "replace")[-4000:])
    log.append(entry)
    if proc.returncode != 0:
        raise RuntimeError(f"command failed rc={proc.returncode}: {argv[0]} {argv[1:4]}\n{entry['stderr']}")


def make_wav(path: Path, kind: str, log: list[dict], cwd: Path) -> None:
    """Write deterministic stereo 48 kHz s16 WAV directly (no lavfi quoting)."""
    t = np.arange(SAMPLES, dtype=np.float64) / SR
    if kind == "music":
        left = 0.20 * np.sin(2.0 * np.pi * 440.0 * t)
        right = left.copy()
    elif kind == "dialogue":
        gate = ((t >= 0.5) & (t < 1.5)) | ((t >= 3.0) & (t < 4.0))
        left = 0.80 * np.sin(2.0 * np.pi * 1000.0 * t) * gate
        right = left.copy()
    elif kind == "silence":
        left = np.zeros(SAMPLES, dtype=np.float64)
        right = left.copy()
    else:
        raise ValueError(kind)
    stereo = np.stack([left, right], axis=1)
    pcm = np.clip(np.round(stereo * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(SR)
        handle.writeframes(pcm.tobytes())
    log.append({"generated": str(path), "kind": kind, "samples": SAMPLES})


def decode_f32(path: Path, log: list[dict], cwd: Path) -> np.ndarray:
    proc = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-vn",
         "-ac", "2", "-ar", str(SR), "-f", "f32le", "pipe:1"],
        cwd=cwd, capture_output=True, timeout=120,
    )
    log.append({"argv": ["ffmpeg", "-i", str(path), "-f", "f32le", "pipe:1"],
                "returncode": proc.returncode,
                "stderr": proc.stderr.decode("utf-8", "replace")[-2000:]})
    if proc.returncode != 0:
        raise RuntimeError("decode failed")
    return np.frombuffer(proc.stdout, dtype="<f4").reshape(-1, 2).astype(np.float64)


def run_duck(music: Path, sidechain: Path, output: Path, log: list[dict], cwd: Path) -> None:
    threshold = 10.0 ** (THRESHOLD_DB / 20.0)
    # sidechaincompress mix = 1 - 10^(-amount_db/20) gives an exact
    # linear wet/dry floor: output_gain_min = 1 - mix = 10^(-amount_db/20).
    mix = 1.0 - 10.0 ** (-AMOUNT_DB / 20.0)
    guard_samples = SR  # 1 s protection tail on BOTH inputs, then exact trim.
    padded = SAMPLES + guard_samples
    graph = (
        "[0:a]aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS,"
        f"apad=whole_len={padded},atrim=end_sample={padded},asetpts=PTS-STARTPTS[main];"
        "[1:a]aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS,"
        f"apad=whole_len={padded},atrim=end_sample={padded},asetpts=PTS-STARTPTS[sc];"
        f"[main][sc]sidechaincompress=threshold={threshold:.12g}:ratio={RATIO}:"
        f"attack={ATTACK_MS}:release={RELEASE_MS}:makeup=1:knee=1:link=maximum:"
        f"detection=rms:level_sc=1:mix={mix:.12g}[duck];"
        f"[duck]atrim=end_sample={SAMPLES},asetpts=PTS-STARTPTS[out]"
    )
    run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
         "-i", str(music), "-i", str(sidechain),
         "-filter_complex", graph, "-map", "[out]", "-c:a", "pcm_f32le",
         "-ar", str(SR), "-ac", "2", str(output)], log, cwd)


def rms(samples: np.ndarray, start: float, end: float) -> float:
    segment = samples[round(start * SR):round(end * SR)]
    return float(np.sqrt(np.mean(segment ** 2)))


def gain_db(ducked: np.ndarray, dry: np.ndarray, start: float, end: float) -> float:
    a, b = round(start * SR), round(end * SR)
    r_duck = float(np.sqrt(np.mean(ducked[a:b] ** 2)))
    r_dry = float(np.sqrt(np.mean(dry[a:b] ** 2)))
    return 20.0 * math.log10(max(r_duck, 1e-15) / max(r_dry, 1e-15))


def best_lag(ducked: np.ndarray, dry: np.ndarray) -> tuple[int, float]:
    """Find integer sample lag minimizing MSE on fully settled tail region."""
    a, b = round(5.0 * SR), round(5.2 * SR)
    target = dry[a:b, 0]
    best = (0, float("inf"))
    for lag in range(-512, 513):
        left, right = a + lag, b + lag
        if left < 0 or right > len(ducked):
            continue
        mse = float(np.mean((ducked[left:right, 0] - target) ** 2))
        if mse < best[1]:
            best = (lag, mse)
    return best


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    args = parser.parse_args()
    root = Path(args.run_dir).resolve()
    if root.exists():
        raise SystemExit(f"refusing to overwrite existing run dir: {root}")
    root.mkdir(parents=True)
    log: list[dict] = []

    music = root / "music.wav"
    dialogue = root / "dialogue.wav"
    silent = root / "silent-original.wav"
    make_wav(music, "music", log, root)
    make_wav(dialogue, "dialogue", log, root)
    make_wav(silent, "silence", log, root)

    ducked_path = root / "ducked-with-dialogue.wav"
    silent_ducked_path = root / "ducked-with-silent-original.wav"
    run_duck(music, dialogue, ducked_path, log, root)
    run_duck(music, silent, silent_ducked_path, log, root)

    dry = decode_f32(music, log, root)
    ducked = decode_f32(ducked_path, log, root)
    silent_ducked = decode_f32(silent_ducked_path, log, root)

    windows = {
        "initial_silence_0.05_0.40": (0.05, 0.40),
        "dialogue_1_0.80_1.40": (0.80, 1.40),
        "release_1.60_1.80": (1.60, 1.80),
        "release_2.00_2.20": (2.00, 2.20),
        "gap_settled_2.40_2.90": (2.40, 2.90),
        "dialogue_2_3.30_3.90": (3.30, 3.90),
        "tail_settled_5.00_5.90": (5.00, 5.90),
    }
    gains = {name: gain_db(ducked, dry, start, end) for name, (start, end) in windows.items()}
    silent_gains = {name: gain_db(silent_ducked, dry, start, end)
                    for name, (start, end) in windows.items()}
    tail_mse = float(np.mean((ducked[round(5.0 * SR):round(5.9 * SR)]
                              - dry[round(5.0 * SR):round(5.9 * SR)]) ** 2))
    lag, lag_mse = best_lag(ducked, dry)
    silent_tail_max = float(np.max(np.abs(
        silent_ducked[round(5.0 * SR):round(5.9 * SR)]
        - dry[round(5.0 * SR):round(5.9 * SR)]
    )))
    checks = {
        "decoded_dry_exact_288000": len(dry) == SAMPLES,
        "decoded_ducked_exact_288000": len(ducked) == SAMPLES,
        "decoded_silent_original_exact_288000": len(silent_ducked) == SAMPLES,
        "dialogue1_attenuated_ge_6db": gains["dialogue_1_0.80_1.40"] <= -6.0,
        "dialogue2_attenuated_ge_6db": gains["dialogue_2_3.30_3.90"] <= -6.0,
        "amount_cap_not_exceeded": min(gains["dialogue_1_0.80_1.40"],
                                       gains["dialogue_2_3.30_3.90"]) >= -(AMOUNT_DB + 0.6),
        "gap_settled_within_0.05db": abs(gains["gap_settled_2.40_2.90"]) <= 0.05,
        "initial_silence_no_duck_within_0.05db": abs(gains["initial_silence_0.05_0.40"]) <= 0.05,
        "tail_settled_no_duck_within_0.05db": abs(gains["tail_settled_5.00_5.90"]) <= 0.05,
        "tail_settled_exact_mse_le_1e-12": tail_mse <= 1e-12,
        "pure_silent_original_no_duck_all_windows": all(abs(v) <= 0.05 for v in silent_gains.values()),
        "pure_silent_original_tail_exact_1e-6": silent_tail_max <= 1e-6,
        "lag_zero_within_-60db_mse": lag == 0 and lag_mse <= 1e-12,
    }
    result = {
        "probe": "r031-ducking-ffmpeg-v1",
        "script_sha256": sha256(Path(__file__)),
        "ffmpeg_version": subprocess.check_output(["ffmpeg", "-version"], text=True).splitlines()[0],
        "parameters": {
            "sample_rate": SR, "channels": 2, "seconds": SECONDS, "expected_samples": SAMPLES,
            "threshold_db": THRESHOLD_DB, "ratio": RATIO, "attack_ms": ATTACK_MS,
            "release_ms": RELEASE_MS, "amount_db": AMOUNT_DB,
            "mix_formula_value": 1.0 - 10.0 ** (-AMOUNT_DB / 20.0),
            "fixed": {"makeup": 1, "knee": 1, "link": "maximum", "detection": "rms", "level_sc": 1},
        },
        "window_gains_db_with_dialogue": gains,
        "window_gains_db_with_pure_silent_original": silent_gains,
        "tail_mse_with_dialogue": tail_mse,
        "best_lag_samples_and_mse": {"lag": lag, "mse": lag_mse},
        "pure_silent_original_tail_max_abs_diff": silent_tail_max,
        "checks": checks,
        "passed": all(checks.values()),
        "media": [{"name": p.name, "bytes": p.stat().st_size, "sha256": sha256(p)}
                  for p in sorted(root.iterdir()) if p.suffix in {".wav", ".mp4"}],
        "commands": log,
    }
    (root / "results.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({k: result[k] for k in (
        "probe", "parameters", "window_gains_db_with_dialogue",
        "window_gains_db_with_pure_silent_original", "best_lag_samples_and_mse",
        "pure_silent_original_tail_max_abs_diff", "checks", "passed", "media")},
        indent=2, ensure_ascii=False, allow_nan=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
