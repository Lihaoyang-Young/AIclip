"""Run EVERY original independent/repeat case against the v2 contract.

Original scripts stay byte-identical. Only obsolete mutable-destination/error
semantics are adapted here; protected old content/reference assertions get
stronger, not weaker. No deselection, xfail or skip for the original red cases.
The two original symlink privilege skips remain the original tests unchanged.
"""
from __future__ import annotations

import importlib
import importlib.util
import os
from pathlib import Path
import sys
import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "tests" / "p3"))
fixed = importlib.import_module("test_du07_dsp_review_fixes")
dsp = fixed.dsp


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


original = load("du07_original_independent_v2_run", "test_independent.py")
followup = load("du07_original_followup_v2_run", "test_followup.py")
RECORDS = Path(os.environ.get("AICLIP_DSP_FIX_EVIDENCE", str(HERE / "reviewer-v2-records"))) / "reviewer-v2"
RECORDS.mkdir(parents=True, exist_ok=True)
original.EVIDENCE = RECORDS
followup.original.EVIDENCE = RECORDS / "repeat"
followup.original.EVIDENCE.mkdir(exist_ok=True)
followup.HERE = RECORDS

case = fixed.case
published = fixed.published
capture_commands = fixed.capture_commands
raw_commands = followup.raw_commands


def test_locked_second_destination_preserves_both_previous_outputs(published, monkeypatch):
    fixed.test_r001_real_second_new_destination_sharing_violation(published, monkeypatch)


def test_locked_first_destination_leaves_previous_outputs_unchanged(published, monkeypatch):
    fixed.test_r001_real_first_new_destination_sharing_violation(published, monkeypatch)


@pytest.mark.parametrize("point", ["first_member", "before_commit", "after_commit"])
def test_cancel_between_pair_replacements_does_not_publish_success(published, monkeypatch, point):
    fixed.test_r001_cancellation_has_one_defined_commit_boundary(published, monkeypatch, point)


def test_source_replacement_cannot_publish_under_old_input_digest(published, monkeypatch):
    source, work, _, _, _ = published
    replacement = original.make(source.with_name("reviewer-same-length.wav"),
                                expr="0.1*sin(2*PI*1000*t)")
    tool = dsp._ExecutionContext.run_tool
    swapped = []

    def run_tool(ctx, stage, program, args):
        value = tool(ctx, stage, program, args)
        if stage == "measure_input":  # EXACT original I06 timing: after measurement.
            os.replace(replacement, source)
            swapped.append(stage)
        return value

    monkeypatch.setattr(dsp._ExecutionContext, "run_tool", run_tool)
    with pytest.raises(dsp.AudioDspValidationError) as raised:
        dsp.normalize_audio(source, work, original.CONFIG)
    assert swapped == ["measure_input"] and raised.value.code == "input_changed"
    fixed.assert_old_kept(published)
    fixed.emit("reviewer-v2-I06", error=raised.value.code, swapped=swapped,
               no_publication=True, old_reference_and_both_members_kept=True)


def test_source_growth_is_stopped_before_exceeding_reserved_disk_budget(published, monkeypatch):
    source, work, _, _, _ = published
    replacement = original.make(source.with_name("reviewer-30s.wav"), seconds=30)
    tool = dsp._ExecutionContext.run_tool
    sizes, swapped = [], []
    quota = dsp._directory_size(work) + dsp.estimate_work_bytes(48000, input_bytes=source.stat().st_size) + 4096

    def run_tool(ctx, stage, program, args):
        if stage == "render_attempt_1":  # EXACT original I07 timing.
            os.replace(replacement, source)
            swapped.append(stage)
        value = tool(ctx, stage, program, args)
        if stage == "render_attempt_1":
            sizes.append(dsp._directory_size(work))
        return value

    monkeypatch.setattr(dsp._ExecutionContext, "run_tool", run_tool)
    with pytest.raises(dsp.AudioDspValidationError) as raised:
        dsp.normalize_audio(source, work, original.CONFIG, quota_bytes=quota, expected_samples=48000)
    assert raised.value.code == "input_changed" and swapped == ["render_attempt_1"]
    assert sizes and max(sizes) <= quota
    fixed.assert_old_kept(published)
    fixed.emit("reviewer-v2-I07", error=raised.value.code, quota=quota, sizes_after_real_render=sizes,
               snapshot_budget_included=True, no_publication=True, old_pair_kept=True)


# Preserve ALL unaffected original assertions/parameterizations without edits.
for name, function in vars(original).items():
    if name.startswith("test_") and name not in globals():
        globals()[name] = function

# Repeat all original followup cases, using the same migrated critical vectors.
for name, function in vars(followup).items():
    if name.startswith("test_"):
        globals()["test_repeat_" + name.removeprefix("test_")] = globals().get(name, function)
