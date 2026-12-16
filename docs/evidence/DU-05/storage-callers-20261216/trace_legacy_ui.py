"""Diagnostic-only legacy Streamlit error observation; no behavior change."""
from pathlib import Path
import functools
import sys
import traceback
import uuid

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
import streamlit
import pytest
from core.workspace import Workspace


original_error = streamlit.error
def error(*args, **kwargs):
    print("LEGACY_UI_ERROR", repr(args), repr(kwargs), file=sys.stderr, flush=True)
    traceback.print_exc()
    return original_error(*args, **kwargs)
streamlit.error = error

original_tool = Workspace._tool
@functools.wraps(original_tool)
def tool(self, name, operation):
    def wrapped():
        try:
            return operation()
        except Exception:
            print("LEGACY_TOOL_EXCEPTION", name, file=sys.stderr, flush=True)
            traceback.print_exc()
            raise
    return original_tool(self, name, wrapped)
Workspace._tool = tool

if __name__ == "__main__":
    assert Path.cwd().resolve() == ROOT
    base = ROOT / "runtime/du05-review-r2" / ("length-" + uuid.uuid4().hex[:8])
    assert not base.exists()
    raise SystemExit(pytest.main([
        "tests/test_app.py::test_workspace_reassesses_after_chat_and_keeps_previous_mp4",
        "tests/test_app.py::test_switching_to_auto_continues_pending_workspace",
        "-q", "-s", "--tb=short", "--basetemp=" + str(base),
    ]))
