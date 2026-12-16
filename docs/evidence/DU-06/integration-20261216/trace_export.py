"""Diagnostic only: print the exception before Worker records internal_error."""
import traceback

import pytest

from server.timeline_render import TimelineRenderer


class Trace:
    def pytest_sessionstart(self, session):
        original = TimelineRenderer.render

        def render(self, *args, **kwargs):
            try:
                return original(self, *args, **kwargs)
            except Exception:
                traceback.print_exc()
                raise

        TimelineRenderer.render = render


raise SystemExit(pytest.main([
    "-q", "-s",
    "tests/p3/test_storage_callers_long_paths.py::test_long_timeline_export_and_download_are_fully_decodable",
], plugins=[Trace()]))
