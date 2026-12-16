"""Read-only exception observer for a fresh diagnostic pytest invocation.

Usage: python observe_io_errors.py PYTEST_ARGS...
Does not patch filesystem calls, tests, exceptions or assertions.
Use a NEW long basetemp; results are diagnostics, not formal test acceptance.
"""

from __future__ import annotations

from pathlib import Path
import sys
import threading

import pytest


ROOT = Path(__file__).resolve().parents[4]
PREFIXES = (str(ROOT / "server").lower(), str(ROOT / "core").lower())
SEEN = set()


def observe(frame, event, argument):
    filename = frame.f_code.co_filename
    if not filename.lower().startswith(PREFIXES):
        return None
    if event == "exception":
        _, error, _ = argument
        if isinstance(error, OSError):
            identity = (filename, frame.f_lineno, repr(error), getattr(error, "filename", None))
            if identity not in SEEN:
                SEEN.add(identity)
                print(
                    "OBSERVED_IO_ERROR",
                    str(Path(filename).relative_to(ROOT)), frame.f_lineno,
                    type(error).__name__, repr(error), repr(getattr(error, "filename", None)),
                    file=sys.stderr, flush=True,
                )
    return observe


if __name__ == "__main__":
    if Path.cwd().resolve() != ROOT:
        raise RuntimeError(f"run from {ROOT}")
    sys.settrace(observe)
    threading.settrace(observe)
    try:
        result = pytest.main(sys.argv[1:])
    finally:
        sys.settrace(None)
        threading.settrace(None)
    raise SystemExit(result)
