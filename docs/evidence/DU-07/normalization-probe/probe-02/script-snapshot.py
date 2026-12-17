"""Standalone bounded-normalization FFmpeg/DSP probe (stdlib only; no product imports/network).

Pre-registered in measurement-plan.md next to this script. Refuses to overwrite run ids.
Media lives in runtime/du07-normalization-probe/<run-id>/; raw evidence lives here/<run-id>/.
"""
from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
EVIDENCE = Path(__file__).resolve().parent
SR = 48_000

TARGET_I = -16.0
TARGET_TP = -1.5
PCM_I_TOL = 0.3
PCM_TP_MAX = -1.4          # predecessor V12: target TP -1.5 + 0.1 dB
AAC_I_TOL = 0.5
AAC_TP_MAX = -1.0
MAX_ATTEMPTS = 6
GAIN_MIN_DB = -24.0
GAIN_MAX_DB = 36.0
STEP_MIN_DB = -12.0
STEP_MAX_DB = 18.0
LIMITER_ATTACK_MS = 1.0    # pre-registered range [0.1, 5.0]
LIMITER_RELEASE_MS = 25.0  # pre-registered range [5, 100]
CEILING_INIT_DB = -2.0
CEILING_MIN_DB = -3.0
CEILING_MAX_DB = -1.5
CEILING_STEP_DB = 0.5


def clamp(value, low, high):
    return max(low, min(high, value))


def db_amp(value):
    return 20.0 * math.log10(value) if value and value > 0 else None


def finite_float(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def dump_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rel_path(path):
    return str(Path(path).resolve().relative_to(ROOT)).replace("\\", "/")


def rms_list(samples):
    return math.sqrt(sum(x * x for x in samples) / len(samples)) if samples else 0.0


def stereo_stats(left, right, start_s=0.0, end_s=None):
    start = max(0, round(start_s * SR))
    end = len(left) if end_s is None else min(len(left), round(end_s * SR))
    if end <= start:
        return {"samples": 0, "rms": 0.0, "peak": 0.0}
    ls = left[start:end]
    rs = right[start:end]
    peak = max(max(map(abs, ls), default=0.0), max(map(abs, rs), default=0.0))
    energy = sum(x * x for x in ls) + sum(x * x for x in rs)
    return {"samples": end - start, "rms": math.sqrt(energy / (2 * len(ls))), "peak": peak}


def stereo_crest_db(left, right):
    stats = stereo_stats(left, right)
    if stats["rms"] <= 0 or stats["peak"] <= 0:
        return None
    return 20.0 * math.log10(stats["peak"] / stats["rms"])


def stereo_min_window_rms(left, right, start_s=0.0, end_s=None,
                          win_s=0.01, hop_s=0.005):
    n = len(left)
    start = max(0, round(start_s * SR))
    end = n if end_s is None else min(n, round(end_s * SR))
    win = round(win_s * SR)
    hop = round(hop_s * SR)
    if end - start < win:
        return None
    prefix = [0.0] * (end - start + 1)
    for i in range(start, end):
        prefix[i - start + 1] = prefix[i - start] + 0.5 * (left[i] * left[i] + right[i] * right[i])
    best = None
    for beginning in range(start, end - win + 1, hop):
        value = (prefix[beginning + win - start] - prefix[beginning - start]) / win
        rms_value = math.sqrt(max(0.0, value))
        if best is None or rms_value < best:
            best = rms_value
    return best


def amplitude(channel, hz, begin_s, end_s):
    start = round(begin_s * SR)
    end = round(end_s * SR)
    chunk = channel[start:end]
    if not chunk:
        return 0.0
    sine = sum(x * math.sin(2 * math.pi * hz * (i + start) / SR) for i, x in enumerate(chunk))
    cosine = sum(x * math.cos(2 * math.pi * hz * (i + start) / SR) for i, x in enumerate(chunk))
    return 2.0 * math.hypot(sine, cosine) / len(chunk)


def max_scaled_difference(out_l, out_r, in_l, in_r, gain_db, start_s=0.0, end_s=None):
    factor = 10.0 ** (gain_db / 20.0)
    n = len(in_l)
    if len(out_l) != n or len(in_r) != n or len(in_l) != len(in_r):
        raise ValueError("length mismatch in scaled-difference check")
    start = max(0, round(start_s * SR))
    end = n if end_s is None else min(n, round(end_s * SR))
    worst = 0.0
    for i in range(start, end):
        worst = max(worst, abs(out_l[i] - in_l[i] * factor),
                    abs(out_r[i] - in_r[i] * factor))
    return worst


def target_checks(pcm_meas, aac_meas=None):
    pcm_i = finite_float(pcm_meas.get("input_i"))
    pcm_tp = finite_float(pcm_meas.get("input_tp"))
    checks = {
        "pcm_i_ok": pcm_i is not None and abs(pcm_i - TARGET_I) <= PCM_I_TOL,
        "pcm_tp_ok": pcm_tp is not None and pcm_tp <= PCM_TP_MAX,
    }
    if aac_meas is not None:
        aac_i = finite_float(aac_meas.get("input_i"))
        aac_tp = finite_float(aac_meas.get("input_tp"))
        checks.update({
            "aac_i_ok": aac_i is not None and abs(aac_i - TARGET_I) <= AAC_I_TOL,
            "aac_tp_ok": aac_tp is not None and aac_tp <= AAC_TP_MAX,
        })
        checks["all_target_checks_ok"] = all(checks[key] for key in
                                             ("pcm_i_ok", "pcm_tp_ok", "aac_i_ok", "aac_tp_ok"))
    return checks


def dynamic_metrics(in_l, in_r, out_l, out_r, gain_db, input_lra_raw, output_lra_raw):
    factor = 10.0 ** (gain_db / 20.0)
    n = len(in_l)
    if len(out_l) != n or len(in_r) != n:
        raise ValueError("length mismatch in dynamic report")
    max_reduction = 0.0
    reduced_samples = 0
    total_samples = 0
    limited_blocks = set()
    for in_ch, out_ch in ((in_l, out_l), (in_r, out_r)):
        for i in range(n):
            ideal = in_ch[i] * factor
            actual = out_ch[i]
            total_samples += 1
            ideal_abs = abs(ideal)
            if ideal_abs <= 1e-9:
                continue
            actual_abs = abs(actual)
            if actual_abs <= 1e-12:
                reduction = 120.0
            else:
                reduction = 20.0 * math.log10(ideal_abs / actual_abs)
            if reduction > 0.05:
                reduced_samples += 1
                limited_blocks.add(i // 480)
                max_reduction = max(max_reduction, min(reduction, 120.0))
    input_stats = stereo_stats(in_l, in_r)
    output_stats = stereo_stats(out_l, out_r)
    return {
        "cumulative_gain_db": round(gain_db, 6),
        "input_sample_crest_db": stereo_crest_db(in_l, in_r),
        "output_sample_crest_db": stereo_crest_db(out_l, out_r),
        "input_rms_dbfs": db_amp(input_stats["rms"]),
        "output_rms_dbfs": db_amp(output_stats["rms"]),
        "input_peak_dbfs": db_amp(input_stats["peak"]),
        "output_peak_dbfs": db_amp(output_stats["peak"]),
        "ideal_linear_peak_dbfs": db_amp(input_stats["peak"] * factor),
        "input_lra_raw_lu": input_lra_raw,
        "output_lra_raw_lu": output_lra_raw,
        "max_sample_reduction_db": max_reduction,
        "samples_reduced_gt_0_05db": reduced_samples,
        "sample_fraction_reduced_gt_0_05db": reduced_samples / total_samples if total_samples else 0.0,
        "limited_10ms_blocks": len(limited_blocks),
        "total_10ms_blocks_two_channels": 2 * ((n + 479) // 480),
    }


class Probe:
    def __init__(self, run_id):
        self.media = ROOT / "runtime" / "du07-normalization-probe" / run_id
        self.out = EVIDENCE / run_id
        if self.media.exists() or self.out.exists():
            raise SystemExit("Use a new --run-id: refusing to overwrite previous evidence/media")
        self.media.mkdir(parents=True)
        self.out.mkdir(parents=True)
        (self.out / "script-snapshot.py").write_bytes(Path(__file__).read_bytes())
        (self.out / "measurement-plan.md").write_bytes((EVIDENCE / "measurement-plan.md").read_bytes())
        for addendum in sorted(EVIDENCE.glob("measurement-plan-addendum*.md")):
            (self.out / addendum.name).write_bytes(addendum.read_bytes())
        self.serial = 0
        self.results = {}
        self.started = time.perf_counter()

    def record(self, name, state):
        self.results[name] = state
        dump_json(self.out / "results.json", self.results)

    def run(self, args, timeout=180, expect_ok=True):
        self.serial += 1
        normalized = [str(x) for x in args]
        command_name = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(normalized[0]).name) or "cmd"
        stem = f"{self.serial:03d}-{command_name}"
        started = datetime.now(timezone.utc).isoformat()
        started_perf = time.perf_counter()
        proc = subprocess.run(normalized, capture_output=True, timeout=timeout, cwd=ROOT)
        elapsed_ms = (time.perf_counter() - started_perf) * 1000.0
        binary_stdout = any(item == "pipe:1" for item in normalized)
        (self.out / f"{stem}.stderr.log").write_bytes(proc.stderr)
        if not binary_stdout:
            (self.out / f"{stem}.stdout.log").write_bytes(proc.stdout)
        with (self.out / "commands.log").open("a", encoding="utf-8") as log:
            log.write(f"{started} elapsed_ms={elapsed_ms:.3f}\n{shlex.join(normalized)}\n"
                      f"exit={proc.returncode} stdout_bytes={len(proc.stdout)} "
                      f"binary_stdout={binary_stdout} stderr={stem}.stderr.log\n\n")
        with (self.out / "commands.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps({
                "argv": normalized, "started_utc": started, "elapsed_ms": round(elapsed_ms, 3),
                "returncode": proc.returncode, "stderr": f"{stem}.stderr.log",
                "stdout_bytes": len(proc.stdout), "binary_stdout": binary_stdout,
            }, ensure_ascii=False) + "\n")
        if expect_ok and proc.returncode != 0:
            raise RuntimeError(f"{stem}: exit {proc.returncode}; see raw stderr log")
        return proc

    def ff(self, *args, **kwargs):
        return self.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", *args], **kwargs)

    def ffprobe_summary(self, path):
        proc = self.run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                         "-of", "json", str(path)])
        data = json.loads(proc.stdout.decode("utf-8"))
        audio = next(stream for stream in data["streams"] if stream.get("codec_type") == "audio")
        fmt = data.get("format", {})
        return {
            "audio": {key: audio.get(key) for key in
                      ("codec_name", "codec_long_name", "sample_fmt", "sample_rate", "channels",
                       "channel_layout", "duration", "bit_rate", "start_time", "nb_frames")
                      if key in audio},
            "format": {key: fmt.get(key) for key in
                       ("format_name", "duration", "size", "bit_rate", "nb_streams")
                       if key in fmt},
        }

    def measure_r128(self, path):
        expression = "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json"
        proc = self.ff("-v", "info", "-i", path, "-af", expression, "-f", "null", "-")
        text = proc.stderr.decode("utf-8", "replace")
        blocks = re.findall(r'\{\s*"input_i".*?\}', text, re.S)
        if not blocks:
            raise RuntimeError("loudnorm did not emit measurement JSON")
        return json.loads(blocks[-1])

    def decode_stereo(self, path):
        proc = self.ff("-v", "error", "-i", path, "-map", "0:a:0",
                       "-af", "pan=stereo|c0=c0|c1=c1", "-ar", str(SR),
                       "-c:a", "pcm_f32le", "-f", "f32le", "pipe:1")
        data = array.array("f")
        data.frombytes(proc.stdout)
        if sys.byteorder != "little":
            data.byteswap()
        if len(data) % 2:
            raise RuntimeError(f"odd interleaved sample count in {path}")
        return data[0::2], data[1::2]

    def canonicalize(self, input_path, name):
        canonical = self.media / f"{name}-canonical.wav"
        self.ff("-v", "error", "-i", input_path, "-map", "0:a:0",
                "-af", "pan=stereo|c0=c0|c1=c1,aresample=48000",
                "-ar", str(SR), "-ac", "2", "-c:a", "pcm_f32le", canonical)
        return canonical

    def encode_aac(self, pcm_path, aac_path):
        self.ff("-v", "error", "-i", pcm_path, "-vn", "-c:a", "aac",
                "-b:a", "192k", "-ar", str(SR), "-ac", "2", aac_path)
        return aac_path

    def full_decode(self, path):
        self.ff("-v", "error", "-xerror", "-i", path, "-f", "null", "-")
        return True

    def make_aevalsrc(self, name, left_expr, right_expr, rate, duration):
        path = self.media / f"{name}.wav"
        spec = f"aevalsrc='{left_expr}|{right_expr}':s={rate}:d={duration}:c=stereo"
        self.ff("-v", "error", "-f", "lavfi", "-i", spec, "-c:a", "pcm_f32le", path)
        return path

    def make_silence(self, name, duration):
        path = self.media / f"{name}.wav"
        self.ff("-v", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                "-t", str(duration), "-c:a", "pcm_f32le", path)
        return path

    def case(self, name, callback):
        state = {"status": "running"}
        self.record(name, state)
        try:
            callback(name, state)
        except Exception as exc:
            state["status"] = "failed"
            state["error"] = f"{type(exc).__name__}: {exc}"
            self.record(name, state)
        else:
            if state.get("status") == "running":
                state["status"] = "passed_native_only"
            self.record(name, state)

    def finish(self):
        inventory = []
        for path in sorted(self.media.rglob("*")):
            if path.is_file():
                inventory.append({
                    "path": rel_path(path),
                    "bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                })
        dump_json(self.out / "media-manifest.json", inventory)
        failed = [name for name, result in self.results.items() if result.get("status") == "failed"]
        summary = {
            "evidence": rel_path(self.out),
            "media": rel_path(self.media),
            "cases": len(self.results),
            "failed": failed,
            "elapsed_s": round(time.perf_counter() - self.started, 3),
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return int(bool(failed))


def expect(condition, message):
    if not condition:
        raise AssertionError(message)


def prepare_input(p, name, input_path, expected_samples, state):
    state["input"] = {
        "path": rel_path(input_path),
        "sha256": sha256_file(input_path),
        "ffprobe": p.ffprobe_summary(input_path),
    }
    p.record(name, state)
    canonical = p.canonicalize(input_path, name)
    state["input"]["canonical_path"] = rel_path(canonical)
    state["input"]["canonical_sha256"] = sha256_file(canonical)
    state["input"]["canonical_ffprobe"] = p.ffprobe_summary(canonical)
    in_l, in_r = p.decode_stereo(canonical)
    state["input"]["canonical_samples"] = len(in_l)
    state["input"]["sample_peak"] = stereo_stats(in_l, in_r)["peak"]
    state["input"]["sample_rms"] = stereo_stats(in_l, in_r)["rms"]
    state["input"]["sample_crest_db"] = stereo_crest_db(in_l, in_r)
    measurement = p.measure_r128(canonical)
    state["input"]["measurement"] = measurement
    p.record(name, state)
    expect(len(in_l) == len(in_r) == expected_samples,
           f"canonical input length {len(in_l)} != {expected_samples}")
    return canonical, in_l, in_r, measurement


def render_attempt(p, name, attempt_no, mode, gain_db, ceiling_db, canonical):
    pcm_path = p.media / f"{name}-attempt{attempt_no:02d}.wav"
    aac_path = p.media / f"{name}-attempt{attempt_no:02d}.m4a"
    factor = 10.0 ** (gain_db / 20.0)
    if mode == "linear_gain":
        filt = f"volume={factor:.12f},pan=stereo|c0=c0|c1=c1"
    else:
        ceiling_lin = 10.0 ** (ceiling_db / 20.0)
        filt = (f"volume={factor:.12f},"
                f"alimiter=limit={ceiling_lin:.12f}:attack={LIMITER_ATTACK_MS}:"
                f"release={LIMITER_RELEASE_MS}:level=0:latency=1,"
                "pan=stereo|c0=c0|c1=c1")
    p.ff("-v", "error", "-i", canonical, "-af", filt, "-ar", str(SR),
         "-ac", "2", "-c:a", "pcm_f32le", pcm_path)
    return pcm_path, aac_path, filt


def normalize_vector(p, name, input_path, expected_samples, state):
    canonical, in_l, in_r, input_meas = prepare_input(p, name, input_path, expected_samples, state)
    input_i = finite_float(input_meas.get("input_i"))
    input_tp = finite_float(input_meas.get("input_tp"))
    input_peak = state["input"]["sample_peak"]
    state["selected_mode"] = None
    state["attempts"] = []
    state["normalization_status"] = "not_started"
    state["target_met"] = False
    state["target"] = {
        "i_lufs": TARGET_I, "pcm_i_tolerance_lu": PCM_I_TOL, "aac_i_tolerance_lu": AAC_I_TOL,
        "target_tp_dbtp": TARGET_TP, "pcm_tp_max_dbtp": PCM_TP_MAX, "aac_tp_max_dbtp": AAC_TP_MAX,
        "max_attempts": MAX_ATTEMPTS, "gain_bounds_db": [GAIN_MIN_DB, GAIN_MAX_DB],
        "per_step_gain_bounds_db": [STEP_MIN_DB, STEP_MAX_DB],
        "limiter_ceiling_initial_dbfs": CEILING_INIT_DB,
        "limiter_ceiling_bounds_dbfs": [CEILING_MIN_DB, CEILING_MAX_DB],
        "limiter_attack_ms": LIMITER_ATTACK_MS, "limiter_release_ms": LIMITER_RELEASE_MS,
        "limiter_level": 0, "limiter_latency_compensation": 1,
    }
    if input_i is None or input_peak <= 1e-8:
        state["selected_mode"] = "bypass_silence_or_below_gate"
        state["mode"] = "bypass_silence_or_below_gate"
        state["normalization_status"] = "silence_or_below_gate"
        state["target_met"] = False
        state["attempts_used"] = 0
        state["bypass_reason"] = "non_finite_input_i_or_peak_at_most_1e-8"
        output_pcm = p.media / f"{name}-output.wav"
        shutil.copyfile(canonical, output_pcm)
        output_aac = p.media / f"{name}-output.m4a"
        p.encode_aac(output_pcm, output_aac)
        state["mode"] = "bypass_silence_or_below_gate"
        state["dynamic_processing"] = {
            "applied": False, "algorithm": "bounded_crest_normalizer_v1",
            "mode": "bypass_silence_or_below_gate",
            "requires_ui_authorization_for_dynamic_processing": False,
            "requires_explicit_master_authorization": False,
            "reason": "silence_or_below_gate; bypass normalization without gain or limiter",
        }
        p.record(name, state)
        artifacts = final_verify(p, name, state, canonical, output_pcm, output_aac,
                                 expected_samples, in_l, in_r)
        return artifacts

    gain_required = TARGET_I - input_i
    predicted_tp = input_tp + gain_required if input_tp is not None else None
    linear_feasible = (
        GAIN_MIN_DB <= gain_required <= GAIN_MAX_DB
        and predicted_tp is not None and predicted_tp <= TARGET_TP
    )
    mode = "linear_gain" if linear_feasible else "bounded_dynamic_crest"
    state["selected_mode"] = mode
    state["mode_selection"] = {
        "gain_required_db": gain_required,
        "predicted_linear_tp_dbtp": predicted_tp,
        "linear_feasible": linear_feasible,
        "rule": "linear iff gain in bounds and predicted input_tp+gain <= target_tp",
    }
    gain_db = None
    ceiling_db = CEILING_INIT_DB if mode == "bounded_dynamic_crest" else None
    final_pcm = None
    final_aac = None
    final_gain_db = None
    final_ceiling_db = None
    success = False
    last_artifacts = None
    state["failure_reason"] = None
    for attempt_no in range(1, MAX_ATTEMPTS + 1):
        if attempt_no == 1:
            if mode == "linear_gain":
                gain_db = clamp(gain_required, GAIN_MIN_DB, GAIN_MAX_DB)
            else:
                step = clamp(TARGET_I - input_i, STEP_MIN_DB, STEP_MAX_DB)
                gain_db = clamp(step, GAIN_MIN_DB, GAIN_MAX_DB)
        pcm_path, aac_path, filt = render_attempt(
            p, name, attempt_no, mode, gain_db, ceiling_db, canonical)
        att_l, att_r = p.decode_stereo(pcm_path)
        pcm_meas = p.measure_r128(pcm_path)
        pcm_checks = target_checks(pcm_meas)
        aac_meas = None
        aac_encoded = False
        if pcm_checks["pcm_i_ok"] and pcm_checks["pcm_tp_ok"]:
            p.encode_aac(pcm_path, aac_path)
            aac_encoded = True
            aac_meas = p.measure_r128(aac_path)
        aac_checks = target_checks(pcm_meas, aac_meas) if aac_encoded else None
        attempt = {
            "attempt": attempt_no,
            "mode": mode,
            "cumulative_gain_db": round(gain_db, 6),
            "gain_factor_linear": 10.0 ** (gain_db / 20.0),
            "ceiling_dbfs": ceiling_db,
            "limiter": ({"attack_ms": LIMITER_ATTACK_MS, "release_ms": LIMITER_RELEASE_MS,
                         "level": 0, "latency": 1, "ceiling_dbfs": ceiling_db,
                         "ceiling_linear": 10.0 ** (ceiling_db / 20.0)}
                        if mode == "bounded_dynamic_crest" else None),
            "filter": filt,
            "pcm_path": rel_path(pcm_path),
            "pcm_sha256": sha256_file(pcm_path),
            "pcm_samples": len(att_l),
            "pcm_measurement": pcm_meas,
            "pcm_checks": pcm_checks,
            "aac_encoded": aac_encoded,
            "aac_path": rel_path(aac_path) if aac_encoded else None,
            "aac_sha256": sha256_file(aac_path) if aac_encoded else None,
            "aac_measurement": aac_meas,
            "aac_checks": aac_checks,
        }
        state["attempts"].append(attempt)
        p.record(name, state)
        expect(len(att_l) == len(att_r) == expected_samples,
               f"attempt {attempt_no} sample count {len(att_l)} != {expected_samples}")
        success = bool(aac_checks and aac_checks.get("all_target_checks_ok"))
        if success:
            final_pcm, final_aac = pcm_path, aac_path
            final_gain_db, final_ceiling_db = gain_db, ceiling_db
            state["final_attempt"] = attempt_no
            break
        if attempt_no == MAX_ATTEMPTS:
            state["failure_reason"] = "max_attempts_exhausted"
            break
        measured_i = finite_float((aac_meas or pcm_meas).get("input_i"))
        if measured_i is None:
            measured_i = finite_float(pcm_meas.get("input_i"))
        error_db = TARGET_I - measured_i if measured_i is not None else 0.0
        correction = clamp(error_db, STEP_MIN_DB, STEP_MAX_DB)
        tp_violation = (not pcm_checks["pcm_tp_ok"]) or (
            aac_encoded and not aac_checks["aac_tp_ok"])
        if tp_violation:
            if mode == "linear_gain":
                mode = "bounded_dynamic_crest"
                ceiling_db = CEILING_INIT_DB
                gain_db = clamp(gain_db + correction, GAIN_MIN_DB, GAIN_MAX_DB)
            else:
                new_ceiling = max(CEILING_MIN_DB, ceiling_db - CEILING_STEP_DB)
                if new_ceiling == ceiling_db:
                    state["failure_reason"] = "limiter_ceiling_floor_reached"
                    break
                ceiling_db = new_ceiling
                gain_db = clamp(gain_db + correction, GAIN_MIN_DB, GAIN_MAX_DB)
        else:
            new_gain = clamp(gain_db + correction, GAIN_MIN_DB, GAIN_MAX_DB)
            if new_gain == gain_db:
                state["failure_reason"] = "gain_bound_reached_or_no_change"
                break
            gain_db = new_gain

    state["attempts_used"] = len(state["attempts"])
    state["mode"] = mode
    if not success:
        state["normalization_status"] = "normalization_target_unmet"
        state["target_met"] = False
        state["dynamic_processing"] = {
            "applied": mode == "bounded_dynamic_crest",
            "algorithm": "bounded_crest_normalizer_v1",
            "mode": mode,
            "requires_ui_authorization_for_dynamic_processing":
                mode == "bounded_dynamic_crest",
            "requires_explicit_master_authorization": True,
            "reason": "normalization_target_unmet; preserve old artifacts and raw measurements",
        }
        p.record(name, state)
        return {"success": False, "state": state, "final_output": None}

    state["normalization_status"] = "target_met"
    state["target_met"] = True
    p.record(name, state)
    artifacts = final_verify(p, name, state, canonical, final_pcm, final_aac,
                             expected_samples, in_l, in_r)
    fo = state["final_output"]
    applied_dynamic = mode == "bounded_dynamic_crest"
    report = {
        "applied": applied_dynamic,
        "algorithm": "bounded_crest_normalizer_v1",
        "mode": mode,
        "requires_ui_authorization_for_dynamic_processing": applied_dynamic,
        "requires_explicit_master_authorization": True,
        "limiter_parameters": ({"ceiling_dbfs": final_ceiling_db,
                                "attack_ms": LIMITER_ATTACK_MS,
                                "release_ms": LIMITER_RELEASE_MS,
                                "level": 0, "latency": 1,
                                "type": "sample_peak_lookahead_limiter_alimiter"}
                               if applied_dynamic else None),
        **dynamic_metrics(in_l, in_r, artifacts["pcm_left"], artifacts["pcm_right"],
                          final_gain_db,
                          state["input"]["measurement"].get("input_lra"),
                          fo["pcm_measurement"].get("input_lra")),
    }
    state["dynamic_processing"] = report
    state["final_output"] = fo
    p.record(name, state)
    return artifacts


def final_verify(p, name, state, canonical, final_pcm, final_aac, expected_samples,
                 in_l=None, in_r=None):
    p.full_decode(final_pcm)
    p.full_decode(final_aac)
    if in_l is None or in_r is None:
        in_l, in_r = p.decode_stereo(canonical)
    pcm_l, pcm_r = p.decode_stereo(final_pcm)
    aac_l, aac_r = p.decode_stereo(final_aac)
    pcm_meas = p.measure_r128(final_pcm)
    aac_meas = p.measure_r128(final_aac)
    checks = target_checks(pcm_meas, aac_meas)
    state["final_output"] = {
        "pcm_path": rel_path(final_pcm),
        "pcm_sha256": sha256_file(final_pcm),
        "aac_path": rel_path(final_aac),
        "aac_sha256": sha256_file(final_aac),
        "pcm_decoded_samples": len(pcm_l),
        "pcm_decoded_right_samples": len(pcm_r),
        "aac_decoded_samples": len(aac_l),
        "aac_decoded_right_samples": len(aac_r),
        "ffprobe_pcm": p.ffprobe_summary(final_pcm),
        "ffprobe_aac": p.ffprobe_summary(final_aac),
        "pcm_measurement": pcm_meas,
        "aac_measurement": aac_meas,
        "checks": checks,
        "full_decode_xerror_ok_for_final_pcm_and_aac": True,
    }
    p.record(name, state)
    return {
        "success": checks.get("all_target_checks_ok", False),
        "input_left": in_l, "input_right": in_r,
        "pcm_left": pcm_l, "pcm_right": pcm_r,
        "aac_left": aac_l, "aac_right": aac_r,
        "final_pcm": final_pcm, "final_aac": final_aac,
        "pcm_measurement": pcm_meas, "aac_measurement": aac_meas,
        "checks": checks, "state": state,
    }


def assert_output_common(state, artifacts, expected_samples, require_target=True):
    fo = state["final_output"]
    expect(len(artifacts["pcm_left"]) == len(artifacts["pcm_right"]) == expected_samples,
           f"final PCM length {len(artifacts['pcm_left'])} != {expected_samples}")
    expect(len(artifacts["aac_left"]) == len(artifacts["aac_right"]) == expected_samples,
           f"final AAC decoded length {len(artifacts['aac_left'])} != {expected_samples}")
    for key, codec in (("ffprobe_pcm", "pcm_f32le"), ("ffprobe_aac", "aac")):
        probe = fo[key]
        audio = probe["audio"]
        expect(audio.get("codec_name") == codec, f"{key} codec {audio.get('codec_name')}")
        expect(audio.get("sample_rate") == "48000", f"{key} sample rate {audio.get('sample_rate')}")
        expect(audio.get("channels") == 2, f"{key} channels {audio.get('channels')}")
        duration = float(probe["format"]["duration"])
        expect(abs(duration - expected_samples / SR) <= 0.002,
               f"{key} duration {duration} != {expected_samples / SR}")
    if require_target:
        expect(state.get("normalization_status") == "target_met" and state.get("target_met") is True,
               f"normalization not met: {state.get('normalization_status')} "
               f"{state.get('failure_reason')}")
        checks = fo["checks"]
        expect(all(checks.get(key) for key in
                   ("pcm_i_ok", "pcm_tp_ok", "aac_i_ok", "aac_tp_ok")),
               f"target checks failed: {checks}")


def case_n01(p, name, state):
    duration = 20
    rate = 48000
    expr = "0.025*sin(2*PI*440*t)+0.015*sin(2*PI*1000*t)"
    input_path = p.make_aevalsrc(name, expr, expr, rate, duration)
    artifacts = normalize_vector(p, name, input_path, duration * SR, state)
    assert_output_common(state, artifacts, duration * SR)
    expect(state["mode"] == "linear_gain", "N01 expected linear_gain mode")
    dp = state["dynamic_processing"]
    expect(dp["applied"] is False, "N01 must not apply dynamic processing")
    expect(dp["sample_fraction_reduced_gt_0_05db"] == 0.0,
           "N01 linear mode has unexpected limiter reduction")
    gain = state["attempts"][-1]["cumulative_gain_db"]
    scaled_error = max_scaled_difference(
        artifacts["pcm_left"], artifacts["pcm_right"],
        artifacts["input_left"], artifacts["input_right"], gain)
    state["vector_checks"] = {
        "mode_linear": True,
        "scaled_sample_max_abs_error": scaled_error,
        "scaled_error_limit": 1e-5,
        "min_10ms_rms": stereo_min_window_rms(artifacts["pcm_left"], artifacts["pcm_right"]),
    }
    p.record(name, state)
    expect(scaled_error <= 1e-5, f"N01 not pure linear scaling: {scaled_error}")
    expect(state["vector_checks"]["min_10ms_rms"] > 1e-4, "N01 new digital silence")
    stereo_per_window = stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 2.0, 2.2)
    lr_diff = max(abs(x - y) for x, y in zip(artifacts["pcm_left"], artifacts["pcm_right"]))
    state["vector_checks"].update({"window_2s_rms": stereo_per_window["rms"],
                                   "lr_max_abs_difference": lr_diff})
    p.record(name, state)
    expect(lr_diff <= 1e-6, "N01 left/right mismatch for identical dual-mono input")


def case_n02(p, name, state):
    duration = 20
    rate = 48000
    expr = ("0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*"
            "gte(mod(t,2),1)*lt(mod(t,2),1.002)")
    input_path = p.make_aevalsrc(name, expr, expr, rate, duration)
    artifacts = normalize_vector(p, name, input_path, duration * SR, state)
    if state.get("normalization_status") != "target_met":
        p.record(name, state)
        expect(False, f"N02 normalization_target_unmet: {state.get('failure_reason')}; "
                      f"attempts={state.get('attempts')}")
    assert_output_common(state, artifacts, duration * SR)
    expect(state["mode"] == "bounded_dynamic_crest", "N02 expected bounded_dynamic_crest")
    expect(state["attempts_used"] <= MAX_ATTEMPTS, "N02 attempts bound")
    dp = state["dynamic_processing"]
    expect(dp["applied"] is True and dp["max_sample_reduction_db"] > 0.5,
           "N02 dynamic processing report missing real limiter reduction")
    gain = state["attempts"][-1]["cumulative_gain_db"]
    aligned_error = max_scaled_difference(
        artifacts["pcm_left"], artifacts["pcm_right"],
        artifacts["input_left"], artifacts["input_right"], gain, 0.1, 0.8)
    min_rms = stereo_min_window_rms(artifacts["pcm_left"], artifacts["pcm_right"])
    state["vector_checks"] = {
        "expected_dynamic_mode": True,
        "pre_first_burst_alignment_max_abs_error": aligned_error,
        "alignment_limit": 1e-4,
        "min_10ms_rms": min_rms,
        "min_10ms_rms_limit": 1e-4,
    }
    p.record(name, state)
    expect(aligned_error <= 1e-4, f"N02 sample alignment/latency drift: {aligned_error}")
    expect(min_rms > 1e-4, f"N02 new digital silence: min {min_rms}")


def case_n03(p, name, state):
    duration = 20
    rate = 48000
    expr = ("0.005*sin(2*PI*330*t)+0.95*sin(2*PI*13000*t)*"
            "gte(t-floor(t),0.5)*lt(t-floor(t),0.5015)")
    input_path = p.make_aevalsrc(name, expr, expr, rate, duration)
    artifacts = normalize_vector(p, name, input_path, duration * SR, state)
    if state.get("normalization_status") != "target_met":
        p.record(name, state)
        expect(False, f"N03 normalization_target_unmet: {state.get('failure_reason')}; "
                      f"attempts={state.get('attempts')}")
    assert_output_common(state, artifacts, duration * SR)
    expect(state["mode"] == "bounded_dynamic_crest", "N03 expected bounded_dynamic_crest")
    expect(state["attempts_used"] <= MAX_ATTEMPTS, "N03 attempts bound")
    expect(state.get("failure_reason") is None, "N03 touched gain/ceiling boundary")
    dp = state["dynamic_processing"]
    expect(dp["applied"] is True and dp["max_sample_reduction_db"] > 0.5,
           "N03 dynamic processing not reported")
    min_rms = stereo_min_window_rms(artifacts["pcm_left"], artifacts["pcm_right"])
    state["vector_checks"] = {"expected_dynamic_mode": True,
                              "min_10ms_rms": min_rms, "min_10ms_rms_limit": 1e-4}
    p.record(name, state)
    expect(min_rms > 1e-4, f"N03 new digital silence: min {min_rms}")


def case_n04(p, name, state, kind):
    duration = 4
    if kind == "silence":
        input_path = p.make_silence(name, duration)
    else:
        level = 10.0 ** (-90.0 / 20.0)
        expr = f"{level:.12f}*sin(2*PI*400*t)"
        input_path = p.make_aevalsrc(name, expr, expr, 48000, duration)
    state["input_kind"] = kind
    artifacts = normalize_vector(p, name, input_path, duration * SR, state)
    assert_output_common(state, artifacts, duration * SR, require_target=False)
    expect(state["normalization_status"] == "silence_or_below_gate",
           f"N04 expected silence_or_below_gate, got {state['normalization_status']}")
    expect(state["mode"] == "bypass_silence_or_below_gate" and state["target_met"] is False,
           "N04 must bypass normalization explicitly")
    expect(state["attempts_used"] == 0, "N04 must not process gain/limiter attempts")
    inp = state["input"]
    fo = state["final_output"]
    expect(fo["pcm_sha256"] == inp["canonical_sha256"],
           "N04 bypassed PCM changed instead of byte-identical passthrough")
    pcm_in_meas = inp["measurement"]
    expect(finite_float(pcm_in_meas.get("input_i")) is None,
           "N04 input was expected to be non-finite/below gate")
    expect(finite_float(fo["pcm_measurement"].get("input_i")) is None,
           "N04 PCM remeasure unexpectedly finite")
    expect(finite_float(fo["aac_measurement"].get("input_i")) is None,
           "N04 AAC remeasure unexpectedly finite")
    pcm_stats = stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"])
    aac_stats = stereo_stats(artifacts["aac_left"], artifacts["aac_right"])
    vector = {
        "bypass_state": state["normalization_status"],
        "pcm_hash_equals_canonical_input": True,
        "pcm_rms": pcm_stats["rms"], "pcm_peak": pcm_stats["peak"],
        "aac_decoded_rms": aac_stats["rms"], "aac_decoded_peak": aac_stats["peak"],
    }
    if kind == "silence":
        expect(pcm_stats["peak"] <= 1e-8 and pcm_stats["rms"] <= 1e-8,
               "N04a PCM silence changed")
        expect(aac_stats["peak"] <= 1e-8 and aac_stats["rms"] <= 1e-8,
               "N04a AAC silence changed")
        vector["limits"] = {"pcm_peak_rms_max": 1e-8, "aac_peak_rms_max": 1e-8}
    else:
        expect(abs(pcm_stats["peak"] - inp["sample_peak"]) <= 1e-9,
               "N04b PCM peak changed")
        expect(pcm_stats["rms"] <= 1e-3 and aac_stats["peak"] <= 1e-3
               and aac_stats["rms"] <= 1e-3, "N04b below-gate output boosted/audible")
        vector["limits"] = {"pcm_unchanged_tolerance": 1e-9,
                            "aac_peak_rms_max": 1e-3}
    state["vector_checks"] = vector
    p.record(name, state)


def case_n05(p, name, state):
    duration = 10
    expr = ("0.8*sin(2*PI*400*t)*if(lt(t,0.5),t/0.5,if(lt(t,4),1,"
            "if(lt(t,4.5),(4.5-t)/0.5,if(lt(t,5.5),0,if(lt(t,6),(t-5.5)/0.5,"
            "if(lt(t,9.5),1,(10-t)/0.5))))))")
    input_path = p.make_aevalsrc(name, expr, expr, 48000, duration)
    artifacts = normalize_vector(p, name, input_path, duration * SR, state)
    if state.get("normalization_status") != "target_met":
        p.record(name, state)
        expect(False, f"N05 normalization_target_unmet: {state.get('failure_reason')}")
    assert_output_common(state, artifacts, duration * SR)
    expect(state["mode"] == "linear_gain", "N05 expected linear_gain")
    dp = state["dynamic_processing"]
    expect(dp["applied"] is False and dp["sample_fraction_reduced_gt_0_05db"] == 0.0,
           "N05 unexpected dynamic processing")
    gain = state["attempts"][-1]["cumulative_gain_db"]
    scaled_error = max_scaled_difference(
        artifacts["pcm_left"], artifacts["pcm_right"],
        artifacts["input_left"], artifacts["input_right"], gain)
    pcm_gap = stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 4.6, 5.4)
    aac_gap = stereo_stats(artifacts["aac_left"], artifacts["aac_right"], 4.75, 5.25)
    active_min_1 = stereo_min_window_rms(artifacts["pcm_left"], artifacts["pcm_right"], 0.6, 4.0)
    active_min_2 = stereo_min_window_rms(artifacts["pcm_left"], artifacts["pcm_right"], 6.0, 9.4)
    windows = {
        "fade_in_1_early": stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 0.05, 0.15)["rms"],
        "fade_in_1_mid": stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 0.2, 0.3)["rms"],
        "fade_in_1_late": stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 0.35, 0.45)["rms"],
        "steady_1": stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 1.0, 1.2)["rms"],
        "fade_out_1_early": stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 4.05, 4.15)["rms"],
        "fade_out_1_mid": stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 4.2, 4.3)["rms"],
        "fade_out_1_late": stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 4.35, 4.45)["rms"],
        "fade_in_2_early": stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 5.55, 5.65)["rms"],
        "fade_in_2_mid": stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 5.7, 5.8)["rms"],
        "fade_in_2_late": stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 5.85, 5.95)["rms"],
        "steady_2": stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 7.0, 7.2)["rms"],
        "fade_out_2_early": stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 9.55, 9.65)["rms"],
        "fade_out_2_mid": stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 9.7, 9.8)["rms"],
        "fade_out_2_late": stereo_stats(artifacts["pcm_left"], artifacts["pcm_right"], 9.85, 9.95)["rms"],
    }
    state["vector_checks"] = {
        "scaled_sample_max_abs_error": scaled_error, "scaled_error_limit": 1e-5,
        "pcm_gap_4.6_5.4": pcm_gap, "pcm_gap_peak_rms_limit": 1e-7,
        "aac_gap_4.75_5.25": aac_gap, "aac_gap_peak_rms_limit": 1e-3,
        "active_min_10ms_rms": [active_min_1, active_min_2], "active_min_limit": 1e-3,
        "fade_windows_rms": windows,
    }
    p.record(name, state)
    expect(scaled_error <= 1e-5, f"N05 scale mismatch: {scaled_error}")
    expect(pcm_gap["peak"] <= 1e-7 and pcm_gap["rms"] <= 1e-7, "N05 intentional PCM gap not silent")
    expect(aac_gap["peak"] <= 1e-3 and aac_gap["rms"] <= 1e-3, "N05 intentional AAC gap filled")
    expect(active_min_1 > 1e-3 and active_min_2 > 1e-3, "N05 new silence in active hold")
    expect(windows["fade_in_1_early"] < windows["fade_in_1_mid"] < windows["fade_in_1_late"]
           < windows["steady_1"], "N05 fade-in 1 not monotonic/ramped")
    expect(windows["fade_out_1_early"] > windows["fade_out_1_mid"] > windows["fade_out_1_late"],
           "N05 fade-out 1 not monotonic/ramped")
    expect(windows["fade_in_2_early"] < windows["fade_in_2_mid"] < windows["fade_in_2_late"]
           < windows["steady_2"], "N05 fade-in 2 not monotonic/ramped")
    expect(windows["fade_out_2_early"] > windows["fade_out_2_mid"] > windows["fade_out_2_late"],
           "N05 fade-out 2 not monotonic/ramped")


def case_n06(p, name, state):
    duration = 12
    left = ("0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*"
            "gte(mod(t,2),1)*lt(mod(t,2),1.002)")
    right = "0.003*sin(2*PI*1000*t)"
    input_path = p.make_aevalsrc(name, left, right, 48000, duration)
    artifacts = normalize_vector(p, name, input_path, duration * SR, state)
    if state.get("normalization_status") != "target_met":
        p.record(name, state)
        expect(False, f"N06 normalization_target_unmet: {state.get('failure_reason')}")
    assert_output_common(state, artifacts, duration * SR)
    expect(state["mode"] == "bounded_dynamic_crest", "N06 expected bounded_dynamic_crest")
    dp = state["dynamic_processing"]
    expect(dp["applied"] is True and dp["max_sample_reduction_db"] > 0.5,
           "N06 dynamic report missing reduction")
    gain = state["attempts"][-1]["cumulative_gain_db"]
    out_l, out_r = artifacts["pcm_left"], artifacts["pcm_right"]
    in_l, in_r = artifacts["input_left"], artifacts["input_right"]
    left_stable_error = max_scaled_difference(out_l, out_r, in_l, in_r, gain, 0.1, 0.8)
    left_tail_error = max_scaled_difference(out_l, out_r, in_l, in_r, gain, 11.1, 11.8)
    right_full_error = max(abs(out_r[i] - in_r[i] * (10.0 ** (gain / 20.0)))
                           for i in range(len(out_r)))
    lr_diff_rms = math.sqrt(sum((a - b) ** 2 for a, b in zip(out_l, out_r)) / len(out_l))
    rows = {}
    for label, begin, end in (("stable_pre_burst", 0.1, 0.8),
                              ("stable_mid", 1.2, 1.8),
                              ("burst_window", 2.9, 3.1)):
        rows[label] = {
            "left_440": amplitude(out_l, 440, begin, end),
            "left_1000": amplitude(out_l, 1000, begin, end),
            "left_11000": amplitude(out_l, 11000, begin, end),
            "right_440": amplitude(out_r, 440, begin, end),
            "right_1000": amplitude(out_r, 1000, begin, end),
            "right_11000": amplitude(out_r, 11000, begin, end),
        }
    input_rows = {}
    for label, begin, end, chl, chr in (("stable_pre_burst", 0.1, 0.8, in_l, in_r),
                                        ("stable_mid", 1.2, 1.8, in_l, in_r)):
        input_rows[label] = {
            "left_440": amplitude(chl, 440, begin, end),
            "left_1000": amplitude(chl, 1000, begin, end),
            "right_440": amplitude(chr, 440, begin, end),
            "right_1000": amplitude(chr, 1000, begin, end),
        }
    min_rms = stereo_min_window_rms(out_l, out_r)
    state["vector_checks"] = {
        "stable_pre_burst_scaled_max_abs_error": left_stable_error,
        "stable_tail_scaled_max_abs_error": left_tail_error,
        "right_channel_full_scaled_max_abs_error": right_full_error,
        "scaled_error_limit": 1e-4,
        "lr_difference_rms": lr_diff_rms,
        "lr_not_mono_required_min": 0.01,
        "frequency_rows": rows,
        "input_frequency_rows": input_rows,
        "leak_limit": 1e-4,
        "min_10ms_rms": min_rms, "min_10ms_rms_limit": 1e-4,
    }
    p.record(name, state)
    expect(left_stable_error <= 1e-4 and left_tail_error <= 1e-4,
           f"N06 stable-window left/right scaling mismatch: {left_stable_error}/{left_tail_error}")
    expect(lr_diff_rms > 0.01, f"N06 stereo channels collapsed: diff RMS {lr_diff_rms}")
    expect(min_rms > 1e-4, f"N06 new digital silence: {min_rms}")
    for label in ("stable_pre_burst", "stable_mid"):
        row = rows[label]
        expect(row["left_440"] > 0.02 and row["right_1000"] > 0.01,
               f"N06 primary tones missing in {label}: {row}")
        expect(row["right_440"] <= 1e-4 and row["right_11000"] <= 1e-4,
               f"N06 left content leaked into right: {label} {row}")
        expect(row["left_1000"] <= 1e-4, f"N06 right content leaked into left: {label} {row}")
    burst_row = rows["burst_window"]
    expect(burst_row["right_11000"] <= 1e-4 and burst_row["right_440"] <= 1e-4,
           f"N06 burst leaked into right channel: {burst_row}")
    for label in ("stable_pre_burst", "stable_mid"):
        row = rows[label]
        for freq_key, out_key, in_l_key in (("left_440", "left_440", "left_440"),
                                            ("right_1000", "right_1000", "right_1000")):
            expected = input_rows[label][in_l_key] * (10.0 ** (gain / 20.0))
            expect(abs(row[out_key] - expected) <= 0.002,
                   f"N06 {label} {freq_key} amplitude changed: {row[out_key]} vs {expected}")


def case_n07_simple(p, name, state, rate):
    duration = 8
    expr = "0.03*sin(2*PI*440*t)+0.02*sin(2*PI*1000*t)"
    input_path = p.make_aevalsrc(name, expr, expr, rate, duration)
    state["intended_input_rate"] = rate
    artifacts = normalize_vector(p, name, input_path, duration * SR, state)
    if state.get("normalization_status") != "target_met":
        p.record(name, state)
        expect(False, f"{name} normalization_target_unmet: {state.get('failure_reason')}")
    assert_output_common(state, artifacts, duration * SR)
    inp = state["input"]
    expect(inp["ffprobe"]["audio"].get("sample_rate") == str(rate),
           f"{name} input rate mismatch: {inp['ffprobe']['audio'].get('sample_rate')}")
    gains = state["attempts"][-1]["cumulative_gain_db"]
    in_l = artifacts["input_left"]
    out_l, out_r = artifacts["pcm_left"], artifacts["pcm_right"]
    factor = 10.0 ** (gains / 20.0)
    amp440 = amplitude(out_l, 440, 2.0, 2.2)
    amp1000 = amplitude(out_l, 1000, 2.0, 2.2)
    amp500 = amplitude(out_l, 500, 2.0, 2.2)
    amp1500 = amplitude(out_l, 1500, 2.0, 2.2)
    scaled_error = max_scaled_difference(out_l, out_r, in_l, artifacts["input_right"], gains)
    min_rms = stereo_min_window_rms(out_l, out_r)
    vector = {
        "input_rate": rate,
        "mode": state["mode"],
        "scaled_sample_max_abs_error": scaled_error,
        "scaled_error_limit": 1e-5,
        "output_amp_440": amp440, "output_amp_1000": amp1000,
        "output_amp_500_unexpected": amp500, "output_amp_1500_unexpected": amp1500,
        "expected_scaled_input_amp_440": amplitude(in_l, 440, 2.0, 2.2) * factor,
        "expected_scaled_input_amp_1000": amplitude(in_l, 1000, 2.0, 2.2) * factor,
        "unexpected_leak_limit": 1e-4,
        "min_10ms_rms": min_rms, "min_10ms_rms_limit": 1e-4,
    }
    state["vector_checks"] = vector
    p.record(name, state)
    if state["mode"] == "linear_gain":
        expect(scaled_error <= 1e-5, f"{name} linear scaling mismatch: {scaled_error}")
        expect(abs(amp440 - vector["expected_scaled_input_amp_440"]) <= 0.002
               and abs(amp1000 - vector["expected_scaled_input_amp_1000"]) <= 0.002,
               f"{name} primary frequency amplitudes changed")
    else:
        expect(amp440 > 0.02 and amp1000 > 0.01, f"{name} primary frequencies missing")
    expect(amp500 <= 1e-4 and amp1500 <= 1e-4, f"{name} unexpected frequency content")
    expect(min_rms > 1e-4, f"{name} new digital silence")


def case_n07_high_crest(p, name, state):
    duration = 12
    rate = 44100
    expr = ("0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*"
            "gte(mod(t,2),1)*lt(mod(t,2),1.002)")
    input_path = p.make_aevalsrc(name, expr, expr, rate, duration)
    state["intended_input_rate"] = rate
    artifacts = normalize_vector(p, name, input_path, duration * SR, state)
    if state.get("normalization_status") != "target_met":
        p.record(name, state)
        expect(False, f"{name} normalization_target_unmet: {state.get('failure_reason')}")
    assert_output_common(state, artifacts, duration * SR)
    inp = state["input"]
    expect(inp["ffprobe"]["audio"].get("sample_rate") == str(rate),
           f"{name} input rate mismatch: {inp['ffprobe']['audio'].get('sample_rate')}")
    expect(state["mode"] == "bounded_dynamic_crest", f"{name} expected dynamic mode")
    expect(state["attempts_used"] <= MAX_ATTEMPTS, f"{name} attempt bound")
    dp = state["dynamic_processing"]
    expect(dp["applied"] is True and dp["max_sample_reduction_db"] > 0.5,
           f"{name} dynamic report missing reduction")
    min_rms = stereo_min_window_rms(artifacts["pcm_left"], artifacts["pcm_right"])
    state["vector_checks"] = {"mode_dynamic": True, "min_10ms_rms": min_rms,
                              "min_10ms_rms_limit": 1e-4}
    p.record(name, state)
    expect(min_rms > 1e-4, f"{name} new digital silence")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True)
    options = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", options.run_id):
        raise SystemExit("run-id must be a simple safe identifier")
    p = Probe(options.run_id)
    plan_bytes = (EVIDENCE / "measurement-plan.md").read_bytes()
    script_bytes = Path(__file__).read_bytes()
    dump_json(p.out / "preregistration.json", {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "script_sha256": hashlib.sha256(script_bytes).hexdigest(),
        "plan_sha256": hashlib.sha256(plan_bytes).hexdigest(),
        "addendum_sha256": {
            extra.name: hashlib.sha256(extra.read_bytes()).hexdigest()
            for extra in sorted(EVIDENCE.glob("measurement-plan-addendum*.md"))
        },
        "python_version": sys.version,
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "targets": {
            "i_lufs": TARGET_I, "pcm_i_tolerance_lu": PCM_I_TOL,
            "aac_i_tolerance_lu": AAC_I_TOL, "target_tp_dbtp": TARGET_TP,
            "pcm_tp_max_dbtp": PCM_TP_MAX, "aac_tp_max_dbtp": AAC_TP_MAX,
        },
        "algorithm": "bounded_crest_normalizer_v1",
        "max_attempts": MAX_ATTEMPTS,
        "gain_bounds_db": [GAIN_MIN_DB, GAIN_MAX_DB],
        "per_step_gain_bounds_db": [STEP_MIN_DB, STEP_MAX_DB],
        "limiter": {
            "ceiling_initial_dbfs": CEILING_INIT_DB,
            "ceiling_bounds_dbfs": [CEILING_MIN_DB, CEILING_MAX_DB],
            "ceiling_step_down_db": CEILING_STEP_DB,
            "attack_ms": LIMITER_ATTACK_MS, "release_ms": LIMITER_RELEASE_MS,
            "level": 0, "latency": 1,
        },
        "vectors": ["N01", "N02", "N03", "N04a_silence", "N04b_below_gate", "N05",
                    "N06", "N07_32000", "N07_44100", "N07_48000", "N07_96000",
                    "N07_44100_high_crest"],
        "scope": "native FFmpeg/DSP synthetic feasibility only; no product acceptance, "
                 "no listening evaluation, no independent Reviewer signoff",
    })
    p.run(["git", "rev-parse", "HEAD"])
    p.run(["git", "status", "--short"])
    p.run(["ffmpeg", "-version"])
    p.run(["ffprobe", "-version"])

    p.case("N01", lambda name, state: case_n01(p, name, state))
    p.case("N02", lambda name, state: case_n02(p, name, state))
    p.case("N03", lambda name, state: case_n03(p, name, state))
    p.case("N04a_silence", lambda name, state: case_n04(p, name, state, "silence"))
    p.case("N04b_below_gate", lambda name, state: case_n04(p, name, state, "below_gate"))
    p.case("N05", lambda name, state: case_n05(p, name, state))
    p.case("N06", lambda name, state: case_n06(p, name, state))
    for rate in (32000, 44100, 48000, 96000):
        p.case(f"N07_{rate}", lambda name, state, r=rate: case_n07_simple(p, name, state, r))
    p.case("N07_44100_high_crest", lambda name, state: case_n07_high_crest(p, name, state))
    return p.finish()


if __name__ == "__main__":
    raise SystemExit(main())
