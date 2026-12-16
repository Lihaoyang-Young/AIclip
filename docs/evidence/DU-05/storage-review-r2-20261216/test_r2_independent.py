"""New independent strong assertions for the selected corrected storage contract."""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path

import pytest
import server.storage as storage


def units(value):
    # Independent counter: each astral code point consumes two Windows units.
    return sum(2 if ord(c) > 0xFFFF else 1 for c in str(value))


def native(path):
    value = os.path.abspath(path)
    if value.startswith("\\\\?\\"):
        return Path(value)
    return Path("\\\\?\\UNC\\" + value[2:] if value.startswith("\\\\")
                else "\\\\?\\" + value)


def put(store, key, body):
    return store.publish(key, io.BytesIO(body),
                         expected_sha256=hashlib.sha256(body).hexdigest(),
                         expected_size=len(body), chunk_size=2)


def only(path, body):
    assert native(path).read_bytes() == body
    assert [p.name for p in native(path.parent).iterdir()] == [path.name]


@pytest.mark.parametrize("length", [247, 248, 249, 259, 260, 301])
@pytest.mark.parametrize("kind", ["drive", "unc"])
@pytest.mark.parametrize("mix", ["ascii", "bmp", "astral", "surrogate"])
def test_exact_units(length, kind, mix):
    start = "C:\\r2\\" if kind == "drive" else "\\\\r2-review-server\\share\\"
    piece = {"ascii": "abc", "bmp": "\u4e2d\u6587a",
             "astral": "\u4e2d\U0001f3aca",
             "surrogate": "a\ud800\udfff"}[mix]
    value = start
    while units(value + piece) <= length:
        value += piece
    value += "x" * (length - units(value))
    path = Path(value)
    assert units(path) == length
    assert units(path) == len(str(path).encode("utf-16-le", errors="surrogatepass")) // 2
    expected = path if length < 248 else native(path)
    actual = storage._io_path(path)
    assert actual == expected
    if length < 248:
        assert actual is path
    assert storage._io_path(actual) == expected


@pytest.mark.parametrize("kind", ["drive", "unc"])
@pytest.mark.parametrize("suffix", ["short", "\u4e2d\U0001f3ac" * 100, "\ud800\udfff" * 150])
def test_existing_prefix_exactly_preserved(kind, suffix):
    start = "\\\\?\\C:\\r2\\" if kind == "drive" else "\\\\?\\UNC\\r2-review-server\\share\\"
    path = Path(start + suffix)
    assert str(storage._io_path(path)) == str(path)
    assert storage._io_path(storage._io_path(path)) == path


def long_root(tmp_path, mix):
    value = tmp_path / "not-created-parent"
    part = {"bmp": "\u4e2d\u6587-root-",
            "astral": "\U0001f3ac-root-",
            "mixed": "\u4e2d\U0001f3ac-root-",
            "surrogate": "lone-\ud800-\udfff-"}[mix]
    while units(value / "asset.dat") < 335:
        value /= part * 3
    assert all(units(p) <= 255 for p in value.parts)
    assert not native(value).exists()
    return value


@pytest.mark.parametrize("operation", ["metadata", "immutable"])
@pytest.mark.parametrize("mix", ["bmp", "astral", "mixed", "surrogate"])
def test_uncreated_unicode_parents_real_ntfs(tmp_path, operation, mix):
    root = long_root(tmp_path, mix)
    target = root / "asset.dat"
    assert units(target) > 260
    if operation == "metadata":
        assert storage.atomic_write_bytes(target, b"old") == target
        assert storage.atomic_write_bytes(target, b"new") == target
        only(target, b"new")
    else:
        store = storage.AtomicFileStore(root)
        result, created = put(store, "asset.dat", b"old")
        assert created and result == target and not str(result).startswith("\\\\?\\")
        result2, created = put(store, "asset.dat", b"old")
        assert not created and result2 == target
        with pytest.raises(OSError, match="different content"):
            put(store, "asset.dat", b"new")
        only(target, b"old")
    print(json.dumps({"operation": operation, "mix": mix,
                      "path_characters": len(str(target)), "utf16_units": units(target),
                      "native_size": native(target).stat().st_size}))


@pytest.mark.parametrize("operation", ["metadata", "immutable"])
@pytest.mark.parametrize("failure", ["final", "fsync", "readback"])
def test_long_relative_real_returns_and_failure_retention(tmp_path, monkeypatch,
                                                        operation, failure):
    monkeypatch.chdir(tmp_path)
    root = Path("relative") / Path(*(["\u4e2d\U0001f3ac-long-segment"] * 16))
    target = root / "asset.dat"
    assert not target.is_absolute() and units(target.absolute()) > 400
    assert storage._io_path(target) == native(target)
    assert not native(root).exists()
    expected = target if operation == "metadata" else target.absolute()

    def execute(body):
        if operation == "metadata":
            return storage.atomic_write_bytes(target, body)
        return put(storage.AtomicFileStore(root), "asset.dat", body)[0]

    result = execute(b"old")
    assert result == expected
    assert result.is_absolute() == (operation == "immutable")
    assert not str(result).startswith("\\\\?\\")
    assert execute(b"old") == expected
    only(target, b"old")
    real_open = Path.open

    def fail(*a, **k):
        raise OSError("R2 relative injected " + failure)

    def readback(path, mode="r", *a, **k):
        if mode == "rb" and (".tmp-" in path.name or ".pending-" in path.name):
            fail()
        return real_open(path, mode, *a, **k)

    with monkeypatch.context() as m:
        if failure == "final":
            m.setattr(storage.os, "replace" if operation == "metadata" else "link", fail)
        elif failure == "fsync":
            m.setattr(storage.os, "fsync", fail)
        else:
            m.setattr(Path, "open", readback)
        with pytest.raises(OSError, match="R2 relative injected"):
            execute(b"new")
    only(target, b"old")
    print(json.dumps({"operation": operation, "failure": failure,
                      "logical_return": str(result), "relative": not result.is_absolute(),
                      "absolute_utf16_units": units(target.absolute())}))


@pytest.mark.parametrize("operation", ["metadata", "immutable"])
def test_short_relative_under_long_cwd_needs_internal_conversion(tmp_path, monkeypatch, operation):
    # SetCurrentDirectoryW itself rejects the >260-unit cwd used in attempt 01,
    # before storage is called. Keep cwd valid but target absolute form >=248.
    part = "cwd-\u4e2d\U0001f3ac" * 5
    padding = 240 - units(tmp_path) - 1 - units(part)
    assert padding >= 0
    root = tmp_path / (part + "x" * padding)
    assert units(root) == 240
    assert not native(root).exists()
    native(root).mkdir(parents=True)
    monkeypatch.chdir(native(root))
    target = Path("short-name.dat")
    assert units(target.absolute()) >= 248
    assert storage._io_path(target) == native(target)
    if operation == "metadata":
        result = storage.atomic_write_bytes(target, b"short-relative")
        assert result == target and not result.is_absolute()
    else:
        result, created = put(storage.AtomicFileStore(Path(".")), target.name, b"short-relative")
        assert created and result == target.resolve()
    only(target, b"short-relative")


@pytest.mark.parametrize("operation", ["metadata", "immutable"])
def test_explicit_prefixed_input_real_io(tmp_path, operation):
    root = native(tmp_path / "explicit-prefixed")
    target = root / "asset.dat"
    if operation == "metadata":
        assert storage.atomic_write_bytes(target, b"prefix") == target
    else:
        result, created = put(storage.AtomicFileStore(root), target.name, b"prefix")
        assert created and result == target
    only(target, b"prefix")


def test_ascii_short_relative_identity(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target = Path("short") / "metadata"
    assert units(target.absolute()) < 248
    assert storage._io_path(target) is target
    assert storage.atomic_write_bytes(target, b"short") == target
    assert target.read_bytes() == b"short"


def test_posix_static_no_host_claim():
    import inspect
    assert 'if os.name != "nt":\n        return path' in inspect.getsource(storage._io_path)
    assert 'if os.name != "posix":' in inspect.getsource(storage._fsync_directory)
