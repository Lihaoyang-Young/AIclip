"""Real long filesystem paths, immutable publication, and containment regressions."""

from __future__ import annotations

import hashlib
import io
import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import server.storage as storage


def native(path: Path) -> Path:
    """Independent test I/O adapter, including fixture creation on Windows."""
    if os.name != "nt":
        return path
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


@pytest.fixture
def long_root(tmp_path: Path) -> Path:
    root = tmp_path
    while len(str(root.absolute())) < 310:
        root /= "long-storage-segment-0123456789"
    # Leave the root nonexistent: production must mkdir deep parents too.
    assert len(str(root.absolute())) > 300
    return root


def publish(store: storage.AtomicFileStore, key: str, payload: bytes):
    return store.publish(
        key, io.BytesIO(payload), expected_sha256=hashlib.sha256(payload).hexdigest(),
        expected_size=len(payload), chunk_size=3,
    )


def assert_only_target(path: Path, payload: bytes) -> None:
    assert native(path).read_bytes() == payload
    assert [p.name for p in native(path.parent).iterdir()] == [path.name]


def test_atomic_write_long_target_and_cleanup(long_root: Path, monkeypatch) -> None:
    target = long_root / "metadata.json"
    assert storage.atomic_write_bytes(target, b"old") == target
    assert storage.atomic_write_bytes(target, b"new") == target
    assert_only_target(target, b"new")

    def fail_replace(*args, **kwargs):
        raise OSError("injected replace failure")

    monkeypatch.setattr(storage.os, "replace", fail_replace)
    with pytest.raises(OSError, match="injected replace"):
        storage.atomic_write_bytes(target, b"must not replace")
    assert_only_target(target, b"new")


def test_publish_long_target_idempotence_and_conflict(long_root: Path) -> None:
    store = storage.AtomicFileStore(long_root)
    key = "project/asset.mp4"
    target, created = publish(store, key, b"original")
    assert created
    assert logical(target) == long_root / key
    again, created = publish(store, key, b"original")
    assert again == target and not created
    with pytest.raises(OSError, match="different content"):
        publish(store, key, b"conflict")
    assert_only_target(target, b"original")


@pytest.mark.parametrize("kind", ["metadata", "immutable"])
def test_temporary_only_crosses_windows_limit(tmp_path: Path, kind: str) -> None:
    # Target is below MAX_PATH; its original, deliberately unshortened staging
    # basename crosses it. Keep this independent of product naming changes.
    root = tmp_path
    while len(str(root.absolute())) < 205:
        root /= "segment-012345"
    target = root / ("asset-" + "x" * max(1, 240 - len(str(root)) - 11))
    assert len(str(target.absolute())) < 260
    assert len(str(target.absolute())) + len(".pending-") + 32 > 260
    if kind == "metadata":
        assert storage.atomic_write_bytes(target, b"small") == target
    else:
        result, created = publish(storage.AtomicFileStore(root), target.name, b"small")
        assert logical(result) == target and created
    assert_only_target(target, b"small")


@pytest.mark.parametrize("failure", ["stream", "type", "hash", "size", "readback", "link"])
def test_publish_failure_retains_old_and_cleans_pending(
    long_root: Path, monkeypatch, failure: str,
) -> None:
    store = storage.AtomicFileStore(long_root)
    target, _ = publish(store, "p/asset.mp4", b"old")
    payload = b"new"
    source = io.BytesIO(payload)
    digest = hashlib.sha256(payload).hexdigest()
    size = len(payload)

    class BrokenStream(io.BytesIO):
        def read(self, size=-1):
            if self.tell():
                raise OSError("injected stream failure")
            return super().read(1)

    if failure == "stream":
        source = BrokenStream(payload)
    elif failure == "type":
        source = io.StringIO("not binary")
    elif failure == "hash":
        digest = "0" * 64
    elif failure == "size":
        size += 1
    elif failure == "readback":
        monkeypatch.setattr(storage, "hash_file", lambda *a, **k: "0" * 64)
    else:
        def fail_link(*args, **kwargs):
            raise OSError("injected link failure")
        monkeypatch.setattr(storage.os, "link", fail_link)
    with pytest.raises((OSError, TypeError)):
        store.publish("p/asset.mp4", source, expected_sha256=digest, expected_size=size)
    assert_only_target(target, b"old")


def test_atomic_readback_failure_preserves_old(long_root: Path, monkeypatch) -> None:
    target = long_root / "metadata.json"
    storage.atomic_write_bytes(target, b"old")
    original_open = Path.open

    def corrupt_readback(path, mode="r", *args, **kwargs):
        if mode == "rb" and ".tmp-" in path.name:
            return io.BytesIO(b"corrupt")
        return original_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", corrupt_readback)
    with pytest.raises(OSError, match="readback mismatch"):
        storage.atomic_write_bytes(target, b"new")
    assert_only_target(target, b"old")


@pytest.mark.parametrize("same_content", [False, True])
def test_concurrent_immutable_publishers(long_root: Path, monkeypatch, same_content: bool) -> None:
    store = storage.AtomicFileStore(long_root)
    barrier = threading.Barrier(2)
    real_link = os.link

    def synchronized_link(*args, **kwargs):
        barrier.wait(timeout=20)
        return real_link(*args, **kwargs)

    monkeypatch.setattr(storage.os, "link", synchronized_link)
    payloads = [b"first", b"first" if same_content else b"second"]

    def attempt(payload):
        try:
            path, created = publish(store, "p/immutable.mp4", payload)
            return payload, created, None
        except OSError as exc:
            return payload, False, str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, payloads))
    winners = [payload for payload, created, error in results if created and error is None]
    assert len(winners) == 1
    errors = [error for _, _, error in results if error]
    assert len(errors) == (0 if same_content else 1)
    if errors:
        assert "different content" in errors[0]
    assert_only_target(store.resolve("p/immutable.mp4"), winners[0])


@pytest.mark.parametrize("key", [
    "", ".", "..", "../outside", "/absolute", "p/../../outside", "p\\file",
    "p/\x00file", "C:/drive", "p/file:stream", "//server/share", "p//file",
    "p/./file", "p/file/",
])
def test_invalid_storage_keys_do_not_write(tmp_path: Path, key: str) -> None:
    root = tmp_path / "store"
    with pytest.raises(ValueError):
        publish(storage.AtomicFileStore(root), key, b"no write")
    assert not root.exists()


@pytest.mark.parametrize("outside", [True, False])
def test_symlink_container_boundary(tmp_path: Path, outside: bool) -> None:
    root = tmp_path / "store"
    root.mkdir()
    destination = tmp_path / "outside" if outside else root / "inside"
    destination.mkdir()
    alias = root / "alias"
    try:
        alias.symlink_to(destination, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"OS cannot create directory symlink: {exc}")
    store = storage.AtomicFileStore(root)
    if outside:
        with pytest.raises(ValueError, match="escapes"):
            publish(store, "alias/asset.mp4", b"no write")
        assert list(destination.iterdir()) == []
    else:
        target, created = publish(store, "alias/asset.mp4", b"inside")
        assert target == destination / "asset.mp4" and created
        assert target.read_bytes() == b"inside"


@pytest.mark.skipif(os.name != "nt", reason="Windows extended filesystem syntax")
def test_already_extended_root(long_root: Path) -> None:
    root = native(long_root)
    store = storage.AtomicFileStore(root)
    target, created = publish(store, "project/asset.mp4", b"extended")
    assert created and native(target).read_bytes() == b"extended"
    assert logical(target) == long_root / "project/asset.mp4"
    metadata = root / "metadata.json"
    assert storage.atomic_write_bytes(metadata, b"metadata") == metadata
    assert metadata.read_bytes() == b"metadata"


@pytest.mark.skipif(os.name != "nt", reason="Windows path syntax vectors")
@pytest.mark.parametrize("value, expected", [
    ("C:\\" + "segment\\" * 40 + "file", "\\\\?\\C:\\" + "segment\\" * 40 + "file"),
    ("\\\\server\\share\\" + "segment\\" * 40 + "file",
     "\\\\?\\UNC\\server\\share\\" + "segment\\" * 40 + "file"),
    ("\\\\?\\C:\\already\\file", "\\\\?\\C:\\already\\file"),
    ("\\\\?\\UNC\\server\\share\\file", "\\\\?\\UNC\\server\\share\\file"),
    ("C:\\short\\file", "C:\\short\\file"),
    ("relative\\file", "relative\\file"),
])
def test_windows_io_path_vectors(value: str, expected: str) -> None:
    assert storage._io_path(Path(value)) == Path(expected)
    assert storage._io_path(storage._io_path(Path(value))) == Path(expected)


def test_posix_io_path_unchanged(tmp_path: Path) -> None:
    if os.name == "nt":
        pytest.skip("POSIX host required; no os/pathlib platform monkeypatch")
    path = tmp_path / ("x" * 100) / "metadata"
    assert storage._io_path(path) is path
    assert storage._io_path(Path("relative")) == Path("relative")


@pytest.mark.skipif(os.name != "nt", reason="Windows junction boundary")
@pytest.mark.parametrize("outside", [True, False])
def test_windows_junction_container_boundary(tmp_path: Path, outside: bool) -> None:
    root = tmp_path / "store"
    root.mkdir()
    destination = tmp_path / "outside" if outside else root / "inside"
    destination.mkdir()
    alias = root / "alias"
    result = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(alias), str(destination)],
        capture_output=True, check=False,
    )
    assert result.returncode == 0, repr(result.stdout + result.stderr)
    store = storage.AtomicFileStore(root)
    if outside:
        with pytest.raises(ValueError, match="escapes"):
            publish(store, "alias/asset.mp4", b"no write")
        assert list(destination.iterdir()) == []
    else:
        target, created = publish(store, "alias/asset.mp4", b"inside")
        assert target == destination / "asset.mp4" and created
        assert target.read_bytes() == b"inside"
