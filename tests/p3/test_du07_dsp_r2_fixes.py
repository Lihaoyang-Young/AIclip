"""Strict R004/R005/R006 regressions; real files, handles, hashes and FFmpeg."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from server import audio_dsp as dsp
from test_du07_dsp_review_fixes import (
    CONFIG, case, published, make, sha, assert_old_kept, capture_commands,
)


def emit(name, **facts):
    root = os.environ.get("AICLIP_DSP_FIX_EVIDENCE")
    if root:
        path = Path(root) / "r2"
        path.mkdir(parents=True, exist_ok=True)
        (path / (name + ".json")).write_text(json.dumps(facts, indent=2, allow_nan=False), encoding="utf-8")


def tree(work):
    return {str(p.relative_to(work)): sha(p) for p in work.rglob("*") if p.is_file()}


def no_guard(*args, **kwargs):
    pytest.fail("namespace conflict reached side-effecting guard")


def reject_unchanged(source, work, before, **kwargs):
    try:
        result = dsp.normalize_audio(source, work, CONFIG, **kwargs)
    except dsp.AudioDspValidationError as exc:
        assert exc.code in ("invalid_output_path", "output_namespace_collision")
    else:
        assert not result.target_met and not result.outputs_published
        assert result.status == "normalization_target_unmet"
        assert result.failure_reason == "output_namespace_collision"
        assert result.pcm_output is result.aac_output is result.pair_manifest is None
        assert result.diagnostics["commands"] == []
    assert tree(work) == before


@pytest.mark.parametrize("name", [".audio.lock", ".AUDIO.LOCK"])
@pytest.mark.parametrize("outcome", ["success", "cancel", "quota", "encode"])
def test_r004_unknown_legacy_lock_file_preserved_on_every_outcome(case, monkeypatch, name, outcome):
    source, work = case
    unknown = work / name
    unknown.write_bytes(b"unknown-preexisting-user-content-not-a-lock")
    before = sha(unknown)
    kwargs = {}
    if outcome == "cancel":
        event = threading.Event()
        event.set()
        kwargs["cancel_event"] = event
    elif outcome == "quota":
        kwargs["quota_bytes"] = 1
    elif outcome == "encode":
        def fail(*args):
            raise dsp._PipelineFailure("r2_injected_encode_failure")
        monkeypatch.setattr(dsp, "_encode_aac", fail)
    if outcome in ("cancel", "quota"):
        with pytest.raises(dsp.AudioDspError):
            dsp.normalize_audio(source, work, CONFIG, **kwargs)
    else:
        result = dsp.normalize_audio(source, work, CONFIG)
        assert result.target_met == (outcome == "success")
    assert unknown.exists() and sha(unknown) == before
    emit("R004-unknown-" + name.replace(".", "_") + "-" + outcome, kept=True, sha256=before)


@pytest.mark.parametrize("alias", ["plain", "extended", "hardlink"])
def test_r004_lock_named_source_and_real_aliases_are_read_only(case, alias):
    original, work = case
    source = work / ".audio.lock"
    shutil.copyfile(original, source)
    before = sha(source)
    if alias == "extended":
        source_arg = (
            "\\\\?\\" + str(source) if os.name == "nt" else
            source.parent / ".." / source.parent.name / source.name
        )
    elif alias == "hardlink":
        source_arg = work / "source-hardlink.wav"
        os.link(source, source_arg)  # Actual NTFS hardlink, no privilege bypass.
        assert os.path.samefile(source, source_arg)
    else:
        source_arg = source
    result = dsp.normalize_audio(source_arg, work, CONFIG)
    assert result.target_met and sha(source) == before and sha(Path(source_arg)) == before
    assert result.input_sha256 == before
    emit("R004-source-" + alias, source_sha=before, result=result.to_dict())


def test_r004_workdir_alias_uses_same_kernel_guard_and_unknown_files_survive(case):
    _, work = case
    unknown = work / ".audio.lock"
    unknown.write_bytes(b"unknown")
    before = tree(work)
    if os.name == "nt":
        aliases = (work, Path(str(work).upper()), Path("\\\\?\\" + str(work)))
    else:
        alias = work.parent / (work.name + "-symlink")
        alias.symlink_to(work, target_is_directory=True)
        aliases = (work, work.parent / ".." / work.parent.name / work.name, alias)
    with dsp._workdir_guard(work):
        for alias in aliases:
            with pytest.raises(dsp.AudioDspResourceError) as exc:
                with dsp._workdir_guard(alias):
                    pytest.fail("directory alias acquired recursive mutex")
            assert exc.value.code == "workdir_busy"
        assert tree(work) == before
    assert tree(work) == before


@pytest.mark.parametrize("collision", ["version_uuid", "temporary_reference"])
def test_r004_exclusive_preparation_never_cleans_up_unowned_objects(published, monkeypatch, collision):
    source, work, old, _, _ = published
    if collision == "version_uuid":
        version = old.pcm_output.parent.name
        unknown = old.pcm_output.parent / "unowned-extra.txt"
    else:
        version = "f" * 32
        unknown = work / (".audio-ref-" + version)
    unknown.write_bytes(b"unowned-preexisting-must-survive")
    digest = sha(unknown)
    monkeypatch.setattr(dsp.uuid, "uuid4", lambda: SimpleNamespace(hex=version))
    with pytest.raises(dsp.AudioDspError) as exc:
        dsp.normalize_audio(source, work, CONFIG)
    assert exc.value.code == "publish_failed"
    assert sha(unknown) == digest
    assert_old_kept(published)
    emit("R004-owned-cleanup-" + collision, unowned_sha=digest, error=exc.value.code)


@pytest.mark.parametrize("alias", ["exact", "uppercase", "relative", "extended", "hardlink"])
def test_r006_aac_reference_collision_rejected_before_guard(published, monkeypatch, alias):
    source, work, old, _, _ = published
    pcm = work / "logical.wav"
    reference = work / "logical.wav.pair.json"
    reference.write_bytes(old.aac_output.read_bytes())  # Actual fully decoded AAC.
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(reference), "-f", "null", "-"],
                   check=True, capture_output=True, timeout=30)
    aac = reference
    if alias == "uppercase":
        aac = Path(str(reference).upper())
    elif alias == "relative":
        aac = Path(os.path.relpath(work / "." / reference.name, ROOT))
    elif alias == "extended":
        aac = Path("\\\\?\\" + str(reference))
    elif alias == "hardlink":
        aac = work / "legal-old-aac.m4a"
        os.link(reference, aac)
        assert os.path.samefile(reference, aac)
    before = tree(work)
    monkeypatch.setattr(dsp, "_workdir_guard", no_guard)
    reject_unchanged(source, work, before, output_pcm_path=pcm, output_aac_path=aac)
    assert_old_kept(published)
    emit("R006-real-AAC-" + alias, rejected_before_guard=True, old_aac_sha=sha(reference))


@pytest.mark.parametrize("alias", ["source_reference", "source_reference_hardlink", "source_hint_hardlink",
                                  "hints_hardlink", "private_version", "private_staging", "private_temp",
                                  "version_root_file", "unknown_reference", "private_source"])
def test_r006_all_reserved_path_relationships_fail_before_writes(case, monkeypatch, alias):
    source, work = case
    pcm, aac = work / "new.wav", work / "new.m4a"
    reference = work / "new.wav.pair.json"
    if alias == "source_reference":
        shutil.copyfile(source, reference)
        source = reference
    elif alias == "source_reference_hardlink":
        os.link(source, reference)
    elif alias == "source_hint_hardlink":
        os.link(source, aac)
    elif alias == "hints_hardlink":
        pcm.write_bytes(b"retained")
        os.link(pcm, aac)
    elif alias == "private_version":
        folder = work / ".audio-versions" / ("a" * 32)
        folder.mkdir(parents=True)
        pcm = folder / "logical.wav"
    elif alias == "private_staging":
        folder = work / ".audio-dsp-unowned"
        folder.mkdir()
        pcm = folder / "logical.wav"
    elif alias == "private_temp":
        pcm = work / ".audio-ref-unowned"
    elif alias == "version_root_file":
        (work / ".audio-versions").write_bytes(b"unknown-namespace-file")
    elif alias == "unknown_reference":
        reference.write_bytes(b"retained-unknown-not-owned-reference")
    else:
        source_copy = work / ".audio-ref-input"
        shutil.copyfile(source, source_copy)
        source = source_copy
    before, input_sha = tree(work), sha(source)
    monkeypatch.setattr(dsp, "_workdir_guard", no_guard)
    reject_unchanged(source, work, before, output_pcm_path=pcm, output_aac_path=aac)
    assert sha(source) == input_sha


def test_r006_old_immutable_result_is_still_a_legal_source(published):
    _, work, old, _, hashes = published
    result = dsp.normalize_audio(old.pcm_output, work, CONFIG,
                                 output_pcm_path=work / "next.wav", output_aac_path=work / "next.m4a")
    assert result.target_met and result.input_sha256 == hashes[0]
    assert (sha(old.pcm_output), sha(old.aac_output)) == hashes
    assert dsp.resolve_audio_pair(old.pair_manifest) == (old.pcm_output, old.aac_output)


SCHEMA_CASES = [
    "samples_false", "samples_zero", "samples_negative", "samples_huge", "samples_float", "samples_nan",
    "input_digest_missing", "input_digest_upper", "input_digest_wrong_type", "schema_unknown",
    "version_traversal", "version_absolute", "version_wrong_type", "pcm_bytes_bool",
    "aac_bytes_float", "aac_bytes_huge", "pcm_digest_short", "aac_digest_missing",
    "pcm_missing", "top_extra", "member_extra", "duplicate_samples", "nested_json",
]


@pytest.mark.parametrize("mutation", SCHEMA_CASES)
def test_r005_strict_complete_reference_schema(published, mutation):
    _, _, old, raw, _ = published
    data = json.loads(raw)
    if mutation.startswith("samples_"):
        data["samples"] = {"false": False, "zero": 0, "negative": -1, "huge": 10**1000,
                           "float": 48000.0, "nan": float("nan")}[mutation.removeprefix("samples_")]
    elif mutation == "input_digest_missing":
        data.pop("input_sha256")
    elif mutation == "input_digest_upper":
        data["input_sha256"] = "A" * 64
    elif mutation == "input_digest_wrong_type":
        data["input_sha256"] = True
    elif mutation == "schema_unknown":
        data["schema"] = "du07.audio_pair.v99"
    elif mutation == "version_traversal":
        data["version"] = "../" + data["version"]
    elif mutation == "version_absolute":
        data["version"] = str(old.pcm_output.parent)
    elif mutation == "version_wrong_type":
        data["version"] = 123
    elif mutation == "pcm_bytes_bool":
        data["pcm"]["bytes"] = True
    elif mutation == "aac_bytes_float":
        data["aac"]["bytes"] = float(data["aac"]["bytes"])
    elif mutation == "aac_bytes_huge":
        data["aac"]["bytes"] = 10**1000
    elif mutation == "pcm_digest_short":
        data["pcm"]["sha256"] = "a" * 63
    elif mutation == "aac_digest_missing":
        del data["aac"]["sha256"]
    elif mutation == "pcm_missing":
        data.pop("pcm")
    elif mutation == "top_extra":
        data["path"] = str(old.pcm_output)
    elif mutation == "member_extra":
        data["aac"]["path"] = str(old.aac_output)
    if mutation == "duplicate_samples":
        text = raw.decode()[:-1] + ',"samples":48000}'
    elif mutation == "nested_json":
        text = "[" * 1500 + "0" + "]" * 1500
    else:
        text = json.dumps(data, allow_nan=True)
    old.pair_manifest.write_text(text, encoding="utf-8")
    before = old.pair_manifest.read_bytes()
    with pytest.raises(dsp.AudioDspValidationError) as exc:
        dsp.resolve_audio_pair(old.pair_manifest)
    assert exc.value.code == "invalid_pair_reference"
    assert old.pair_manifest.read_bytes() == before
    emit("R005-schema-" + mutation, rejected=True, code=exc.value.code)


@pytest.mark.parametrize("kind", ["pcm", "aac", "pcm_reset_digest", "aac_reset_digest", "samples_changed"])
def test_r005_member_data_and_digest_both_checked(published, kind):
    _, _, old, raw, _ = published
    data = json.loads(raw)
    if kind == "samples_changed":
        data["samples"] -= 1  # Still a valid int/range, but wrong actual samples.
    else:
        path = old.pcm_output if kind.startswith("pcm") else old.aac_output
        with path.open("r+b") as handle:
            handle.write(b"DEAD")
        if kind.endswith("reset_digest"):
            key = "pcm" if kind.startswith("pcm") else "aac"
            data[key]["sha256"] = sha(path)
    old.pair_manifest.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(dsp.AudioDspValidationError) as exc:
        dsp.resolve_audio_pair(old.pair_manifest)
    assert exc.value.code == "invalid_pair_reference"
    emit("R005-data-" + kind, rejected=True, code=exc.value.code)


@pytest.mark.parametrize("kind", ["cancel", "timeout", "bytes", "wrong_workdir"])
def test_r005_reader_budgets_fail_without_changing_committed_pair(published, kind, tmp_path):
    _, work, old, raw, _ = published
    kwargs = {}
    expected = dsp.AudioDspValidationError
    if kind == "cancel":
        event = threading.Event()
        event.set()
        kwargs["cancel_event"] = event
        expected = dsp.AudioDspCancelled
    elif kind == "timeout":
        kwargs["timeout_s"] = 1e-9
        expected = dsp.AudioDspTimeout
    elif kind == "bytes":
        data = json.loads(raw)
        kwargs["max_bytes"] = len(raw) + data["pcm"]["bytes"] + data["aac"]["bytes"] - 1
        expected = dsp.AudioDspResourceError
    else:
        other = tmp_path / "other"
        other.mkdir()
        kwargs["workdir"] = other
    with pytest.raises(expected):
        dsp.resolve_audio_pair(old.pair_manifest, **kwargs)
    assert_old_kept(published)


@pytest.mark.parametrize("kind", ["cancel", "timeout"])
def test_r005_mid_hash_budget_is_cooperative(published, monkeypatch, kind):
    _, work, old, _, _ = published
    event = threading.Event()
    factory, initialize = hashlib.sha256, dsp._ExecutionContext.__init__
    contexts, triggered = [], []

    def init(ctx, *args, **kwargs):
        initialize(ctx, *args, **kwargs)
        contexts.append(ctx)

    class Hash:
        def __init__(self, *args, **kwargs):
            self.actual = factory(*args, **kwargs)
        def update(self, raw):
            self.actual.update(raw)
            if not triggered:
                triggered.append(kind)
                if kind == "cancel":
                    event.set()
                else:
                    contexts[-1].deadline = time.perf_counter() - 1
        def hexdigest(self):
            return self.actual.hexdigest()

    monkeypatch.setattr(dsp._ExecutionContext, "__init__", init)
    monkeypatch.setattr(dsp.hashlib, "sha256", Hash)
    with pytest.raises(dsp.AudioDspCancelled if kind == "cancel" else dsp.AudioDspTimeout):
        dsp.resolve_audio_pair(old.pair_manifest, cancel_event=event)
    assert triggered == [kind]
    monkeypatch.undo()
    assert_old_kept(published)


def test_r005_relative_reference_and_typed_workdir_errors(published, tmp_path):
    _, work, old, _, _ = published
    sibling = tmp_path / "sibling-cwd"
    sibling.mkdir()
    previous_cwd = os.getcwd()
    try:
        os.chdir(sibling)
        relative = os.path.relpath(old.pair_manifest, sibling)
        assert ".." in relative
        assert dsp.resolve_audio_pair(relative) == (old.pcm_output, old.aac_output)
        invalid = tmp_path / "missing-workdir"
        with pytest.raises(dsp.AudioDspValidationError) as exc:
            dsp.resolve_audio_pair(old.pair_manifest, workdir=invalid)
        assert exc.value.code == "invalid_workdir"
        with pytest.raises(dsp.AudioDspValidationError) as outside:
            dsp.resolve_audio_pair(old.pair_manifest, workdir=old.pcm_output.parent)
        assert outside.value.code == "invalid_pair_reference"
    finally:
        os.chdir(previous_cwd)


def test_r005_reader_reads_reference_once_and_exact_byte_budget_succeeds(published, monkeypatch):
    _, work, old, raw, _ = published
    original = Path.open
    opens = []

    def opened(path, *args, **kwargs):
        if path == old.pair_manifest:
            opens.append(str(path))
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", opened)
    data = json.loads(raw)
    budget = len(raw) + data["pcm"]["bytes"] + data["aac"]["bytes"]
    pair = dsp.resolve_audio_pair(old.pair_manifest, max_bytes=budget, workdir=work)
    assert len(opens) == 1 and pair == (old.pcm_output, old.aac_output)
    assert pair[0].parent == pair[1].parent


@pytest.mark.parametrize("point", ["result_constructor", "serialization"])
def test_r001_new_reader_work_never_moves_fallible_result_build_after_commit(published, monkeypatch, point):
    source, work, old, _, _ = published
    if point == "result_constructor":
        def fail(*args, **kwargs):
            raise ValueError("injected precommit result failure")
        monkeypatch.setattr(dsp, "_make_result", fail)
    else:
        def fail(*args, **kwargs):
            raise ValueError("injected precommit JSON failure")
        monkeypatch.setattr(dsp.NormalizationResult, "to_json", fail)
    with pytest.raises(ValueError, match="precommit"):
        dsp.normalize_audio(source, work, CONFIG)
    monkeypatch.undo()
    assert_old_kept(published)


def test_r001_postcommit_deadline_cancel_does_not_reenter_result_or_reader(published, monkeypatch):
    source, work, old, _, hashes = published
    event = threading.Event()
    original_replace, build, serialize = os.replace, dsp._make_result, dsp.NormalizationResult.to_json
    committed, normal_context = [], []
    before = []

    def make_result(*args, **kwargs):
        assert not committed
        normal_context.append(kwargs["ctx"])
        before.append("build")
        return build(*args, **kwargs)

    def to_json(result):
        assert not committed
        before.append("json")
        return serialize(result)

    def replace(src, dst):
        original_replace(src, dst)
        if Path(dst) == old.pair_manifest:
            committed.append(True)
            event.set()
            normal_context[-1].deadline = time.perf_counter() - 1

    monkeypatch.setattr(dsp, "_make_result", make_result)
    monkeypatch.setattr(dsp.NormalizationResult, "to_json", to_json)
    monkeypatch.setattr(dsp.os, "replace", replace)
    result = dsp.normalize_audio(source, work, CONFIG, cancel_event=event)
    assert result.target_met and result.outputs_published and committed == [True]
    assert before == ["build", "json"]
    assert (sha(old.pcm_output), sha(old.aac_output)) == hashes
    monkeypatch.undo()
    assert dsp.resolve_audio_pair(old.pair_manifest) == (result.pcm_output, result.aac_output)
