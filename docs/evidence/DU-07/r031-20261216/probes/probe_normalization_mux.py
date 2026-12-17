"""R031 D1 minimal integration probe: audited DSP normalize_audio + AAC copy mux.

Read-only import of the already-reviewed server.audio_dsp module. No production
file is modified; all media/workdirs stay in gitignored runtime/.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import struct
import subprocess
from pathlib import Path

import numpy as np

from server.audio_dsp import NormalizationConfig, normalize_audio, resolve_audio_pair

SR = 48_000


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1_048_576), b""):
            h.update(chunk)
    return h.hexdigest()


def run(argv: list[str], log: list[dict], cwd: Path, timeout: int = 180) -> subprocess.CompletedProcess:
    proc = subprocess.run(argv, cwd=cwd, capture_output=True, timeout=timeout)
    log.append({"argv": argv, "cwd": str(cwd), "returncode": proc.returncode,
                "stderr_tail": proc.stderr.decode("utf-8", "replace")[-2500:]})
    if proc.returncode != 0:
        raise RuntimeError(f"command failed rc={proc.returncode}: {argv[:5]}\n{proc.stderr.decode('utf-8','replace')[-1500:]}")
    return proc


def write_float_wav(path: Path, left: np.ndarray, right: np.ndarray) -> None:
    stereo = np.stack([left, right], axis=1).astype("<f4")
    data = stereo.tobytes()
    header = (
        b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE"
        + b"fmt " + struct.pack("<IHHIIHH", 16, 3, 2, SR, SR * 2 * 4, 2 * 4, 32)
        + b"data" + struct.pack("<I", len(data))
    )
    path.write_bytes(header + data)


def make_source(path: Path, kind: str, seconds: float) -> None:
    n = round(seconds * SR)
    t = np.arange(n, dtype=np.float64) / SR
    if kind == "low_crest_5s":
        left = 0.025 * np.sin(2 * np.pi * 440 * t) + 0.015 * np.sin(2 * np.pi * 1000 * t)
        right = left.copy()
    elif kind == "high_crest_4s":
        burst = ((np.mod(t, 2.0) >= 1.0) & (np.mod(t, 2.0) < 1.002)).astype(np.float64)
        left = 0.005 * np.sin(2 * np.pi * 440 * t) + 0.8 * np.sin(2 * np.pi * 11000 * t) * burst
        right = left.copy()
    elif kind == "high_crest_20s":
        burst = ((np.mod(t, 2.0) >= 1.0) & (np.mod(t, 2.0) < 1.002)).astype(np.float64)
        left = 0.005 * np.sin(2 * np.pi * 440 * t) + 0.8 * np.sin(2 * np.pi * 11000 * t) * burst
        right = left.copy()
    else:
        raise ValueError(kind)
    write_float_wav(path, left, right)


def decode_f32(path: Path) -> np.ndarray:
    proc = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-vn",
         "-ac", "2", "-ar", str(SR), "-f", "f32le", "pipe:1"],
        capture_output=True, timeout=180,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"decode failed {path}: {proc.stderr.decode('utf-8','replace')[-1000:]}")
    return np.frombuffer(proc.stdout, dtype="<f4").reshape(-1, 2).astype(np.float64)


def probe(path: Path) -> dict:
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format",
         "-of", "json", str(path)],
        capture_output=True, timeout=120, check=True,
    )
    return json.loads(proc.stdout)


def packets(path: Path) -> list[dict]:
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_packets",
         "-show_entries", "packet=pts,dts,duration,size:packet_side_data=skip_samples,discard_padding",
         "-of", "json", str(path)],
        capture_output=True, timeout=120, check=True,
    )
    return json.loads(proc.stdout)["packets"]


def loudnorm(path: Path) -> dict:
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-v", "info", "-i", str(path), "-vn",
         "-sn", "-dn", "-af", "loudnorm=I=-16.0:TP=-1.5:LRA=11.0:print_format=json",
         "-f", "null", "-"],
        capture_output=True, timeout=180,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"loudnorm failed {path}")
    text = proc.stderr.decode("utf-8", "replace")
    matches = re.findall(r"\{\s*\"input_i\".*?\}", text, flags=re.S)
    if not matches:
        raise RuntimeError("loudnorm JSON not found")
    return json.loads(matches[-1])


def audit_copy(source_m4a: Path, final_mp4: Path, expected_samples: int,
               clip_log: list[dict], root: Path) -> dict:
    base = root / f"base-{expected_samples}.mov"
    seconds = expected_samples / SR
    run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
         "-f", "lavfi", "-i", f"color=c=red:s=1280x720:r=30:d={seconds}",
         "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-bf", "0",
         "-pix_fmt", "yuv420p", "-video_track_timescale", "30000", str(base)], clip_log, root)
    run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
         "-i", str(base), "-i", str(source_m4a), "-map", "0:v:0", "-map", "1:a:0",
         "-c:v", "copy", "-c:a", "copy", "-movflags", "+faststart",
         "-video_track_timescale", "30000", "-t", f"{seconds:.6f}", str(final_mp4)], clip_log, root)
    pcm_m4a = decode_f32(source_m4a)
    pcm_mp4 = decode_f32(final_mp4)
    meta_m4a = probe(source_m4a)
    meta_mp4 = probe(final_mp4)
    a_m4a = next(s for s in meta_m4a["streams"] if s["codec_type"] == "audio")
    a_mp4 = next(s for s in meta_mp4["streams"] if s["codec_type"] == "audio")
    v_mp4 = next(s for s in meta_mp4["streams"] if s["codec_type"] == "video")
    pk_m4a = packets(source_m4a)
    pk_mp4 = packets(final_mp4)
    pts_mp4 = [int(p["pts"]) for p in pk_mp4]
    gaps = [(i, pts_mp4[i - 1], pts_mp4[i], pts_mp4[i] - pts_mp4[i - 1])
            for i in range(1, len(pts_mp4)) if pts_mp4[i] - pts_mp4[i - 1] != 1024]
    data_packets = math.ceil(expected_samples / 1024)
    expected_discard = data_packets * 1024 - expected_samples
    last_side = (pk_mp4[-1].get("side_data_list") or [{}])[0]
    first_side = (pk_mp4[0].get("side_data_list") or [{}])[0]
    ln_m4a = loudnorm(source_m4a)
    ln_mp4 = loudnorm(final_mp4)
    pcm_m4a_hash = sha_bytes(pcm_m4a.astype("<f4").tobytes())
    pcm_mp4_hash = sha_bytes(pcm_mp4.astype("<f4").tobytes())
    checks = {
        "m4a_decoded_exact_samples": len(pcm_m4a) == expected_samples,
        "mp4_decoded_exact_samples": len(pcm_mp4) == expected_samples,
        "mp4_audio_codec_aac_48k_stereo": (
            a_mp4.get("codec_name") == "aac" and int(a_mp4.get("sample_rate", 0)) == SR
            and int(a_mp4.get("channels", 0)) == 2),
        "mp4_video_h264_yuv420p_1280x720_30fps": (
            v_mp4.get("codec_name") == "h264" and v_mp4.get("pix_fmt") == "yuv420p"
            and int(v_mp4.get("width", 0)) == 1280 and int(v_mp4.get("height", 0)) == 720
            and v_mp4.get("r_frame_rate") == "30/1"
            and int(v_mp4.get("nb_read_frames", 0)) == round(seconds * 30)),
        "decoded_pcm_bit_exact_m4a_vs_mp4": pcm_m4a_hash == pcm_mp4_hash,
        "mp4_packet_count_ceilN_1024_plus_priming": len(pk_mp4) == data_packets + 1,
        "mp4_first_pts_minus1024": pts_mp4 and pts_mp4[0] == -1024,
        "mp4_data_pts_step_1024_contiguous": not gaps,
        "mp4_all_durations_1024": all(int(p.get("duration", 0)) == 1024 for p in pk_mp4),
        "mp4_first_skip_samples_1024": int(first_side.get("skip_samples", 0)) == 1024,
        "mp4_last_discard_padding_exact": int(last_side.get("discard_padding", 0)) == expected_discard,
        "mp4_audio_duration_ts_exact": int(a_mp4.get("duration_ts", -1)) == expected_samples,
        "mp4_initial_padding_1024": int(a_mp4.get("initial_padding", -1)) == 1024,
        "loudness_m4a_vs_mp4_eq_within_0.01lu": abs(float(ln_m4a["input_i"]) - float(ln_mp4["input_i"])) <= 0.01,
        "true_peak_m4a_vs_mp4_eq_within_0.01db": abs(float(ln_m4a["input_tp"]) - float(ln_mp4["input_tp"])) <= 0.01,
    }
    return {
        "source_m4a": {"bytes": source_m4a.stat().st_size, "sha256": sha_file(source_m4a),
                       "audio": {k: a_m4a.get(k) for k in ("codec_name", "sample_rate", "channels", "initial_padding", "duration_ts", "nb_read_frames")},
                       "packet_count": len(pk_m4a), "first_pts": int(pk_m4a[0]["pts"]) if pk_m4a else None,
                       "first_side": (pk_m4a[0].get("side_data_list") or [{}])[0],
                       "last_side": (pk_m4a[-1].get("side_data_list") or [{}])[0],
                       "decoded_samples": len(pcm_m4a), "decoded_pcm_sha256": pcm_m4a_hash,
                       "loudnorm": ln_m4a},
        "final_mp4": {"bytes": final_mp4.stat().st_size, "sha256": sha_file(final_mp4),
                      "audio": {k: a_mp4.get(k) for k in ("codec_name", "sample_rate", "channels", "initial_padding", "duration_ts", "nb_read_frames")},
                      "video": {k: v_mp4.get(k) for k in ("codec_name", "pix_fmt", "width", "height", "r_frame_rate", "nb_read_frames")},
                      "packet_count": len(pk_mp4), "first_pts": pts_mp4[0] if pts_mp4 else None,
                      "last_pts": pts_mp4[-1] if pts_mp4 else None, "pts_gaps": gaps,
                      "first_side": first_side, "last_side": last_side,
                      "expected_discard_padding": expected_discard,
                      "decoded_samples": len(pcm_mp4), "decoded_pcm_sha256": pcm_mp4_hash,
                      "decoded_max_abs_diff_vs_m4a": float(np.max(np.abs(pcm_m4a - pcm_mp4))) if len(pcm_m4a) == len(pcm_mp4) else None,
                      "loudnorm": ln_mp4},
        "checks": checks,
        "passed": all(checks.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    args = parser.parse_args()
    root = Path(args.run_dir).resolve()
    if root.exists():
        raise SystemExit(f"refusing to overwrite existing run dir: {root}")
    root.mkdir(parents=True)
    log: list[dict] = []
    results: dict[str, dict] = {}

    # A. low-crest 5 s: allow_dynamic=False -> linear target_met, copy AAC.
    src_a = root / "low-crest-5s.wav"
    make_source(src_a, "low_crest_5s", 5.0)
    wd_a = root / "work-a-linear"
    wd_a.mkdir()
    res_a = normalize_audio(
        src_a, wd_a, NormalizationConfig(mode="normalize", allow_dynamic=False),
        expected_samples=240_000, timeout_s=180, quota_bytes=512 * 1024**2,
    )
    pair_a = resolve_audio_pair(res_a.pair_manifest, workdir=wd_a, timeout_s=30) if res_a.pair_manifest else None
    copy_a = audit_copy(pair_a[1], root / "final-linear.mp4", 240_000, log, root) if pair_a else None
    results["linear_copy_5s"] = {
        "config": res_a.config, "status": res_a.status, "mode": res_a.mode,
        "target_met": res_a.target_met, "failure_reason": res_a.failure_reason,
        "outputs_published": res_a.outputs_published, "attempts_used": res_a.attempts_used,
        "input_samples": res_a.input_samples, "output_pcm_samples": res_a.output_pcm_samples,
        "output_aac_decoded_samples": res_a.output_aac_decoded_samples,
        "output_pcm_sha256": res_a.output_pcm_sha256,
        "output_aac_sha256": res_a.output_aac_sha256,
        "pair_manifest_sha256": sha_file(res_a.pair_manifest) if res_a.pair_manifest else None,
        "pair_manifest_keys": sorted(json.loads(res_a.pair_manifest.read_text(encoding="utf-8")).keys()) if res_a.pair_manifest else None,
        "final_output": res_a.final_output,
        "dynamic_processing": res_a.dynamic_processing,
        "copy_audit": copy_a,
    }

    # B. high-crest 4 s: allow_dynamic=False -> authorization_required, no outputs.
    src_b = root / "high-crest-4s.wav"
    make_source(src_b, "high_crest_4s", 4.0)
    wd_b = root / "work-b-dynamic-denied"
    wd_b.mkdir()
    res_b = normalize_audio(
        src_b, wd_b, NormalizationConfig(mode="normalize", allow_dynamic=False),
        expected_samples=192_000, timeout_s=120, quota_bytes=256 * 1024**2,
    )
    results["dynamic_denied_4s"] = {
        "config": res_b.config, "status": res_b.status, "mode": res_b.mode,
        "target_met": res_b.target_met, "failure_reason": res_b.failure_reason,
        "outputs_published": res_b.outputs_published, "attempts_used": res_b.attempts_used,
        "input_samples": res_b.input_samples, "output_pcm_samples": res_b.output_pcm_samples,
        "pcm_output_is_none": res_b.pcm_output is None, "aac_output_is_none": res_b.aac_output is None,
        "pair_manifest_is_none": res_b.pair_manifest is None,
        "mode_selection": res_b.mode_selection,
        "dynamic_processing": res_b.dynamic_processing,
        "workdir_entries_after": sorted(str(p.relative_to(wd_b)) for p in wd_b.rglob("*")),
        "checks": {
            "status_authorization_required": res_b.status == "authorization_required",
            "failure_reason_dynamic_processing_not_authorized": res_b.failure_reason == "dynamic_processing_not_authorized",
            "target_not_met": res_b.target_met is False,
            "no_outputs_published": res_b.outputs_published is False and res_b.pcm_output is None and res_b.aac_output is None and res_b.pair_manifest is None,
            "no_output_files_in_workdir": not any(wd_b.iterdir()),
            "no_attempts": res_b.attempts_used == 0,
        },
    }
    results["dynamic_denied_4s"]["passed"] = all(results["dynamic_denied_4s"]["checks"].values())

    # C. high-crest 20 s (N02 formula): allow_dynamic=True -> target_met dynamic, exact AAC copy.
    src_c = root / "high-crest-20s.wav"
    make_source(src_c, "high_crest_20s", 20.0)
    wd_c = root / "work-c-dynamic-authorized"
    wd_c.mkdir()
    res_c = normalize_audio(
        src_c, wd_c, NormalizationConfig(mode="normalize", allow_dynamic=True),
        expected_samples=960_000, timeout_s=240, quota_bytes=1024 * 1024**2,
    )
    pair_c = resolve_audio_pair(res_c.pair_manifest, workdir=wd_c, timeout_s=30) if res_c.pair_manifest else None
    copy_c = audit_copy(pair_c[1], root / "final-dynamic.mp4", 960_000, log, root) if pair_c else None
    results["dynamic_authorized_20s"] = {
        "config": res_c.config, "status": res_c.status, "mode": res_c.mode,
        "target_met": res_c.target_met, "failure_reason": res_c.failure_reason,
        "outputs_published": res_c.outputs_published, "attempts_used": res_c.attempts_used,
        "input_samples": res_c.input_samples, "output_pcm_samples": res_c.output_pcm_samples,
        "output_aac_decoded_samples": res_c.output_aac_decoded_samples,
        "output_pcm_sha256": res_c.output_pcm_sha256,
        "output_aac_sha256": res_c.output_aac_sha256,
        "pair_manifest_keys": sorted(json.loads(res_c.pair_manifest.read_text(encoding="utf-8")).keys()) if res_c.pair_manifest else None,
        "final_output": res_c.final_output,
        "dynamic_processing": res_c.dynamic_processing,
        "copy_audit": copy_c,
    }
    results["dynamic_authorized_20s"]["checks"] = {
        "status_target_met": res_c.status == "target_met" and res_c.target_met is True,
        "mode_bounded_dynamic_crest": res_c.mode == "bounded_dynamic_crest",
        "outputs_published": res_c.outputs_published is True and pair_c is not None,
        "attempts_within_1_to_6": 1 <= res_c.attempts_used <= 6,
        "exact_960000_samples": res_c.output_pcm_samples == 960_000 and res_c.output_aac_decoded_samples == 960_000,
        "copy_passed": bool(copy_c and copy_c["passed"]),
    }
    results["dynamic_authorized_20s"]["passed"] = all(results["dynamic_authorized_20s"]["checks"].values())

    overall = bool(
        results["linear_copy_5s"]["status"] == "target_met"
        and results["linear_copy_5s"]["target_met"] is True
        and results["linear_copy_5s"]["mode"] == "linear_gain"
        and results["linear_copy_5s"]["output_pcm_samples"] == 240_000
        and results["linear_copy_5s"]["output_aac_decoded_samples"] == 240_000
        and copy_a and copy_a["passed"]
        and results["dynamic_denied_4s"]["passed"]
        and results["dynamic_authorized_20s"]["passed"]
    )
    output = {
        "probe": "r031-normalization-aac-copy-v1",
        "script_sha256": sha_file(Path(__file__)),
        "ffmpeg_version": subprocess.check_output(["ffmpeg", "-version"], text=True).splitlines()[0],
        "passed": overall,
        "cases": results,
        "commands": log,
    }
    (root / "results.json").write_text(json.dumps(output, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    summary = {
        "probe": output["probe"], "passed": overall,
        "linear": {k: results["linear_copy_5s"].get(k) for k in (
            "status", "mode", "target_met", "attempts_used", "output_pcm_samples",
            "output_aac_decoded_samples", "output_pcm_sha256", "output_aac_sha256",
            "pair_manifest_keys")},
        "linear_copy_checks": copy_a["checks"] if copy_a else None,
        "linear_m4a_loudnorm": copy_a["source_m4a"]["loudnorm"] if copy_a else None,
        "linear_mp4_loudnorm": copy_a["final_mp4"]["loudnorm"] if copy_a else None,
        "linear_copy_facts": {
            "m4a_packet_count": copy_a["source_m4a"]["packet_count"] if copy_a else None,
            "m4a_first_pts": copy_a["source_m4a"]["first_pts"] if copy_a else None,
            "m4a_decoded_pcm_sha": copy_a["source_m4a"]["decoded_pcm_sha256"] if copy_a else None,
            "mp4_packet_count": copy_a["final_mp4"]["packet_count"] if copy_a else None,
            "mp4_first_pts": copy_a["final_mp4"]["first_pts"] if copy_a else None,
            "mp4_last_pts": copy_a["final_mp4"]["last_pts"] if copy_a else None,
            "mp4_first_side": copy_a["final_mp4"]["first_side"] if copy_a else None,
            "mp4_last_side": copy_a["final_mp4"]["last_side"] if copy_a else None,
            "mp4_decoded_pcm_sha": copy_a["final_mp4"]["decoded_pcm_sha256"] if copy_a else None,
        } if copy_a else None,
        "dynamic_denied": {k: results["dynamic_denied_4s"].get(k) for k in (
            "status", "mode", "target_met", "failure_reason", "attempts_used",
            "output_published" if False else "outputs_published", "pcm_output_is_none",
            "aac_output_is_none", "pair_manifest_is_none", "workdir_entries_after", "checks", "passed")},
        "dynamic_authorized": {k: results["dynamic_authorized_20s"].get(k) for k in (
            "status", "mode", "target_met", "attempts_used", "output_pcm_samples",
            "output_aac_decoded_samples", "output_aac_sha256", "checks", "passed")},
        "dynamic_authorized_copy_checks": copy_c["checks"] if copy_c else None,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False, allow_nan=False))
    return 0 if overall else 1


if __name__ == "__main__":
    raise SystemExit(main())
