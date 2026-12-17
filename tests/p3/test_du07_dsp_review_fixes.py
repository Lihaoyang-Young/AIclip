"""Strict R001-R003 regressions. Fault hooks coordinate real FFmpeg/OS I/O.

No mocks of successful DSP, no private media, ports, providers or dependencies.
Set AICLIP_DSP_FIX_EVIDENCE to retain JSON/commands outside media basetemp.
"""
from __future__ import annotations

import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from server import audio_dsp as dsp

CONFIG = dsp.NormalizationConfig(mode="normalize")


def emit(name, **facts):
    root = os.environ.get("AICLIP_DSP_FIX_EVIDENCE")
    if root:
        directory = Path(root)
        directory.mkdir(parents=True, exist_ok=True)
        safe_name = re.sub(r"[^a-zA-Z0-9_.-]", "_", name)
        if len(safe_name) > 150:
            safe_name = safe_name[:130] + "-" + hashlib.sha256(name.encode()).hexdigest()[:16]
        (directory / (safe_name + ".json")).write_text(
            json.dumps(facts, indent=2, allow_nan=False), encoding="utf-8")


@pytest.fixture(autouse=True)
def capture_commands(request, monkeypatch):
    popen = subprocess.Popen
    children = []

    def track(*args, **kwargs):
        child = popen(*args, **kwargs)
        children.append((args[0] if args else kwargs["args"], child))
        return child

    monkeypatch.setattr(subprocess, "Popen", track)
    yield
    emit("commands-" + request.node.name,
         children=[dict(argv=[str(t) for t in argv], pid=child.pid, rc=child.poll())
                   for argv, child in children])
    assert all(child.poll() is not None for _, child in children)


def make(path, seconds=1, expr="0.1*sin(2*PI*440*t)"):
    child = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-y",
         "-f", "lavfi", "-i", f"aevalsrc={expr}:s=48000:d={seconds}",
         "-ac", "2", "-c:a", "pcm_f32le", "-f", "wav", str(path)],
        capture_output=True, timeout=60)
    assert child.returncode == 0, child.stderr
    return path


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@pytest.fixture
def case(tmp_path):
    source = make(tmp_path / "input.wav")
    work = tmp_path / "work"
    work.mkdir()
    (work / "normalized.wav").write_bytes(b"legacy-last-good-pcm")
    (work / "normalized.m4a").write_bytes(b"legacy-last-good-aac")
    return source, work


@pytest.fixture
def published(case):
    source, work = case
    result = dsp.normalize_audio(source, work, CONFIG)
    assert result.target_met
    reference = result.pair_manifest.read_bytes()
    hashes = (sha(result.pcm_output), sha(result.aac_output))
    return source, work, result, reference, hashes


def assert_old_kept(published):
    source, work, result, reference, hashes = published
    assert result.pair_manifest.read_bytes() == reference
    assert dsp.resolve_audio_pair(result.pair_manifest) == (result.pcm_output, result.aac_output)
    assert (sha(result.pcm_output), sha(result.aac_output)) == hashes
    assert (work / "normalized.wav").read_bytes() == b"legacy-last-good-pcm"
    assert (work / "normalized.m4a").read_bytes() == b"legacy-last-good-aac"
    assert not list(work.glob(".audio-dsp-*"))


@pytest.mark.parametrize("locked_member", ["pcm", "aac", "legacy_pcm", "legacy_aac"])
def test_r001_locked_old_members_never_need_replacement(published, locked_member):
    source, work, old, reference, hashes = published
    path = {
        "pcm": old.pcm_output, "aac": old.aac_output,
        "legacy_pcm": work / "normalized.wav", "legacy_aac": work / "normalized.m4a",
    }[locked_member]
    with path.open("rb"):
        result = dsp.normalize_audio(source, work, CONFIG)
    assert result.target_met and result.pcm_output.parent != old.pcm_output.parent
    assert sha(old.pcm_output) == hashes[0] and sha(old.aac_output) == hashes[1]
    assert dsp.resolve_audio_pair(old.pair_manifest) == (result.pcm_output, result.aac_output)
    emit("R001-held-" + locked_member, result=result.to_dict(), old_hashes=hashes,
         old_immutable_pair_kept=True, legacy_pair_kept=True)
    assert (work / "normalized.wav").read_bytes() == b"legacy-last-good-pcm"
    assert (work / "normalized.m4a").read_bytes() == b"legacy-last-good-aac"


def test_r001_real_second_new_destination_sharing_violation(published, monkeypatch):
    source, work, old, _, _ = published
    original = os.replace
    handles, blockers, faults = [], [], []

    def replace(src, dst):
        destination = Path(dst)
        if destination.name == "pcm.wav":
            original(src, dst)
            second = destination.with_name("aac.m4a")
            if os.name == "nt":
                second.write_bytes(b"locked-unpublished-destination")
                handles.append(second.open("rb"))  # Actual Windows deny-delete handle.
            else:
                second.mkdir()
                (second / "blocker").write_bytes(b"nonempty-directory-blocks-replace")
                blockers.append(second)
            return
        try:
            return original(src, dst)
        except OSError as exc:
            faults.append(dict(winerror=getattr(exc, "winerror", None), errno=exc.errno))
            raise

    monkeypatch.setattr(dsp.os, "replace", replace)
    try:
        with pytest.raises(dsp.AudioDspError) as raised:
            dsp.normalize_audio(source, work, CONFIG)
    finally:
        for handle in handles:
            handle.close()
        for blocker in blockers:
            shutil.rmtree(blocker, ignore_errors=True)
    assert raised.value.code == "publish_failed"
    # Windows uses deny-delete handles; POSIX uses a real non-empty directory
    # because advisory locks do not make rename(2) fail.
    if os.name == "nt":
        assert faults and faults[-1]["winerror"] in (5, 32)
    else:
        assert faults and faults[-1]["errno"] in (errno.EACCES, errno.EPERM, errno.EISDIR, errno.ENOTEMPTY)
    assert_old_kept(published)
    emit("R001-second-new-target-lock", error=raised.value.code, faults=faults,
         old_reference_and_both_members_kept=True)


def test_r001_real_first_new_destination_sharing_violation(published, monkeypatch):
    source, work, old, _, _ = published
    original = os.replace
    handles, blockers, faults = [], [], []

    def replace(src, dst):
        destination = Path(dst)
        if destination.name == "pcm.wav":
            if os.name == "nt":
                destination.write_bytes(b"locked-unpublished-first-destination")
                handles.append(destination.open("rb"))
            else:
                destination.mkdir()
                (destination / "blocker").write_bytes(b"nonempty-directory-blocks-replace")
                blockers.append(destination)
        try:
            return original(src, dst)
        except OSError as exc:
            faults.append(dict(winerror=getattr(exc, "winerror", None), errno=exc.errno))
            raise

    monkeypatch.setattr(dsp.os, "replace", replace)
    try:
        with pytest.raises(dsp.AudioDspError) as raised:
            dsp.normalize_audio(source, work, CONFIG)
    finally:
        for handle in handles:
            handle.close()
        for blocker in blockers:
            shutil.rmtree(blocker, ignore_errors=True)
    assert raised.value.code == "publish_failed" and faults
    if os.name == "nt":
        assert faults[-1]["winerror"] in (5, 32)
    else:
        assert faults[-1]["errno"] in (errno.EACCES, errno.EPERM, errno.EISDIR, errno.ENOTEMPTY)
    assert_old_kept(published)
    emit("R001-first-new-target-lock", error=raised.value.code, actual_os_faults=faults,
         old_reference_and_both_members_kept=True)


@pytest.mark.parametrize("fault", ["lock", "readonly"])
def test_r001_actual_reference_permission_failure_preserves_consumable_pair(published, fault, monkeypatch):
    source, work, old, _, _ = published
    handle = None
    work_mode = stat.S_IMODE(work.stat().st_mode)
    if os.name != "nt":
        original_replace = os.replace

        def replace(src, dst):
            parent = Path(dst).parent
            if Path(dst) == old.pair_manifest:
                previous = stat.S_IMODE(parent.stat().st_mode)
                parent.chmod(0o555)
                try:
                    # rename(2) checks parent-directory write permission, not
                    # the old file's mode or an advisory open-handle lock.
                    return original_replace(src, dst)
                finally:
                    parent.chmod(previous)
            return original_replace(src, dst)

        monkeypatch.setattr(dsp.os, "replace", replace)
    try:
        if os.name == "nt" and fault == "lock":
            handle = old.pair_manifest.open("rb")
        elif fault == "readonly":
            old.pair_manifest.chmod(stat.S_IREAD)
        with pytest.raises(dsp.AudioDspError) as raised:
            dsp.normalize_audio(source, work, CONFIG)
    finally:
        if handle:
            handle.close()
        work.chmod(work_mode)
        old.pair_manifest.chmod(stat.S_IREAD | stat.S_IWRITE)
    assert raised.value.code == "publish_failed"
    cause = raised.value.__cause__
    assert isinstance(cause, OSError)
    if os.name == "nt":
        assert cause.winerror in (5, 32)
    else:
        assert cause.errno in (errno.EACCES, errno.EPERM)
    assert_old_kept(published)
    emit("R001-reference-" + fault, error=raised.value.code,
         winerror=getattr(cause, "winerror", None), errno=cause.errno,
         old_reference_and_pair_kept=True)


@pytest.mark.parametrize("point", ["first_member", "before_commit", "after_commit"])
def test_r001_cancellation_has_one_defined_commit_boundary(published, monkeypatch, point):
    source, work, old, reference, hashes = published
    event = threading.Event()
    original = os.replace
    triggered = []

    def replace(src, dst):
        destination = Path(dst)
        if destination == old.pair_manifest and point == "before_commit":
            # Coordination point is before the final ctx.check, not an invented
            # atomic syscall which mutates and then reports failure.
            pytest.fail("cancel gate should have stopped before reference syscall")
        original(src, dst)
        if point == "first_member" and destination.name == "pcm.wav":
            event.set()
            triggered.append(point)
        if point == "after_commit" and destination == old.pair_manifest:
            event.set()
            triggered.append(point)

    verify = dsp._verify_source

    def verify_source(ctx):
        verify(ctx)
        if point == "before_commit" and ctx.snapshot_bytes and len(list(work.glob(".audio-ref-*"))):
            event.set()
            triggered.append(point)

    monkeypatch.setattr(dsp.os, "replace", replace)
    monkeypatch.setattr(dsp, "_verify_source", verify_source)
    if point == "after_commit":
        result = dsp.normalize_audio(source, work, CONFIG, cancel_event=event)
        assert event.is_set() and result.outputs_published and result.target_met
        assert dsp.resolve_audio_pair(old.pair_manifest) == (result.pcm_output, result.aac_output)
        assert (sha(old.pcm_output), sha(old.aac_output)) == hashes
    else:
        with pytest.raises(dsp.AudioDspCancelled):
            dsp.normalize_audio(source, work, CONFIG, cancel_event=event)
        assert_old_kept(published)
    assert triggered == [point]
    emit("R001-cancel-" + point, point=point, triggered=triggered,
         commit_won=point == "after_commit", old_members_kept=True)


CRASH_SCRIPT = r"""
import os,sys
from pathlib import Path
from server import audio_dsp as d
source,work,point=Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]
replace=os.replace
def crash_replace(src,dst):
    dst=Path(dst)
    if point=='before_commit' and dst.name.endswith('.pair.json'):
        os._exit(91)
    replace(src,dst)
    if ((point=='first_member' and dst.name=='pcm.wav') or
        (point=='second_member' and dst.name=='aac.m4a') or
        (point=='after_commit' and dst.name.endswith('.pair.json'))):
        os._exit(91)
d.os.replace=crash_replace
d.normalize_audio(source,work,d.NormalizationConfig(mode='normalize'))
raise AssertionError('crash point not reached')
"""


@pytest.mark.parametrize("point", ["first_member", "second_member", "before_commit", "after_commit"])
def test_r001_real_process_death_restart_resolves_only_complete_pair(published, point):
    source, work, old, reference, hashes = published
    child = subprocess.run([sys.executable, "-c", CRASH_SCRIPT, str(source), str(work), point],
                           cwd=ROOT, capture_output=True, timeout=90)
    assert child.returncode == 91, child.stderr.decode("utf-8", "replace")
    pair = dsp.resolve_audio_pair(old.pair_manifest)
    if point == "after_commit":
        assert pair != (old.pcm_output, old.aac_output)
        assert sha(pair[0]) == hashes[0] and sha(pair[1]) == hashes[1]
    else:
        assert_old_reference = old.pair_manifest.read_bytes() == reference
        assert assert_old_reference and pair == (old.pcm_output, old.aac_output)
    assert (sha(old.pcm_output), sha(old.aac_output)) == hashes
    before = dsp._directory_size(work)
    # Kernel lock died with child. Orphans are NOT silently deleted or ignored
    # in admission. A quota that only covers one new pair must still reject.
    with pytest.raises(dsp.AudioDspResourceError) as raised:
        dsp.normalize_audio(source, work, CONFIG, quota_bytes=before + source.stat().st_size - 1)
    assert raised.value.code == "workdir_quota_exceeded"
    assert dsp.resolve_audio_pair(old.pair_manifest) == pair
    restarted = dsp.normalize_audio(source, work, CONFIG)
    assert restarted.target_met
    assert sha(pair[0]) == hashes[0] and sha(pair[1]) == hashes[1]
    emit("R001-process-crash-" + point, exit_code=child.returncode,
         retained_bytes_including_orphans=before, resolved_complete_pair=True,
         restarted=restarted.to_dict(), old_pair_hashes=hashes)


@pytest.mark.parametrize("mutation", ["replace", "same_bytes_replace", "inplace", "grow", "truncate", "silence"])
@pytest.mark.parametrize("stage", ["measure_input", "render_attempt_1"])
def test_r002_source_mutation_is_never_published_or_over_quota(published, monkeypatch, mutation, stage):
    source, work, old, _, _ = published
    replacement = make(source.with_name("replacement.wav"), seconds=30 if mutation == "grow" else 1,
                       expr="0" if mutation == "silence" else "0.1*sin(2*PI*1000*t)")
    original_sha = sha(source)
    if mutation == "same_bytes_replace":
        replacement.write_bytes(source.read_bytes())
    tool = dsp._ExecutionContext.run_tool
    write = dsp._write_checked
    sizes, triggered = [], []
    quota = dsp._directory_size(work) + dsp.estimate_work_bytes(48000, input_bytes=source.stat().st_size) + 4096

    def run_tool(ctx, current, program, args):
        if current == stage:
            if mutation in ("replace", "grow", "silence", "same_bytes_replace"):
                os.replace(replacement, source)
            elif mutation == "inplace":
                previous = source.stat()
                source.write_bytes(replacement.read_bytes())
                os.utime(source, ns=(previous.st_atime_ns, previous.st_mtime_ns))
            else:
                with source.open("r+b") as handle:
                    handle.truncate(92 + 1000 * 8)
            triggered.append(stage)
        value = tool(ctx, current, program, args)
        sizes.append(dsp._directory_size(work))
        return value

    def checked(ctx, handle, data, cap):
        write(ctx, handle, data, cap)
        sizes.append(dsp._directory_size(work))

    monkeypatch.setattr(dsp._ExecutionContext, "run_tool", run_tool)
    monkeypatch.setattr(dsp, "_write_checked", checked)
    with pytest.raises(dsp.AudioDspValidationError) as raised:
        dsp.normalize_audio(source, work, CONFIG, expected_samples=48000, quota_bytes=quota)
    assert triggered == [stage] and raised.value.code == "input_changed"
    assert max(sizes) <= quota
    assert_old_kept(published)
    emit(f"R002-{stage}-{mutation}", error=raised.value.code, original_sha=original_sha,
         current_sha=sha(source), peak_workdir_bytes=max(sizes), quota=quota,
         all_stages_read_frozen_snapshot=True, old_reference_and_pair_kept=True)


@pytest.mark.parametrize("mutation", ["inplace", "grow"])
def test_r002_changes_during_snapshot_fail_before_unsafe_copy(case, monkeypatch, mutation):
    source, work = case
    make(source, seconds=4)
    write = dsp._write_checked
    triggered, sizes = [], []
    quota = source.stat().st_size * 3

    def checked(ctx, handle, data, cap):
        write(ctx, handle, data, cap)
        if not triggered:
            triggered.append(mutation)
            with source.open("r+b") as original:
                if mutation == "grow":
                    original.seek(0, 2)
                    original.write(b"\0" * (2 * 1024 * 1024))
                else:
                    original.seek(4096)
                    original.write(b"\0" * 4096)
        sizes.append(dsp._directory_size(work))

    monkeypatch.setattr(dsp, "_write_checked", checked)
    with pytest.raises(dsp.AudioDspValidationError) as raised:
        dsp.normalize_audio(source, work, CONFIG, quota_bytes=quota)
    assert raised.value.code == "input_changed" and triggered
    assert max(sizes) <= quota and not list(work.glob(".audio-dsp-*"))
    assert not list(work.glob("*.pair.json"))
    emit("R002-snapshot-" + mutation, error=raised.value.code, quota=quota, peak=max(sizes))


@pytest.mark.parametrize("mutation", ["replace", "grow", "inplace"])
def test_r002_concurrent_mutation_while_real_render_child_is_live(published, monkeypatch, mutation):
    source, work, old, _, _ = published
    replacement = make(source.with_name("live-replacement.wav"), seconds=30 if mutation == "grow" else 1,
                       expr="0.1*sin(2*PI*1000*t)")
    open_stream, write = dsp._ExecutionContext.open_stream, dsp._write_checked
    contexts, live_children, sizes = [], [], []
    quota = dsp._directory_size(work) + dsp.estimate_work_bytes(48000, input_bytes=source.stat().st_size) + 4096

    def stream(ctx, stage, program, args):
        child_stream = open_stream(ctx, stage, program, args)
        if stage == "render_attempt_1":
            assert child_stream._proc.poll() is None
            frozen_input = Path(args[args.index("-i") + 1])
            assert frozen_input != source and frozen_input.parent.parent == work
            contexts.append(ctx)
            live_children.append(child_stream._proc.pid)
            if mutation == "inplace":
                source.write_bytes(replacement.read_bytes())
            else:
                os.replace(replacement, source)
        return child_stream

    def checked(ctx, handle, data, cap):
        write(ctx, handle, data, cap)
        sizes.append(dsp._directory_size(work))

    monkeypatch.setattr(dsp._ExecutionContext, "open_stream", stream)
    monkeypatch.setattr(dsp, "_write_checked", checked)
    with pytest.raises(dsp.AudioDspValidationError) as raised:
        dsp.normalize_audio(source, work, CONFIG, expected_samples=48000, quota_bytes=quota)
    assert raised.value.code == "input_changed" and live_children
    renders = [record for record in contexts[0].commands if record["stage"] == "render_attempt_1"]
    assert renders and renders[0]["ok"]
    assert max(sizes) <= quota
    assert_old_kept(published)
    emit("R002-live-render-" + mutation, error=raised.value.code, live_child_pids=live_children,
         render_completed_from_snapshot=True, quota=quota, peak_bytes=max(sizes))


@pytest.mark.skipif(
    os.name != "nt",
    reason="NTFS mandatory sharing fence; POSIX requires external source-writer coordination",
)
@pytest.mark.parametrize("mutation", ["replace", "inplace"])
def test_r002_real_source_commit_fence_blocks_last_syscall_window(published, monkeypatch, mutation):
    source, work, old, _, _ = published
    replacement = make(source.with_name("racing-source.wav"), expr="0.1*sin(2*PI*1000*t)")
    previous = sha(source)
    replace = os.replace
    faults = []

    def race(src, dst):
        if Path(dst) == old.pair_manifest:
            try:
                if mutation == "replace":
                    replace(replacement, source)
                else:
                    with source.open("r+b") as handle:
                        handle.seek(4096)
                        handle.write(b"\0" * 4096)
            except OSError as exc:
                faults.append(dict(winerror=exc.winerror, errno=exc.errno, type=type(exc).__name__))
                raise
            pytest.fail("source write must be fenced until the atomic reference switch")
        return replace(src, dst)

    monkeypatch.setattr(dsp.os, "replace", race)
    with pytest.raises(dsp.AudioDspError) as raised:
        dsp.normalize_audio(source, work, CONFIG)
    assert raised.value.code == "publish_failed" and faults
    if mutation == "replace":
        assert faults[0]["winerror"] in (5, 32)
    else:
        assert faults[0]["type"] == "PermissionError" and faults[0]["errno"] == 13
    assert sha(source) == previous
    assert_old_kept(published)
    emit("R002-last-window-" + mutation, error=raised.value.code, actual_os_faults=faults,
         old_source_reference_and_pair_kept=True)


def test_r002_pcm_output_is_hard_bounded_even_if_filter_grows_output(published, monkeypatch):
    source, work, old, _, _ = published
    attempt_filter = dsp._attempt_filter
    write = dsp._write_checked
    sizes = []
    quota = dsp._directory_size(work) + dsp.estimate_work_bytes(48000)

    def filters(*args):
        return attempt_filter(*args) + ",apad=whole_dur=30"

    def checked(ctx, handle, data, cap):
        write(ctx, handle, data, cap)
        sizes.append(dsp._directory_size(work))

    monkeypatch.setattr(dsp, "_attempt_filter", filters)
    monkeypatch.setattr(dsp, "_write_checked", checked)
    with pytest.raises(dsp.AudioDspResourceError) as raised:
        dsp.normalize_audio(source, work, CONFIG, quota_bytes=quota)
    assert raised.value.code == "output_size_limit" and max(sizes) <= quota
    assert_old_kept(published)
    emit("R002-PCM-hard-cap", error=raised.value.code, quota=quota, peak=max(sizes))


def test_r002_aac_packets_cannot_grow_past_validated_samples(published, monkeypatch):
    source, work, old, _, _ = published
    longer = make(source.with_name("longer.wav"), seconds=30)
    encode = dsp._encode_aac

    def oversized(ctx, pcm, aac):
        encode(ctx, longer, aac)

    monkeypatch.setattr(dsp, "_encode_aac", oversized)
    result = dsp.normalize_audio(source, work, CONFIG)
    assert not result.outputs_published and not result.target_met
    assert result.diagnostics["pipeline_error_code"] == "aac_packaging"
    assert_old_kept(published)
    emit("R002-AAC-hard-cap", result=result.to_dict(), old_pair_kept=True)


def test_r002_low_disk_mid_render_stops_before_next_write(published, monkeypatch):
    source, work, old, _, _ = published
    actual_free = dsp._disk_free_bytes
    write = dsp._write_checked
    trigger = []

    def checked(ctx, handle, data, cap):
        if Path(handle.name).name.startswith("attempt-") and not trigger:
            trigger.append(True)
            monkeypatch.setattr(dsp, "_disk_free_bytes", lambda p: 0)
        write(ctx, handle, data, cap)

    monkeypatch.setattr(dsp, "_write_checked", checked)
    with pytest.raises(dsp.AudioDspResourceError) as raised:
        dsp.normalize_audio(source, work, CONFIG)
    assert raised.value.code == "insufficient_disk_space" and trigger
    assert_old_kept(published)


def test_r002_scan_stops_just_after_global_bound_not_after_complete_input(case, monkeypatch):
    source, work = case
    make(source, seconds=10)
    monkeypatch.setattr(dsp, "MAX_NORMALIZATION_SAMPLES", 48000)
    original = dsp._CommandStream.read
    observed = [0]

    def read(stream, count):
        raw = original(stream, count)
        if stream.stage == "scan_input_canonical":
            observed[0] += len(raw) // 8
        return raw

    monkeypatch.setattr(dsp._CommandStream, "read", read)
    with pytest.raises(dsp.AudioDspValidationError) as raised:
        dsp.normalize_audio(source, work, CONFIG)
    assert raised.value.code == "input_too_long"
    assert 48000 < observed[0] <= 48000 + dsp.COMPARE_CHUNK_FRAMES
    assert not list(work.glob(".audio-dsp-*")) and not list(work.glob("*.pair.json"))
    emit("R002-early-bound-scaled", real_input_seconds=10, scaled_limit_frames=48000,
         frames_read=observed[0], actual_2h_test=False)


@pytest.mark.parametrize("entry", ["target_i_lufs", "target_tp_dbtp", "target_lra_lu",
                                  "timeout", "keyframe", "default_gain"])
@pytest.mark.parametrize("value", [10**1000, -(10**1000), True, float("nan"), float("inf"), -float("inf")],
                         ids=["huge_positive", "huge_negative", "bool", "nan", "positive_inf", "negative_inf"])
def test_r003_all_numeric_entrypoints_raise_typed_finite_errors(entry, value):
    with pytest.raises(dsp.AudioDspValidationError) as raised:
        if entry.startswith("target_"):
            dsp.NormalizationConfig(**{entry: value})
        elif entry == "timeout":
            dsp._validate_timeout(value)
        elif entry == "keyframe":
            dsp.GainKeyframe(0, value)
        else:
            dsp.compile_gain_curve([], duration_us=1000, default_value=value)
    assert raised.value.code == ("invalid_timeout" if entry == "timeout" else "invalid_normalization_config")
    assert not isinstance(raised.value.__cause__, OSError)


def test_numeric_range_endpoints_stay_strict():
    assert dsp._validate_timeout(dsp.MAX_TIMEOUT_S) == dsp.MAX_TIMEOUT_S
    for value in (0, -1, dsp.MAX_TIMEOUT_S + 1):
        with pytest.raises(dsp.AudioDspValidationError):
            dsp._validate_timeout(value)
    assert dsp.GainKeyframe(0, 0).value == 0
    assert dsp.GainKeyframe(0, 4).value == 4
    for value in (-1, 4.0000001):
        with pytest.raises(dsp.AudioDspValidationError):
            dsp.GainKeyframe(0, value)


def test_high_volume_tool_logs_are_bounded_drained_and_tail_retained(tmp_path):
    ctx = dsp._ExecutionContext(cancel_event=None, timeout_s=10, workdir=tmp_path, input_path=tmp_path / "unused")
    program = "import sys; sys.stderr.buffer.write(b'x'*(3*1024*1024)+b'\\nTAIL-JSON\\n'); sys.stdout.buffer.write(b'{}')"
    result = ctx.run_tool("high_log", sys.executable, ["-c", program])
    assert result.stdout == b"{}" and len(result.stderr) == dsp.MAX_STDERR_CAPTURE_BYTES
    assert result.stderr.endswith(b"TAIL-JSON\n")
    with pytest.raises(dsp._PipelineFailure) as raised:
        ctx.run_tool("stdout_limit", sys.executable, ["-c", "import sys;sys.stdout.buffer.write(b'x'*(3*1024*1024))"])
    assert raised.value.code == "tool_stdout_limit"
    emit("bounded-high-log", generated_stderr_bytes=3*1024*1024+11,
         captured_stderr_bytes=len(result.stderr), tail_retained=True, stdout_rejected=True)


def test_interprocess_guard_rejects_writers_and_recovers_after_process_death(case):
    source, work = case
    script = (
        "import os,sys,time;from pathlib import Path;from server.audio_dsp import _workdir_guard;"
        "g=_workdir_guard(Path(sys.argv[1]).resolve());g.__enter__();"
        "print('LOCKED',os.getpid(),flush=True);time.sleep(60)"
    )
    child = subprocess.Popen([sys.executable, "-c", script, str(work)], cwd=ROOT,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    payload_pid = None
    try:
        handshake = child.stdout.readline().split()
        assert len(handshake) == 2 and handshake[0] == b"LOCKED"
        payload_pid = int(handshake[1])
        with pytest.raises(dsp.AudioDspResourceError) as raised:
            dsp.normalize_audio(source, work, CONFIG)
        assert raised.value.code == "workdir_busy"
    finally:
        # Windows venv python.exe may be a launcher. Terminating only Popen.pid
        # is NOT a worker crash and can leave its live interpreter holding lock.
        # Kill ONLY the worker PID received from this exact child's handshake.
        if payload_pid is not None:
            if os.name == "nt":
                kernel = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
                kernel.OpenProcess.restype = ctypes.c_void_p
                kernel.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
                kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
                kernel.CloseHandle.argtypes = [ctypes.c_void_p]
                handle = kernel.OpenProcess(0x100001, False, payload_pid)
                assert handle, "cannot terminate own handshake-identified test worker"
                try:
                    assert kernel.TerminateProcess(handle, 91)
                    assert kernel.WaitForSingleObject(handle, 5000) == 0
                finally:
                    kernel.CloseHandle(handle)
            else:
                # POSIX launches the interpreter directly; kill only the exact
                # handshake-identified worker, never an unrelated process group.
                os.kill(payload_pid, signal.SIGKILL)
        else:
            child.kill()
        child.wait(timeout=5)
        child.stdout.close()
        child.stderr.close()
    result = dsp.normalize_audio(source, work, CONFIG)
    assert result.target_met and not (work / ".audio.lock").exists()
    with dsp._workdir_guard(work):
        with pytest.raises(dsp.AudioDspResourceError) as nested:
            with dsp._workdir_guard(work):
                pytest.fail("same-process reentry must not enter")
        assert nested.value.code == "workdir_busy"
    emit("interprocess-guard", launcher_pid=child.pid, worker_pid=payload_pid,
         killed_child_rc=child.returncode, recovered=result.to_dict())


def test_quota_covers_retained_history_at_exact_admission_boundary(published):
    source, work, old, _, _ = published
    retained = dsp._directory_size(work)
    additional = dsp.estimate_work_bytes(48000, input_bytes=source.stat().st_size)
    with pytest.raises(dsp.AudioDspResourceError) as raised:
        dsp.normalize_audio(source, work, CONFIG, quota_bytes=retained + additional - 1)
    assert raised.value.code == "workdir_quota_exceeded"
    assert_old_kept(published)
    result = dsp.normalize_audio(source, work, CONFIG, quota_bytes=retained + additional)
    assert result.target_met
    assert dsp._directory_size(work) <= retained + additional
    assert old.pcm_output.exists() and old.aac_output.exists()
    emit("exact-quota-boundary", retained=retained, additional=additional, result=result.to_dict())


@pytest.mark.parametrize("seconds", [1, 30, 180])
def test_real_synthetic_resource_and_independent_pcm_aac_measurement(tmp_path, monkeypatch, seconds):
    source = make(tmp_path / "source.wav", seconds=seconds)
    work = tmp_path / "work"
    work.mkdir()
    active, samples = [], []
    original = subprocess.Popen
    stop = threading.Event()

    if os.name == "nt":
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
            handle = kernel.OpenProcess(0x410, 0, pid)
            if not handle:
                return 0
            try:
                counters = Counters()
                counters.cb = ctypes.sizeof(counters)
                return counters.WorkingSetSize if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb) else 0
            finally:
                kernel.CloseHandle(handle)
    else:
        def rss(pid):
            try:
                fields = Path(f"/proc/{pid}/statm").read_text(encoding="ascii").split()
                return int(fields[1]) * os.sysconf("SC_PAGE_SIZE")
            except (OSError, IndexError, ValueError):
                return 0

    def track(*args, **kwargs):
        child = original(*args, **kwargs)
        active.append(child)
        return child

    def monitor():
        while not stop.wait(0.03):
            running = [p for p in list(active) if p.poll() is None]
            samples.append(dict(parent_rss=rss(os.getpid()),
                                children_rss=sum(rss(p.pid) for p in running),
                                subprocesses=len(running), bytes=dsp._directory_size(work)))

    monkeypatch.setattr(subprocess, "Popen", track)
    monitor_thread = threading.Thread(target=monitor)
    monitor_thread.start()
    start = time.perf_counter()
    try:
        result = dsp.normalize_audio(source, work, CONFIG, expected_samples=seconds*48000, timeout_s=300)
    finally:
        stop.set()
        monitor_thread.join(timeout=5)
    wall = time.perf_counter() - start
    assert result.target_met and result.output_pcm_samples == result.output_aac_decoded_samples == seconds*48000
    independent = {}
    for kind, path in (("wav", result.pcm_output), ("mov", result.aac_output)):
        command = ["ffmpeg", "-v", "info", "-xerror", "-nostdin", "-f", kind, "-i", str(path),
                   "-af", "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"]
        measurement = subprocess.run(command, capture_output=True, timeout=90)
        assert measurement.returncode == 0
        independent[kind] = json.loads(re.findall(r'\{\s*"input_i".*?\}', measurement.stderr.decode("utf-8", "replace"), re.S)[-1])
    assert abs(float(independent["wav"]["input_i"]) + 16) <= 0.3
    assert float(independent["wav"]["input_tp"]) <= -1.4
    assert abs(float(independent["mov"]["input_i"]) + 16) <= 0.5
    assert float(independent["mov"]["input_tp"]) <= -1.0
    assert max(s["bytes"] for s in samples) <= result.diagnostics["resource"]["estimated_peak_bytes"]
    assert max(s["subprocesses"] for s in samples) <= 2
    assert not list(work.glob(".audio-dsp-*"))
    emit("resources-" + str(seconds), seconds=seconds, wall_seconds=wall, sample_count=len(samples),
         parent_rss_peak=max(s["parent_rss"] for s in samples),
         children_rss_peak=max(s["children_rss"] for s in samples),
         combined_rss_peak=max(s["parent_rss"]+s["children_rss"] for s in samples),
         workdir_bytes_peak=max(s["bytes"] for s in samples), independent=independent,
         result=result.to_dict(), samples=samples, actual_2h_test=False)
