"""Real NTFS astral/relative storage I/O plus exact UTF-16 helper boundaries."""
from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path

import pytest

import server.storage as storage

pytestmark = pytest.mark.skipif(os.name != "nt", reason="real Windows filesystem paths")


def units(value) -> int:
    return len(str(value).encode("utf-16-le", errors="surrogatepass")) // 2


def native(path: Path) -> Path:
    """Independent fixture adapter, deliberately unconditional for Windows."""
    value = os.path.abspath(path)
    if value.startswith("\\\\?\\"):
        return Path(value)
    if value.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + value[2:])
    return Path("\\\\?\\" + value)


def logical(path: Path) -> Path:
    value = str(path)
    if value.startswith("\\\\?\\UNC\\"):
        return Path("\\\\" + value[8:])
    if value.startswith("\\\\?\\"):
        return Path(value[4:])
    return path


def put(store, key, body):
    return store.publish(key, io.BytesIO(body),
                         expected_sha256=hashlib.sha256(body).hexdigest(),
                         expected_size=len(body), chunk_size=2)


def only(target, body):
    assert native(target).read_bytes() == body
    assert [p.name for p in native(target.parent).iterdir()] == [target.name]


@pytest.fixture
def astral_root(tmp_path):
    # Match Reviewer's 238-code-point / 288-unit target, not a shorter workaround.
    # Keep the Reviewer's EXACT 238/288 case whenever the unchanged tmp_path
    # permits it. A deeper root must test a LONGER path, never relocate/shorten.
    target_characters = max(238, len(str(tmp_path)) + 1 + 50 + len("/asset.dat") + 1)
    padding = target_characters - len("/asset.dat") - len(str(tmp_path)) - 1 - 50
    assert padding >= 0
    root = tmp_path / ("\U0001f3ac" * 50 + "x" * padding)
    target = root / "asset.dat"
    assert len(str(target)) == target_characters and units(target) == target_characters + 50
    assert target_characters >= 238 and units(target) >= 288
    assert all(units(part) <= 255 for part in root.parts)
    print({"target_characters": len(str(target)), "target_utf16_units": units(target),
           "root_characters": len(str(root)), "root_utf16_units": units(root),
           "component_utf16_units": units(root.name)})
    # Preflight a separate, equally valid NTFS component. Product root stays absent.
    probe_root = root.with_name(root.name[:-1] + "p")
    assert len(str(probe_root)) == len(str(root)) and units(probe_root) == units(root)
    native(probe_root).mkdir(parents=True)
    probe = probe_root / "asset.dat"
    native(probe).write_bytes(b"NTFS preflight")
    assert native(probe).read_bytes() == b"NTFS preflight"
    assert not native(root).exists()
    return root


def test_real_astral_metadata_preserves_old_and_cleans(astral_root, monkeypatch):
    target = astral_root / "asset.dat"
    assert storage.atomic_write_bytes(target, b"old") == target
    assert storage.atomic_write_bytes(target, b"new") == target
    only(target, b"new")

    def fail_replace(*args, **kwargs):
        raise OSError("astral injected replace failure")

    monkeypatch.setattr(storage.os, "replace", fail_replace)
    with pytest.raises(OSError, match="astral injected replace"):
        storage.atomic_write_bytes(target, b"must not overwrite")
    only(target, b"new")


def test_real_astral_immutable_preserves_old_and_cleans(astral_root, monkeypatch):
    store = storage.AtomicFileStore(astral_root)
    target, created = put(store, "asset.dat", b"old")
    assert created and logical(target) == astral_root / "asset.dat"
    same, created = put(store, "asset.dat", b"old")
    assert same == target and not created
    with pytest.raises(OSError, match="different content"):
        put(store, "asset.dat", b"conflict")
    only(target, b"old")
    with pytest.raises(OSError, match="declared size/hash"):
        store.publish("fresh.dat", io.BytesIO(b"bad"), expected_sha256="0" * 64,
                      expected_size=3)
    only(target, b"old")

    def fail_link(*args, **kwargs):
        raise OSError("astral injected link failure")

    monkeypatch.setattr(storage.os, "link", fail_link)
    with pytest.raises(OSError, match="astral injected link"):
        put(store, "fresh.dat", b"new")
    only(target, b"old")


@pytest.mark.parametrize("length", [247, 248, 249, 259, 260, 301])
@pytest.mark.parametrize("kind", ["drive", "unc"])
def test_windows_utf16_exact_boundary(length, kind):
    start = "C:\\storage\\" if kind == "drive" else "\\\\storage-server\\share\\"
    value = start + "\U0001f3ac" * 50
    value += "x" * (length - units(value))
    path = Path(value)
    assert units(path) == length and len(str(path)) == length - 50
    expected = path if length < 248 else native(path)
    assert storage._io_path(path) == expected
    assert storage._io_path(expected) == expected


@pytest.mark.parametrize("kind", ["metadata", "immutable"])
def test_real_long_relative_io_and_logical_returns(tmp_path, monkeypatch, kind):
    monkeypatch.chdir(tmp_path)
    root = Path("segment") / Path(*(["relative-storage-segment"] * 12))
    target = root / "asset.dat"
    assert not target.is_absolute() and units(target.absolute()) > 300
    assert storage._io_path(target) == native(target)
    assert storage._io_path(storage._io_path(target)) == native(target)
    print({"kind": kind, "relative_characters": len(str(target)),
           "absolute_utf16_units": units(target.absolute())})
    if kind == "metadata":
        assert storage.atomic_write_bytes(target, b"old") == target
        assert storage.atomic_write_bytes(target, b"new") == target
        only(target, b"new")
    else:
        result, created = put(storage.AtomicFileStore(root), "asset.dat", b"old")
        assert result.is_absolute() and logical(result) == target.absolute() and created
        again, created = put(storage.AtomicFileStore(root), "asset.dat", b"old")
        assert again == result and not created
        with pytest.raises(OSError, match="different content"):
            put(storage.AtomicFileStore(root), "asset.dat", b"new")
        only(result, b"old")


def test_real_short_relative_unchanged(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target = Path("short") / "metadata"
    assert units(target.absolute()) < 248
    assert storage._io_path(target) is target
    assert storage.atomic_write_bytes(target, b"short") == target
    assert target.read_bytes() == b"short"
