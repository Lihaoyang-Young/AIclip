"""Local filesystem operands, separate from logical paths and authorization."""
from __future__ import annotations

import ntpath
import os
from pathlib import Path


def windows_io_name(value: str, *, force_extended: bool = False) -> str:
    """Pure absolute Windows drive/UNC adapter; usable as vectors on any OS."""
    if "\x00" in value:
        raise ValueError("embedded null byte")
    if value.startswith("\\\\?\\"):
        return value
    if not ntpath.isabs(value) or not ntpath.splitdrive(value)[0]:
        raise ValueError("an absolute Windows drive or UNC path is required")
    value = ntpath.normpath(value)
    if len(value.encode("utf-16-le", errors="surrogatepass")) // 2 < 248 and not force_extended:
        return value
    if value.startswith("\\\\"):
        return "\\\\?\\UNC\\" + value[2:]
    return "\\\\?\\" + value


def io_path(path: Path | str, *, force_extended: bool = False) -> Path:
    """Adapt Windows I/O operands, not logical/public return paths.

    Threshold is directory-safe MAX_PATH (260-12), measured in UTF-16 units.
    Short operands and POSIX operands retain their input form. Long relative
    operands are absolutized internally for extended Windows I/O; callers
    retain logical return paths. abspath is lexical, not symlink resolution.
    force_extended is for temporary-directory/walk parents: generated children
    can cross the boundary even when the parent does not.
    """
    original = path if isinstance(path, Path) else Path(path)
    if os.name != "nt":
        return original
    value = os.path.abspath(original)
    adapted = windows_io_name(value, force_extended=force_extended)
    return original if adapted == value else Path(adapted)


def comparison_path(path: Path) -> Path:
    """Normalize extended syntax ONLY after resolve(), for containment checks."""
    value = str(path)
    if value.startswith("\\\\?\\UNC\\"):
        return Path("\\\\" + value[8:])
    if value.startswith("\\\\?\\"):
        return Path(value[4:])
    return path
