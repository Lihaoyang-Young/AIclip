"""Independent DSP scheme review for DU07 bounded_crest_normalizer_v1.

Not a product implementation and not a DU07 Reviewer sign-off.
Writes only under docs/evidence/DU-07/normalization-review/ and
runtime/du07-normalization-review/. Pre-registered in measurement-plan.md.
"""
from __future__ import annotations

import array
import hashlib
import importlib.util
import inspect
import json
import math
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
EVID = Path(__file__).resolve().parent
PROBE_EVID = ROOT / "docs" / "evidence" / "DU-07" / "normalization-probe"
PROBE_PATH = PROBE_EVID / "normalization_probe.py"
SR = 48_000

TARGET_I = -16.0
PCM_I_TOL = 0.3
AAC_I_TOL = 0.5
TARGET_TP = -1.5
PCM_TP_MAX = -1.4
AAC_TP_MAX = -1.0
MAX_ATTEMPTS = 6
GAIN_MIN_DB = -24.0
GAIN_MAX_DB = 36.0
STEP_MIN_DB = -12.0
STEP_MAX_DB = 18.0
CEILING_INIT_DB = -2.0
CEILING_MIN_DB = -3.0
CEILING_MAX_DB = -1.5
CEILING_STEP_DB = 0.5

EXPECTED_PROBE_SHA = "8660e26caea545e35ded8231169b288f7eb7c7c336e9d756701baf556fe4be7b"
KEY_PROBE_CASES = ["N01", "N02", "N03", "N04a_silence", "N04b_below_gate",
                   "N05", "N06", "N07_44100_high_crest"]


def now_utc():
    return datetime.now(timezone.utc).isoformat()


def strict_json_load(path):
    def reject_constant(token):
        raise ValueError(f"non-standard JSON constant {token!r} in {path}")
    return json.loads(Path(path).read_text(encoding="utf-8"), parse_constant=reject_constant)


def dump_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                          encoding="utf-8")


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def finite_float(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def clamp(value, low, high):
    return max(low, min(high, value))


def rms_list(samples):
    return math.sqrt(sum(x * x for x in samples) / len(samples)) if samples else 0.0


def stats(l, r, start_s=0.0, end_s=None):
    start = max(0, round(start_s * SR))
    end = len(l) if end_s is None else min(len(l), round(end_s * SR))
    if end <= start:
        return {"samples": 0, "rms": 0.0, "peak": 0.0}
    ls, rs = l[start:end], r[start:end]
    peak = max(max(map(abs, ls), default=0.0), max(map(abs, rs), default=0.0))
    energy = sum(x * x for x in ls) + sum(x * x for x in rs)
    return {"samples": end - start, "rms": math.sqrt(energy / (2 * len(ls))), "peak": peak}


def min_window_rms(l, r, start_s=0.0, end_s=None, win_s=0.01, hop_s=0.005):
    n = len(l)
    start = max(0, round(start_s * SR))
    end = n if end_s is None else min(n, round(end_s * SR))
    win = round(win_s * SR)
    hop = round(hop_s * SR)
    if end - start < win:
        return None
    prefix = [0.0] * (end - start + 1)
    for i in range(start, end):
        prefix[i - start + 1] = prefix[i - start] + 0.5 * (l[i] * l[i] + r[i] * r[i])
    best = None
    for b in range(start, end - win + 1, hop):
        v = (prefix[b + win - start] - prefix[b - start]) / win
        rv = math.sqrt(max(0.0, v))
        if best is None or rv < best:
            best = rv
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


def scaled_diff(out_l, out_r, in_l, in_r, gain_db, start_s=0.0, end_s=None):
    factor = 10.0 ** (gain_db / 20.0)
    n = len(in_l)
    if len(out_l) != n or len(out_r) != n or len(in_l) != len(in_r):
        raise ValueError("length mismatch")
    start = max(0, round(start_s * SR))
    end = n if end_s is None else min(n, round(end_s * SR))
    worst = 0.0
    for i in range(start, end):
        worst = max(worst, abs(out_l[i] - in_l[i] * factor),
                    abs(out_r[i] - in_r[i] * factor))
    return worst


def dynamic_recompute(in_l, in_r, out_l, out_r, gain_db):
    factor = 10.0 ** (gain_db / 20.0)
    max_reduction = 0.0
    reduced = 0
    total = 0
    blocks = set()
    for ic, oc in ((in_l, out_l), (in_r, out_r)):
        for i in range(len(ic)):
            ideal = ic[i] * factor
            actual = oc[i]
            total += 1
            ia = abs(ideal)
            if ia <= 1e-9:
                continue
            aa = abs(actual)
            if aa <= 1e-12:
                red = 120.0
            else:
                red = 20.0 * math.log10(ia / aa)
            if red > 0.05:
                reduced += 1
                blocks.add(i // 480)
                max_reduction = max(max_reduction, min(red, 120.0))
    return {
        "max_sample_reduction_db": max_reduction,
        "samples_reduced_gt_0_05db": reduced,
        "sample_fraction_reduced_gt_0_05db": reduced / total if total else 0.0,
        "limited_10ms_blocks": len(blocks),
    }


def strip_ansi(text):
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


class AuditTools:
    """Independent subprocess wrapper with raw command logging inside review dir."""

    def __init__(self, out_dir):
        self.out = Path(out_dir)
        self.logs = self.out / "audit-logs"
        self.logs.mkdir(parents=True, exist_ok=True)
        self.serial = 0
        self.started = time.perf_counter()

    def run(self, args, timeout=240, binary_stdout=False):
        self.serial += 1
        normalized = [str(x) for x in args]
        stem = f"A{self.serial:03d}-{re.sub(r'[^A-Za-z0-9_-]+', '-', Path(normalized[0]).name)}"
        started = now_utc()
        t0 = time.perf_counter()
        proc = subprocess.run(normalized, capture_output=True, timeout=timeout, cwd=ROOT)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        (self.logs / f"{stem}.stderr.log").write_bytes(proc.stderr)
        if not binary_stdout:
            (self.logs / f"{stem}.stdout.log").write_bytes(proc.stdout)
        with (self.out / "audit-commands.log").open("a", encoding="utf-8") as log:
            log.write(f"{started} elapsed_ms={elapsed_ms:.3f}\n{shlex.join(normalized)}\n"
                      f"exit={proc.returncode} stdout_bytes={len(proc.stdout)} "
                      f"binary_stdout={binary_stdout} stderr={stem}.stderr.log\n\n")
        with (self.out / "audit-commands.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps({
                "argv": normalized, "started_utc": started,
                "elapsed_ms": round(elapsed_ms, 3), "returncode": proc.returncode,
                "stdout_bytes": len(proc.stdout), "binary_stdout": binary_stdout,
                "stderr": f"{stem}.stderr.log",
            }, ensure_ascii=False) + "\n")
        return proc

    def loudnorm(self, path):
        expr = "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json"
        proc = self.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "info",
                         "-i", str(path), "-af", expr, "-f", "null", "-"])
        text = proc.stderr.decode("utf-8", "replace")
        blocks = re.findall(r'\{\s*"input_i".*?\}', text, re.S)
        if not blocks:
            raise RuntimeError(f"loudnorm emitted no JSON for {path}")
        return json.loads(blocks[-1])

    def ebur128(self, path):
        proc = self.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "info",
                         "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"])
        text = strip_ansi(proc.stderr.decode("utf-8", "replace"))
        mi = re.search(r"Integrated loudness:\s*\n\s*I:\s+([-+0-9.]+|inf|-inf)\s+LUFS", text)
        mt = re.search(r"True peak:\s*\n\s*Peak:\s+([-+0-9.]+|inf|-inf)\s+dBFS", text)
        ml = re.search(r"Loudness range:\s*\n\s*LRA:\s+([-+0-9.]+|inf|-inf)\s+LU", text)
        return {
            "input_i": mi.group(1) if mi else None,
            "input_tp": mt.group(1) if mt else None,
            "input_lra": ml.group(1) if ml else None,
            "parsed": bool(mi and mt),
        }

    def ffprobe(self, path):
        proc = self.run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                         "-of", "json", str(path)])
        data = json.loads(proc.stdout.decode("utf-8"))
        audio = next(s for s in data["streams"] if s.get("codec_type") == "audio")
        fmt = data.get("format", {})
        return {
            "audio": {k: audio.get(k) for k in
                      ("codec_name", "sample_fmt", "sample_rate", "channels",
                       "channel_layout", "duration", "bit_rate", "start_time", "nb_frames")
                      if k in audio},
            "format": {k: fmt.get(k) for k in
                       ("format_name", "duration", "size", "bit_rate") if k in fmt},
        }

    def decode(self, path):
        proc = self.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
                         "-i", str(path), "-map", "0:a:0",
                         "-af", "pan=stereo|c0=c0|c1=c1", "-ar", str(SR),
                         "-c:a", "pcm_f32le", "-f", "f32le", "pipe:1"],
                        binary_stdout=True)
        data = array.array("f")
        data.frombytes(proc.stdout)
        if sys.byteorder != "little":
            data.byteswap()
        if len(data) % 2:
            raise RuntimeError(f"odd interleaved samples in {path}: {len(data)}")
        return data[0::2], data[1::2]


def threshold_checks_from_measurements(pcm_meas, aac_meas):
    pcm_i = finite_float(pcm_meas.get("input_i"))
    pcm_tp = finite_float(pcm_meas.get("input_tp"))
    aac_i = finite_float(aac_meas.get("input_i"))
    aac_tp = finite_float(aac_meas.get("input_tp"))
    checks = {
        "pcm_i_ok": pcm_i is not None and abs(pcm_i - TARGET_I) <= PCM_I_TOL,
        "pcm_tp_ok": pcm_tp is not None and pcm_tp <= PCM_TP_MAX,
        "aac_i_ok": aac_i is not None and abs(aac_i - TARGET_I) <= AAC_I_TOL,
        "aac_tp_ok": aac_tp is not None and aac_tp <= AAC_TP_MAX,
    }
    checks["all_target_checks_ok"] = all(checks[k] for k in
                                         ("pcm_i_ok", "pcm_tp_ok", "aac_i_ok", "aac_tp_ok"))
    return checks


def independent_eval(tools, pcm_path, aac_path, expected_samples):
    pcm_l, pcm_r = tools.decode(pcm_path)
    aac_l, aac_r = tools.decode(aac_path)
    pcm_meas = tools.loudnorm(pcm_path)
    aac_meas = tools.loudnorm(aac_path)
    pcm_probe = tools.ffprobe(pcm_path)
    aac_probe = tools.ffprobe(aac_path)
    checks = threshold_checks_from_measurements(pcm_meas, aac_meas)
    if expected_samples is not None:
        checks["pcm_samples_exact"] = len(pcm_l) == len(pcm_r) == expected_samples
        checks["aac_decoded_samples_exact"] = len(aac_l) == len(aac_r) == expected_samples
        for label, probe, codec in (("pcm", pcm_probe, "pcm_f32le"), ("aac", aac_probe, "aac")):
            audio = probe["audio"]
            checks[f"{label}_codec_ok"] = audio.get("codec_name") == codec
            checks[f"{label}_rate_48k_ok"] = audio.get("sample_rate") == "48000"
            checks[f"{label}_channels_2_ok"] = audio.get("channels") == 2
            dur = finite_float(probe["format"].get("duration"))
            checks[f"{label}_duration_ok"] = dur is not None and abs(dur - expected_samples / SR) <= 0.002
        checks["all_independent_output_checks_ok"] = all(checks.values())
    return {
        "pcm_measurement": pcm_meas,
        "aac_measurement": aac_meas,
        "pcm_ebur128": tools.ebur128(pcm_path),
        "aac_ebur128": tools.ebur128(aac_path),
        "pcm_ffprobe": pcm_probe,
        "aac_ffprobe": aac_probe,
        "pcm_decoded_left_samples": len(pcm_l),
        "pcm_decoded_right_samples": len(pcm_r),
        "aac_decoded_left_samples": len(aac_l),
        "aac_decoded_right_samples": len(aac_r),
        "pcm_stats": stats(pcm_l, pcm_r),
        "aac_stats": stats(aac_l, aac_r),
        "checks": checks,
    }


def state_attempt_summary(state):
    rows = []
    for att in state.get("attempts", []):
        pcm_m = att.get("pcm_measurement") or {}
        aac_m = att.get("aac_measurement") or {}
        rows.append({
            "attempt": att.get("attempt"),
            "mode": att.get("mode"),
            "cumulative_gain_db": att.get("cumulative_gain_db"),
            "ceiling_dbfs": att.get("ceiling_dbfs"),
            "pcm_i": pcm_m.get("input_i"),
            "pcm_tp": pcm_m.get("input_tp"),
            "pcm_lra": pcm_m.get("input_lra"),
            "pcm_checks": att.get("pcm_checks"),
            "aac_encoded": att.get("aac_encoded"),
            "aac_i": aac_m.get("input_i") if att.get("aac_encoded") else None,
            "aac_tp": aac_m.get("input_tp") if att.get("aac_encoded") else None,
            "aac_checks": att.get("aac_checks"),
            "filter": att.get("filter"),
        })
    return rows


def audit_attempt_constraints(state):
    attempts = state.get("attempts", [])
    gains = [a.get("cumulative_gain_db") for a in attempts]
    ceils = [a.get("ceiling_dbfs") for a in attempts if a.get("ceiling_dbfs") is not None]
    checks = {
        "attempts_le_6": len(attempts) <= MAX_ATTEMPTS,
        "gains_within_bounds": all(g is not None and GAIN_MIN_DB - 1e-6 <= g <= GAIN_MAX_DB + 1e-6
                                   for g in gains),
        "gain_steps_within_step_bounds": all(
            STEP_MIN_DB - 1e-5 <= (gains[i] - gains[i - 1]) <= STEP_MAX_DB + 1e-5
            for i in range(1, len(gains))),
        "ceilings_within_bounds": all(CEILING_MIN_DB - 1e-6 <= c <= CEILING_MAX_DB + 1e-6
                                      for c in ceils),
        "ceiling_deltas_only_0_or_minus_0p5": all(
            abs((ceils[i] - ceils[i - 1]) - 0.0) <= 1e-6
            or abs((ceils[i] - ceils[i - 1]) + 0.5) <= 1e-6
            for i in range(1, len(ceils))),
    }
    filter_checks = []
    for att in attempts:
        filt = att.get("filter") or ""
        gain = att.get("cumulative_gain_db")
        row = {"attempt": att.get("attempt"), "mode": att.get("mode")}
        m = re.search(r"volume=([0-9.]+)", filt)
        expected_factor = 10.0 ** (gain / 20.0) if gain is not None else None
        row["volume_matches_gain"] = bool(
            m and expected_factor is not None
            and abs(float(m.group(1)) - expected_factor) <= 1e-9)
        if att.get("mode") == "bounded_dynamic_crest":
            ceil = att.get("ceiling_dbfs")
            row["has_alimiter"] = "alimiter=" in filt
            lm = re.search(r"alimiter=limit=([0-9.]+):attack=1\.0:release=25\.0:level=0:latency=1", filt)
            row["alimiter_params_match"] = bool(
                lm and ceil is not None
                and abs(float(lm.group(1)) - 10.0 ** (ceil / 20.0)) <= 1e-9)
            row["asc_omitted_defaults_false"] = "asc=" not in filt
        else:
            row["linear_no_alimiter"] = "alimiter=" not in filt
        filter_checks.append(row)
    checks["filter_checks"] = filter_checks
    checks["all_filters_match"] = all(
        all(v for k, v in row.items() if k not in ("attempt", "mode"))
        for row in filter_checks)
    checks["all_attempt_constraints_ok"] = all(
        v for k, v in checks.items() if k not in ("filter_checks",))
    return {"gains": gains, "ceilings": ceils, "checks": checks}


def audit_probe02(tools, run_dir):
    result = {"started_utc": now_utc()}
    results_path = PROBE_EVID / "probe-02" / "results.json"
    raw = strict_json_load(results_path)
    result["probe02_results_sha256"] = sha256_file(results_path)
    result["strict_json_no_nan_infinity"] = True
    result["case_names"] = list(raw.keys())
    result["statuses"] = {k: v.get("status") for k, v in raw.items()}
    result["all_cases_passed_native_only"] = all(
        v.get("status") == "passed_native_only" for v in raw.values())

    # media manifest
    manifest_path = PROBE_EVID / "probe-02" / "media-manifest.json"
    manifest = strict_json_load(manifest_path)
    manifest_bad = []
    total_bytes = 0
    max_file = {"path": None, "bytes": 0}
    for entry in manifest:
        path = (ROOT / entry["path"]).resolve()
        if not str(path).startswith(str(ROOT.resolve())):
            manifest_bad.append({"path": entry["path"], "error": "path escape"})
            continue
        if not path.is_file():
            manifest_bad.append({"path": entry["path"], "error": "missing"})
            continue
        size = path.stat().st_size
        total_bytes += size
        if size > max_file["bytes"]:
            max_file = {"path": entry["path"], "bytes": size}
        digest = sha256_file(path)
        if size != entry["bytes"] or digest != entry["sha256"]:
            manifest_bad.append({"path": entry["path"], "error": "size/hash mismatch",
                                 "expected_bytes": entry["bytes"], "actual_bytes": size,
                                 "expected_sha256": entry["sha256"], "actual_sha256": digest})
    result["media_manifest"] = {
        "entries": len(manifest),
        "bad_entries": manifest_bad,
        "all_match": len(manifest_bad) == 0,
        "total_bytes": total_bytes,
        "max_file": max_file,
    }

    # reference-hash and value checks
    media_hash_mismatches = []
    value_check_failures = []
    n04_bypass = {}
    all_attempts = []
    for name, state in raw.items():
        target = state.get("target", {})
        if not (target.get("i_lufs") == TARGET_I
                and target.get("pcm_i_tolerance_lu") == PCM_I_TOL
                and target.get("aac_i_tolerance_lu") == AAC_I_TOL
                and target.get("pcm_tp_max_dbtp") == PCM_TP_MAX
                and target.get("aac_tp_max_dbtp") == AAC_TP_MAX
                and target.get("max_attempts") == MAX_ATTEMPTS):
            value_check_failures.append({"case": name, "issue": "target constants mismatch"})
        # canonical/input hashes and referenced paths
        inp = state.get("input", {})
        for key in ("path", "canonical_path"):
            rel = inp.get(key)
            if rel:
                p = ROOT / rel
                hash_key = "sha256" if key == "path" else "canonical_sha256"
                if not p.is_file() or sha256_file(p) != inp.get(hash_key):
                    media_hash_mismatches.append({"case": name, "key": key, "path": rel})
        for att in state.get("attempts", []):
            all_attempts.append((name, att))
            for key, hkey in (("pcm_path", "pcm_sha256"), ("aac_path", "aac_sha256")):
                rel = att.get(key)
                if rel:
                    p = ROOT / rel
                    if not p.is_file() or sha256_file(p) != att.get(hkey):
                        media_hash_mismatches.append({"case": name, "attempt": att.get("attempt"),
                                                      "key": key, "path": rel})
        fo = state.get("final_output")
        if state.get("normalization_status") == "target_met":
            if not state.get("target_met"):
                value_check_failures.append({"case": name, "issue": "target_met flag false"})
            if not fo:
                value_check_failures.append({"case": name, "issue": "missing final_output"})
            else:
                for key, hkey in (("pcm_path", "pcm_sha256"), ("aac_path", "aac_sha256")):
                    rel = fo.get(key)
                    p = ROOT / rel
                    if not p.is_file() or sha256_file(p) != fo.get(hkey):
                        media_hash_mismatches.append({"case": name, "final": key, "path": rel})
                rechecks = threshold_checks_from_measurements(
                    fo["pcm_measurement"], fo["aac_measurement"])
                if not rechecks["all_target_checks_ok"]:
                    value_check_failures.append({"case": name, "issue": "final input_* outside thresholds",
                                                 "checks": rechecks})
                if not all(fo.get("checks", {}).get(k) for k in
                           ("pcm_i_ok", "pcm_tp_ok", "aac_i_ok", "aac_tp_ok")):
                    value_check_failures.append({"case": name, "issue": "final checks not all true"})
                if fo.get("pcm_decoded_samples") != fo.get("pcm_decoded_right_samples"):
                    value_check_failures.append({"case": name, "issue": "PCM L/R decoded length mismatch"})
                if fo.get("aac_decoded_samples") != fo.get("aac_decoded_right_samples"):
                    value_check_failures.append({"case": name, "issue": "AAC L/R decoded length mismatch"})
        elif state.get("normalization_status") == "silence_or_below_gate":
            if state.get("target_met") is not False or state.get("attempts_used") != 0:
                value_check_failures.append({"case": name, "issue": "bypass status flags wrong"})
            n04_bypass[name] = {
                "status": state.get("normalization_status"),
                "target_met": state.get("target_met"),
                "attempts_used": state.get("attempts_used"),
                "input_measurement": state["input"]["measurement"],
                "final_pcm_measurement": fo["pcm_measurement"] if fo else None,
                "final_aac_measurement": fo["aac_measurement"] if fo else None,
                "pcm_hash_equals_canonical": bool(
                    fo and fo.get("pcm_sha256") == state["input"].get("canonical_sha256")),
                "final_sha_matches": bool(
                    fo and (ROOT / fo["pcm_path"]).is_file()
                    and sha256_file(ROOT / fo["pcm_path"]) == state["input"].get("canonical_sha256")),
            }
        else:
            value_check_failures.append({"case": name, "issue": "unexpected status"})
    result["reference_hashes"] = {"mismatches": media_hash_mismatches,
                                  "all_match": len(media_hash_mismatches) == 0}
    result["value_checks"] = {"failures": value_check_failures,
                              "all_pass": len(value_check_failures) == 0}
    result["n04_bypass"] = n04_bypass

    # parameter/filter audit across all probe-02 attempts
    param_failures = []
    for name, att in all_attempts:
        g = att.get("cumulative_gain_db")
        if g is None or not (GAIN_MIN_DB - 1e-6 <= g <= GAIN_MAX_DB + 1e-6):
            param_failures.append({"case": name, "attempt": att.get("attempt"), "issue": "gain bounds"})
        if att.get("ceiling_dbfs") is not None and not (
                CEILING_MIN_DB - 1e-6 <= att["ceiling_dbfs"] <= CEILING_MAX_DB + 1e-6):
            param_failures.append({"case": name, "attempt": att.get("attempt"), "issue": "ceiling bounds"})
        filt = att.get("filter", "")
        if att.get("mode") == "bounded_dynamic_crest":
            if "alimiter=limit=" not in filt or "attack=1.0:release=25.0:level=0:latency=1" not in filt:
                param_failures.append({"case": name, "attempt": att.get("attempt"), "issue": "limiter filter"})
            if "asc=" in filt:
                param_failures.append({"case": name, "attempt": att.get("attempt"), "issue": "asc explicitly set"})
        elif att.get("mode") == "linear_gain":
            if "alimiter=" in filt:
                param_failures.append({"case": name, "attempt": att.get("attempt"), "issue": "linear has limiter"})
        else:
            param_failures.append({"case": name, "attempt": att.get("attempt"), "issue": "unknown mode"})
    # step/ceiling sequences per case
    step_failures = []
    drop_events = []
    for name, state in raw.items():
        atts = state.get("attempts", [])
        gains = [a["cumulative_gain_db"] for a in atts]
        ceils = [a["ceiling_dbfs"] for a in atts if a.get("ceiling_dbfs") is not None]
        for i in range(1, len(gains)):
            d = gains[i] - gains[i - 1]
            if not (STEP_MIN_DB - 1e-5 <= d <= STEP_MAX_DB + 1e-5):
                step_failures.append({"case": name, "attempt": i + 1, "delta": d})
        for i in range(1, len(ceils)):
            d = ceils[i] - ceils[i - 1]
            if not (abs(d) <= 1e-6 or abs(d + 0.5) <= 1e-6):
                step_failures.append({"case": name, "attempt": i + 1, "ceiling_delta": d})
            if d < -1e-6:
                drop_events.append({"case": name, "attempt": i + 1, "from": ceils[i - 1], "to": ceils[i]})
    result["parameter_audit"] = {
        "attempts_checked": len(all_attempts),
        "gain_or_filter_failures": param_failures,
        "step_or_ceiling_failures": step_failures,
        "all_pass": len(param_failures) == 0 and len(step_failures) == 0,
        "ceiling_drop_events_in_probe02": drop_events,
        "alimiter_option_defaults_from_ffmpeg_help": {
            "asc_default": False, "level_default": True, "latency_default": False,
            "note": "probe filter sets level=0 and latency=1, omits asc=0 which equals default false",
        },
        "probe02_all_dynamic_ceiling_minus2": all(
            a.get("ceiling_dbfs") == -2.0 for _, a in all_attempts
            if a.get("mode") == "bounded_dynamic_crest"),
    }

    # commands/resource audit
    cmd_path = PROBE_EVID / "probe-02" / "commands.jsonl"
    cmd_entries = []
    for line in cmd_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            cmd_entries.append(json.loads(line))
    counts = {}
    total_elapsed = 0.0
    max_cmd = {"elapsed_ms": 0.0, "argv": None}
    missing_stderr = []
    for entry in cmd_entries:
        exe = Path(entry["argv"][0]).name
        counts[exe] = counts.get(exe, 0) + 1
        total_elapsed += entry.get("elapsed_ms", 0.0)
        if entry.get("elapsed_ms", 0.0) > max_cmd["elapsed_ms"]:
            max_cmd = {"elapsed_ms": entry.get("elapsed_ms"), "argv": entry.get("argv")}
        if not (PROBE_EVID / "probe-02" / entry["stderr"]).is_file():
            missing_stderr.append(entry["stderr"])
    prereg = strict_json_load(PROBE_EVID / "probe-02" / "preregistration.json")
    result["resources"] = {
        "commands_jsonl_entries": len(cmd_entries),
        "commands_by_exe": counts,
        "commands_elapsed_ms_sum": round(total_elapsed, 3),
        "slowest_command": max_cmd,
        "missing_stderr_logs": missing_stderr,
        "media_total_bytes": total_bytes,
        "media_entry_count": len(manifest),
        "single_file_max": max_file,
        "preregistration_script_sha256": prereg.get("script_sha256"),
        "preregistration_plan_sha256": prereg.get("plan_sha256"),
        "preregistration_hashes_match": bool(
            prereg.get("script_sha256") == EXPECTED_PROBE_SHA
            and prereg.get("plan_sha256") == sha256_file(PROBE_EVID / "measurement-plan.md")
            and prereg.get("addendum_sha256") == {
                p.name: sha256_file(p) for p in sorted(PROBE_EVID.glob("measurement-plan-addendum*.md"))}),
        "extrapolated_2h_float32_bytes_per_attempt": SR * 2 * 4 * 7200,
        "extrapolated_2h_6_attempt_pcm_bytes": SR * 2 * 4 * 7200 * 6,
        "extrapolated_2h_aac192k_approx_bytes": 192000 // 8 * 7200,
        "note": "no 2h vector executed in this review; extrapolation only",
    }

    # independent remeasurement / recomputation of key probe-02 cases
    indep = {}
    for name in KEY_PROBE_CASES:
        state = raw[name]
        fo = state.get("final_output")
        if not fo:
            indep[name] = {"error": "no final_output"}
            continue
        pcm_path = ROOT / fo["pcm_path"]
        aac_path = ROOT / fo["aac_path"]
        eval_ = independent_eval(tools, pcm_path, aac_path, expected_samples=None)
        # expected_samples derived from raw decoded or canonical; use actual raw final counts
        row = {
            "reported_pcm_measurement": fo["pcm_measurement"],
            "reported_aac_measurement": fo["aac_measurement"],
            "independent_pcm_measurement": eval_["pcm_measurement"],
            "independent_aac_measurement": eval_["aac_measurement"],
            "independent_pcm_ebur128": eval_["pcm_ebur128"],
            "independent_aac_ebur128": eval_["aac_ebur128"],
            "independent_pcm_samples": eval_["pcm_decoded_left_samples"],
            "independent_aac_samples": eval_["aac_decoded_left_samples"],
            "reported_pcm_samples": fo.get("pcm_decoded_samples"),
            "reported_aac_samples": fo.get("aac_decoded_samples"),
            "sample_counts_match": (eval_["pcm_decoded_left_samples"] == fo.get("pcm_decoded_samples")
                                    and eval_["aac_decoded_left_samples"] == fo.get("aac_decoded_samples")),
            "pcm_ffprobe": eval_["pcm_ffprobe"],
            "aac_ffprobe": eval_["aac_ffprobe"],
        }
        diffs = {}
        for kind, rep, ind in (("pcm", fo["pcm_measurement"], eval_["pcm_measurement"]),
                               ("aac", fo["aac_measurement"], eval_["aac_measurement"])):
            for key in ("input_i", "input_tp", "input_lra", "input_thresh"):
                rv, iv = rep.get(key), ind.get(key)
                rf, inf_ = finite_float(rv), finite_float(iv)
                if rf is None and inf_ is None:
                    diffs[f"{kind}_{key}"] = {"reported": rv, "independent": iv, "both_nonfinite": True, "abs_diff": 0.0}
                elif rf is not None and inf_ is not None:
                    diffs[f"{kind}_{key}"] = {"reported": rv, "independent": iv,
                                              "abs_diff": abs(rf - inf_)}
                else:
                    diffs[f"{kind}_{key}"] = {"reported": rv, "independent": iv,
                                              "abs_diff": None, "mismatch_finite": True}
        row["measurement_diffs"] = diffs
        row["loudnorm_reproduce_ok"] = all(
            (d.get("abs_diff") is not None and d["abs_diff"] <= 0.02)
            for d in diffs.values())
        row["ebur128_crosscheck"] = {
            "pcm_i_diff": (abs(finite_float(fo["pcm_measurement"].get("input_i"))
                               - finite_float(eval_["pcm_ebur128"].get("input_i")))
                           if finite_float(fo["pcm_measurement"].get("input_i")) is not None
                           and finite_float(eval_["pcm_ebur128"].get("input_i")) is not None else None),
            "pcm_tp_diff": (abs(finite_float(fo["pcm_measurement"].get("input_tp"))
                                - finite_float(eval_["pcm_ebur128"].get("input_tp")))
                            if finite_float(fo["pcm_measurement"].get("input_tp")) is not None
                            and finite_float(eval_["pcm_ebur128"].get("input_tp")) is not None else None),
            "aac_i_diff": (abs(finite_float(fo["aac_measurement"].get("input_i"))
                               - finite_float(eval_["aac_ebur128"].get("input_i")))
                           if finite_float(fo["aac_measurement"].get("input_i")) is not None
                           and finite_float(eval_["aac_ebur128"].get("input_i")) is not None else None),
            "aac_tp_diff": (abs(finite_float(fo["aac_measurement"].get("input_tp"))
                                - finite_float(eval_["aac_ebur128"].get("input_tp")))
                            if finite_float(fo["aac_measurement"].get("input_tp")) is not None
                            and finite_float(eval_["aac_ebur128"].get("input_tp")) is not None else None),
        }
        indep[name] = row

    # N02 specific independent recomputation
    n02 = raw["N02"]
    n02_fo = n02["final_output"]
    n02_gain = n02["attempts"][-1]["cumulative_gain_db"]
    n02_in_l, n02_in_r = tools.decode(ROOT / n02["input"]["canonical_path"])
    n02_out_l, n02_out_r = tools.decode(ROOT / n02_fo["pcm_path"])
    t0 = time.perf_counter()
    n02_dyn = dynamic_recompute(n02_in_l, n02_in_r, n02_out_l, n02_out_r, n02_gain)
    n02_dyn_seconds = time.perf_counter() - t0
    n02_dyn["reported"] = {
        "max_sample_reduction_db": n02["dynamic_processing"].get("max_sample_reduction_db"),
        "samples_reduced_gt_0_05db": n02["dynamic_processing"].get("samples_reduced_gt_0_05db"),
        "sample_fraction_reduced_gt_0_05db": n02["dynamic_processing"].get("sample_fraction_reduced_gt_0_05db"),
        "limited_10ms_blocks": n02["dynamic_processing"].get("limited_10ms_blocks"),
    }
    n02_dyn["diffs"] = {
        "max_sample_reduction_db": abs(n02_dyn["max_sample_reduction_db"] - n02["dynamic_processing"]["max_sample_reduction_db"]),
        "sample_fraction_gt_0_05db": abs(n02_dyn["sample_fraction_reduced_gt_0_05db"]
                                          - n02["dynamic_processing"]["sample_fraction_reduced_gt_0_05db"]),
    }
    n02_align = scaled_diff(n02_out_l, n02_out_r, n02_in_l, n02_in_r, n02_gain, 0.1, 0.8)
    n02_min_rms = min_window_rms(n02_out_l, n02_out_r)
    indep["N02_recompute"] = {
        "gain_db": n02_gain,
        "preburst_alignment_max_abs_error_recomputed": n02_align,
        "preburst_alignment_reported": n02["vector_checks"].get("pre_first_burst_alignment_max_abs_error"),
        "preburst_alignment_diff": abs(n02_align - n02["vector_checks"]["pre_first_burst_alignment_max_abs_error"]),
        "min_10ms_rms_recomputed": n02_min_rms,
        "min_10ms_rms_reported": n02["vector_checks"].get("min_10ms_rms"),
        "min_10ms_rms_diff": abs(n02_min_rms - n02["vector_checks"]["min_10ms_rms"]),
        "dynamic_recompute": n02_dyn,
        "dynamic_recompute_wall_seconds_20s_signal": n02_dyn_seconds,
        "pcm_samples": len(n02_out_l),
        "aac_decoded_samples": indep["N02"]["independent_aac_samples"],
    }

    # N04 bypass independent checks
    n04_indep = {}
    for name in ("N04a_silence", "N04b_below_gate"):
        st = raw[name]
        fo = st["final_output"]
        pcm_l, pcm_r = tools.decode(ROOT / fo["pcm_path"])
        aac_l, aac_r = tools.decode(ROOT / fo["aac_path"])
        n04_indep[name] = {
            "pcm_hash_equals_canonical": sha256_file(ROOT / fo["pcm_path"]) == st["input"]["canonical_sha256"],
            "pcm_measurement_input_i": fo["pcm_measurement"].get("input_i"),
            "aac_measurement_input_i": fo["aac_measurement"].get("input_i"),
            "pcm_stats": stats(pcm_l, pcm_r),
            "aac_stats": stats(aac_l, aac_r),
            "pcm_samples": len(pcm_l),
            "aac_decoded_samples": len(aac_l),
            "target_met": st.get("target_met"),
            "status": st.get("normalization_status"),
        }
    indep["N04_recompute"] = n04_indep

    # N05 linear scaling + intentional silence independent recompute
    n05 = raw["N05"]
    n05_fo = n05["final_output"]
    n05_gain = n05["attempts"][-1]["cumulative_gain_db"]
    n05_in_l, n05_in_r = tools.decode(ROOT / n05["input"]["canonical_path"])
    n05_out_l, n05_out_r = tools.decode(ROOT / n05_fo["pcm_path"])
    n05_aac_l, n05_aac_r = tools.decode(ROOT / n05_fo["aac_path"])
    n05_scale = scaled_diff(n05_out_l, n05_out_r, n05_in_l, n05_in_r, n05_gain)
    n05_pcm_gap = stats(n05_out_l, n05_out_r, 4.6, 5.4)
    n05_aac_gap = stats(n05_aac_l, n05_aac_r, 4.75, 5.25)
    indep["N05_recompute"] = {
        "gain_db": n05_gain,
        "max_scaled_diff": n05_scale,
        "reported_max_scaled_diff": n05["vector_checks"].get("scaled_sample_max_abs_error"),
        "pcm_gap_peak_rms": [n05_pcm_gap["peak"], n05_pcm_gap["rms"]],
        "aac_gap_peak_rms": [n05_aac_gap["peak"], n05_aac_gap["rms"]],
        "pcm_samples": len(n05_out_l),
        "aac_decoded_samples": len(n05_aac_l),
    }

    # N06 spectrum/phase leakage and stereo-linked difference independent recompute
    n06 = raw["N06"]
    n06_fo = n06["final_output"]
    n06_gain = n06["attempts"][-1]["cumulative_gain_db"]
    n06_out_l, n06_out_r = tools.decode(ROOT / n06_fo["pcm_path"])
    n06_in_l, n06_in_r = tools.decode(ROOT / n06["input"]["canonical_path"])
    rows = {}
    for label, begin, end in (("stable_pre_burst", 0.1, 0.8), ("stable_mid", 1.2, 1.8)):
        rows[label] = {
            "left_440": amplitude(n06_out_l, 440, begin, end),
            "left_1000": amplitude(n06_out_l, 1000, begin, end),
            "left_11000": amplitude(n06_out_l, 11000, begin, end),
            "right_440": amplitude(n06_out_r, 440, begin, end),
            "right_1000": amplitude(n06_out_r, 1000, begin, end),
            "right_11000": amplitude(n06_out_r, 11000, begin, end),
        }
    factor6 = 10.0 ** (n06_gain / 20.0)
    right_err = max(abs(n06_out_r[i] - n06_in_r[i] * factor6) for i in range(len(n06_out_r)))
    indep["N06_recompute"] = {
        "gain_db": n06_gain,
        "rows_recomputed": rows,
        "reported_rows": n06["vector_checks"].get("frequency_rows"),
        "stable_leak_max": max(
            rows[l]["left_1000"] for l in rows) + max(
            max(rows[l]["right_440"], rows[l]["right_11000"]) for l in rows),
        "leak_limit": 1e-4,
        "right_full_scaled_error": right_err,
        "reported_right_full_scaled_error": n06["vector_checks"].get("right_channel_full_scaled_max_abs_error"),
        "pcm_samples": len(n06_out_l),
    }

    result["independent_remeasurement"] = indep
    result["finished_utc"] = now_utc()
    return result


def inspect_native_source(module):
    params = list(inspect.signature(module.normalize_vector).parameters)
    source = inspect.getsource(module.normalize_vector)
    tokens = ["allow_dynamic", "dynamic_allowed", "authorization_required",
              "requires_authorization", "authorized_dynamic", "permission",
              "requires_ui_authorization_for_dynamic_processing"]
    return {
        "normalize_vector_parameters": params,
        "has_dynamic_permission_parameter": any(
            any(tok in p.lower() for tok in ("dynamic", "auth", "allow", "permission"))
            for p in params),
        "source_token_presence": {tok: (tok in source) for tok in tokens},
        "source_has_if_on_permission": bool(
            re.search(r"if[^\n]*(allow_dynamic|dynamic_allowed|authorization|permission)", source)),
        "module_constants_match": {
            "TARGET_I": module.TARGET_I == TARGET_I,
            "TARGET_TP": module.TARGET_TP == TARGET_TP,
            "PCM_I_TOL": module.PCM_I_TOL == PCM_I_TOL,
            "PCM_TP_MAX": module.PCM_TP_MAX == PCM_TP_MAX,
            "AAC_I_TOL": module.AAC_I_TOL == AAC_I_TOL,
            "AAC_TP_MAX": module.AAC_TP_MAX == AAC_TP_MAX,
            "MAX_ATTEMPTS": module.MAX_ATTEMPTS == MAX_ATTEMPTS,
            "GAIN_MIN_DB": module.GAIN_MIN_DB == GAIN_MIN_DB,
            "GAIN_MAX_DB": module.GAIN_MAX_DB == GAIN_MAX_DB,
            "STEP_MIN_DB": module.STEP_MIN_DB == STEP_MIN_DB,
            "STEP_MAX_DB": module.STEP_MAX_DB == STEP_MAX_DB,
        },
    }


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", default="run-01")
    options = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", options.run_id):
        raise SystemExit("safe run-id required")
    started_utc = now_utc()
    review_media = ROOT / "runtime" / "du07-normalization-review" / options.run_id
    sandbox_root = review_media / "sandbox-root"
    sandbox_root.mkdir(parents=True, exist_ok=True)

    # verify probe source unchanged
    probe_sha = sha256_file(PROBE_PATH)
    if probe_sha != EXPECTED_PROBE_SHA:
        raise SystemExit(f"probe script hash changed: {probe_sha}")

    # load under-review module read-only and redirect its write roots into allowed review dirs
    spec = importlib.util.spec_from_file_location("normalization_probe_under_review", PROBE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.ROOT = sandbox_root
    mod.EVIDENCE = EVID
    p = mod.Probe(options.run_id)
    out = p.out  # docs/evidence/DU-07/normalization-review/<run-id>
    media = p.media  # runtime/du07-normalization-review/<run-id>/sandbox-root/runtime/du07-normalization-probe/<run-id>
    shutil.copyfile(Path(__file__), out / "review_probe.py")
    tools = AuditTools(out)

    plan_sha = sha256_file(EVID / "measurement-plan.md")
    review_script_sha = sha256_file(Path(__file__))
    dump_json(out / "preregistration.json", {
        "started_utc": started_utc,
        "workspace_root": str(ROOT),
        "review_evidence_dir": str(EVID),
        "review_media_dir": str(review_media),
        "plan_sha256": plan_sha,
        "probe_script_sha256": probe_sha,
        "review_script_sha256": review_script_sha,
        "probe_snapshot_in_run_sha256": sha256_file(out / "script-snapshot.py"),
        "python_version": sys.version,
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "targets_unchanged": {
            "target_i_lufs": TARGET_I, "pcm_i_tolerance_lu": PCM_I_TOL,
            "aac_i_tolerance_lu": AAC_I_TOL, "target_tp_dbtp": TARGET_TP,
            "pcm_tp_max_dbtp": PCM_TP_MAX, "aac_tp_max_dbtp": AAC_TP_MAX,
            "max_attempts": MAX_ATTEMPTS, "gain_bounds_db": [GAIN_MIN_DB, GAIN_MAX_DB],
            "step_bounds_db": [STEP_MIN_DB, STEP_MAX_DB],
            "ceiling_initial_dbfs": CEILING_INIT_DB,
            "ceiling_bounds_dbfs": [CEILING_MIN_DB, CEILING_MAX_DB],
            "ceiling_step_db": CEILING_STEP_DB,
        },
        "vectors_pre_registered": [
            "R01b_ceiling_drop_recover", "R02b_ceiling_floor_fail",
            "R03b_gain_upper_fail", "R04_gain_lower_fail",
            "R05_no_dynamic_permission", "R06a_E01_short_0p25s",
            "R06b_E02_short_0p5s", "R06c_E03_short_1p0s",
            "R07_fade_silence_dynamic", "R08_one_sided",
            "R09_antiphase_aac_tp", "R10_attempt_stress",
        ],
        "scope": "independent DSP scheme review only; not product acceptance, not DU07 Reviewer sign-off",
    })
    # environment records in audit log
    tools.run(["git", "rev-parse", "HEAD"])
    tools.run(["git", "status", "--short"])
    tools.run(["ffmpeg", "-version"])
    tools.run(["ffprobe", "-version"])
    static_audit = inspect_native_source(mod)
    static_audit["ffmpeg_filter_help"] = tools.run(
        ["ffmpeg", "-hide_banner", "-h", "filter=alimiter"]).stdout.decode("utf-8", "replace")

    # 1. read-only probe-02 audit
    try:
        probe_audit = audit_probe02(tools, out)
        xml_ok = True
    except Exception as exc:
        probe_audit = {"error": f"{type(exc).__name__}: {exc}",
                       "traceback": traceback.format_exc()}
        xml_ok = False
    dump_json(EVID / "audit-probe-02.json", probe_audit)
    dump_json(out / "static-audit.json", static_audit)

    review = {
        "run_id": options.run_id,
        "started_utc": started_utc,
        "plan_sha256": plan_sha,
        "probe_script_sha256": probe_sha,
        "review_script_sha256": review_script_sha,
        "static_audit": static_audit,
        "probe02_audit_summary": {
            "error": probe_audit.get("error"),
            "all_cases_passed_native_only": probe_audit.get("all_cases_passed_native_only"),
            "media_manifest_all_match": (probe_audit.get("media_manifest") or {}).get("all_match"),
            "value_checks_all_pass": (probe_audit.get("value_checks") or {}).get("all_pass"),
            "reference_hash_all_match": (probe_audit.get("reference_hashes") or {}).get("all_match"),
            "parameter_audit_all_pass": (probe_audit.get("parameter_audit") or {}).get("all_pass"),
            "n02_recompute": (probe_audit.get("independent_remeasurement") or {}).get("N02_recompute"),
        },
        "vectors": {},
        "execution_errors": [],
    }
    review_path = out / "review-results.json"
    dump_json(review_path, review)

    def actual_path(path_or_rel):
        q = Path(path_or_rel)
        if q.is_absolute():
            return q
        return sandbox_root / q

    def resolve_final_paths(state):
        fo = state.get("final_output") or {}
        pcm = fo.get("pcm_path")
        aac = fo.get("aac_path")
        if not pcm or not aac:
            return None, None
        return actual_path(pcm), actual_path(aac)

    def check_failure_common(state, expected_reason=None):
        attempts = state.get("attempts", [])
        last = attempts[-1] if attempts else None
        checks = {
            "status_unmet": state.get("normalization_status") == "normalization_target_unmet",
            "target_met_false": state.get("target_met") is False,
            "attempts_le_6": state.get("attempts_used", len(attempts)) <= MAX_ATTEMPTS,
            "has_attempts_evidence": bool(attempts),
            "no_final_output": state.get("final_output") is None,
            "no_success_output_file": not (media / f"{state.get('_name', '')}-output.wav").exists(),
        }
        if expected_reason is not None:
            checks["expected_failure_reason"] = state.get("failure_reason") == expected_reason
        if last:
            pcm_path = actual_path(last["pcm_path"])
            ind = tools.loudnorm(pcm_path)
            checks["last_pcm_remeasure_matches"] = all(
                abs((finite_float(last["pcm_measurement"].get(k)) or -999.0)
                    - (finite_float(ind.get(k)) or -999.0)) <= 0.02
                for k in ("input_i", "input_tp"))
            last_i = finite_float(last["pcm_measurement"].get("input_i"))
            last_tp = finite_float(last["pcm_measurement"].get("input_tp"))
            checks["last_pcm_i_finite"] = last_i is not None
            checks["last_pcm_tp_finite"] = last_tp is not None
        else:
            ind = None
        return checks, last, ind

    def generic_target_check(state, expected_samples, artifacts=None):
        pcm, aac = resolve_final_paths(state)
        res = {"status": state.get("normalization_status"),
               "target_met": state.get("target_met"),
               "mode": state.get("mode"),
               "failure_reason": state.get("failure_reason"),
               "attempts_used": state.get("attempts_used"),
               "selected_mode": state.get("selected_mode"),
               "mode_selection": state.get("mode_selection"),
               "attempts": state_attempt_summary(state),
               "constraints": audit_attempt_constraints(state),
               "input_measurement": state.get("input", {}).get("measurement"),
               "input_peak": state.get("input", {}).get("sample_peak"),
               "dynamic_processing": state.get("dynamic_processing")}
        if pcm and aac and pcm.is_file() and aac.is_file():
            ind = independent_eval(tools, pcm, aac, expected_samples)
            res["independent"] = ind
            res["independent_target_ok"] = bool(ind["checks"]["all_independent_output_checks_ok"])
            res["reported_measurement_matches_independent"] = all(
                abs((finite_float(state["final_output"]["pcm_measurement"].get(k)) or -999.0)
                    - (finite_float(ind["pcm_measurement"].get(k)) or -999.0)) <= 0.02
                for k in ("input_i", "input_tp"))
        else:
            res["independent"] = None
            res["independent_target_ok"] = False
        return res

    def run_vector(name, spec_text, left_expr, right_expr, duration, expected_samples,
                   checker):
        entry = {"name": name, "spec": spec_text, "duration_s": duration,
                 "expected_samples": expected_samples,
                 "left_expr": left_expr, "right_expr": right_expr}
        t0 = time.perf_counter()
        state = {"status": "running", "_name": name}
        p.results[name] = state
        try:
            input_path = p.make_aevalsrc(name, left_expr, right_expr, SR, duration)
            entry["input_path_sandbox_rel"] = mod.rel_path(input_path)
            artifacts = mod.normalize_vector(p, name, input_path, expected_samples, state)
            state["status"] = "executed"
            entry["raw_state"] = state
            entry["artifacts_summary"] = {
                "success": bool(artifacts.get("success")) if isinstance(artifacts, dict) else None,
                "final_output_paths": (state.get("final_output") or {}).get("pcm_path"),
            }
            # remove private helper key before dumping state? keep harmless but avoid non-schema
            entry["raw_state"] = {k: v for k, v in state.items() if k != "_name"}
            entry["checks"] = checker(state, artifacts, expected_samples)
        except Exception as exc:
            entry["error"] = f"{type(exc).__name__}: {exc}"
            entry["traceback"] = traceback.format_exc()
            entry["raw_state"] = {k: v for k, v in state.items() if k != "_name"}
            review["execution_errors"].append({"vector": name, "error": entry["error"]})
        entry["wall_seconds"] = round(time.perf_counter() - t0, 3)
        review["vectors"][name] = entry
        dump_json(review_path, review)
        print(f"{name}: status={state.get('normalization_status')} mode={state.get('mode')} "
              f"attempts={state.get('attempts_used')} wall={entry['wall_seconds']}s "
              f"error={entry.get('error')}", flush=True)

    # ---- vector checkers ----
    def check_r01(state, artifacts, expected_samples):
        g = generic_target_check(state, expected_samples, artifacts)
        attempts = state.get("attempts", [])
        ceilings = [a.get("ceiling_dbfs") for a in attempts if a.get("ceiling_dbfs") is not None]
        g["ceiling_series"] = ceilings
        g["ceiling_drop_observed"] = any(c <= -2.5 + 1e-9 for c in ceilings)
        g["recovered_target_met"] = bool(state.get("target_met") is True
                                         and g.get("independent_target_ok"))
        g["checks"] = {
            "status_target_met": state.get("normalization_status") == "target_met",
            "target_met_true": state.get("target_met") is True,
            "independent_target_ok": g.get("independent_target_ok", False),
            "attempts_le_6": state.get("attempts_used", 0) <= MAX_ATTEMPTS,
            "ceiling_drop_observed": g["ceiling_drop_observed"],
            "constraints_ok": g["constraints"]["checks"]["all_attempt_constraints_ok"],
        }
        return g

    def check_r02(state, artifacts, expected_samples):
        checks, last, ind = check_failure_common(state, "limiter_ceiling_floor_reached")
        attempts = state.get("attempts", [])
        ceilings = [a.get("ceiling_dbfs") for a in attempts if a.get("ceiling_dbfs") is not None]
        g = {
            "failure_reason": state.get("failure_reason"),
            "attempts_used": state.get("attempts_used"),
            "attempts": state_attempt_summary(state),
            "constraints": audit_attempt_constraints(state),
            "ceiling_series": ceilings,
            "last_attempt_pcm_measurement_reported": last["pcm_measurement"] if last else None,
            "last_attempt_pcm_measurement_independent": ind,
            "dynamic_processing": state.get("dynamic_processing"),
        }
        last_tp = finite_float(last["pcm_measurement"].get("input_tp")) if last else None
        checks.update({
            "failure_reason_is_floor_or_max": state.get("failure_reason") in
                ("limiter_ceiling_floor_reached", "max_attempts_exhausted"),
            "ceiling_reached_floor": any(abs(c - CEILING_MIN_DB) <= 1e-6 for c in ceilings),
            "last_tp_violates_pcm_limit": last_tp is not None and last_tp > PCM_TP_MAX,
            "constraints_ok": g["constraints"]["checks"]["all_attempt_constraints_ok"],
        })
        g["checks"] = checks
        return g

    def check_gain_failure(state, artifacts, expected_samples, expected_gain):
        checks, last, ind = check_failure_common(state, "gain_bound_reached_or_no_change")
        attempts = state.get("attempts", [])
        gains = [a.get("cumulative_gain_db") for a in attempts]
        g = {
            "failure_reason": state.get("failure_reason"),
            "attempts_used": state.get("attempts_used"),
            "attempts": state_attempt_summary(state),
            "constraints": audit_attempt_constraints(state),
            "gains": gains,
            "last_attempt_pcm_measurement_reported": last["pcm_measurement"] if last else None,
            "last_attempt_pcm_measurement_independent": ind,
            "dynamic_processing": state.get("dynamic_processing"),
        }
        last_i = finite_float(last["pcm_measurement"].get("input_i")) if last else None
        checks.update({
            "final_gain_at_expected_bound": bool(gains and abs(gains[-1] - expected_gain) <= 1e-6),
            "all_gains_within_bounds": all(
                gv is not None and GAIN_MIN_DB - 1e-6 <= gv <= GAIN_MAX_DB + 1e-6 for gv in gains),
            "last_pcm_meets_target_i": bool(last_i is not None and abs(last_i - TARGET_I) <= PCM_I_TOL),
        })
        # For a failure case the last PCM must NOT meet target I; rename check with clear meaning.
        checks["last_pcm_meets_target_i_as_expected"] = not checks.pop("last_pcm_meets_target_i")
        g["checks"] = checks
        return g

    def check_r05(state, artifacts, expected_samples):
        g = generic_target_check(state, expected_samples, artifacts)
        g["policy_audit"] = {
            "native_signature_has_dynamic_permission": static_audit["has_dynamic_permission_parameter"],
            "selected_mode": state.get("selected_mode"),
            "mode_selection": state.get("mode_selection"),
            "dynamic_filter_attempts": sum(
                1 for a in state.get("attempts", []) if a.get("mode") == "bounded_dynamic_crest"),
            "dynamic_processing_applied": (state.get("dynamic_processing") or {}).get("applied"),
        }
        g["checks"] = {
            "no_dynamic_permission_parameter_in_native": not static_audit["has_dynamic_permission_parameter"],
            "linear_infeasible_recorded": bool(
                (state.get("mode_selection") or {}).get("linear_feasible") is False),
            "native_entered_dynamic_without_permission_input": bool(
                state.get("selected_mode") == "bounded_dynamic_crest"
                and any(a.get("mode") == "bounded_dynamic_crest" for a in state.get("attempts", []))),
            "native_has_no_authorization_required_branch": not bool(
                static_audit["source_has_if_on_permission"]),
        }
        if state.get("normalization_status") == "target_met":
            g["checks"]["target_and_independent_ok"] = bool(
                state.get("target_met") is True and g.get("independent_target_ok"))
        return g

    def check_short(state, artifacts, expected_samples):
        g = generic_target_check(state, expected_samples, artifacts)
        pcm, aac = resolve_final_paths(state)
        ind_stats = {}
        if pcm and aac and pcm.is_file() and aac.is_file():
            pl, pr = tools.decode(pcm)
            al, ar = tools.decode(aac)
            ind_stats = {
                "pcm_stats": stats(pl, pr),
                "aac_stats": stats(al, ar),
                "pcm_decoded_samples": len(pl),
                "pcm_decoded_right_samples": len(pr),
                "aac_decoded_samples": len(al),
                "aac_decoded_right_samples": len(ar),
                "pcm_hash_equals_canonical": sha256_file(pcm) == state["input"].get("canonical_sha256"),
            }
        g["short_audio"] = {
            "input_measurement": state.get("input", {}).get("measurement"),
            "input_peak": state.get("input", {}).get("sample_peak"),
            "normalization_status": state.get("normalization_status"),
            "bypass_reason": state.get("bypass_reason"),
            "attempts_used": state.get("attempts_used"),
            "final_independent_stats": ind_stats,
        }
        peak = state.get("input", {}).get("sample_peak") or 0.0
        g["checks"] = {
            "source_audible_peak_gt_0p1": peak > 0.1,
            "bypass_misclassified_audible_as_silence": bool(
                peak > 0.1 and state.get("normalization_status") == "silence_or_below_gate"),
            "pcm_samples_exact": ind_stats.get("pcm_decoded_samples") == expected_samples
                                 and ind_stats.get("pcm_decoded_right_samples") == expected_samples,
            "aac_samples_exact": ind_stats.get("aac_decoded_samples") == expected_samples
                                 and ind_stats.get("aac_decoded_right_samples") == expected_samples,
            "pcm_hash_equals_canonical_if_bypass": bool(
                state.get("normalization_status") != "silence_or_below_gate"
                or ind_stats.get("pcm_hash_equals_canonical") is True),
        }
        if state.get("normalization_status") == "target_met":
            g["checks"]["independent_target_ok"] = g.get("independent_target_ok", False)
        return g

    def check_r07(state, artifacts, expected_samples):
        g = generic_target_check(state, expected_samples, artifacts)
        pcm, aac = resolve_final_paths(state)
        fade_gap = {}
        if pcm and aac and pcm.is_file() and aac.is_file():
            pl, pr = tools.decode(pcm)
            al, ar = tools.decode(aac)
            pcm_gap = stats(pl, pr, 3.1, 3.9)
            aac_gap = stats(al, ar, 3.25, 3.75)
            windows = {
                "fade_in_1_early": stats(pl, pr, 0.02, 0.12)["rms"],
                "fade_in_1_mid": stats(pl, pr, 0.18, 0.28)["rms"],
                "fade_in_1_late": stats(pl, pr, 0.34, 0.44)["rms"],
                "steady_1": stats(pl, pr, 1.0, 1.2)["rms"],
                "fade_out_1_early": stats(pl, pr, 6.52, 6.62)["rms"],
                "fade_out_1_mid": stats(pl, pr, 6.67, 6.77)["rms"],
                "fade_out_1_late": stats(pl, pr, 6.84, 6.94)["rms"],
                "fade_in_2_early": stats(pl, pr, 4.03, 4.13)["rms"],
                "fade_in_2_mid": stats(pl, pr, 4.18, 4.28)["rms"],
                "fade_in_2_late": stats(pl, pr, 4.34, 4.44)["rms"],
                "steady_2": stats(pl, pr, 5.0, 5.2)["rms"],
            }
            active_min_1 = min_window_rms(pl, pr, 0.6, 2.9)
            active_min_2 = min_window_rms(pl, pr, 4.6, 6.4)
            fade_gap = {
                "pcm_gap_3p1_3p9": pcm_gap,
                "aac_gap_3p25_3p75": aac_gap,
                "fade_windows_rms": windows,
                "active_min_10ms_rms": [active_min_1, active_min_2],
                "pcm_samples": len(pl),
                "aac_decoded_samples": len(al),
            }
            fade_gap["checks"] = {
                "pcm_gap_silent_le_1e-7": pcm_gap["peak"] <= 1e-7 and pcm_gap["rms"] <= 1e-7,
                "aac_gap_silent_le_1e-3": aac_gap["peak"] <= 1e-3 and aac_gap["rms"] <= 1e-3,
                "fade_in_1_monotonic": windows["fade_in_1_early"] < windows["fade_in_1_mid"]
                    < windows["fade_in_1_late"] < windows["steady_1"],
                "fade_in_2_monotonic": windows["fade_in_2_early"] < windows["fade_in_2_mid"]
                    < windows["fade_in_2_late"] < windows["steady_2"],
                "fade_out_1_monotonic": windows["fade_out_1_early"] > windows["fade_out_1_mid"]
                    > windows["fade_out_1_late"],
                "active_hold_no_new_silence": bool(
                    active_min_1 is not None and active_min_2 is not None
                    and active_min_1 > 1e-3 and active_min_2 > 1e-3),
                "samples_exact": len(pl) == expected_samples and len(al) == expected_samples,
            }
        g["fade_and_gap"] = fade_gap
        # If normalization failed, inspect the last retained attempt PCM for protected fade/silence behavior.
        last_attempt_info = {}
        attempts = state.get("attempts", [])
        if attempts and not (pcm and pcm.is_file()):
            lp = actual_path(attempts[-1]["pcm_path"])
            if lp.is_file():
                ll, rr = tools.decode(lp)
                last_gap = stats(ll, rr, 3.1, 3.9)
                last_windows = {
                    "fade_in_1_early": stats(ll, rr, 0.02, 0.12)["rms"],
                    "fade_in_1_mid": stats(ll, rr, 0.18, 0.28)["rms"],
                    "fade_in_1_late": stats(ll, rr, 0.34, 0.44)["rms"],
                    "steady_1": stats(ll, rr, 1.0, 1.2)["rms"],
                    "fade_out_1_early": stats(ll, rr, 6.52, 6.62)["rms"],
                    "fade_out_1_mid": stats(ll, rr, 6.67, 6.77)["rms"],
                    "fade_out_1_late": stats(ll, rr, 6.84, 6.94)["rms"],
                    "fade_in_2_early": stats(ll, rr, 4.03, 4.13)["rms"],
                    "fade_in_2_mid": stats(ll, rr, 4.18, 4.28)["rms"],
                    "fade_in_2_late": stats(ll, rr, 4.34, 4.44)["rms"],
                    "steady_2": stats(ll, rr, 5.0, 5.2)["rms"],
                }
                last_active = [min_window_rms(ll, rr, 0.6, 2.9),
                               min_window_rms(ll, rr, 4.6, 6.4)]
                last_attempt_info = {
                    "attempt_number": attempts[-1].get("attempt"),
                    "pcm_path": attempts[-1].get("pcm_path"),
                    "pcm_samples": len(ll),
                    "gap_3p1_3p9": last_gap,
                    "fade_windows_rms": last_windows,
                    "active_min_10ms_rms": last_active,
                    "checks": {
                        "pcm_gap_silent_le_1e-7": last_gap["peak"] <= 1e-7 and last_gap["rms"] <= 1e-7,
                        "fade_in_1_monotonic": last_windows["fade_in_1_early"] < last_windows["fade_in_1_mid"]
                            < last_windows["fade_in_1_late"] < last_windows["steady_1"],
                        "fade_out_1_monotonic": last_windows["fade_out_1_early"] > last_windows["fade_out_1_mid"]
                            > last_windows["fade_out_1_late"],
                        "fade_in_2_monotonic": last_windows["fade_in_2_early"] < last_windows["fade_in_2_mid"]
                            < last_windows["fade_in_2_late"] < last_windows["steady_2"],
                        "active_hold_no_new_silence": bool(
                            last_active[0] is not None and last_active[1] is not None
                            and last_active[0] > 1e-3 and last_active[1] > 1e-3),
                    },
                }
        g["last_attempt_pcm"] = last_attempt_info
        dp_applied = (state.get("dynamic_processing") or {}).get("applied")
        g["checks"] = {
            "status_target_met": state.get("normalization_status") == "target_met",
            "target_met_true": state.get("target_met") is True,
            "independent_target_ok": g.get("independent_target_ok", False),
            "dynamic_applied_true": dp_applied is True,
            "all_fade_gap_checks_ok": bool(fade_gap.get("checks")
                                           and all(fade_gap["checks"].values())),
        }
        return g

    def check_r08(state, artifacts, expected_samples):
        g = generic_target_check(state, expected_samples, artifacts)
        pcm, aac = resolve_final_paths(state)
        one_side = {}
        if pcm and aac and pcm.is_file() and aac.is_file():
            pl, pr = tools.decode(pcm)
            al, ar = tools.decode(aac)
            aac_right_peak = max(map(abs, ar), default=0.0)
            aac_right_rms = math.sqrt(sum(x * x for x in ar) / len(ar)) if ar else 0.0
            aac_left_peak = max(map(abs, al), default=0.0)
            one_side = {
                "pcm_right_max_abs": max(map(abs, pr), default=0.0),
                "pcm_left_max_abs": max(map(abs, pl), default=0.0),
                "aac_right_peak": aac_right_peak,
                "aac_right_rms": aac_right_rms,
                "aac_left_peak": aac_left_peak,
                "left_440_stable_preburst": amplitude(pl, 440, 0.1, 0.8),
                "left_11000_stable_preburst": amplitude(pl, 11000, 0.1, 0.8),
                "left_11000_burst_1s_1p05s": amplitude(pl, 11000, 1.0, 1.05),
                "lr_difference_rms": math.sqrt(
                    sum((a - b) ** 2 for a, b in zip(pl, pr)) / len(pl)),
                "aac_right_max_abs": aac_right_peak,
                "pcm_samples": len(pl),
                "aac_decoded_samples": len(al),
            }
            one_side["checks"] = {
                "pcm_silent_channel_le_1e-7": one_side["pcm_right_max_abs"] <= 1e-7,
                "aac_silent_channel_leak_info_le_1e-3": one_side["aac_right_peak"] <= 1e-3
                                                         and one_side["aac_right_rms"] <= 1e-3,
                "stereo_not_collapsed": one_side["lr_difference_rms"] > 0.01,
                "left_tone_present": one_side["left_440_stable_preburst"] > 0.02,
            }
        g["one_sided"] = one_side
        g["checks"] = {
            "status_target_met": state.get("normalization_status") == "target_met",
            "target_met_true": state.get("target_met") is True,
            "independent_target_ok": g.get("independent_target_ok", False),
            "one_side_checks_ok": bool(one_side.get("checks") and all(one_side["checks"].values())),
        }
        return g

    def check_r09(state, artifacts, expected_samples):
        g = generic_target_check(state, expected_samples, artifacts)
        pcm, aac = resolve_final_paths(state)
        phase = {}
        if pcm and aac and pcm.is_file() and aac.is_file():
            pl, pr = tools.decode(pcm)
            al, ar = tools.decode(aac)
            max_sum = max((abs(a + b) for a, b in zip(pl, pr)), default=0.0)
            max_val = max(max(map(abs, pl), default=0.0), max(map(abs, pr), default=0.0))
            phase = {
                "pcm_max_abs_left_plus_right": max_sum,
                "pcm_max_abs_sample": max_val,
                "pcm_antiphase_residual_ratio": (max_sum / max_val) if max_val > 0 else None,
                "pcm_left_peak": max(map(abs, pl), default=0.0),
                "pcm_right_peak": max(map(abs, pr), default=0.0),
                "aac_max_abs_left_plus_right": max((abs(a + b) for a, b in zip(al, ar)), default=0.0),
                "pcm_samples": len(pl),
                "aac_decoded_samples": len(al),
                "pcm_measurement": (state.get("final_output") or {}).get("pcm_measurement"),
                "aac_measurement": (state.get("final_output") or {}).get("aac_measurement"),
            }
            phase["checks"] = {
                "pcm_antiphase_preserved": max_sum <= max(1e-6, 1e-5 * max_val),
                "pcm_samples_exact": len(pl) == expected_samples,
                "aac_decoded_samples_exact": len(al) == expected_samples,
            }
        g["antiphase"] = phase
        g["checks"] = {
            "status_target_met": state.get("normalization_status") == "target_met",
            "target_met_true": state.get("target_met") is True,
            "independent_target_ok": g.get("independent_target_ok", False),
            "phase_checks_ok": bool(phase.get("checks") and all(phase["checks"].values())),
        }
        return g

    def check_r10(state, artifacts, expected_samples):
        g = generic_target_check(state, expected_samples, artifacts)
        g["failure_reason"] = state.get("failure_reason")
        g["attempts_used"] = state.get("attempts_used")
        g["hit_max_attempts_exhausted"] = state.get("failure_reason") == "max_attempts_exhausted"
        g["used_six_attempts"] = state.get("attempts_used") == 6
        if state.get("normalization_status") == "target_met":
            g["checks"] = {
                "status_target_met": True,
                "independent_target_ok": g.get("independent_target_ok", False),
                "attempts_le_6": state.get("attempts_used", 0) <= MAX_ATTEMPTS,
                "constraints_ok": g["constraints"]["checks"]["all_attempt_constraints_ok"],
            }
        else:
            checks, last, ind = check_failure_common(state, None)
            checks["failure_reason_allowed"] = state.get("failure_reason") in (
                "max_attempts_exhausted", "gain_bound_reached_or_no_change",
                "limiter_ceiling_floor_reached")
            checks["constraints_ok"] = g["constraints"]["checks"]["all_attempt_constraints_ok"]
            g["last_attempt_pcm_measurement_independent"] = ind
            g["checks"] = checks
        return g

    # ---- run preregistered vectors ----
    run_vector("R01b_ceiling_drop_recover",
               "8s dual-mono 440Hz floor + 6kHz 5ms bursts every 2s, phase-aligned for inter-sample peak",
               "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*6000*t+1.1780972450961724)*gte(mod(t,2),1)*lt(mod(t,2),1.005)",
               "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*6000*t+1.1780972450961724)*gte(mod(t,2),1)*lt(mod(t,2),1.005)",
               8, 8 * SR, check_r01)
    run_vector("R02b_ceiling_floor_fail",
               "8s dual-mono 440Hz floor + 12kHz 45deg 5ms bursts every 2s (fs/4 +3.01dB true-peak)",
               "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*12000*t+0.7853981633974483)*gte(mod(t,2),1)*lt(mod(t,2),1.005)",
               "0.005*sin(2*PI*440*t)+0.8*sin(2*PI*12000*t+0.7853981633974483)*gte(mod(t,2),1)*lt(mod(t,2),1.005)",
               8, 8 * SR, check_r02)
    run_vector("R03b_gain_upper_fail",
               "4s dual-mono 997Hz amplitude 0.001 (-60dBFS peak), required gain > +36dB",
               "0.001*sin(2*PI*997*t)", "0.001*sin(2*PI*997*t)",
               4, 4 * SR,
               lambda s, a, n: check_gain_failure(s, a, n, GAIN_MAX_DB))
    run_vector("R04_gain_lower_fail",
               "4s dual-mono 1kHz amplitude 4.0 (float32 >0dBFS), required gain < -24dB",
               "4.0*sin(2*PI*1000*t)", "4.0*sin(2*PI*1000*t)",
               4, 4 * SR,
               lambda s, a, n: check_gain_failure(s, a, n, GAIN_MIN_DB))
    r05_expr = ("0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*"
                "gte(mod(t,2),1)*lt(mod(t,2),1.002)")
    run_vector("R05_no_dynamic_permission",
               "4s dual-mono V12 high-crest short; called native normalize_vector without any permission flag",
               r05_expr, r05_expr, 4, 4 * SR, check_r05)
    for suffix, duration in (("R06a_E01_short_0p25s", 0.25),
                             ("R06b_E02_short_0p5s", 0.5),
                             ("R06c_E03_short_1p0s", 1.0)):
        expr = "0.5*sin(2*PI*1000*t)"
        run_vector(suffix, f"{duration}s dual-mono 1kHz amplitude 0.5 (-6.02dBFS peak) short R128",
                   expr, expr, duration, round(duration * SR), check_short)
    r07_env = ("if(lt(t,0.5),t/0.5,if(lt(t,3),1,if(lt(t,4),0,"
               "if(lt(t,4.5),(t-4)/0.5,if(lt(t,6.5),1,(7-t)/0.5)))))")
    r07_expr = ("(" + r07_env + ")*(0.005*sin(2*PI*440*t)+"
                "0.8*sin(2*PI*11000*t)*gte(mod(t,0.5),0.30)*lt(mod(t,0.5),0.302))")
    run_vector("R07_fade_silence_dynamic",
               "7s dual-mono fades + 1s intentional digital silence [3,4)s + high-crest bursts",
               r07_expr, r07_expr, 7, 7 * SR, check_r07)
    run_vector("R08_one_sided",
               "6s left=V12 high-crest, right=digital 0",
               r05_expr, "0", 6, 6 * SR, check_r08)
    r09_right = ("-0.005*sin(2*PI*440*t)-0.8*sin(2*PI*11000*t)*"
                 "gte(mod(t,2),1)*lt(mod(t,2),1.002)")
    run_vector("R09_antiphase_aac_tp",
               "6s left=+V12 high-crest, right=-V12 high-crest (antiphase)",
               r05_expr, r09_right, 6, 6 * SR, check_r09)
    r10_expr = ("0.003*sin(2*PI*440*t)+0.9*sin(2*PI*11000*t)*"
                "gte(mod(t,2),1)*lt(mod(t,2),1.002)")
    run_vector("R10_attempt_stress",
               "20s dual-mono floor 0.003*440 + 0.9*11000 2ms bursts every 2s",
               r10_expr, r10_expr, 20, 20 * SR, check_r10)

    # media manifest for review synthetic media
    inventory = []
    for path in sorted(media.rglob("*")):
        if path.is_file():
            try:
                rel = str(path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
            except ValueError:
                rel = str(path)
            inventory.append({"path": rel, "bytes": path.stat().st_size,
                              "sha256": sha256_file(path)})
    dump_json(out / "media-manifest.json", inventory)
    review["finished_utc"] = now_utc()
    review["resources"] = {
        "review_script_wall_seconds": round(time.perf_counter() - tools.started, 3),
        "audit_commands": tools.serial,
        "media_files": len(inventory),
        "media_total_bytes": sum(x["bytes"] for x in inventory),
        "audit_probe02_ok": xml_ok,
    }
    dump_json(review_path, review)
    print(json.dumps({
        "run_id": options.run_id,
        "execution_errors": review["execution_errors"],
        "vectors": {k: {"mode": v.get("raw_state", {}).get("mode"),
                        "status": v.get("raw_state", {}).get("normalization_status"),
                        "attempts": v.get("raw_state", {}).get("attempts_used"),
                        "checks_all_true": all(bool(x) for x in (v.get("checks", {}).get("checks") or {}).values())
                        if isinstance(v.get("checks", {}).get("checks"), dict) else None}
                    for k, v in review["vectors"].items()},
        "audit_commands": tools.serial,
        "media_total_bytes": review["resources"]["media_total_bytes"],
    }, ensure_ascii=False, indent=2))
    return 0 if not review["execution_errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
