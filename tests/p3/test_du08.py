"""DU08 product contract and real-FFmpeg vectors; loopback/local media only."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from server.effects import Effect, REGISTRY_VERSION, registry, retime_effects
from server.timeline_models import (
    MAX_AUTHORIZATION_GRANTS, PROTECTED_PROPERTIES, Rational, SetPlaybackRateCommand,
    SetEffectCommand, Timeline, TimelineClip, TimelineCommandRequest,
)
from test_du05 import (
    AgentProvider, _add, _clips, _command, _decode, _frame_rgb, _prepare_stack,
    _probe, _project_get, _timeline, _upload, _video, _csrf,
)
from test_du07 import RenderContext, _approve, _task


def _render(app, current: dict, output: Path) -> tuple[dict, Path]:
    output.mkdir(parents=True, exist_ok=False)
    result = app.state.timeline_service.renderer()._render(
        Timeline.model_validate(current["timeline"]), output, RenderContext(),
    )
    path = Path(result["output"])
    _decode(path)
    return result, path


def _pcm_samples(path: Path) -> int:
    raw = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
        "-map", "0:a:0", "-ac", "2", "-ar", "48000", "-f", "s16le", "-",
    ], check=True, capture_output=True, timeout=120).stdout
    assert len(raw) % 4 == 0
    return len(raw) // 4


def _split_video(path: Path, *, seconds: int = 2, frequency: int = 440) -> Path:
    """Red left/green right makes slide and wipe spatially distinguishable."""
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c=red:s=320x180:r=30:d={seconds}",
        "-f", "lavfi", "-i", f"color=c=green:s=160x180:r=30:d={seconds}",
        "-f", "lavfi", "-i", f"sine=frequency={frequency}:sample_rate=48000:duration={seconds}",
        "-filter_complex", "[0:v][1:v]overlay=x=160:y=0:shortest=1[v]",
        "-map", "[v]", "-map", "2:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


def test_du08_registry_strict_effects_transitions_and_retime():
    actual = registry()
    assert actual["version"] == REGISTRY_VERSION == "du08.1"
    definitions = {item["id"]: item for item in actual["effects"]}
    assert definitions["rotate"]["dynamic_properties"] == ["angle_deg"]
    assert definitions["color"]["dynamic_properties"] == ["brightness"]
    assert definitions["blur"]["dynamic_properties"] == []
    assert {item["id"] for item in actual["transitions"]} >= {
        "fade_white", "slide_left", "wipe_left", "zoom_in", "blur",
    }
    assert actual["layers"]["max_video_tracks"] == 4
    assert actual["playback_rate"]["gui_presets"] == [0.5, 1.0, 2.0]
    assert len(PROTECTED_PROPERTIES) == len(set(PROTECTED_PROPERTIES)) == 60
    assert MAX_AUTHORIZATION_GRANTS == 60_000
    for bad in [
        {"registry_id": "rotate", "params": {"angle_deg": 181}},
        {"registry_id": "rotate", "params": {"angle_deg": True}},
        {"registry_id": "color", "params": {"preset": "arbitrary"}},
        {"registry_id": "color", "params": {"contrast": 2.1}},
        {"registry_id": "color", "params": {"brightness": float("nan")}},
        {"registry_id": "blur", "params": {"sigma": 41}},
        {"registry_id": "blur", "params": {"unknown": 1}},
        {"registry_id": "blur", "keyframes": [{"property": "sigma", "time_us": 0, "value": 2}]},
    ]:
        with pytest.raises(ValidationError):
            Effect.model_validate(bad)
    original = Effect(registry_id="rotate", keyframes=[
        {"property": "angle_deg", "time_us": 0, "value": 0, "interpolation": "smoothstep"},
        {"property": "angle_deg", "time_us": 2_000_000, "value": 90},
        {"property": "angle_deg", "time_us": 4_000_000, "value": 180},
    ])
    moved = retime_effects([original], Rational(num=1, den=1), Rational(num=2, den=1))[0]
    assert [point.time_us for point in moved.keyframes] == [0, 1_000_000, 2_000_000]
    assert moved.keyframes[0].interpolation == "smoothstep"
    request = TimelineCommandRequest.model_validate({
        "timeline_id": "t1", "expected_revision": 1, "idempotency_key": "du08",
        "commands": [
            {"type": "add_video_track", "z_order": 2},
            {"type": "set_track_layer", "clip_id": "c1", "z_order": 2},
            {"type": "set_playback_rate", "clip_id": "c1", "playback_rate": {"num": 2, "den": 1}},
            {"type": "set_transition", "clip_id": "c1", "to_clip_id": "c2",
             "transition_type": "fade_white", "duration_us": 500_000},
        ],
    })
    assert len(request.commands) == 4
    with pytest.raises(ValidationError):
        SetPlaybackRateCommand(clip_id="c1", playback_rate={"num": 5, "den": 1})


def test_du08_rate_rational_boundaries_use_exact_integer_comparison():
    scale = 10**20
    for rate in ({"num": 4 * scale, "den": scale}, {"num": scale, "den": 4 * scale}):
        command = SetPlaybackRateCommand(
            type="set_playback_rate", clip_id="c1", playback_rate=rate,
        )
        assert command.playback_rate.model_dump() == rate
    for rate in (
        {"num": 4 * scale + 1, "den": scale},
        {"num": scale, "den": 4 * scale + 1},
    ):
        with pytest.raises(ValidationError):
            SetPlaybackRateCommand(type="set_playback_rate", clip_id="c1", playback_rate=rate)


def test_du08_five_extended_transitions_real_product_render(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, _worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU08Transitions", videos=0,
        )
        with client:
            first = _upload(client, pid, _split_video(tmp_path / "split.mp4"),
                            _project_get(client, pid)["project_revision"], key="split")
            second = _upload(client, pid, _video(tmp_path / "blue.mp4", color="blue", duration=2),
                             _project_get(client, pid)["project_revision"], key="blue")
            current = _add(client, pid, current, first, key="add-split")
            current = _add(client, pid, current, second, key="add-blue")
            first_id, second_id = [clip["id"] for clip in _clips(current["timeline"], "video")]
            observations = {}
            for index, kind in enumerate(("fade_white", "slide_left", "wipe_left", "zoom_in", "blur")):
                current = _command(client, pid, current, [{
                    "type": "set_transition", "clip_id": first_id, "to_clip_id": second_id,
                    "transition_type": kind, "duration_us": 500_000, "ripple_mode": "linked",
                }], key=f"transition-{index}")
                assert current["timeline"]["duration_us"] == 3_500_000
                assert current["timeline"]["transitions"][0]["type"] == kind
                _result, output = _render(app, current, tmp_path / f"render-{kind}")
                probe = _probe(output)
                video = next(stream for stream in probe["streams"] if stream["codec_type"] == "video")
                assert int(video["nb_read_frames"]) == 105, (kind, video)
                frame = _frame_rgb(output, 1.75)
                left = frame[360, 64].astype(int)
                observations[kind] = {
                    "left_rgb": left.tolist(),
                    "frame_sha256": hashlib.sha256(frame.tobytes()).hexdigest(),
                    "output_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
                }
                if kind == "slide_left":
                    assert left[1] > 120 and left[0] < 120, observations[kind]
                if kind == "wipe_left":
                    assert left[0] > 180 and left[1] < 100, observations[kind]
                if kind == "fade_white":
                    assert frame.mean() > 150, observations[kind]
            assert len({item["frame_sha256"] for item in observations.values()}) == 5, observations
            undone = _command(client, pid, current, [{"type": "undo"}], key="undo-transition")
            assert undone["timeline"]["transitions"][0]["type"] == "zoom_in"


def test_du08_playback_rate_retimes_linked_media_effects_and_subtitles(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, _worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU08Speed", videos=0,
        )
        with client:
            asset = _upload(client, pid, _video(tmp_path / "four.mp4", duration=4),
                            _project_get(client, pid)["project_revision"], key="four")
            current = _add(client, pid, current, asset, key="add-four")
            video = _clips(current["timeline"], "video")[0]
            current = _command(client, pid, current, [
                {"type": "set_keyframes", "clip_id": video["id"], "registry_id": "rotate",
                 "property": "angle_deg", "keyframes": [
                     {"time_us": 0, "value": 0}, {"time_us": 2_000_000, "value": 90},
                     {"time_us": 4_000_000, "value": 180},
                 ]},
                {"type": "subtitle", "text": "independent", "timeline_start": 1_000_000,
                 "timeline_end": 2_000_000},
            ], key="speed-setup")
            fast = _command(client, pid, current, [{
                "type": "set_playback_rate", "clip_id": video["id"],
                "playback_rate": {"num": 2, "den": 1}, "link_mode": "linked",
            }], key="speed-2x")
            fast_video = _clips(fast["timeline"], "video")[0]
            fast_audio = _clips(fast["timeline"], "original")[0]
            assert fast_video["duration_us"] == fast_audio["duration_us"] == 2_000_000
            assert "playback_rate" in fast_video["protected_properties"]
            assert "playback_rate" in fast_audio["protected_properties"]
            rotate = next(effect for effect in fast_video["effects"] if effect["registry_id"] == "rotate")
            assert [point["time_us"] for point in rotate["keyframes"]] == [0, 1_000_000, 2_000_000]
            independent = next(clip for clip in _clips(fast["timeline"], "subtitle") if clip["text"] == "independent")
            assert (independent["timeline_start"], independent["duration_us"]) == (1_000_000, 1_000_000)
            result, output = _render(app, fast, tmp_path / "fast")
            assert int(next(s for s in _probe(output)["streams"] if s["codec_type"] == "video")["nb_read_frames"]) == 60
            assert _pcm_samples(output) == 96_000
            assert "00:00:01.000 --> 00:00:02.000" in result["subtitles_vtt"]

            # Source-linked ASR cue mapping is exercised through the same command
            # engine with a bound source/hash, including 0.5x in the other direction.
            typed = Timeline.model_validate(fast["timeline"])
            cue = TimelineClip(
                id="source-cue", track_id="subtitle-s1", asset_id=asset["asset_id"],
                source=fast_video["source"], source_in=500_000, source_out=1_500_000,
                timeline_start=250_000, duration_us=500_000,
                playback_rate=fast_video["playback_rate"], linked_group_id=fast_video["linked_group_id"],
                text="source cue",
            )
            next(track for track in typed.tracks if track.id == "subtitle-s1").clips.append(cue)
            service = app.state.timeline_service
            # Use the real owner/asset lookup rather than constructing a substitute Asset.
            with service.database.read() as connection:
                project = connection.execute("SELECT owner_id FROM projects WHERE project_id=?", (pid,)).fetchone()
                assets = service._assets(connection, project["owner_id"], pid)
            candidate, _changes, _conflicts = service._prepare_candidate(
                typed, [SetPlaybackRateCommand(type="set_playback_rate", clip_id=fast_video["id"], playback_rate={"num": 1, "den": 2})],
                assets, origin="manual", actor_id="test",
            )
            mapped = next(clip for track in candidate.tracks for clip in track.clips if clip.id == "source-cue")
            # From 2x to 0.5x the same 0.5–1.5s source cue occupies 1–3s output.
            assert mapped.timeline_start == 1_000_000
            assert mapped.duration_us == 2_000_000
            assert mapped.playback_rate.model_dump() == {"num": 1, "den": 2}
            slow_dir = tmp_path / "slow"
            slow_dir.mkdir()
            slow_result = service.renderer()._render(candidate, slow_dir, RenderContext())
            slow_output = Path(slow_result["output"])
            _decode(slow_output)
            assert int(next(s for s in _probe(slow_output)["streams"] if s["codec_type"] == "video")["nb_read_frames"]) == 240
            assert _pcm_samples(slow_output) == 384_000
            assert "00:00:01.000 --> 00:00:03.000" in slow_result["subtitles_vtt"]
            _agent_candidate, _agent_changes, agent_conflicts = service._prepare_candidate(
                typed, [SetEffectCommand(
                    type="set_effect", clip_id=fast_video["id"],
                    effect={"registry_id": "rotate", "version": 1, "params": {"angle_deg": 45}, "keyframes": []},
                )], assets, origin="agent", actor_id="agent:test",
            )
            assert any(conflict["clip_id"] == fast_video["id"]
                       and conflict["property"] == "effective.rotate.angle_deg"
                       for conflict in agent_conflicts), agent_conflicts


def test_du08_diverged_linked_speed_and_protected_rate_agent_exact_approval(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU08DivergedRate", videos=0,
        )
        with client:
            asset = _upload(client, pid, _video(tmp_path / "four-diverged.mp4", duration=4),
                            _project_get(client, pid)["project_revision"], key="four-diverged")
            current = _add(client, pid, current, asset, key="add-four-diverged")
            video = _clips(current["timeline"], "video")[0]
            audio = _clips(current["timeline"], "original")[0]
            current = _command(client, pid, current, [
                {"type": "set_effect", "clip_id": audio["id"], "effect": {
                    "registry_id": "fade_in", "version": 1,
                    "params": {"start_us": 1_000_000, "duration_us": 1_000_000}, "keyframes": [],
                }},
                {"type": "set_keyframes", "clip_id": audio["id"], "registry_id": "volume",
                 "property": "gain", "keyframes": [
                     {"time_us": 0, "value": 1.0, "interpolation": "linear"},
                     {"time_us": 4_000_000, "value": 0.5, "interpolation": "linear"},
                 ]},
            ], key="audio-own-clock")
            original_fade = next(effect for effect in _clips(current["timeline"], "original")[0]["effects"]
                                 if effect["registry_id"] == "fade_in")
            original_gain = next(effect for effect in _clips(current["timeline"], "original")[0]["effects"]
                                 if effect["registry_id"] == "volume")["keyframes"]
            diverged = _command(client, pid, current, [{
                "type": "set_playback_rate", "clip_id": video["id"],
                "playback_rate": {"num": 2, "den": 1}, "link_mode": "current",
            }], key="video-only-2x")
            assert _clips(diverged["timeline"], "video")[0]["duration_us"] == 2_000_000
            diverged_audio = _clips(diverged["timeline"], "original")[0]
            assert diverged_audio["duration_us"] == 4_000_000
            assert diverged_audio["playback_rate"] == {"num": 1, "den": 1}
            linked = _command(client, pid, diverged, [{
                "type": "set_playback_rate", "clip_id": video["id"],
                "playback_rate": {"num": 1, "den": 1}, "link_mode": "linked",
            }], key="relinked-1x")
            linked_audio = _clips(linked["timeline"], "original")[0]
            assert linked_audio["duration_us"] == 4_000_000
            assert linked_audio["playback_rate"] == {"num": 1, "den": 1}
            assert next(effect for effect in linked_audio["effects"]
                        if effect["registry_id"] == "fade_in")["params"] == original_fade["params"]
            assert next(effect for effect in linked_audio["effects"]
                        if effect["registry_id"] == "volume")["keyframes"] == original_gain

            job = _task(client, worker, pid, provider, linked, [{
                "type": "set_playback_rate", "clip_id": video["id"],
                "playback_rate": {"num": 2, "den": 1}, "link_mode": "current",
            }], "agent-protected-rate", selected=[video["id"]])
            assert job["status"] == "waiting_approval", job
            conflicts = job["result"]["conflicts"]
            assert sorted((item["clip_id"], item["property"]) for item in conflicts) == [
                (video["id"], "duration_us"), (video["id"], "playback_rate"),
            ]
            rate_conflict = next(item for item in conflicts if item["property"] == "playback_rate")
            assert rate_conflict["old_value"] == {"num": 1, "den": 1}
            assert rate_conflict["new_value"] == {"num": 2, "den": 1}
            wrong = client.post(f"/api/projects/{pid}/authorizations", json={
                "timeline_id": linked["timeline"]["id"], "expected_revision": linked["timeline"]["revision"],
                "job_id": job["job_id"], "idempotency_key": "wrong-rate-grant",
                "grants": [{"clip_id": video["id"], "property": "playback_rate"}],
            }, headers=_csrf(client))
            assert wrong.status_code == 409 and wrong.json()["code"] == "authorization_scope_mismatch"
            assert _timeline(client, pid)["timeline"]["revision"] == linked["timeline"]["revision"]
            approved = _approve(client, pid, linked, job)
            assert approved["job"]["status"] == "succeeded"
            after = _timeline(client, pid)
            assert _clips(after["timeline"], "video")[0]["duration_us"] == 2_000_000
            after_audio = _clips(after["timeline"], "original")[0]
            assert after_audio["duration_us"] == 4_000_000
            assert next(effect for effect in after_audio["effects"]
                        if effect["registry_id"] == "fade_in")["params"] == original_fade["params"]


def test_du08_dynamic_color_rotate_blur_combination_real_frames(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, _worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU08Visuals", videos=0,
        )
        with client:
            asset = _upload(client, pid, _split_video(tmp_path / "visual.mp4"),
                            _project_get(client, pid)["project_revision"], key="visual")
            current = _add(client, pid, current, asset, key="add-visual")
            clip = _clips(current["timeline"], "video")[0]
            knots = [0, 1_000_000, 2_000_000]
            current = _command(client, pid, current, [
                {"type": "set_effect", "clip_id": clip["id"], "effect": {
                    "registry_id": "color", "version": 1,
                    "params": {"contrast": 1, "saturation": 1, "preset": "custom"}, "keyframes": [],
                }},
                {"type": "set_keyframes", "clip_id": clip["id"], "registry_id": "color",
                 "property": "brightness", "keyframes": [
                     {"time_us": time, "value": value, "interpolation": "linear"}
                     for time, value in zip(knots, (-0.2, 0, 0.2))
                 ]},
            ], key="dynamic-color")
            _result, colored = _render(app, current, tmp_path / "color")
            means = [float(_frame_rgb(colored, time).mean()) for time in (0.0, 1.0, 1.9)]
            assert means[0] < means[1] < means[2], means
            current = _command(client, pid, current, [
                {"type": "set_effect", "clip_id": clip["id"], "effect": {
                    "registry_id": "rotate", "version": 1, "params": {}, "keyframes": [],
                }},
                {"type": "set_keyframes", "clip_id": clip["id"], "registry_id": "rotate",
                 "property": "angle_deg", "keyframes": [
                     {"time_us": time, "value": value, "interpolation": "smoothstep"}
                     for time, value in zip(knots, (0, 90, 180))
                 ]},
                {"type": "set_effect", "clip_id": clip["id"], "effect": {
                    "registry_id": "blur", "version": 1, "params": {"sigma": 3}, "keyframes": [],
                }},
            ], key="visual-combination")
            _result, combined = _render(app, current, tmp_path / "combined")
            hashes = [hashlib.sha256(_frame_rgb(combined, time).tobytes()).hexdigest()
                      for time in (0.0, 1.0, 1.9)]
            assert len(set(hashes)) == 3
            assert hashlib.sha256(_frame_rgb(colored, 1.0).tobytes()).hexdigest() != hashes[1]


def test_du08_multilayer_pip_audio_choice_and_z_order_real_render(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, _worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU08Layers", videos=0,
        )
        with client:
            base = _upload(client, pid, _video(tmp_path / "base.mp4", color="red", duration=2),
                           _project_get(client, pid)["project_revision"], key="base")
            overlay = _upload(client, pid, _video(tmp_path / "overlay.mp4", color="blue", duration=2),
                              _project_get(client, pid)["project_revision"], key="overlay")
            current = _add(client, pid, current, base, key="add-base")
            current = _command(client, pid, current, [{"type": "add_video_track", "z_order": 1}], key="add-v2")
            assert [track["id"] for track in current["timeline"]["tracks"][:2]] == ["video-v1", "video-v2"]
            current = _command(client, pid, current, [{
                "type": "add_clip", "track_id": "video-v2", "asset_id": overlay["asset_id"],
                "timeline_start": 0, "loop": False, "audio_mode": "muted",
            }], key="add-overlay")
            originals = _clips(current["timeline"], "original")
            assert len(originals) == 2
            assert next(clip for clip in originals if clip["asset_id"] == overlay["asset_id"])["muted"] is True
            assert next(clip for clip in originals if clip["asset_id"] == base["asset_id"])["muted"] is False
            overlay_clip = next(track for track in current["timeline"]["tracks"] if track["id"] == "video-v2")["clips"][0]
            current = _command(client, pid, current, [{
                "type": "set_effect", "clip_id": overlay_clip["id"], "effect": {
                    "registry_id": "transform", "version": 1,
                    "params": {"scale": 0.25, "position_x": 0.25, "position_y": 0.25}, "keyframes": [],
                },
            }], key="pip")
            _result, normal = _render(app, current, tmp_path / "normal")
            frame = _frame_rgb(normal, 1.0)
            center = frame[360, 640].astype(int)
            pip = frame[540, 1000].astype(int)
            assert center[0] > 220 and center[2] < 30, center
            assert pip[2] > 220 and pip[0] < 30, pip
            base_clip = _clips(current["timeline"], "video")[0]
            # _clips(role=video) remains the fixed base track; lowering it below V2
            # makes its full-frame red picture the top overlay and must change output.
            lowered = _command(client, pid, current, [{
                "type": "set_track_layer", "clip_id": base_clip["id"], "z_order": 2,
            }], key="lower-base")
            lowered_base = next(track for track in lowered["timeline"]["tracks"] if track["id"] == "video-v1")["clips"][0]
            assert "z_order" in lowered_base["protected_properties"]
            _result, swapped = _render(app, lowered, tmp_path / "swapped")
            swapped_frame = _frame_rgb(swapped, 1.0)
            assert swapped_frame[540, 1000, 0] > 220 and swapped_frame[540, 1000, 2] < 30
            assert hashlib.sha256(normal.read_bytes()).digest() != hashlib.sha256(swapped.read_bytes()).digest()
            restored = _command(client, pid, lowered, [{"type": "undo"}], key="undo-layer")
            restored_track = next(track for track in restored["timeline"]["tracks"] if track["id"] == "video-v1")
            assert restored_track["z_order"] == 0


def test_du08_layer_limits_and_overlay_unsupported_effects_fail_without_write(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, _worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU08Bounds", videos=1,
        )
        with client:
            current = _add(client, pid, current, _assets[0], key="add-bound-base")
            for index, z in enumerate((1, 2, 3)):
                current = _command(client, pid, current, [{"type": "add_video_track", "z_order": z}], key=f"layer-{z}")
            revision = current["timeline"]["revision"]
            rejected = _command(client, pid, current, [{"type": "add_video_track", "z_order": 4}],
                                key="layer-too-many", expected_status=413)
            assert rejected["code"] == "layer_limit"
            assert _timeline(client, pid)["timeline"]["revision"] == revision
            base_clip = _clips(current["timeline"], "video")[0]
            conflict = _command(client, pid, current, [{
                "type": "set_track_layer", "clip_id": base_clip["id"], "z_order": 1,
            }], key="duplicate-layer-order", expected_status=422)
            assert conflict["code"] == "layer_order_conflict"
            current = _command(client, pid, current, [{
                "type": "add_clip", "track_id": "video-v2", "asset_id": _assets[0]["asset_id"],
                "timeline_start": 0, "loop": False, "audio_mode": "none",
            }], key="overlay-without-audio")
            assert len(_clips(current["timeline"], "original")) == 1
            overlay_clip = next(track for track in current["timeline"]["tracks"] if track["id"] == "video-v2")["clips"][0]
            overlay_revision = current["timeline"]["revision"]
            for key, effect in (
                ("fade", {"registry_id": "fade_in", "version": 1,
                          "params": {"start_us": 0, "duration_us": 500_000}, "keyframes": []}),
                ("crop", {"registry_id": "transform", "version": 1,
                          "params": {"crop_left": 0.2}, "keyframes": []}),
            ):
                rejected = _command(client, pid, current, [{
                    "type": "set_effect", "clip_id": overlay_clip["id"], "effect": effect,
                }], key=f"unsupported-overlay-{key}", expected_status=422)
                assert rejected["code"] == "unsupported_overlay_effect"
                assert _timeline(client, pid)["timeline"]["revision"] == overlay_revision
