"""Repeat critical counterexamples with raw child-command capture, no product fix."""
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import time

import pytest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("independent_review_helpers", HERE / "test_independent.py")
original = importlib.util.module_from_spec(spec)
spec.loader.exec_module(original)
RECORDS = HERE / "followup-records"
RECORDS.mkdir(exist_ok=True)
original.EVIDENCE = RECORDS
dsp = original.dsp


@pytest.fixture(autouse=True)
def raw_commands(request, monkeypatch):
    popen = subprocess.Popen
    children = []

    def track(*args, **kwargs):
        p = popen(*args, **kwargs)
        children.append((time.time(), args[0] if args else kwargs.get("args"), p))
        return p

    monkeypatch.setattr(subprocess, "Popen", track)
    yield
    with (HERE / "followup-raw-commands.jsonl").open("a", encoding="utf-8") as f:
        for started, argv, child in children:
            f.write(json.dumps(dict(test=request.node.name, started_epoch=started,
                                    argv=[str(x) for x in argv], pid=child.pid,
                                    returncode=child.poll()), allow_nan=False) + "\n")


test_locked_second_destination_preserves_both_previous_outputs = original.test_locked_second_destination_preserves_both_previous_outputs
test_cancel_between_pair_replacements_does_not_publish_success = original.test_cancel_between_pair_replacements_does_not_publish_success
test_source_replacement_cannot_publish_under_old_input_digest = original.test_source_replacement_cannot_publish_under_old_input_digest
test_source_growth_is_stopped_before_exceeding_reserved_disk_budget = original.test_source_growth_is_stopped_before_exceeding_reserved_disk_budget
test_huge_integer_validation_is_typed_and_public_safe = original.test_huge_integer_validation_is_typed_and_public_safe
test_two_live_comparison_children_are_reaped = original.test_two_live_comparison_children_are_reaped


def test_metadata_before_data_does_not_defeat_bounded_capture(tmp_path, monkeypatch):
    source = original.make(tmp_path / "before.wav", seconds=0.25)
    content = source.read_bytes()
    # Insert the INFO chunk before all original WAV chunks so demux sees it.
    comment = b"review-synthetic-only-" + b"x" * (512*1024) + b"\0"
    if len(comment) % 2:
        comment += b"\0"
    payload = b"INFOICMT" + struct.pack("<I", len(comment)) + comment
    new = content[:12] + b"LIST" + struct.pack("<I", len(payload)) + payload + content[12:]
    source.write_bytes(new[:4] + struct.pack("<I", len(new)-8) + new[8:])
    work = tmp_path / "work"
    work.mkdir()
    tool = dsp._ExecutionContext.run_tool
    captures = []

    def run_tool(ctx, stage, program, args):
        value = tool(ctx, stage, program, args)
        captures.append(dict(stage=stage, stdout_bytes=len(value.stdout),
                             stderr_bytes=len(value.stderr),
                             stderr_sha256=__import__("hashlib").sha256(value.stderr).hexdigest()))
        return value

    monkeypatch.setattr(dsp._ExecutionContext, "run_tool", run_tool)
    result = dsp.normalize_audio(source, work, original.CONFIG)
    original.emit("I15-metadata-before-data", captures=captures, result=result.to_dict(),
                  cap=dsp.MAX_STDERR_CAPTURE_BYTES, input_bytes=source.stat().st_size)
    assert all(c["stderr_bytes"] <= dsp.MAX_STDERR_CAPTURE_BYTES for c in captures), captures


def test_missing_ffmpeg_is_typed_and_off_has_no_subprocess(tmp_path, monkeypatch):
    source, work, pcm, aac = original.setup(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path / "empty-path"))
    result = dsp.normalize_audio(source, work, dsp.NormalizationConfig())
    assert result.status == "off" and result.diagnostics["commands"] == []
    with pytest.raises(dsp.AudioDspValidationError) as exc:
        dsp.normalize_audio(source, work, original.CONFIG)
    original.emit("I16-missing-ffmpeg", error=exc.value.code, off=result.to_dict(),
                  pcm_unchanged=pcm.read_bytes() == b"last-good-pcm",
                  aac_unchanged=aac.read_bytes() == b"last-good-aac")
    assert exc.value.code == "ffmpeg_unavailable"
    assert pcm.read_bytes() == b"last-good-pcm" and aac.read_bytes() == b"last-good-aac"
