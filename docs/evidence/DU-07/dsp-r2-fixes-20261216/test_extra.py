"""Independent R2 checks, not the Developer migration adapter."""
from __future__ import annotations

import array
import hashlib
import io
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading
import time
import wave

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT))
from server import audio_dsp as dsp
from server.audio_dsp_mux import package_aac

CONFIG = dsp.NormalizationConfig(mode="normalize")
RECORDS = HERE / os.environ.get("AICLIP_DSP_R2_EXTRA_RECORDS", "extra-01-records")
RECORDS.mkdir(exist_ok=True)


def emit(name, **facts):
    (RECORDS / (name + ".json")).write_text(
        json.dumps(facts, indent=2, allow_nan=False), encoding="utf-8")


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024*1024), b""):
            h.update(b)
    return h.hexdigest()


def command(args):
    p = subprocess.run(args, capture_output=True, timeout=90)
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")[-2000:]
    return p


@pytest.fixture(autouse=True)
def child_commands(request, monkeypatch):
    original = subprocess.Popen
    children = []
    def popen(*args, **kwargs):
        p = original(*args, **kwargs)
        children.append((args[0] if args else kwargs["args"], p))
        return p
    monkeypatch.setattr(subprocess, "Popen", popen)
    yield
    emit("commands-" + request.node.name.replace("/", "_"),
         children=[dict(argv=[str(a) for a in args], pid=p.pid, rc=p.poll()) for args, p in children])
    assert all(p.poll() is not None for _, p in children)


def media(path, samples=48000, frequency=440):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(48000)
        f.writeframes(b"".join(struct.pack("<hh", *([int(8000*math.sin(2*math.pi*frequency*i/48000))]*2))
                               for i in range(samples)))
    return path


@pytest.fixture
def published(tmp_path):
    source = media(tmp_path / "source.wav")
    work = tmp_path / "work"
    work.mkdir()
    old = dsp.normalize_audio(source, work, CONFIG)
    assert old.target_met
    return source, work, old, old.pair_manifest.read_bytes(), (sha(old.pcm_output), sha(old.aac_output))


def unchanged(p):
    _, _, old, ref, hashes = p
    return old.pair_manifest.read_bytes() == ref and (sha(old.pcm_output), sha(old.aac_output)) == hashes


def test_source_named_lock_is_never_deleted(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    source = media(work / ".audio.lock")
    before = sha(source)
    error = None
    try:
        dsp.normalize_audio(source, work, CONFIG)
    except dsp.AudioDspError as exc:
        error = exc.code
    facts = dict(error=error, existed_before=True, exists_after=source.exists(),
                 source_sha_before=before, source_sha_after=sha(source) if source.exists() else None)
    emit("R2-lock-name-source", **facts)
    assert source.exists() and sha(source) == before, facts


def test_existing_lock_path_content_is_never_deleted(tmp_path):
    source = media(tmp_path / "source.wav")
    work = tmp_path / "work"
    work.mkdir()
    artifact = work / ".audio.lock"
    artifact.write_bytes(b"retained-user-file-do-not-delete")
    result, error = None, None
    try:
        result = dsp.normalize_audio(source, work, CONFIG)
    except dsp.AudioDspError as exc:
        error = exc.code
    facts = dict(error=error, status=result.status if result else None,
                 original_file_exists=artifact.exists(),
                 original_file_kept=artifact.exists() and artifact.read_bytes() == b"retained-user-file-do-not-delete")
    emit("R2-lock-name-existing", **facts)
    assert facts["original_file_kept"], facts


@pytest.mark.parametrize("mutation", ["wrong_hash", "missing_hash", "same_size_corrupt_media", "wrong_samples"])
def test_resolver_rejects_corruption_not_only_length(published, mutation):
    source, work, old, raw, hashes = published
    data = json.loads(raw)
    if mutation == "wrong_hash":
        data["pcm"]["sha256"] = "0"*64
    elif mutation == "missing_hash":
        data["aac"].pop("sha256")
    elif mutation == "wrong_samples":
        data["samples"] = False
    else:
        with old.pcm_output.open("r+b") as f:
            f.write(b"DEAD")
    if mutation != "same_size_corrupt_media":
        old.pair_manifest.write_text(json.dumps(data), encoding="utf-8")
    accepted, error = None, None
    try:
        pair = dsp.resolve_audio_pair(old.pair_manifest)
        accepted = [p.name for p in pair]
    except dsp.AudioDspValidationError as exc:
        error = exc.code
    emit("R2-resolver-" + mutation, accepted_pair=accepted, error=error,
         recorded_pcm_hash=data["pcm"].get("sha256"), actual_pcm_hash=sha(old.pcm_output))
    assert error == "invalid_pair_reference" and accepted is None


@pytest.mark.parametrize("kind", ["oversize", "traversal", "absolute_version", "wrong_bytes"])
def test_resolver_obvious_bad_reference_rejected(published, kind):
    _, _, old, raw, _ = published
    data = json.loads(raw)
    if kind == "oversize":
        old.pair_manifest.write_bytes(b" "*16385)
    else:
        if kind == "traversal":
            data["version"] = "../" + data["version"]
        elif kind == "absolute_version":
            data["version"] = str(old.pcm_output.parent)
        else:
            data["aac"]["bytes"] += 1
        old.pair_manifest.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(dsp.AudioDspValidationError) as exc:
        dsp.resolve_audio_pair(old.pair_manifest)
    emit("R2-resolver-bad-" + kind, error=exc.value.code)
    assert exc.value.code == "invalid_pair_reference"


def test_logical_aac_hint_cannot_alias_commit_reference(tmp_path):
    source = media(tmp_path / "source.wav")
    work = tmp_path / "work"
    work.mkdir()
    pcm = work / "logical.wav"
    aac = work / "logical.wav.pair.json"
    aac.write_bytes(b"legacy-success-at-legal-aac-hint")
    result, error = None, None
    try:
        result = dsp.normalize_audio(source, work, CONFIG, output_pcm_path=pcm, output_aac_path=aac)
    except dsp.AudioDspError as exc:
        error = exc.code
    emit("R2-logical-reference-alias", error=error, status=result.status if result else None,
         old_hint_kept=aac.read_bytes() == b"legacy-success-at-legal-aac-hint")
    assert aac.read_bytes() == b"legacy-success-at-legal-aac-hint"


def test_valid_previous_aac_at_logical_hint_is_never_replaced(published):
    source, work, old, raw, hashes = published
    pcm = work / "different-logical.wav"
    hint = work / "different-logical.wav.pair.json"
    hint.write_bytes(old.aac_output.read_bytes())
    original = sha(hint)
    command(["ffmpeg", "-v", "error", "-xerror", "-i", str(hint), "-f", "null", "-"])
    result = dsp.normalize_audio(source, work, CONFIG, output_pcm_path=pcm, output_aac_path=hint)
    emit("R2-valid-aac-reference-alias", before_sha=original, after_sha=sha(hint),
         status=result.status, previous_valid_aac_kept=sha(hint) == original,
         unrelated_current_reference_kept=unchanged(published))
    assert sha(hint) == original


@pytest.mark.parametrize("point", ["precommit", "postcommit"])
def test_deadline_linearization_and_history(published, monkeypatch, point):
    source, work, old, raw, hashes = published
    verify, replace = dsp._verify_source, os.replace
    contexts = []
    triggered = []
    def verification(ctx):
        verify(ctx)
        contexts.append(ctx)
        if point == "precommit" and list(work.glob(".audio-ref-*")):
            ctx.deadline = time.perf_counter()-1
            triggered.append(point)
    def commit(src, dst):
        replace(src, dst)
        if point == "postcommit" and Path(dst) == old.pair_manifest:
            contexts[-1].deadline = time.perf_counter()-1
            triggered.append(point)
    monkeypatch.setattr(dsp, "_verify_source", verification)
    monkeypatch.setattr(dsp.os, "replace", commit)
    if point == "precommit":
        with pytest.raises(dsp.AudioDspTimeout):
            dsp.normalize_audio(source, work, CONFIG)
        assert unchanged(published)
    else:
        new = dsp.normalize_audio(source, work, CONFIG)
        assert new.target_met and dsp.resolve_audio_pair(old.pair_manifest) == (new.pcm_output, new.aac_output)
        assert (sha(old.pcm_output), sha(old.aac_output)) == hashes
    emit("R2-timeout-" + point, triggered=triggered, commit_won=point == "postcommit")
    assert triggered == [point]


def test_readers_observe_single_pair_and_old_versions_survive(published):
    source, work, old, raw, hashes = published
    stop = threading.Event()
    observed, errors = [], []
    def reader():
        while not stop.is_set():
            try:
                pair = dsp.resolve_audio_pair(old.pair_manifest)
                observed.append((pair[0].parent.name, pair[1].parent.name))
                assert sha(pair[0]) == hashes[0] and sha(pair[1]) == hashes[1]
            except Exception as exc:
                errors.append(type(exc).__name__)
            stop.wait(.005)
    t = threading.Thread(target=reader)
    t.start()
    commits, blocked = [], []
    try:
        for _ in range(3):
            try:
                new = dsp.normalize_audio(source, work, CONFIG)
                commits.append(new.pcm_output.parent.name)
            except dsp.AudioDspError as exc:
                blocked.append(exc.code)
    finally:
        stop.set()
        t.join(timeout=10)
    emit("R2-concurrent-reader", observations=len(observed), distinct_pairs=len(set(observed)),
         errors=errors, commits=commits, blocked=blocked, old_hashes_kept=(sha(old.pcm_output), sha(old.aac_output)) == hashes)
    assert not errors and observed and all(a == b for a, b in observed)
    assert commits and (sha(old.pcm_output), sha(old.aac_output)) == hashes


def boxes(raw, start=0, end=None):
    end = len(raw) if end is None else end
    at = start
    result = {}
    while at < end:
        size, kind = struct.unpack_from(">I4s", raw, at)
        header = 8
        if size == 1:
            size = struct.unpack_from(">Q", raw, at+8)[0]
            header = 16
        assert size >= header and at+size <= end, (kind, at, size, end)
        assert kind not in result
        result[kind] = (at, at+header, at+size)
        at += size
    assert at == end
    return result


def children(raw, item):
    return boxes(raw, item[1], item[2])


@pytest.mark.parametrize("n", [1, 1023, 1024, 1025, 19199, 19200, 48001])
def test_mux_box_tables_and_native_container_decode_match(tmp_path, n):
    source = media(tmp_path / "source.wav", samples=n, frequency=997)
    prefix = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror", "-f", "wav", "-i", str(source),
              "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-profile:a", "aac_low"]
    adts = command([*prefix, "-f", "adts", "pipe:1"]).stdout
    output = tmp_path / "independent.m4a"
    with output.open("w+b", buffering=0) as f:
        package_aac(io.BytesIO(adts), f, n, lambda h, b: h.write(b))
    reference = tmp_path / "native.m4a"
    command([*prefix, "-f", "ipod", str(reference)])
    raw = output.read_bytes()
    top = boxes(raw)
    assert set(top) == {b"ftyp", b"mdat", b"moov"}
    moov = children(raw, top[b"moov"])
    trak = children(raw, moov[b"trak"])
    edit = children(raw, trak[b"edts"])[b"elst"]
    assert struct.unpack_from(">IIII", raw, edit[1]) == (0, 1, n, 1024)
    mdia = children(raw, trak[b"mdia"])
    mdhd = mdia[b"mdhd"]
    assert struct.unpack_from(">II", raw, mdhd[1]+12) == (48000, n+1024)
    stbl = children(raw, children(raw, mdia[b"minf"])[b"stbl"])
    stsz = stbl[b"stsz"]
    zero, count = struct.unpack_from(">II", raw, stsz[1]+4)
    assert zero == 0 and count == (n+1023)//1024+1
    sizes = struct.unpack_from(">"+"I"*count, raw, stsz[1]+12)
    assert sum(sizes) == top[b"mdat"][2]-top[b"mdat"][1]
    stco = stbl[b"stco"]
    assert struct.unpack_from(">II", raw, stco[1]+4) == (1, top[b"mdat"][1])
    stts = stbl[b"stts"]
    entries = struct.unpack_from(">I", raw, stts[1]+4)[0]
    table = [struct.unpack_from(">II", raw, stts[1]+8+i*8) for i in range(entries)]
    assert sum(c for c, d in table) == count and sum(c*d for c, d in table) == n+1024
    assert all(c > 0 and 0 < d <= 1024 for c, d in table)
    decoded = []
    for p in (output, reference):
        decoded.append(command(["ffmpeg", "-v", "error", "-xerror", "-i", str(p),
                                "-af", "pan=stereo|c0=c0|c1=c1", "-c:a", "pcm_f32le", "-f", "f32le", "pipe:1"]).stdout)
    emit("R2-mux-" + str(n), samples=n, boxes={k.decode():v for k,v in top.items()},
         packet_count=count, stts=table, decoded_bytes=[len(d) for d in decoded],
         native_pcm_equal=decoded[0] == decoded[1], decoded_sha=[hashlib.sha256(d).hexdigest() for d in decoded])
    assert len(decoded[0]) == len(decoded[1]) == n*8 and decoded[0] == decoded[1]
