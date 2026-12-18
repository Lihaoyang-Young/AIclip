"""Synthetic legacy migration fixture for the real F02 Chromium regression."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from server.app import create_app
from tests.p3 import test_du05 as h
from tests.p3.test_du03_workflow import _approve
from tests.p3.test_du04_legacy_subtitles import _legacy_project

root = Path(sys.argv[1])
app = create_app(web_dist=root / "none", data_dir=root, secure_cookies=False)
fixture = root / "f02"
fixture.mkdir()
with h._client(app) as c:
    p = _legacy_project(app, c, fixture)
    cur = h._timeline(c, p)
    video = h._clips(cur["timeline"], "video")[0]
    blue = h._upload(c, p, h._video(fixture / "f02-blue.mp4", color="blue", duration=1),
                     h._project_get(c, p)["project_revision"])
    changed = h._command(c, p, cur, [{
        "type": "replace_clip", "clip_id": video["id"], "asset_id": blue["asset_id"],
        "link_mode": "current",
    }], key="f02-replace-current")
    assert h._clips(changed["timeline"], "video")[0]["linked_group_id"] is None
    h._command(c, p, changed, [{
        "type": "add_clip", "track_id": "video-v1", "asset_id": blue["asset_id"],
        "timeline_start": 2_000_000,
    }], key="f02-other-instance")
    h._set_stage(c, p, "editing")
    # This approved job freezes the actual detached current IR. No ASR fixture
    # mutation; the normal E2E loopback Provider/Worker performs real restoration.
    _approve(c, p, "cut")
    print(json.dumps({"project_id": p, "video_id": video["id"],
                      "old_audio": h._clips(changed["timeline"], "original")}))
