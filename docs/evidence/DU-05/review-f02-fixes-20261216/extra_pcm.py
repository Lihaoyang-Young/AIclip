"""Developer extra variant: all unrelated Clip fields and three audio windows.

Frozen thresholds before execution: PCM RMSE<0.0002, RMS>0.05 in each
[0.15,0.85], [1.15,1.85], [2.15,2.85] window; moved/deleted gap frame max<5.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from server.app import create_app
from tests.p3 import test_du05 as h
from tests.p3.test_du04 import _frame
from tests.p3.test_du05_recovery_detached import _prepare, _pcm
from tests.p3.test_du05_recovery_mapping import _recover, _export

BASE = ROOT.parent / "f02-extra-pcm-20261216"
BASE.mkdir()
OUT = Path(__file__).resolve().parent
with h.AgentProvider() as provider, pytest.MonkeyPatch.context() as patch:
    for key, value in {
        "DASHSCOPE_API_KEY": "offline-extra-pcm",
        "AICLIP_API_URL": provider.analysis_url, "AICLIP_ASR_API_URL": provider.asr_url,
        "AICLIP_PROVIDER_ALLOW_LOOPBACK": "1",
    }.items():
        patch.setenv(key, value)
    app = create_app(web_dist=BASE / "none", data_dir=BASE / "data", secure_cookies=False)
    with h._client(app) as c:
        p, cur, first, blue, w = _prepare(c, app, BASE)
        green = h._upload(c, p, h._video(BASE / "green.mp4", color="green", duration=1, frequency=2400),
                          h._project_get(c, p)["project_revision"])
        for index, asset in enumerate([blue, green]):
            cur = h._command(c, p, cur, [{
                "type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"],
                "timeline_start": (index + 1) * 1_000_000,
            }], key=f"extra-add-{index}")
            v = h._clips(cur["timeline"], "video")[-1]
            cur = h._command(c, p, cur, [{
                "type": "replace_clip", "clip_id": v["id"], "asset_id": asset["asset_id"],
                "link_mode": "current",
            }], key=f"extra-detach-{index}")
        restored = _recover(c, p, cur, w, "extra-recover")
        parent = next(v for v in h._clips(restored["timeline"], "video") if v["id"] == first)
        unrelated = {clip["id"]: clip for track in restored["timeline"]["tracks"] for clip in track["clips"]
                     if clip["linked_group_id"] != parent["linked_group_id"]}
        baseline, _ = _export(c, p, restored, w, BASE, "extra-baseline")
        reference = _pcm(baseline)
        results = []
        moved = h._command(c, p, restored, [{
            "type": "move_clip", "clip_id": first, "timeline_start": 4_000_000, "link_mode": "linked",
        }], key="extra-move")
        for action in ["move", "delete"]:
            state = moved if action == "move" else h._command(c, p, moved, [{
                "type": "delete_clip", "clip_id": first, "link_mode": "linked",
            }], key="extra-delete")
            actual = {clip["id"]: clip for track in state["timeline"]["tracks"] for clip in track["clips"]}
            for clip_id, clip in unrelated.items():
                assert actual[clip_id] == clip
            media, job = _export(c, p, state, w, BASE, f"extra-{action}")
            samples = _pcm(media)
            errors = []
            for second in range(3):
                lo, hi = int((second + .15) * 48000), int((second + .85) * 48000)
                left, right = reference[lo:hi], samples[lo:hi]
                error = float(np.sqrt(np.mean((left - right) ** 2)))
                assert left.shape == right.shape and len(left) > 30000
                assert float(np.sqrt(np.mean(right ** 2))) > .05 and error < .0002
                errors.append(error)
            assert _frame(media, .2).max() < 5
            assert _frame(media, 1.2)[:360].mean(axis=(0, 1))[2] > 150
            assert _frame(media, 2.2)[:360].mean(axis=(0, 1))[1] > 80
            results.append({"action": action, "unchanged_clip_count": len(unrelated),
                            "pcm_rmse": errors, "state": state, "export": job,
                            "media": str(media), "sha256": hashlib.sha256(media.read_bytes()).hexdigest()})
        assert provider.asr_calls == 2
        record = {"baseline": str(baseline), "restored": restored, "results": results, "asr_calls": 2}
        (OUT / "extra-pcm.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"asr_calls": 2, "results": [
            {k: row[k] for k in ["action", "unchanged_clip_count", "pcm_rmse", "sha256"]} for row in results
        ]}))
