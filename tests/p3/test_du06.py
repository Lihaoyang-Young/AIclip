"""DU06 offline HTTP/real FFmpeg tests (not formal Qwen acceptance)."""
from __future__ import annotations

import json
import os
import hashlib
import shutil
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from server.effects import Effect, CurvePoint, expression, remap_effects, sample
from server.timeline_models import TimelineCommandRequest
from test_du05 import (
    AgentProvider, _prepare_stack, _add, _clips, _command, _csrf, _timeline,
    _project_get, _upload, _video, _export, _workspace, _job_by_id, _probe,
    _decode, _frame_rgb, _tone_amplitude, _agent_task, _context,
)


def _effect(clip_id: str, **params):
    return {"type": "set_effect", "clip_id": clip_id, "effect": {
        "registry_id": "transform", "version": 1, "params": params, "keyframes": [],
    }}


@pytest.mark.parametrize("params", [
    {"scale": True}, {"scale": 5}, {"unknown": 1}, {"opacity": -0.01},
    {"position_x": float("inf")}, {"crop_left": 0.5, "crop_right": 0.5},
])
def test_du06_registry_strict_invalid(params):
    with pytest.raises(ValidationError):
        Effect(registry_id="transform", params=params)


@pytest.mark.parametrize("interpolation", ["linear", "hold", "smoothstep"])
def test_du06_curves_and_trim_preserve_function(interpolation):
    points = [CurvePoint(time_us=0, value=0.0, interpolation=interpolation),
              CurvePoint(time_us=4_000_000, value=1.0)]
    expected = {"linear": 0.25, "hold": 0.0, "smoothstep": 0.15625}[interpolation]
    assert sample(points, 1_000_000) == expected
    effect = Effect(registry_id="transform", keyframes=[
        {"property": "opacity", **p.model_dump()} for p in points
    ])
    trimmed = remap_effects([effect], 1_000_000, 2_000_000)[0]
    for time in range(0, 2_000_001, 125_000):
        assert sample(trimmed.keyframes, time) == pytest.approx(sample(points, time + 1_000_000), abs=1e-12)
    assert "T" in expression(trimmed, "opacity")


def test_du06_command_schema_rejects_unknown_dynamic_and_times():
    for points in [
        [{"property": "duration_us", "time_us": 0, "value": 1.0}],
        [{"property": "scale", "time_us": 0, "value": 1.0},
         {"property": "scale", "time_us": 0, "value": 2.0}],
    ]:
        with pytest.raises(ValidationError):
            Effect(registry_id="transform", keyframes=points)
    with pytest.raises(ValidationError):
        TimelineCommandRequest.model_validate({
            "timeline_id": "t1", "expected_revision": 1, "idempotency_key": "bad",
            "commands": [{"type": "set_transition", "clip_id": "c1", "duration_us": True,
                          "transition_type": "cross_dissolve"}],
        })


def test_du06_vertical_cross_dissolve_preview_export_agent_batch_undo(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU06Vertical", videos=0,
        )
        with client:
            for color, duration in (("red", 5), ("blue", 6)):
                asset = _upload(client, pid, _video(tmp_path / f"{color}.mp4", color=color,
                    duration=duration, frequency=440 if color == "red" else 880),
                    _project_get(client, pid)["project_revision"])
                assets.append(asset)
                current = _add(client, pid, current, asset, key=f"add-{color}")
            first, second = _clips(current["timeline"], "video")
            commands = [
                {"type": "set_transition", "clip_id": first["id"], "to_clip_id": second["id"],
                 "transition_type": "cross_dissolve", "duration_us": 1_000_000, "ripple_mode": "linked"},
                _effect(first["id"], scale=1.0, opacity=1.0),
                {"type": "set_keyframes", "clip_id": first["id"], "registry_id": "transform",
                 "property": "scale", "keyframes": [
                     {"time_us": 0, "value": 1.0}, {"time_us": 2_500_000, "value": 1.1},
                     {"time_us": 5_000_000, "value": 1.2}]},
                {"type": "set_keyframes", "clip_id": second["id"], "registry_id": "transform",
                 "property": "opacity", "keyframes": [
                     {"time_us": 0, "value": 1.0}, {"time_us": 3_000_000, "value": 0.5},
                     {"time_us": 6_000_000, "value": 1.0}]},
            ]
            preflight = client.post(f"/api/projects/{pid}/command-previews", json={
                "timeline_id": current["timeline"]["id"], "expected_revision": 3,
                "idempotency_key": "preflight", "commands": commands,
            }, headers=_csrf(client))
            assert preflight.status_code == 200, preflight.text
            assert preflight.json()["timeline"]["duration_us"] == 10_000_000
            assert _timeline(client, pid)["timeline"]["revision"] == 3  # no writes
            provider.agent_commands = commands
            task = _agent_task(client, pid, instruction="两镜头交叉溶解并推近和透明度变化",
                context=_context(pid, 3, selected=[first["id"], second["id"]]),
                expected_revision=_project_get(client, pid)["project_revision"], key="effects-agent")
            assert worker.run_once()
            job = _job_by_id(_workspace(client, pid), task["job"]["job_id"])
            assert job["status"] == "succeeded", job
            current = _timeline(client, pid)
            assert current["timeline"]["duration_us"] == 10_000_000
            assert _clips(current["timeline"], "video")[1]["timeline_start"] == 4_000_000
            assert _clips(current["timeline"], "original")[1]["timeline_start"] == 4_000_000
            body = {"timeline_id": current["timeline"]["id"], "expected_revision": 4,
                    "idempotency_key": "preview"}
            preview = client.post(f"/api/projects/{pid}/preview-jobs", json=body, headers=_csrf(client))
            assert preview.status_code == 202, preview.text
            duplicate = client.post(f"/api/projects/{pid}/preview-jobs",
                                   json={**body, "idempotency_key": "preview-dedup"}, headers=_csrf(client))
            assert duplicate.status_code == 200
            assert duplicate.json()["job"]["job_id"] == preview.json()["job"]["job_id"]
            assert worker.run_once()
            preview_job = _job_by_id(_workspace(client, pid), preview.json()["job"]["job_id"])
            assert preview_job["status"] == "succeeded", preview_job
            result = preview_job["result"]
            download_url = f"/api/projects/{pid}/artifacts/{result['artifact_id']}/download"
            low = tmp_path / "preview.mp4"
            low.write_bytes(client.get(download_url).content)
            lowprobe = _probe(low)
            lowvideo = next(s for s in lowprobe["streams"] if s["codec_type"] == "video")
            assert (lowvideo["width"], lowvideo["height"], int(lowvideo["nb_read_frames"])) == (640, 360, 300)
            _decode(low)
            cached = client.post(f"/api/projects/{pid}/preview-jobs",
                json={**body, "idempotency_key": "cache"}, headers=_csrf(client))
            assert cached.status_code == 200 and cached.json()["job"]["job_id"] == preview_job["job_id"]
            assert _workspace(client, pid)["artifacts"] == []  # preview is not a formal deliverable
            exported = _export(client, pid, current, key="export-effects")
            assert worker.run_once()
            ws = _workspace(client, pid)
            export_job = _job_by_id(ws, exported["job"]["job_id"])
            assert export_job["status"] == "succeeded", export_job
            artifact = ws["artifacts"][0]
            final = tmp_path / "final.mp4"
            final.write_bytes(client.get(artifact["download_url"]).content)
            probe = _probe(final)
            video = next(s for s in probe["streams"] if s["codec_type"] == "video")
            assert (video["width"], video["height"], int(video["nb_read_frames"])) == (1280, 720, 300)
            assert float(probe["format"]["duration"]) == pytest.approx(10.0, abs=0.066)
            _decode(final)
            rgb0 = _frame_rgb(final, 0.0).mean((0, 1))
            rgbmiddle = _frame_rgb(final, 4.5).mean((0, 1))
            rgbend = _frame_rgb(final, 9.9).mean((0, 1))
            assert rgb0[0] > 240 and rgb0[2] < 12
            assert 110 < rgbmiddle[0] < 140 and 105 < rgbmiddle[2] < 135, rgbmiddle
            assert rgbend[2] > 235 and rgbend[0] < 12
            red_amplitude = _tone_amplitude(final, start_s=1, duration_s=0.2, frequency=440)
            blue_amplitude = _tone_amplitude(final, start_s=6, duration_s=0.2, frequency=880)
            assert red_amplitude > 1500 and blue_amplitude > 1500
            red_middle = _tone_amplitude(final, start_s=4.45, duration_s=0.1, frequency=440)
            blue_middle = _tone_amplitude(final, start_s=4.45, duration_s=0.1, frequency=880)
            assert red_middle / red_amplitude == pytest.approx(0.5, abs=0.03)
            assert blue_middle / blue_amplitude == pytest.approx(0.5, abs=0.03)
            if os.environ.get("AICLIP_DU06_EVIDENCE_DIR"):
                evidence = Path(os.environ["AICLIP_DU06_EVIDENCE_DIR"])
                evidence.mkdir(parents=True, exist_ok=True)
                media = Path(os.environ["AICLIP_DU06_MEDIA_DIR"])
                media.mkdir(parents=True, exist_ok=True)
                for name, path in (("preview.mp4", low), ("final.mp4", final)):
                    assert not (media / name).exists(), "do not overwrite prior evidence"
                    shutil.copyfile(path, media / name)
                payload = {
                    "timeline": current["timeline"], "ffprobe": probe, "lowres_ffprobe": lowprobe,
                    "rgb": {"start": rgb0.tolist(), "middle": rgbmiddle.tolist(), "end": rgbend.tolist()},
                    "pcm": {"red_amplitude": red_amplitude, "blue_amplitude": blue_amplitude,
                            "red_overlap_ratio": red_middle / red_amplitude,
                            "blue_overlap_ratio": blue_middle / blue_amplitude},
                    "media": [{"path": str(media / name),
                               "sha256": hashlib.sha256((media / name).read_bytes()).hexdigest(),
                               "size_bytes": (media / name).stat().st_size}
                              for name in ("preview.mp4", "final.mp4")],
                    "provider": {"kind": "isolated_loopback", "calls": provider.agent_calls,
                                 "formal_qwen": "blocked_no_authorization", "cost": "unknown"},
                }
                target = evidence / "vertical-ir-media.json"
                assert not target.exists()
                target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            undone = _command(client, pid, current, [{"type": "undo"}], key="undo-effects-agent")
            assert undone["timeline"]["duration_us"] == 11_000_000
            assert undone["timeline"]["transitions"] == []
            assert all(not c["effects"] for c in _clips(undone["timeline"], "video"))
            assert client.get(artifact["download_url"]).status_code == 200
            assert provider.agent_calls == 1
