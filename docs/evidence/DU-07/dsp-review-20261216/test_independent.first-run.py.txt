"""Independent DSP review: real synthetic media; hooks coordinate faults only.

No product or existing test is edited. Red assertions are retained as findings.
All created media/output targets are under this review's runtime basetemp.
"""
from __future__ import annotations

import array
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import threading
import time
import wave

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from server import audio_dsp as dsp

EVIDENCE = Path(__file__).resolve().parent
CONFIG = dsp.NormalizationConfig(mode="normalize")


def emit(name, **data):
    (EVIDENCE / f"{name}.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )


def run(argv):
    p = subprocess.run(argv, capture_output=True, timeout=180)
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")[-2000:]
    return p


def make(path, seconds=1, channels=2, rate=48000, expr="0.1*sin(2*PI*440*t)"):
    path.parent.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-y",
         "-f", "lavfi", "-i", f"aevalsrc={expr}:s={rate}:d={seconds}",
         "-ac", str(channels), "-c:a", "pcm_f32le", "-f", "wav", str(path)])
    return path


def setup(tmp_path):
    source = make(tmp_path / "input.wav")
    work = tmp_path / "work"
    work.mkdir()
    pcm, aac = work / "normalized.wav", work / "normalized.m4a"
    pcm.write_bytes(b"last-good-pcm")
    aac.write_bytes(b"last-good-aac")
    return source, work, pcm, aac


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def no_staging(work):
    return not list(work.glob(".audio-dsp-*"))


def test_locked_second_destination_preserves_both_previous_outputs(tmp_path):
    source, work, pcm, aac = setup(tmp_path)
    error = None
    # On Windows an ordinary open handle denies FILE_SHARE_DELETE: real OS fault.
    with aac.open("rb") as held:
        try:
            result = dsp.normalize_audio(source, work, CONFIG)
        except dsp.AudioDspError as e:
            error = e.code
    facts = dict(error=error, pcm_unchanged=pcm.read_bytes() == b"last-good-pcm",
                 aac_unchanged=aac.read_bytes() == b"last-good-aac",
                 pcm_bytes=pcm.stat().st_size, aac_bytes=aac.stat().st_size,
                 staging_cleaned=no_staging(work))
    emit("I01-second-output-lock", **facts)
    assert error == "publish_failed"
    assert facts["pcm_unchanged"] and facts["aac_unchanged"], facts


def test_locked_first_destination_leaves_previous_outputs_unchanged(tmp_path):
    source, work, pcm, aac = setup(tmp_path)
    with pcm.open("rb"):
        with pytest.raises(dsp.AudioDspError) as exc:
            dsp.normalize_audio(source, work, CONFIG)
    facts = dict(error=exc.value.code, pcm_unchanged=pcm.read_bytes() == b"last-good-pcm",
                 aac_unchanged=aac.read_bytes() == b"last-good-aac",
                 staging_cleaned=no_staging(work))
    emit("I02-first-output-lock", **facts)
    assert all(facts[k] for k in ("pcm_unchanged", "aac_unchanged", "staging_cleaned"))


def test_cancel_between_pair_replacements_does_not_publish_success(tmp_path, monkeypatch):
    source, work, pcm, aac = setup(tmp_path)
    cancel = threading.Event()
    replace = os.replace
    replaced = []

    def coordinated_replace(src, dst):
        replace(src, dst)
        replaced.append(Path(dst).name)
        if Path(dst) == pcm:
            cancel.set()

    monkeypatch.setattr(dsp.os, "replace", coordinated_replace)
    result, error = None, None
    try:
        result = dsp.normalize_audio(source, work, CONFIG, cancel_event=cancel)
    except dsp.AudioDspError as e:
        error = e.code
    facts = dict(error=error, cancel_set=cancel.is_set(), replaced=replaced,
                 returned_status=result.status if result else None,
                 published=result.outputs_published if result else None,
                 pcm_unchanged=pcm.read_bytes() == b"last-good-pcm",
                 aac_unchanged=aac.read_bytes() == b"last-good-aac")
    emit("I03-cancel-publication", **facts)
    assert not result or not result.outputs_published, facts


@pytest.mark.parametrize("kind", ["cancel", "timeout"])
def test_two_live_comparison_children_are_reaped(tmp_path, monkeypatch, kind):
    source, work, pcm, aac = setup(tmp_path)
    event = threading.Event()
    original = dsp._ExecutionContext.open_stream
    children, triggered = [], []
    baseline = {t.ident for t in threading.enumerate()}

    def open_stream(ctx, stage, program, args):
        stream = original(ctx, stage, program, args)
        children.append((stage, stream))
        if stage == "compare_linear_output":
            triggered.append(stage)
            if kind == "cancel":
                event.set()
            else:
                ctx.deadline = time.perf_counter() - 1
        return stream

    monkeypatch.setattr(dsp._ExecutionContext, "open_stream", open_stream)
    cls = dsp.AudioDspCancelled if kind == "cancel" else dsp.AudioDspTimeout
    with pytest.raises(cls):
        dsp.normalize_audio(source, work, CONFIG, cancel_event=event)
    facts = dict(triggered=triggered,
                 children=[dict(stage=s, pid=p._proc.pid, rc=p._proc.poll(),
                                stdout_thread_alive=p._stdout_thread.is_alive(),
                                stderr_thread_alive=p._stderr_thread.is_alive())
                           for s, p in children],
                 pcm_unchanged=pcm.read_bytes() == b"last-good-pcm",
                 aac_unchanged=aac.read_bytes() == b"last-good-aac",
                 staging_cleaned=no_staging(work),
                 extra_threads=[t.name for t in threading.enumerate()
                                if t.ident not in baseline])
    emit("I04-two-children-" + kind, **facts)
    assert triggered == ["compare_linear_output"]
    assert all(c["rc"] is not None and not c["stdout_thread_alive"]
               and not c["stderr_thread_alive"] for c in facts["children"])
    assert facts["pcm_unchanged"] and facts["aac_unchanged"] and facts["staging_cleaned"]


def test_cancellation_during_actual_render_reaps_child_and_cleans(tmp_path, monkeypatch):
    source = make(tmp_path / "input.wav", seconds=60)
    work = tmp_path / "work"
    work.mkdir()
    (work / "normalized.wav").write_bytes(b"old")
    event, opened, triggered = threading.Event(), [], []
    popen = subprocess.Popen
    tool = dsp._ExecutionContext.run_tool
    timers = []

    def track(*args, **kwargs):
        p = popen(*args, **kwargs)
        opened.append(p)
        return p

    def run_tool(ctx, stage, program, args):
        if stage.startswith("render_attempt"):
            triggered.append(stage)
            timer = threading.Timer(0.05, event.set)
            timer.start()
            timers.append(timer)
        return tool(ctx, stage, program, args)

    monkeypatch.setattr(dsp.subprocess, "Popen", track)
    monkeypatch.setattr(dsp._ExecutionContext, "run_tool", run_tool)
    try:
        with pytest.raises(dsp.AudioDspCancelled):
            dsp.normalize_audio(source, work, CONFIG, cancel_event=event)
    finally:
        for t in timers:
            t.cancel()
            t.join()
    facts = dict(triggered=triggered, children=[dict(pid=p.pid, rc=p.poll()) for p in opened],
                 staging_cleaned=no_staging(work),
                 old_unchanged=(work / "normalized.wav").read_bytes() == b"old")
    emit("I05-render-cancel", **facts)
    assert triggered and all(c["rc"] is not None for c in facts["children"])
    assert facts["staging_cleaned"] and facts["old_unchanged"]


def test_source_replacement_cannot_publish_under_old_input_digest(tmp_path, monkeypatch):
    source, work, pcm, aac = setup(tmp_path)
    replacement = make(tmp_path / "replacement.wav", expr="0.1*sin(2*PI*1000*t)")
    old_sha = sha(source)
    original = dsp._ExecutionContext.run_tool
    swapped = []

    def run_tool(ctx, stage, program, args):
        value = original(ctx, stage, program, args)
        if stage == "measure_input":
            os.replace(replacement, source)
            swapped.append(stage)
        return value

    monkeypatch.setattr(dsp._ExecutionContext, "run_tool", run_tool)
    result = dsp.normalize_audio(source, work, CONFIG)
    facts = dict(swapped=swapped, old_sha=old_sha, current_source_sha=sha(source),
                 reported_sha=result.input_sha256, status=result.status,
                 published=result.outputs_published,
                 linear=result.dynamic_processing.get("linear_verification"),
                 staging_cleaned=no_staging(work))
    emit("I06-input-identity-race", **facts)
    assert not result.outputs_published or result.input_sha256 == sha(source), facts


def test_source_growth_is_stopped_before_exceeding_reserved_disk_budget(tmp_path, monkeypatch):
    source, work, pcm, aac = setup(tmp_path)
    replacement = make(tmp_path / "longer.wav", seconds=30)
    original = dsp._ExecutionContext.run_tool
    sizes = []
    quota = dsp.estimate_work_bytes(48000) + pcm.stat().st_size + aac.stat().st_size + 4096

    def run_tool(ctx, stage, program, args):
        if stage == "render_attempt_1":
            os.replace(replacement, source)
        value = original(ctx, stage, program, args)
        if stage == "render_attempt_1":
            sizes.append(sum(p.stat().st_size for p in work.rglob("*") if p.is_file()))
        return value

    monkeypatch.setattr(dsp._ExecutionContext, "run_tool", run_tool)
    with pytest.raises(dsp.AudioDspResourceError) as exc:
        dsp.normalize_audio(source, work, CONFIG, quota_bytes=quota, expected_samples=48000)
    facts = dict(error=exc.value.code, quota=quota, observed_bytes_after_render=sizes,
                 old_pcm_unchanged=pcm.read_bytes() == b"last-good-pcm",
                 old_aac_unchanged=aac.read_bytes() == b"last-good-aac",
                 staging_cleaned=no_staging(work))
    emit("I07-source-growth-quota", **facts)
    assert sizes and max(sizes) <= quota, facts


def test_initial_output_symlink_is_rejected(tmp_path):
    source, work, pcm, aac = setup(tmp_path)
    outside = tmp_path / "outside.wav"
    outside.write_bytes(b"outside-kept")
    link = work / "link.wav"
    try:
        link.symlink_to(outside)
    except OSError as e:
        emit("I08-initial-symlink", not_run=str(type(e).__name__), winerror=e.winerror)
        pytest.skip("OS does not permit symlink creation in this environment")
    with pytest.raises(dsp.AudioDspValidationError) as exc:
        dsp.normalize_audio(source, work, CONFIG, output_pcm_path=link)
    emit("I08-initial-symlink", error=exc.value.code, outside_unchanged=outside.read_bytes() == b"outside-kept")
    assert exc.value.code == "invalid_output_path" and outside.read_bytes() == b"outside-kept"


def test_parent_retarget_before_publication_cannot_write_outside_workdir(tmp_path, monkeypatch):
    source, work, pcm, aac = setup(tmp_path)
    subdir, outside = work / "dest", tmp_path / "outside"
    subdir.mkdir()
    outside.mkdir()
    probe = work / "symlink-probe"
    try:
        probe.symlink_to(outside, target_is_directory=True)
        probe.unlink()
    except OSError as e:
        emit("I09-parent-symlink-race", not_run=str(type(e).__name__), winerror=e.winerror)
        pytest.skip("OS does not permit symlink creation in this environment")
    original = dsp._publish_pair

    def publish(ctx, stage_pcm, stage_aac, out_pcm, out_aac):
        subdir.rename(work / "original-dest")
        subdir.symlink_to(outside, target_is_directory=True)
        return original(ctx, stage_pcm, stage_aac, out_pcm, out_aac)

    monkeypatch.setattr(dsp, "_publish_pair", publish)
    result, error = None, None
    try:
        result = dsp.normalize_audio(source, work, CONFIG, output_pcm_path=subdir / "result.wav",
                                     output_aac_path=subdir / "result.m4a")
    except dsp.AudioDspError as e:
        error = e.code
    names = [p.name for p in outside.iterdir()]
    emit("I09-parent-symlink-race", error=error, outside_files=names,
         status=result.status if result else None)
    assert names == [], names


@pytest.mark.parametrize("samples,expr", [(4800, "0.5*sin(2*PI*997*t)"),
                                         (19199, "0.5*sin(2*PI*997*t)"),
                                         (19200, "0.5*sin(2*PI*997*t)"),
                                         (4800, "0"), (12000, "0")])
def test_independent_short_boundary_and_silence(tmp_path, samples, expr):
    source = make(tmp_path / "input.wav", seconds=samples / 48000, expr=expr)
    work = tmp_path / "work"
    work.mkdir()
    result = dsp.normalize_audio(source, work, CONFIG, expected_samples=samples)
    data = json.loads(result.to_json(), parse_constant=lambda x: pytest.fail(x))
    emit(f"I10-short-{samples}-{'silence' if expr == '0' else 'audible'}", result=data)
    assert result.input_samples == samples
    if expr == "0":
        assert result.status == "silence_or_below_gate" and not result.target_met
        assert result.outputs_published and result.final_output["pcm_stream_sha256"] == result.canonical_input_pcm_sha256
    elif samples < 19200:
        assert result.status == "unmeasurable_too_short" and not result.outputs_published
    else:
        assert result.target_met and result.output_pcm_samples == samples


@pytest.mark.parametrize("channels,rate", [(1, 22050), (2, 88200)])
def test_independent_channel_rate_and_strict_public_json(tmp_path, channels, rate):
    source = make(tmp_path / "review-only.wav", seconds=1, channels=channels, rate=rate)
    work = tmp_path / "work"
    work.mkdir()
    result = dsp.normalize_audio(source, work, CONFIG, expected_samples=48000)
    text = result.to_json()
    data = json.loads(text, parse_constant=lambda x: pytest.fail(x))
    emit(f"I11-channel-{channels}-{rate}", result=data)
    assert str(tmp_path) not in text and "stderr" not in data
    assert result.target_met and result.output_pcm_samples == result.output_aac_decoded_samples == 48000
    raw = run(["ffmpeg", "-v", "error", "-f", "wav", "-i", str(result.pcm_output),
               "-f", "f32le", "-c:a", "pcm_f32le", "pipe:1"]).stdout
    values = array.array("f")
    values.frombytes(raw)
    if channels == 1:
        assert max(abs(a-b) for a, b in zip(values[::2], values[1::2])) < 1e-6


def test_huge_integer_validation_is_typed_and_public_safe():
    errors = []
    for call in (lambda: dsp.NormalizationConfig(target_i_lufs=10**1000),
                 lambda: dsp._validate_timeout(10**1000),
                 lambda: dsp.GainKeyframe(0, 10**1000)):
        try:
            call()
        except Exception as e:
            errors.append(dict(type=type(e).__name__, code=getattr(e, "code", None), message=str(e)))
    emit("I12-huge-integer", errors=errors)
    assert len(errors) == 3 and all(e["type"] == "AudioDspValidationError" for e in errors), errors


def test_all_subprocess_captures_respect_fixed_diagnostic_buffer(tmp_path, monkeypatch):
    source = tmp_path / "metadata.wav"
    # Small audible input + large synthetic RIFF INFO text. No private metadata.
    n = 12000
    pcm = b"".join(struct.pack("<hh", int(10000 * math.sin(2*math.pi*997*i/48000)),
                              int(10000 * math.sin(2*math.pi*997*i/48000))) for i in range(n))
    with wave.open(str(source), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(48000)
        f.writeframes(pcm)
    comment = b"review-synthetic-only-" + b"x" * (1024*1024) + b"\0"
    if len(comment) % 2:
        comment += b"\0"
    payload = b"INFOICMT" + struct.pack("<I", len(comment)) + comment
    with source.open("r+b") as f:
        f.seek(0, 2)
        f.write(b"LIST" + struct.pack("<I", len(payload)) + payload)
        length = f.tell()
        f.seek(4)
        f.write(struct.pack("<I", length - 8))
    work = tmp_path / "work"
    work.mkdir()
    original = dsp._ExecutionContext.run_tool
    captures = []

    def run_tool(ctx, stage, program, args):
        value = original(ctx, stage, program, args)
        captures.append(dict(stage=stage, stdout_bytes=len(value.stdout), stderr_bytes=len(value.stderr)))
        return value

    monkeypatch.setattr(dsp._ExecutionContext, "run_tool", run_tool)
    result = dsp.normalize_audio(source, work, CONFIG)
    emit("I13-unbounded-tool-capture", captures=captures, status=result.status,
         configured_stderr_cap=dsp.MAX_STDERR_CAPTURE_BYTES, input_bytes=source.stat().st_size)
    assert all(c["stderr_bytes"] <= dsp.MAX_STDERR_CAPTURE_BYTES for c in captures), captures


def test_medium_signal_resource_measurement(tmp_path, monkeypatch):
    source = make(tmp_path / "medium.wav", seconds=120, expr="0.03*sin(2*PI*440*t)")
    work = tmp_path / "work"
    work.mkdir()
    original = subprocess.Popen
    active, lock, stop = [], threading.Lock(), threading.Event()
    samples = []

    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]

    def rss(pid):
        h = kernel.OpenProcess(0x410, 0, pid)
        if not h:
            return 0
        try:
            c = Counters()
            c.cb = ctypes.sizeof(c)
            return c.WorkingSetSize if psapi.GetProcessMemoryInfo(h, ctypes.byref(c), c.cb) else 0
        finally:
            kernel.CloseHandle(h)

    def track(*args, **kwargs):
        p = original(*args, **kwargs)
        with lock:
            active.append(p)
        return p

    def sample():
        while not stop.wait(0.02):
            with lock:
                running = [p for p in active if p.poll() is None]
            files = list(work.glob(".audio-dsp-*/attempt-*"))
            sizes = []
            for p in files:
                try:
                    sizes.append(p.stat().st_size)
                except OSError:
                    pass
            samples.append(dict(parent_rss=rss(os.getpid()),
                                children_rss=sum(rss(p.pid) for p in running),
                                subprocesses=len(running), files=len(sizes), bytes=sum(sizes)))

    monkeypatch.setattr(dsp.subprocess, "Popen", track)
    monitor = threading.Thread(target=sample)
    monitor.start()
    start = time.perf_counter()
    try:
        result = dsp.normalize_audio(source, work, CONFIG, timeout_s=300)
    finally:
        stop.set()
        monitor.join()
    facts = dict(seconds=120, frames=5760000, wall_seconds=time.perf_counter()-start,
                 resource=result.diagnostics["resource"], status=result.status,
                 observed_parent_rss_peak=max(s["parent_rss"] for s in samples),
                 observed_children_rss_peak=max(s["children_rss"] for s in samples),
                 observed_combined_rss_peak=max(s["parent_rss"]+s["children_rss"] for s in samples),
                 observed_concurrent_children=max(s["subprocesses"] for s in samples),
                 observed_staging_files_peak=max(s["files"] for s in samples),
                 observed_staging_bytes_peak=max(s["bytes"] for s in samples),
                 monitor_sample_count=len(samples), process_returncodes=[p.poll() for p in active],
                 result=result.to_dict())
    emit("I14-medium-resources", **facts)
    emit("I14-resource-samples", samples=samples)
    assert result.target_met and result.output_pcm_samples == result.output_aac_decoded_samples == 5760000
    assert facts["observed_concurrent_children"] <= 2 and facts["observed_staging_files_peak"] <= 2
    assert facts["observed_staging_bytes_peak"] <= result.diagnostics["resource"]["estimated_peak_bytes"]
    assert all(p.poll() is not None for p in active) and no_staging(work)
