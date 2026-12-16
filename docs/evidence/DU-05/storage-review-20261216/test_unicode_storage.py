"""Real valid NTFS roots whose UTF-16 length exceeds Python's character count."""
import hashlib
import io
from pathlib import Path

import pytest

import server.storage as storage


def native(path):
    return Path("\\\\?\\" + str(path.absolute()))


@pytest.mark.parametrize("operation", ["metadata", "immutable"])
def test_valid_astral_root_crosses_native_limit(tmp_path, operation):
    # Keep every component below NTFS's 255 UTF-16-unit limit.
    # The operand is <248 Python characters but >260 Windows UTF-16 units.
    padding = 228 - len(str(tmp_path)) - 1 - 50
    assert padding >= 0
    root = tmp_path / ("\U0001f3ac" * 50 + "x" * padding)
    target = root / "asset.dat"
    units = len(str(target).encode("utf-16-le")) // 2
    assert len(str(target)) < 248 and units > 260
    print({"operation": operation, "python_characters": len(str(target)),
           "utf16_units": units, "root_component_utf16_units":
           len(root.name.encode("utf-16-le")) // 2})
    # Independent actual NTFS preflight: the path and component ARE valid.
    native(root).mkdir(parents=True)
    native(target).write_bytes(b"old")
    assert native(target).read_bytes() == b"old"
    try:
        if operation == "metadata":
            assert storage.atomic_write_bytes(target, b"new") == target
            assert native(target).read_bytes() == b"new"
        else:
            store = storage.AtomicFileStore(root)
            # Check a new key so existing-content conflict isn't the failure.
            published, created = store.publish(
                "fresh.dat", io.BytesIO(b"new"),
                expected_sha256=hashlib.sha256(b"new").hexdigest(), expected_size=3)
            assert created and native(published).read_bytes() == b"new"
    finally:
        # Failure must leave the previous target untouched.
        if operation == "immutable":
            assert native(target).read_bytes() == b"old"
        assert all(".tmp-" not in p.name and ".pending-" not in p.name
                   for p in native(root).iterdir())
