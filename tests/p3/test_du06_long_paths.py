"""DU06 command files must not require a long process working directory."""
import os

import pytest

from core.filesystem import io_path
from server.effects import Effect
from server.timeline_models import Timeline
from tests.p3.test_du05 import AgentProvider, _prepare_stack, _add, _decode, _frame_rgb
from tests.p3.test_du06_media import Context


@pytest.mark.skipif(os.name != "nt", reason="Windows long-path regression")
def test_deep_transform_command_files_decode_without_long_process_cwd(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, _, pid, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DeepTransform", videos=1)
        with client:
            current = _add(client, pid, current, assets[0], key="add")
            timeline = Timeline.model_validate(current["timeline"])
            timeline.tracks[0].clips[0].effects = [Effect(registry_id="transform", keyframes=[
                {"property": "opacity", "time_us": 0, "value": 0, "interpolation": "linear"},
                {"property": "opacity", "time_us": 2_000_000, "value": 1, "interpolation": "linear"},
                {"property": "crop_left", "time_us": 0, "value": 0, "interpolation": "linear"},
                {"property": "crop_left", "time_us": 2_000_000, "value": .25, "interpolation": "linear"},
            ])]
            directory = tmp_path / "quote's [bracket];commands"
            while len(str(directory)) < 340:
                directory /= "ordinary-directory-segment"
            assert not str(directory).startswith("\\\\?\\")
            io_path(directory).mkdir(parents=True)
            result = app.state.timeline_service.renderer()._render(timeline, directory, Context())
            _decode(result["output"])
            assert _frame_rgb(result["output"], 0)[360, 640].max() < 12
            middle = _frame_rgb(result["output"], 1)
            assert abs(int(middle[360, 640, 0]) - 126) < 12
            assert middle[360, 50].max() < 12
