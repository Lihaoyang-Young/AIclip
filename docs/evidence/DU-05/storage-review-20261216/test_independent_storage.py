"""Independent, local NTFS review checks; not product tests or DU acceptance."""
from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import pytest
import server.storage as storage


def native(path):
    value = os.path.abspath(path)
    return Path(value if value.startswith("\\\\?\\") else
                "\\\\?\\UNC\\" + value[2:] if value.startswith("\\\\") else
                "\\\\?\\" + value)


def put(store, key, body):
    return store.publish(key, io.BytesIO(body),
                         expected_sha256=hashlib.sha256(body).hexdigest(),
                         expected_size=len(body), chunk_size=2)


@pytest.fixture
def deep(tmp_path):
    path = tmp_path
    while len(str(path)) < 330:
        path /= "independent-ntfs-long-path"
    return path


def only(path, body):
    assert native(path).read_bytes() == body
    assert sorted(p.name for p in native(path.parent).iterdir()) == [path.name]


@pytest.mark.parametrize("length", [247, 248, 249, 259, 260, 301])
@pytest.mark.parametrize("kind", ["drive", "unc"])
def test_exact_helper_boundaries(length, kind):
    start = "C:\\review\\" if kind == "drive" else "\\\\review-server\\share\\"
    value = start + "x" * (length - len(start))
    path = Path(value)
    actual = storage._io_path(path)
    expected = path if length < 248 else native(path)
    assert actual == expected
    assert storage._io_path(actual) == expected


@pytest.mark.parametrize("value", ["relative/file", ".", "../relative/file",
                                  "C:\\review\\file",
                                  "\\\\?\\C:\\review\\file",
                                  "\\\\?\\UNC\\review-server\\share\\file"])
def test_short_relative_and_prefixed_unchanged(value):
    path = Path(value)
    assert storage._io_path(path) == path


def test_long_relative_helper_contract():
    # Deliberately literal expectation from the helper docstring.
    # No real I/O, no mocked success; failure is a contract discrepancy.
    path = Path("segment/" * 40 + "file")
    assert not path.is_absolute()
    assert storage._io_path(path) == path


def test_real_long_paths_logical_returns(deep):
    target = deep / "internal.json"
    assert len(str(target)) > 260
    result = storage.atomic_write_bytes(target, b"first")
    assert result == target and not str(result).startswith("\\\\?\\")
    only(target, b"first")
    store = storage.AtomicFileStore(deep)
    first, created = put(store, "project/object.mp4", b"body")
    assert created
    second, created = put(store, "project/object.mp4", b"body")
    assert not created and first == second
    assert not str(first).startswith("\\\\?\\")
    assert not str(second).startswith("\\\\?\\")
    assert not str(store.resolve("project/object.mp4")).startswith("\\\\?\\")
    only(first, b"body")
    print(json.dumps({"target_length": len(str(first)), "returned": str(first)}))


@pytest.mark.parametrize("operation", ["metadata", "immutable"])
@pytest.mark.parametrize("stage", ["mkdir", "open", "write", "flush", "fsync", "read", "final"])
def test_real_staging_failures(deep, monkeypatch, operation, stage):
    target = deep / "old.dat"
    if operation == "metadata":
        storage.atomic_write_bytes(target, b"old")
    else:
        put(storage.AtomicFileStore(deep), target.name, b"old")
    real_open = Path.open
    real_mkdir = Path.mkdir

    def fail(*a, **k):
        raise OSError("review injected " + stage)

    class Wrapped:
        def __init__(self, file):
            self.file = file

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return self.file.__exit__(*a)

        def __getattr__(self, name):
            if name == stage:
                return fail
            return getattr(self.file, name)

    def opened(path, mode="r", *a, **k):
        if ".tmp-" in path.name or ".pending-" in path.name:
            if stage == "open":
                fail()
            file = real_open(path, mode, *a, **k)
            return Wrapped(file)
        return real_open(path, mode, *a, **k)

    def mkdir(path, *a, **k):
        if stage == "mkdir":
            fail()
        return real_mkdir(path, *a, **k)

    with monkeypatch.context() as m:
        m.setattr(Path, "open", opened)
        m.setattr(Path, "mkdir", mkdir)
        if stage == "fsync":
            m.setattr(storage.os, "fsync", fail)
        if stage == "final":
            m.setattr(storage.os, "replace" if operation == "metadata" else "link", fail)
        with pytest.raises(OSError, match="review injected"):
            if operation == "metadata":
                storage.atomic_write_bytes(target, b"new")
            else:
                put(storage.AtomicFileStore(deep), target.name, b"new")
    only(target, b"old")


@pytest.mark.parametrize("same", [True, False])
def test_ntfs_race(deep, monkeypatch, same):
    store = storage.AtomicFileStore(deep)
    link = os.link
    barrier = threading.Barrier(4)

    def synchronized(*a, **k):
        barrier.wait(timeout=20)
        return link(*a, **k)

    def attempt(body):
        try:
            p, won = put(store, "project/immutable.bin", body)
            return body, won, None
        except OSError as exc:
            return body, False, str(exc)

    monkeypatch.setattr(storage.os, "link", synchronized)
    bodies = [b"same"] * 4 if same else [bytes([i]) * 8 for i in range(4)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        result = list(pool.map(attempt, bodies))
    winners = [body for body, won, err in result if won and err is None]
    assert len(winners) == 1
    assert len([err for _, _, err in result if err]) == (0 if same else 3)
    assert all(err is None or "different content" in err for _, _, err in result)
    only(store.resolve("project/immutable.bin"), winners[0])
    print(result)


@pytest.mark.parametrize("key", [
    "", ".", "..", "p/../outside", "p//x", "p/./x", "p/x/", "/x",
    "C:/x", "C:x", "p/x:ads", "//server/share/x", "p\\x", "p/\0x",
    "p/..", "./p", "p///x", "\\\\?\\C:\\x",
])
def test_reject_before_ntfs_write(tmp_path, key):
    root = tmp_path / "uncreated"
    with pytest.raises(ValueError):
        put(storage.AtomicFileStore(root), key, b"not written")
    assert not root.exists()


@pytest.mark.parametrize("outside", [True, False])
def test_actual_junction(tmp_path, outside):
    root = tmp_path / "root"
    destination = tmp_path / "outside" if outside else root / "inside"
    root.mkdir()
    destination.mkdir()
    alias = root / "alias"
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(alias), str(destination)],
                            capture_output=True)
    assert result.returncode == 0, repr(result.stdout + result.stderr)
    store = storage.AtomicFileStore(root)
    if outside:
        with pytest.raises(ValueError, match="escapes"):
            put(store, "alias/object", b"forbidden")
        assert list(destination.iterdir()) == []
    else:
        target, created = put(store, "alias/object", b"inside")
        assert created and target == destination / "object"
        only(target, b"inside")


def test_short_vs_long_consumer_boundary(deep):
    store = storage.AtomicFileStore(deep)
    target, created = put(store, "project/asset.mp4", b"synthetic boundary")
    assert created and native(target).stat().st_size == 18
    try:
        observed = target.read_bytes()
        raw = {"read": observed.decode()}
    except OSError as exc:
        raw = {"exception": type(exc).__name__, "winerror": exc.winerror}
    print(json.dumps({"raw_consumer": raw, "length": len(str(target))}))
    # Boundary probe, not a claim that raw application consumers work.
    assert native(target).read_bytes() == b"synthetic boundary"


def test_relative_metadata_return(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target = Path("relative") / "metadata"
    assert storage.atomic_write_bytes(target, b"relative") == target
    assert target.read_bytes() == b"relative"


def test_compatibility_against_frozen_baseline(tmp_path):
    baseline = subprocess.check_output([
        "git", "show", "5fbdd26774ea6bf8f42df3e1059464762c1ad30e:server/storage.py",
    ], text=True, encoding="utf-8")
    namespace = {"__name__": "storage_baseline_review"}
    exec(compile(baseline, "<fixed baseline storage>", "exec"), namespace)
    before = namespace["AtomicFileStore"](tmp_path)
    after = storage.AtomicFileStore(tmp_path)
    for key in ["project/asset.mp4", "p/exports/id.mp4", "p/music.wav",
                "p/subtitles/id.vtt", "p/proxy/id.json", "p/a-b_01"]:
        assert before.resolve(key) == after.resolve(key)
    changes = []
    for key in [".", "p//file", "p/./file", "p/file/"]:
        old = str(before.resolve(key))
        with pytest.raises(ValueError):
            after.resolve(key)
        changes.append({"key": key, "baseline_accepts": old, "target_rejects": True})
    print(json.dumps(changes))


def test_posix_branch_static_only():
    import inspect
    source = inspect.getsource(storage._io_path)
    assert 'if os.name != "nt":\n        return path' in source
    source = inspect.getsource(storage._fsync_directory)
    assert 'if os.name != "posix":' in source
    assert "os.fsync(descriptor)" in source
    # No platform monkeypatch; NOT a real POSIX host result.
