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
    if len(value) < 248 and not force_extended:
        return value
    if value.startswith("\\\\"):
        return "\\\\?\\UNC\\" + value[2:]
    return "\\\\?\\" + value


def io_path(path: Path | str, *, force_extended: bool = False) -> Path:
    """Prefix only Windows operands needing it; never resolve symlinks here."""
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
