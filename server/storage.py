"""Same-directory temporary writes and safe immutable artifact publication."""

from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path, PurePosixPath
from typing import BinaryIO

from server.cache import hash_file


def _comparison_path(path: Path) -> Path:
    """Normalize only Windows' extended prefix for root containment comparison.

    Keep the original resolved target for I/O.  Depending on whether another
    thread has just created the parent, Windows may return ``\\\\?\\C:\\...`` for
    one path and ``C:\\...`` for its equally resolved root.
    """
    value = str(path)
    if value.startswith("\\\\?\\UNC\\"):
        return Path("\\\\" + value[8:])
    if value.startswith("\\\\?\\"):
        return Path(value[4:])
    return path


def _io_path(path: Path) -> Path:
    """Adapt only long Windows filesystem operands, not logical/public paths.

    Use the directory-safe MAX_PATH boundary (260 - 12) in UTF-16 code units,
    including for parents of not-yet-created files. Temporary names can cross
    this boundary even when the destination does not. POSIX I/O is unchanged.
    Keep the operand unchanged when its absolute form is short; long relative
    operands must be absolutized internally for extended Windows I/O. Logical
    return paths are unchanged. abspath is lexical: containment/symlink
    resolution remains resolve()'s job.
    """
    if os.name != "nt":
        return path
    value = os.path.abspath(path)
    if value.startswith("\\\\?\\"):
        return Path(value)
    if len(value.encode("utf-16-le", errors="surrogatepass")) // 2 < 248:
        return path
    if value.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + value[2:])
    return Path("\\\\?\\" + value)


def _fsync_directory(path: Path) -> None:
    if os.name != "posix":
        return
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def atomic_write_bytes(path: Path | str, payload: bytes) -> Path:
    """Replace a small internal file only after a complete fsync + readback.

    A failed write leaves any previous destination untouched and removes its own
    unique temporary file.  Authoritative ProjectState remains in SQLite; this is
    for internal metadata only, not a second project-state source.
    """
    target = Path(path)
    _io_path(target.parent).mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.tmp-{uuid.uuid4().hex}")
    temporary_io = _io_path(temporary)
    try:
        with temporary_io.open("xb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        with temporary_io.open("rb") as stream:
            observed = stream.read()
        if observed != payload:
            raise OSError("atomic write readback mismatch")
        os.replace(temporary_io, _io_path(target))
        _fsync_directory(target.parent)
        return target
    finally:
        temporary_io.unlink(missing_ok=True)


class AtomicFileStore:
    """Publish immutable files below a server-controlled root, never by user path."""

    def __init__(self, root: Path | str):
        self.root = Path(root).resolve()

    def resolve(self, storage_key: str) -> Path:
        if not storage_key or "\\" in storage_key or "\x00" in storage_key:
            raise ValueError("invalid storage key")
        pure = PurePosixPath(storage_key)
        if pure.is_absolute() or any(
            part in {"", ".", ".."} for part in storage_key.split("/")
        ):
            raise ValueError("storage key must be a clean relative POSIX path")
        if any(":" in part for part in pure.parts):
            raise ValueError("drive/ADS syntax is not allowed in storage keys")
        target = (self.root / Path(*pure.parts)).resolve()
        try:
            _comparison_path(target).relative_to(_comparison_path(self.root))
        except ValueError as exc:
            raise ValueError("storage key escapes the storage root") from exc
        return target

    def publish(
        self,
        storage_key: str,
        source: BinaryIO,
        *,
        expected_sha256: str,
        expected_size: int,
        chunk_size: int = 1024 * 1024,
    ) -> tuple[Path, bool]:
        """Stream to a temporary file, validate, then hard-link atomically.

        Returns ``(path, published)``.  If the immutable target already exists it
        must have exactly the declared hash/size; no existing artifact is ever
        overwritten.  Hard-link publication avoids ``os.replace`` overwriting a
        racer's different artifact.
        """
        if len(expected_sha256) != 64 or any(
            character not in "0123456789abcdef" for character in expected_sha256.lower()
        ):
            raise ValueError("expected_sha256 must be complete SHA-256")
        if expected_size < 0 or chunk_size <= 0:
            raise ValueError("invalid size/chunk_size")
        target = self.resolve(storage_key)
        _io_path(target.parent).mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.pending-{uuid.uuid4().hex}")
        temporary_io = _io_path(temporary)
        target_io = _io_path(target)
        digest = hashlib.sha256()
        size = 0
        try:
            with temporary_io.open("xb") as output:
                while True:
                    chunk = source.read(chunk_size)
                    if not chunk:
                        break
                    if not isinstance(chunk, bytes):
                        raise TypeError("source must be a binary stream")
                    output.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
                output.flush()
                os.fsync(output.fileno())
            actual_hash = digest.hexdigest()
            if size != expected_size or actual_hash != expected_sha256.lower():
                raise OSError("published content does not match its declared size/hash")
            # Independent streaming readback catches incomplete/corrupt staging.
            if hash_file(temporary_io, chunk_size=chunk_size) != actual_hash:
                raise OSError("published content readback hash mismatch")
            try:
                os.link(temporary_io, target_io)
                published = True
            except FileExistsError:
                if (
                    target_io.stat().st_size != expected_size
                    or hash_file(target_io, chunk_size=chunk_size) != expected_sha256.lower()
                ):
                    raise OSError("immutable target already exists with different content")
                published = False
            _fsync_directory(target.parent)
            return target, published
        finally:
            temporary_io.unlink(missing_ok=True)
