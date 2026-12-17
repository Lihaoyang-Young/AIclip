"""Standalone synthetic FFmpeg DSP feasibility probe; no product imports/network."""
from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
import platform
import re
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
EVIDENCE = Path(__file__).resolve().parent
SR = 48_000


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def db(value):
    return 20 * math.log10(value) if value > 0 else None


def rms(samples):
    return math.sqrt(sum(x * x for x in samples) / len(samples)) if samples else 0.0


def window(samples, begin, end):
    return samples[round(begin * SR):round(end * SR)]


def amplitude(samples, hz, begin, end):
    chunk = window(samples, begin, end)
    start = round(begin * SR)
    sine = sum(x * math.sin(2 * math.pi * hz * (i + start) / SR) for i, x in enumerate(chunk))
    cosine = sum(x * math.cos(2 * math.pi * hz * (i + start) / SR) for i, x in enumerate(chunk))
    return 2 * math.hypot(sine, cosine) / len(chunk)


def expect(condition, message):
    if not condition:
        raise AssertionError(message)


class Probe:
    def __init__(self, run_id):
        self.media = ROOT / "runtime" / "du07-preflight" / run_id
        self.out = EVIDENCE / run_id
        if self.media.exists() or self.out.exists():
            raise SystemExit("Use a new --run-id: refusing to overwrite previous evidence/media")
        self.media.mkdir(parents=True)
        self.out.mkdir(parents=True)
        (self.out / "script-snapshot.py").write_bytes(Path(__file__).read_bytes())
        for name in ("measurement-plan.md", "measurement-plan-addendum-02.md",
                     "measurement-plan-addendum-03.md"):
            (self.out / name).write_bytes((EVIDENCE / name).read_bytes())
        self.serial = 0
        self.results = {}

    def run(self, args):
        self.serial += 1
        stem = f"{self.serial:03d}-{args[0]}"
        normalized = [str(x) for x in args]
        started = datetime.now(timezone.utc).isoformat()
        proc = subprocess.run(normalized, capture_output=True, timeout=120, cwd=ROOT)
        (self.out / f"{stem}.stderr.log").write_bytes(proc.stderr)
        binary = normalized[-1] == "pipe:1"
        if not binary:
            (self.out / f"{stem}.stdout.log").write_bytes(proc.stdout)
        with (self.out / "commands.log").open("a", encoding="utf-8") as log:
            log.write(f"{started}\n{shlex.join(normalized)}\nexit={proc.returncode} "
                      f"stdout_bytes={len(proc.stdout)} stderr={stem}.stderr.log\n\n")
        with (self.out / "commands.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps({"argv": normalized, "started_utc": started,
                                  "returncode": proc.returncode, "stderr": f"{stem}.stderr.log",
                                  "stdout_bytes": len(proc.stdout)}, ensure_ascii=False) + "\n")
        if proc.returncode:
            raise RuntimeError(f"{stem}: exit {proc.returncode}; see raw stderr")
        return proc.stdout, proc.stderr

    def ff(self, *args):
        return self.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", *args])

    def tone(self, name, hz, duration, level=0.2, rate=SR):
        path = self.media / f"{name}.wav"
        self.ff("-v", "error", "-f", "lavfi", "-i",
                f"aevalsrc={level}*sin(2*PI*{hz}*t):s={rate}:d={duration}",
                "-c:a", "pcm_f32le", path)
        return path

    def filtered(self, name, inputs, graph, label="out"):
        path = self.media / f"{name}.wav"
        args = []
        for item in inputs:
            args += ["-i", item]
        self.ff("-v", "error", *args, "-filter_complex",
                graph + f";[{label}]pan=stereo|c0=c0|c1=c0[stereo]",
                "-map", "[stereo]", "-ar", str(SR), "-c:a", "pcm_f32le", path)
        return path

    def pcm(self, path, channel=0):
        raw, _ = self.ff("-v", "error", "-i", path, "-map", "0:a:0",
                         "-af", f"pan=mono|c0=c{channel}", "-ar", str(SR), "-c:a", "pcm_f32le",
                         "-f", "f32le", "pipe:1")
        data = array.array("f")
        data.frombytes(raw)
        if sys.byteorder != "little":
            data.byteswap()
        return data

    def loudness(self, path, **measured):
        expression = "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json"
        for key, value in measured.items():
            expression += f":{key}={value}"
        _, stderr = self.ff("-v", "info", "-i", path, "-af", expression, "-f", "null", "-")
        text = stderr.decode("utf-8", "replace")
        blocks = re.findall(r'\{\s*"input_i".*?\}', text, re.S)
        expect(bool(blocks), "loudnorm did not emit measurement JSON")
        return json.loads(blocks[-1])

    def case(self, name, callback):
        try:
            result = callback()
        except Exception as exc:
            self.results[name] = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
        else:
            self.results[name] = {"status": "passed_native_only", **result}
        dump(self.out / "results.json", self.results)

    def finish(self):
        inventory = []
        for path in sorted(self.media.iterdir()):
            if path.is_file():
                inventory.append({"path": str(path.relative_to(ROOT)).replace("\\", "/"),
                                  "bytes": path.stat().st_size,
                                  "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        dump(self.out / "media-manifest.json", inventory)
        failed = [name for name, result in self.results.items() if result["status"] == "failed"]
        print(json.dumps({"evidence": str(self.out), "cases": len(self.results), "failed": failed}, indent=2))
        return int(bool(failed))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True)
    options = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", options.run_id):
        raise SystemExit("run-id must be a simple safe identifier")
    p = Probe(options.run_id)
    dump(p.out / "preregistration.json", {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "plan_sha256": hashlib.sha256((EVIDENCE / "measurement-plan.md").read_bytes()).hexdigest(),
        "addendum_sha256": hashlib.sha256((EVIDENCE / "measurement-plan-addendum-02.md").read_bytes()).hexdigest(),
        "addendum03_sha256": hashlib.sha256((EVIDENCE / "measurement-plan-addendum-03.md").read_bytes()).hexdigest(),
        "vectors": [f"V{i:02d}" for i in range(1, 14)],
        "scope": "native FFmpeg/DSP only; no product acceptance or human listening",
        "python": sys.version, "platform": platform.platform(),
    })
    p.run(["git", "rev-parse", "HEAD"])
    p.run(["git", "status", "--short"])
    p.run(["ffmpeg", "-version"])
    p.run(["ffprobe", "-version"])
    base = p.tone("base-400", 400, 4)

    def v01():
        path = p.filtered("fades", [base],
                          "[0:a]afade=t=in:ss=0:ns=24000:curve=tri,"
                          "afade=t=out:ss=168000:ns=24000:curve=tri[out]")
        data = p.pcm(path)
        expect(len(data) == 192000, "fade sample count")
        rows = []
        for begin, end in [(0, .1), (.2, .3), (.4, .5), (1, 1.1),
                           (3, 3.1), (3.5, 3.6), (3.7, 3.8), (3.9, 4)]:
            reference = [
                .2 * math.sin(2 * math.pi * 400 * n / SR)
                * min(1, n / 24000) * min(1, (192000 - n) / 24000)
                for n in range(round(begin * SR), round(end * SR))
            ]
            actual, expected = rms(window(data, begin, end)), rms(reference)
            rows.append({"window": [begin, end], "rms": actual, "expected_rms": expected})
            expect(abs(actual / expected - 1) <= .01, f"fade RMS {rows[-1]}")
        return {"samples": len(data), "windows": rows, "peak": max(map(abs, data))}
    p.case("V01", v01)

    def v02():
        curves = {
            "linear": ("if(lt(t,1),0.25+0.75*t,if(lt(t,2),1-0.5*(t-1),0.5))",
                       lambda t: .25 + .75*t if t < 1 else 1-.5*(t-1) if t < 2 else .5),
            "hold": ("if(lt(t,1),0.25,if(lt(t,2),1,0.5))",
                     lambda t: .25 if t < 1 else 1 if t < 2 else .5),
            "smoothstep": ("if(lt(t,1),0.25+0.75*(3*t*t-2*t*t*t),"
                           "if(lt(t,2),1-0.5*(3*(t-1)*(t-1)-2*(t-1)*(t-1)*(t-1)),0.5))",
                           lambda t: .25+.75*(3*t*t-2*t*t*t) if t < 1 else
                           1-.5*(3*(t-1)**2-2*(t-1)**3) if t < 2 else .5),
        }
        results = {}
        for name, (expression, function) in curves.items():
            path = p.filtered("keyframes-" + name, [base], f"[0:a]aeval='val(0)*({expression})'[out]")
            data = p.pcm(path)
            rows = []
            expect(len(data) == 192000, "keyframe sample count")
            for begin, end in [(.1, .2), (.45, .55), (.8, .9), (.95, 1.05),
                               (1.45, 1.55), (1.95, 2.05), (2.5, 2.6)]:
                expected = rms([.2*math.sin(2*math.pi*400*n/SR)*function(n/SR)
                                for n in range(round(begin*SR), round(end*SR))])
                actual = rms(window(data, begin, end))
                rows.append({"window": [begin, end], "rms": actual, "expected_rms": expected})
                expect(abs(actual/expected-1) <= .01, f"{name} RMS {rows[-1]}")
            results[name] = rows
        frame = p.filtered("frame-eval-warning", [base], "[0:a]volume='if(lt(t,1),0.25,1)':eval=frame[out]")
        data = p.pcm(frame)
        first_high = next(n for n in range(45000, 50000)
                          if abs(math.sin(2*math.pi*400*n/SR)) > .9 and abs(data[n]) > .15)
        results["frame_eval_diagnostic"] = {"first_high_sample": first_high,
                                            "ideal_change_sample": SR,
                                            "delay_samples": first_high-SR,
                                            "not_sample_accurate": True}
        return results
    p.case("V02", v02)

    a = p.tone("cross-a", 400, 3)
    b = p.tone("cross-b", 1000, 3)
    def cross(curve, name, second=b):
        return p.filtered(name, [a, second], f"[0:a][1:a]acrossfade=ns=48000:c1={curve}:c2={curve}[out]")

    def v03():
        path = cross("tri", "cross-linear")
        data = p.pcm(path)
        expect(len(data) == 240000, "crossfade must be 3+3-1=5 s")
        rows = []
        for begin, end in [(1, 1.2), (2.1, 2.2), (2.45, 2.55), (2.8, 2.9), (3.5, 3.7)]:
            mid = (begin+end)/2
            first = .2 if mid < 2 else .2*(3-mid) if mid < 3 else 0
            second = 0 if mid < 2 else .2*(mid-2) if mid < 3 else .2
            row = {"window": [begin, end], "amp_400": amplitude(data, 400, begin, end),
                   "amp_1000": amplitude(data, 1000, begin, end),
                   "expected_400": first, "expected_1000": second, "rms": rms(window(data, begin, end))}
            rows.append(row)
            expect(abs(row["amp_400"]-first) <= .003 and abs(row["amp_1000"]-second) <= .003,
                   f"crossfade envelope {row}")
        return {"samples": len(data), "windows": rows}
    p.case("V03", v03)

    def v04():
        data = p.pcm(cross("qsin", "cross-equal-power"))
        coherent = p.pcm(cross("qsin", "cross-coherent", a))
        baseline = .2/math.sqrt(2)
        middle = rms(window(data, 2.45, 2.55))
        coherent_middle = rms(window(coherent, 2.45, 2.55))
        expect(abs(middle/baseline-1) <= .02, "uncorrelated equal-power middle")
        expect(abs(coherent_middle/baseline-math.sqrt(2)) <= .02, "coherent +3 dB demonstration")
        return {"uncorrelated_middle_rms": middle, "baseline_rms": baseline,
                "coherent_middle_rms": coherent_middle, "coherent_gain_db": db(coherent_middle/baseline),
                "samples": len(data), "limitation": "Correlated/phase-inverted audio needs listening; no universal no-cancellation claim."}
    p.case("V04", v04)

    def v05():
        source = p.media / "jl-source.wav"
        p.ff("-v", "error", "-f", "lavfi", "-i",
             "aevalsrc='0.2*sin(2*PI*if(lt(t,1),1600,if(lt(t,4),1000,2000))*t)':s=48000:d=5",
             "-c:a", "pcm_f32le", source)
        j = p.filtered("j-stem", [source],
                       "[0:a]atrim=start=1:end=4,asetpts=PTS-STARTPTS,"
                       "adelay=48000S:all=1,apad=whole_len=240000,atrim=end_sample=240000[out]")
        l = p.filtered("l-stem", [a], "[0:a]apad=whole_len=240000,atrim=end_sample=240000[out]")
        mixed = p.filtered("jl-mix", [j, l], "[0:a][1:a]amix=inputs=2:normalize=0:duration=longest[out]")
        jd, ld, data = p.pcm(j), p.pcm(l), p.pcm(mixed)
        expect(len(jd) == len(ld) == len(data) == 240000, "J/L sample duration")
        expect(max(map(abs, jd[:48000])) < 1e-8 and max(map(abs, jd[192000:])) < 1e-8,
               "J pre/post range leaked")
        expect(max(map(abs, ld[144000:])) < 1e-8, "L post range leaked")
        onset = next(n for n, x in enumerate(jd) if abs(x) > 1e-6)
        last = max(n for n, x in enumerate(jd) if abs(x) > 1e-6)
        expect(abs(onset-48000) <= 2 and abs(last-191999) <= 2, "J boundary sample accuracy")
        rows = []
        for begin, end in [(.5, .7), (1.2, 1.4), (2.5, 2.7), (3.5, 3.7), (4.2, 4.4)]:
            row = {"window": [begin, end], "amp_400": amplitude(data, 400, begin, end),
                   "amp_1000": amplitude(data, 1000, begin, end),
                   "unexpected_1600": amplitude(data, 1600, begin, end),
                   "unexpected_2000": amplitude(data, 2000, begin, end)}
            rows.append(row)
            expect(abs(row["amp_400"]-(.2 if begin < 3 else 0)) < .003, f"L envelope {row}")
            expect(abs(row["amp_1000"]-(.2 if 1 <= begin < 4 else 0)) < .003, f"J envelope {row}")
            expect(max(row["unexpected_1600"], row["unexpected_2000"]) < .003, "source trim leaked")
        cue = {"source_us": [1200000, 1600000], "audio_source_in_us": 1000000,
               "audio_timeline_start_us": 1000000, "mapped_timeline_us": [1200000, 1600000],
               "video_timeline_start_us": 2000000, "video_anchored_wrong_us": [2200000, 2600000]}
        return {"onset_sample": onset, "last_nonzero_sample": last, "visual_cut_us": 2000000,
                "j_lead_us": 1000000, "l_tail_us": 1000000, "windows": rows,
                "subtitle_arithmetic_only_not_product_test": cue}
    p.case("V05", v05)

    def v06():
        music = p.tone("duck-music", 400, 10, .12)
        control = p.media / "duck-control.wav"
        p.ff("-v", "error", "-f", "lavfi", "-i",
             "aevalsrc='0.2*sin(2*PI*1000*t)*(gte(t,2)*lt(t,4)+gte(t,6)*lt(t,8))':s=48000:d=10",
             "-c:a", "pcm_f32le", control)
        ducked = p.filtered("ducked-music", [music, control],
                            "[0:a]apad=pad_len=48000[music];[1:a]apad=pad_len=48000[control];"
                            "[music][control]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=250:"
                            "knee=1:makeup=1:level_sc=1:detection=rms:link=maximum,"
                            "atrim=end_sample=480000[out]")
        mixed = p.filtered("duck-mix", [ducked, control],
                           "[1:a]pan=stereo|c0=c0|c1=c0[control];"
                           "[0:a][control]amix=inputs=2:normalize=0:duration=longest[out]")
        music_data, data = p.pcm(ducked), p.pcm(mixed)
        rows = []
        for begin, end, active in [(1, 1.5, False), (3, 3.5, True), (5, 5.5, False),
                                   (7, 7.5, True), (9, 9.5, False)]:
            music_amp = amplitude(data, 400, begin, end)
            voice_amp = amplitude(data, 1000, begin, end)
            reduction = db(music_amp/.12)
            row = {"window": [begin, end], "music_amp": music_amp, "voice_amp": voice_amp,
                   "music_gain_db": reduction, "voice_gain_db": db(voice_amp/.2) if active else None}
            rows.append(row)
        dump(p.out / "duck-windows.json", {"music_samples": len(music_data),
                                          "mixed_samples": len(data), "windows": rows})
        expect(len(music_data) == len(data) == 480000, "ducking input EOF lost tail samples")
        for row in rows:
            active = row["voice_gain_db"] is not None
            reduction = row["music_gain_db"]
            if active:
                expect(-22 <= reduction <= -10, f"ducking gain {row}")
                expect(abs(row["voice_gain_db"]) <= .2, f"dialogue was attenuated {row}")
            else:
                expect(abs(reduction) <= .5, f"ducking recovery {row}")
        envelope = [{"start_s": i/10, "rms": rms(window(music_data, i/10, (i+1)/10)),
                     "amp_400": amplitude(music_data, 400, i/10, (i+1)/10)}
                    for i in range(100)]
        dump(p.out / "duck-envelope-100ms.json", envelope)
        expect(abs(db(envelope[-1]["amp_400"]/.12)) <= .5, "ducking silently lost tail")
        return {"windows": rows, "samples": len(data), "parameters": {
            "threshold": .02, "ratio": 8, "attack_ms": 20, "release_ms": 250,
            "knee": 1, "makeup": 1, "detection": "rms", "level_sc": 1}}
    p.case("V06", v06)

    def v07():
        source = p.media / "norm-input.wav"
        p.ff("-v", "error", "-f", "lavfi", "-i",
             "aevalsrc='0.025*sin(2*PI*440*t)+0.015*sin(2*PI*1000*t)':s=48000:d=20",
             "-af", "pan=stereo|c0=c0|c1=c0", "-c:a", "pcm_f32le", source)
        first = p.loudness(source)
        dump(p.out / "loudnorm-pass1.json", first)
        expect(all(math.isfinite(float(first[key])) for key in
                   ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")),
               "non-finite first pass")
        expression = ("loudnorm=I=-16:TP=-1.5:LRA=11:linear=true:print_format=json"
                      f":measured_I={first['input_i']}:measured_TP={first['input_tp']}"
                      f":measured_LRA={first['input_lra']}:measured_thresh={first['input_thresh']}"
                      f":offset={first['target_offset']}")
        output = p.media / "normalized.wav"
        _, second_stderr = p.ff("-v", "info", "-i", source, "-af", expression,
                                "-ar", str(SR), "-ac", "2", "-c:a", "pcm_f32le", output)
        blocks = re.findall(r'\{\s*"input_i".*?\}', second_stderr.decode("utf-8", "replace"), re.S)
        dump(p.out / "loudnorm-pass2.json", json.loads(blocks[-1]))
        pcm_measurement = p.loudness(output)
        dump(p.out / "loudnorm-pcm-remeasure.json", pcm_measurement)
        aac = p.media / "normalized.m4a"
        p.ff("-v", "error", "-i", output, "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), aac)
        aac_measurement = p.loudness(aac)
        dump(p.out / "loudnorm-aac-remeasure.json", aac_measurement)
        for measured, tolerance in [(pcm_measurement, .3), (aac_measurement, .5)]:
            expect(abs(float(measured["input_i"])+16) <= tolerance, f"loudness {measured}")
            expect(float(measured["input_tp"]) <= -1.0, f"true peak {measured}")
        data = p.pcm(output)
        decoded = p.pcm(aac)
        expect(len(data) == 20*SR, "normalization changed PCM length")
        p.ff("-v", "error", "-xerror", "-i", aac, "-f", "null", "-")
        return {"input": first, "pcm_remeasure": pcm_measurement, "aac_remeasure": aac_measurement,
                "pcm_samples": len(data), "aac_decoded_samples": len(decoded),
                "pcm_peak": max(map(abs, data)), "aac_peak": max(map(abs, decoded))}
    p.case("V07", v07)

    def v08():
        silence = p.media / "silence.wav"
        p.ff("-v", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
             "-t", "4", "-c:a", "pcm_f32le", silence)
        low = p.tone("below-gate", 400, 4, 10**(-90/20))
        rows = {}
        for name, path in [("silence", silence), ("below_gate", low)]:
            measured = p.loudness(path)
            data = p.pcm(path)
            expect(not math.isfinite(float(measured["input_i"])), "gate unexpectedly measurable")
            if name == "silence":
                expect(max(map(abs, data)) <= 1e-8 and rms(data) <= 1e-8, "silence not silent")
            rows[name] = {"loudness": measured, "action": "silence_or_below_gate; bypass normalization",
                          "peak": max(map(abs, data)), "rms": rms(data)}
        return rows
    p.case("V08", v08)

    def v09():
        rows = []
        for rate in [32000, 44100, 48000, 96000]:
            source = p.tone(f"sample-rate-{rate}", 400, .7, rate=rate)
            output = p.filtered(f"resample-{rate}", [source],
                                "[0:a]atrim=start=0.1:end=0.6,asetpts=PTS-STARTPTS,"
                                "aresample=48000,apad=whole_len=24000,atrim=end_sample=24000,"
                                "adelay=5926S:all=1,apad=whole_len=48000,atrim=end_sample=48000[out]")
            data = p.pcm(output)
            amp = amplitude(data, 400, .2, .4)
            onset = next(n for n, x in enumerate(data) if abs(x) > 1e-6)
            last = max(n for n, x in enumerate(data) if abs(x) > 1e-6)
            row = {"input_rate": rate, "samples": len(data), "amp_400": amp,
                   "onset_sample": onset, "last_nonzero_sample": last, "expected_range": [5926, 29926]}
            rows.append(row)
            expect(len(data) == 48000 and abs(amp/.2-1) <= .005, f"resample amplitude/length {row}")
            expect(abs(onset-5926) <= 2 and abs(last-29925) <= 2, f"resample boundary {row}")
            expect(max(map(abs, data[:5926])) <= 1e-8 and max(map(abs, data[29926:])) <= 1e-8,
                   f"resample escaped selected output interval {rate}")
        # Mixed-rate sources must meet at the same canonical sample rate, not only pass individually.
        output = p.filtered("mixed-rates", [p.media / "sample-rate-44100.wav",
                                            p.media / "sample-rate-32000.wav"],
                            "[0:a]aresample=48000[a];[1:a]aresample=48000[b];"
                            "[a][b]amix=inputs=2:normalize=0[out]")
        data = p.pcm(output)
        expect(len(data) == 33600 and abs(amplitude(data, 400, .2, .4)-.4) < .003,
               "mixed-rate summation")
        return {"individual": rows, "mixed_samples": len(data), "mixed_amp_400": amplitude(data, 400, .2, .4)}
    p.case("V09", v09)

    def v10():
        source = p.tone("overload-source", 400, 2, .8)
        output = p.filtered("limited", [source, source, source],
                            "[0:a][1:a][2:a]amix=inputs=3:normalize=0:duration=longest,"
                            "alimiter=limit=0.95:level=0:latency=1[out]")
        data = p.pcm(output)
        peak = max(map(abs, data))
        min_rms = min(rms(window(data, i/100, (i+1)/100)) for i in range(200))
        expect(len(data) == 96000, "limiter latency changed duration")
        expect(peak <= .951 and peak > .94, "limiter peak control")
        expect(min_rms > .2, "limiter introduced a silent window")
        return {"samples": len(data), "unlimited_analytic_peak": 2.4, "peak": peak,
                "peak_dbfs": db(peak), "minimum_10ms_rms": min_rms,
                "limitation": "sample peak only; not AAC true-peak proof"}
    p.case("V10", v10)

    def v11():
        silent_video = p.media / "video-no-audio.mp4"
        p.ff("-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=160x90:r=30:d=1",
             "-an", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", silent_video)
        raw, _ = p.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", silent_video])
        before = json.loads(raw)
        expect(not any(s["codec_type"] == "audio" for s in before["streams"]), "input had audio")
        output = p.media / "video-silence-added.mp4"
        p.ff("-v", "error", "-i", silent_video, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
             "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
             "-b:a", "192k", "-t", "1", output)
        raw, _ = p.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", output])
        after = json.loads(raw)
        audio = next(s for s in after["streams"] if s["codec_type"] == "audio")
        data = p.pcm(output)
        expect(audio["sample_rate"] == "48000" and audio["channels"] == 2, "silent output format")
        expect(max(map(abs, data)) <= 1e-8 and rms(data) <= 1e-8, "silent mux was not silent")
        expect(abs(float(after["format"]["duration"])-1) <= 1/SR, "silent mux duration")
        p.ff("-v", "error", "-xerror", "-i", output, "-f", "null", "-")
        dump(p.out / "silent-input-probe.json", before)
        dump(p.out / "silent-output-probe.json", after)
        return {"decoded_samples_including_aac_padding": len(data), "peak": max(map(abs, data)),
                "rms": rms(data), "output_duration_s": float(after["format"]["duration"]),
                "sample_rate": audio["sample_rate"], "channels": audio["channels"]}
    p.case("V11", v11)

    def v12():
        source = p.media / "high-crest-input.wav"
        p.ff("-v", "error", "-f", "lavfi", "-i",
             "aevalsrc='0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*"
             "gte(mod(t,2),1)*lt(mod(t,2),1.002)':s=48000:d=20",
             "-af", "pan=stereo|c0=c0|c1=c0", "-c:a", "pcm_f32le", source)
        first = p.loudness(source)
        dump(p.out / "high-crest-pass1.json", first)
        results = {}
        failures = []
        for target_tp in [-1.5, -3.0]:
            name = f"high-crest-tp{abs(target_tp):.1f}"
            expression = (f"loudnorm=I=-16:TP={target_tp}:LRA=11:linear=true:print_format=json"
                          f":measured_I={first['input_i']}:measured_TP={first['input_tp']}"
                          f":measured_LRA={first['input_lra']}:measured_thresh={first['input_thresh']}"
                          f":offset={first['target_offset']}")
            output = p.media / f"{name}.wav"
            _, stderr = p.ff("-v", "info", "-i", source, "-af", expression,
                             "-ar", str(SR), "-ac", "2", "-c:a", "pcm_f32le", output)
            blocks = re.findall(r'\{\s*"input_i".*?\}', stderr.decode("utf-8", "replace"), re.S)
            second = json.loads(blocks[-1])
            pcm_measurement = p.loudness(output)
            aac = p.media / f"{name}.m4a"
            p.ff("-v", "error", "-i", output, "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), aac)
            aac_measurement = p.loudness(aac)
            checks = {
                "pcm_i": abs(float(pcm_measurement["input_i"])+16) <= .3,
                "aac_i": abs(float(aac_measurement["input_i"])+16) <= .5,
                "pcm_tp": float(pcm_measurement["input_tp"]) <= target_tp+.1,
                "aac_tp": float(aac_measurement["input_tp"]) <= -1.0,
            }
            results[name] = {"target_tp": target_tp, "pass2": second,
                             "pcm_remeasure": pcm_measurement, "aac_remeasure": aac_measurement,
                             "checks": checks}
            failures += [f"{name}:{key}" for key, passed in checks.items() if not passed]
            dump(p.out / "high-crest-results.json", results)
        expect(not failures, f"High-crest preset failures: {failures}; all metrics in high-crest-results.json")
        return results
    p.case("V12", v12)

    def v13():
        source = p.media / "stereo-separated.wav"
        p.ff("-v", "error", "-f", "lavfi", "-i",
             "aevalsrc='0.2*sin(2*PI*400*t)|0.1*sin(2*PI*1000*t)':s=48000:d=4:c=stereo",
             "-c:a", "pcm_f32le", source)
        output = p.media / "stereo-keyframes.wav"
        p.ff("-v", "error", "-i", source, "-af",
             "aeval=exprs='val(ch)*if(lt(t,1),0.25+0.75*t,1)':c=same",
             "-c:a", "pcm_f32le", output)
        left, right = p.pcm(output), p.pcm(output, channel=1)
        row = {"samples_left": len(left), "samples_right": len(right),
               "left_400": amplitude(left, 400, .45, .55), "right_1000": amplitude(right, 1000, .45, .55),
               "leak_window_s": [2, 2.2],
               "left_1000_leak": amplitude(left, 1000, 2, 2.2),
               "right_400_leak": amplitude(right, 400, 2, 2.2),
               "left_max_reference_error": max(abs(x-.2*math.sin(2*math.pi*400*n/SR)
                                                    *(.25+.75*n/SR if n < SR else 1))
                                                for n, x in enumerate(left)),
               "right_max_reference_error": max(abs(x-.1*math.sin(2*math.pi*1000*n/SR)
                                                     *(.25+.75*n/SR if n < SR else 1))
                                                 for n, x in enumerate(right))}
        dump(p.out / "stereo-keyframes-results.json", row)
        expect(len(left) == len(right) == 192000, "stereo sample duration")
        expect(abs(row["left_400"]-.125) <= .003 and abs(row["right_1000"]-.0625) <= .003,
               "stereo envelope")
        expect(row["left_1000_leak"] <= 1e-6 and row["right_400_leak"] <= 1e-6, "stereo channel leak")
        expect(row["left_max_reference_error"] <= 1e-7 and row["right_max_reference_error"] <= 1e-7,
               "stereo sample reference mismatch")
        return row
    p.case("V13", v13)
    return p.finish()


if __name__ == "__main__":
    raise SystemExit(main())
