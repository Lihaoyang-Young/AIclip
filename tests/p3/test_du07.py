"""DU-07 P3-R030 product slice: real audio fades/crossfades/J-L cut tests.

Uses existing loopback Agent provider only for engineering authorization tests;
never a formal Qwen acceptance or R031 normalization/ducking test.
"""
from __future__ import annotations

import json
import math
import subprocess
import threading
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from server.effects import CurvePoint, Effect, defaults, sample
from server.timeline_models import Timeline, TimelineCommandRequest
from test_du04_contract_fixes import _persist_timeline
from test_du05 import (
    AgentProvider, _add, _agent_task, _clips, _command, _context, _csrf, _decode,
    _doc_counts, _frame_rgb, _job_by_id, _prepare_stack, _probe, _project_get,
    _tone_amplitude, _timeline, _upload, _workspace,
)


class RenderContext:
    cancel_event = threading.Event()

    def check(self, **_kwargs):
        pass


def _wav(path: Path, expr: str, *, seconds: float = 2.0, rate: int = 48_000,
         channels: int = 2) -> Path:
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y", "-f", "lavfi",
        "-i", f"aevalsrc={expr}:s={rate}:d={seconds}:c={'stereo' if channels == 2 else 'mono'}",
        "-c:a", "pcm_f32le", str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


def _video_audio(path: Path, *, color: str, frequency: float, seconds: float = 2.0,
                 amplitude: float = 0.8, rate: int = 48_000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=30:d={seconds}",
        "-f", "lavfi", "-i",
        f"aevalsrc={amplitude}*sin(2*PI*{frequency}*t)|{amplitude}*sin(2*PI*{frequency}*t)"
        f":s={rate}:d={seconds}:c=stereo",
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


def _set_fade(clip_id: str, registry_id: str, start_us: int, duration_us: int):
    return {"type": "set_effect", "clip_id": clip_id, "effect": {
        "registry_id": registry_id, "version": 1,
        "params": {"start_us": start_us, "duration_us": duration_us}, "keyframes": [],
    }}


def _remove(clip_id: str, registry_id: str):
    return {"type": "remove_effect", "clip_id": clip_id, "registry_id": registry_id}


def _decode_f32(path: Path, *, rate: int = 48_000) -> np.ndarray:
    raw = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-vn",
        "-ac", "2", "-ar", str(rate), "-f", "f32le", "pipe:1",
    ], check=True, capture_output=True, timeout=120).stdout
    return np.frombuffer(raw, dtype="<f4").reshape(-1, 2).astype(np.float64)


def _render(app, current: dict, directory: Path) -> tuple[Timeline, dict, Path]:
    ir = Timeline.model_validate(current["timeline"])
    directory.mkdir(parents=True, exist_ok=True)
    result = app.state.timeline_service.renderer()._render(ir, directory, RenderContext())
    return ir, result, Path(result["output"])


def _task(client, worker, pid, provider, current, commands, key, *, selected=None):
    provider.agent_commands = commands
    task = _agent_task(
        client, pid, instruction="离线R030边界提案",
        context=_context(pid, current["timeline"]["revision"], selected=selected),
        expected_revision=_project_get(client, pid)["project_revision"], key=key,
    )
    assert worker.run_once()
    return _job_by_id(_workspace(client, pid), task["job"]["job_id"])


def _approve(client, pid, current, job):
    grants = [{"clip_id": c["clip_id"], "property": c["property"]} for c in job["result"]["conflicts"]]
    body = {
        "timeline_id": current["timeline"]["id"],
        "expected_revision": current["timeline"]["revision"],
        "job_id": job["job_id"], "idempotency_key": f"approve-{job['job_id']}", "grants": grants,
    }
    response = client.post(f"/api/projects/{pid}/authorizations", json=body, headers=_csrf(client))
    assert response.status_code == 201, response.text
    return response.json()


def test_du07_audio_fades_real_pcm_formula_with_volume_keyframes_and_boundaries(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU07Fades", videos=0,
        )
        with client:
            wav = _wav(tmp_path / "tone.wav", "0.4*sin(2*PI*440*t)|0.6*sin(2*PI*880*t)")
            asset = _upload(client, pid, wav, _project_get(client, pid)["project_revision"],
                            media_type="audio", key="upload-tone")
            current = _add(client, pid, current, asset, track="audio-music", key="add-tone")
            clip = _clips(current["timeline"], "music")[0]
            points = [
                {"time_us": 0, "value": 1.0, "interpolation": "linear"},
                {"time_us": 1_000_000, "value": 0.5, "interpolation": "linear"},
                {"time_us": 2_000_000, "value": 1.0, "interpolation": "linear"},
            ]
            # Baseline red: audio fade_in/fade_out are currently rejected as video-only.
            current = _command(client, pid, current, [
                {"type": "set_audio", "clip_id": clip["id"], "volume": 0.8},
                {"type": "set_keyframes", "clip_id": clip["id"], "registry_id": "volume",
                 "property": "gain", "keyframes": points},
                _set_fade(clip["id"], "fade_in", 0, 500_000),
                _set_fade(clip["id"], "fade_out", 1_500_000, 500_000),
            ], key="audio-fades")
            ir = Timeline.model_validate(current["timeline"])
            effect_clip = _clips(current["timeline"], "music")[0]
            assert {e["registry_id"] for e in effect_clip["effects"]} == {"volume", "fade_in", "fade_out"}
            assert "effects.fade_in.start_us" in effect_clip["protected_properties"]
            directory = tmp_path / "audio-pcm"
            directory.mkdir()
            rendered = app.state.timeline_service.renderer()._audio(ir, directory, {}, RenderContext(), [], [])
            assert len(rendered) == 1
            pcm = _decode_f32(rendered[0][0])
            assert len(pcm) == 96_000
            time = np.arange(96_000) / 48_000.0
            curve = np.array([sample([CurvePoint(**p) for p in points], round(t * 1_000_000))
                              for t in time])
            fade_in = np.clip(time / 0.5, 0, 1)
            fade_out = 1.0 - np.clip((time - 1.5) / 0.5, 0, 1)
            fade = fade_in * fade_out
            source = np.stack([0.4 * np.sin(2 * np.pi * 440 * time),
                               0.6 * np.sin(2 * np.pi * 880 * time)], axis=1)
            reference = source * curve[:, None] * fade[:, None] * 0.8
            assert np.max(np.abs(pcm - reference)) < 6e-5
            assert abs(float(pcm[0, 0])) < 1e-5 and abs(float(pcm[-1, 0])) < 1e-5
            # Beginning, middle, end and outside fade plateau.
            base = source * curve[:, None] * 0.8
            for center_us, expected_fade in ((250_000, 0.5), (400_000, 0.8), (750_000, 1.0),
                                             (1_250_000, 1.0), (1_750_000, 0.5), (1_900_000, 0.2)):
                lo = round(center_us / 1_000_000 * 48_000) - 120
                hi = lo + 240
                measured_rms = float(np.sqrt(np.mean(pcm[lo:hi] ** 2)))
                base_rms = float(np.sqrt(np.mean(base[lo:hi] ** 2)))
                assert abs(measured_rms / base_rms - expected_fade) < 1e-4, (center_us, measured_rms / base_rms)

            before = _project_get(client, pid)["project_revision"]
            revision = current["timeline"]["revision"]
            # Wrong-track capability and strict audio-fade bounds reject atomically.
            wrong = client.post(f"/api/projects/{pid}/commands", headers=_csrf(client), json={
                "timeline_id": current["timeline"]["id"], "expected_revision": revision,
                "idempotency_key": "audio-transform", "commands": [{
                    "type": "set_effect", "clip_id": clip["id"], "effect": {
                        "registry_id": "transform", "version": 1, "params": {"scale": 1.2}, "keyframes": [],
                    },
                }],
            })
            assert wrong.status_code == 422 and wrong.json()["code"] == "effect_track_mismatch"
            for key, command, code in [
                ("fade-overflow", _set_fade(clip["id"], "fade_out", 1_800_000, 500_000), "invalid_fade"),
                ("fade-too-short", _set_fade(clip["id"], "fade_in", 0, 10), "invalid_fade"),
                ("atomic-second-bad", None, "invalid_fade"),
            ]:
                commands = [command] if command else [
                    _set_fade(clip["id"], "fade_in", 0, 250_000),
                    _set_fade(clip["id"], "fade_out", 1_900_000, 200_000),
                ]
                bad = client.post(f"/api/projects/{pid}/commands", headers=_csrf(client), json={
                    "timeline_id": current["timeline"]["id"], "expected_revision": revision,
                    "idempotency_key": key, "commands": commands,
                })
                assert bad.status_code == 422 and bad.json()["code"] == code, bad.text
            assert _timeline(client, pid)["timeline"]["revision"] == revision
            assert _project_get(client, pid)["project_revision"] == before
            for bad_effect in (
                {"registry_id": "fade_in", "params": {"duration_us": -1}},
                {"registry_id": "fade_out", "params": {"start_us": 0, "duration_us": False}},
                {"registry_id": "fade_out", "params": {"start_us": 0, "duration_us": 10.5}},
            ):
                with pytest.raises(ValidationError):
                    TimelineCommandRequest.model_validate({
                        "timeline_id": current["timeline"]["id"], "expected_revision": revision,
                        "idempotency_key": "schema", "commands": [
                            {"type": "set_effect", "clip_id": clip["id"], "effect": {
                                "registry_id": bad_effect["registry_id"], "version": 1,
                                "params": bad_effect["params"], "keyframes": []}},
                        ],
                    })
            assert _timeline(client, pid)["timeline"]["revision"] == revision


def test_du07_crossfade_overlap_real_mix_linear_weights_and_no_drift(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU07Crossfade", videos=0,
        )
        with client:
            a = _upload(client, pid, _video_audio(tmp_path / "red.mp4", color="red", frequency=440),
                        _project_get(client, pid)["project_revision"], key="upload-red")
            b = _upload(client, pid, _video_audio(tmp_path / "blue.mp4", color="blue", frequency=880),
                        _project_get(client, pid)["project_revision"], key="upload-blue")
            current = _add(client, pid, current, a, key="add-red")
            current = _add(client, pid, current, b, key="add-blue")
            current = _command(client, pid, current, [{
                "type": "subtitle", "text": "跨淡化后字幕不动",
                "timeline_start": 2_000_000, "timeline_end": 3_000_000,
            }], key="subtitle")
            videos = _clips(current["timeline"], "video")
            originals = _clips(current["timeline"], "original")
            subtitles = _clips(current["timeline"], "subtitle")
            assert [c["timeline_start"] for c in videos] == [0, 2_000_000]
            assert [c["timeline_start"] for c in originals] == [0, 2_000_000]
            red, blue = originals
            overlap = 500_000
            current = _command(client, pid, current, [
                {"type": "move_clip", "clip_id": blue["id"],
                 "timeline_start": blue["timeline_start"] - overlap, "link_mode": "current"},
                _set_fade(red["id"], "fade_out", red["duration_us"] - overlap, overlap),
                _set_fade(blue["id"], "fade_in", 0, overlap),
            ], key="crossfade")
            after_videos = _clips(current["timeline"], "video")
            after_originals = _clips(current["timeline"], "original")
            after_subtitles = _clips(current["timeline"], "subtitle")
            assert [(c["timeline_start"], c["duration_us"], c["source"]) for c in after_videos] == [
                (c["timeline_start"], c["duration_us"], c["source"]) for c in videos]
            assert [(c["timeline_start"], c["duration_us"], c["source_in"], c["source_out"])
                    for c in after_originals] == [(0, 2_000_000, 0, 2_000_000),
                                                  (1_500_000, 2_000_000, 0, 2_000_000)]
            assert after_subtitles == subtitles
            _, rendered, output = _render(app, current, tmp_path / "render-crossfade")
            _decode(output)
            vtt = rendered["subtitles_vtt"]
            assert "00:00:02.000 --> 00:00:03.000" in vtt
            probe = _probe(output)
            audio = next(s for s in probe["streams"] if s["codec_type"] == "audio")
            assert (audio["codec_name"], int(audio["sample_rate"]), int(audio["channels"])) == ("aac", 48_000, 2)
            assert float(probe["format"]["duration"]) == pytest.approx(4.0, abs=0.07)
            pcm = _decode_f32(output)
            assert len(pcm) >= 192_000 - 2048
            full_a = _tone_amplitude(output, start_s=1.0, duration_s=0.2, frequency=440)
            full_b = _tone_amplitude(output, start_s=2.7, duration_s=0.2, frequency=880)
            assert full_a > 1000 and full_b > 1000
            for center, ra, rb in ((1.75, 0.5, 0.5), (1.57, 0.86, 0.14), (1.93, 0.14, 0.86)):
                amp_a = _tone_amplitude(output, start_s=center - 0.03, duration_s=0.06, frequency=440)
                amp_b = _tone_amplitude(output, start_s=center - 0.03, duration_s=0.06, frequency=880)
                assert amp_a / full_a == pytest.approx(ra, abs=0.08), (center, amp_a / full_a)
                assert amp_b / full_b == pytest.approx(rb, abs=0.08), (center, amp_b / full_b)
            # Seam is not silent and old source is gone after its clip end.
            seam = pcm[round(1.74 * 48_000):round(1.76 * 48_000)]
            assert float(np.sqrt(np.mean(seam ** 2))) > 0.03
            after_a = _tone_amplitude(output, start_s=2.2, duration_s=0.2, frequency=440)
            assert after_a / full_a < 0.06
            before_b = _tone_amplitude(output, start_s=0.8, duration_s=0.2, frequency=880)
            assert before_b / full_b < 0.06
            # Video/subtitle timing and source range survived actual export.
            assert _frame_rgb(output, 1.75)[360:720, 640].mean() > 0  # rendered image exists
            assert _clips(_timeline(client, pid)["timeline"], "subtitle") == subtitles
            # Whole crossfade batch is one undo/redo history unit.
            undo = _command(client, pid, current, [{"type": "undo"}], key="undo-crossfade")
            assert [c["timeline_start"] for c in _clips(undo["timeline"], "original")] == [0, 2_000_000]
            assert all(not c["effects"] for c in _clips(undo["timeline"], "original"))
            redo = _command(client, pid, undo, [{"type": "redo"}], key="redo-crossfade")
            assert _clips(redo["timeline"], "original") == after_originals


def test_du07_j_cut_l_cut_current_edits_preserve_video_subtitles_and_source_bounds(
    tmp_path, monkeypatch,
):
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU07JLCut", videos=0,
        )
        with client:
            a = _upload(client, pid, _video_audio(tmp_path / "red.mp4", color="red",
                                                   frequency=440, seconds=2),
                        _project_get(client, pid)["project_revision"], key="upload-red")
            b = _upload(client, pid, _video_audio(tmp_path / "blue.mp4", color="blue",
                                                   frequency=880, seconds=2),
                        _project_get(client, pid)["project_revision"], key="upload-blue")
            current = _add(client, pid, current, a, key="add-red")
            current = _add(client, pid, current, b, key="add-blue")
            current = _command(client, pid, current, [
                {"type": "subtitle", "text": "第一画面", "timeline_start": 0, "timeline_end": 2_000_000},
                {"type": "subtitle", "text": "第二画面", "timeline_start": 2_000_000, "timeline_end": 4_000_000},
            ], key="subtitles")
            videos_before = _clips(current["timeline"], "video")
            subs_before = _clips(current["timeline"], "subtitle")
            original_b = _clips(current["timeline"], "original")[1]
            # J-cut: move only linked audio B 0.5 s earlier; video B and B subtitle stay.
            current = _command(client, pid, current, [{
                "type": "move_clip", "clip_id": original_b["id"],
                "timeline_start": 1_500_000, "link_mode": "current",
            }], key="j-cut")
            assert _clips(current["timeline"], "video") == videos_before
            assert _clips(current["timeline"], "subtitle") == subs_before
            audio_b = _clips(current["timeline"], "original")[1]
            assert (audio_b["timeline_start"], audio_b["source_in"], audio_b["source_out"],
                    audio_b["duration_us"]) == (1_500_000, 0, 2_000_000, 2_000_000)
            ir, rendered, j_output = _render(app, current, tmp_path / "render-jcut")
            assert rendered["subtitles_vtt"] == (
                "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\n第一画面\n\n"
                "00:00:02.000 --> 00:00:04.000\n第二画面\n"
            )
            assert float(_tone_amplitude(j_output, start_s=1.55, duration_s=0.2, frequency=880)) > 300
            rgb_before_cut = _frame_rgb(j_output, 1.75).mean((0, 1))
            rgb_after_cut = _frame_rgb(j_output, 2.15).mean((0, 1))
            assert rgb_before_cut[0] > rgb_before_cut[2] and rgb_after_cut[2] > rgb_after_cut[0]
            assert [c["timeline_start"] for c in _clips(_timeline(client, pid)["timeline"], "original")] == [
                0, 1_500_000]

        # L-cut requires source tail exists: 3 s assets trimmed to 2 s, then extend audio A only.
        with AgentProvider() as provider:
            app, client, worker, pid, _assets, current = _prepare_stack(
                tmp_path / "lcut", monkeypatch, provider, name="DU07LCut", videos=0,
            )
            with client:
                a = _upload(client, pid, _video_audio(tmp_path / "lcut/red3.mp4", color="red",
                                                       frequency=440, seconds=3),
                            _project_get(client, pid)["project_revision"], key="upload-red3")
                b = _upload(client, pid, _video_audio(tmp_path / "lcut/blue3.mp4", color="blue",
                                                       frequency=880, seconds=3),
                            _project_get(client, pid)["project_revision"], key="upload-blue3")
                current = _add(client, pid, current, a, key="add-red3")
                current = _add(client, pid, current, b, key="add-blue3")
                video_a = _clips(current["timeline"], "video")[0]
                video_b = _clips(current["timeline"], "video")[1]
                current = _command(client, pid, current, [
                    {"type": "trim_clip", "clip_id": video_a["id"], "source_in": 0,
                     "source_out": 2_000_000, "link_mode": "linked"},
                    {"type": "move_clip", "clip_id": video_b["id"],
                     "timeline_start": 2_000_000, "link_mode": "linked"},
                    {"type": "subtitle", "text": "第二镜头字幕", "timeline_start": 2_000_000,
                     "timeline_end": 5_000_000},
                ], key="prepare-lcut")
                videos_before = _clips(current["timeline"], "video")
                subs_before = _clips(current["timeline"], "subtitle")
                audio_a = _clips(current["timeline"], "original")[0]
                current = _command(client, pid, current, [{
                    "type": "trim_clip", "clip_id": audio_a["id"],
                    "source_out": 2_500_000, "link_mode": "current",
                }], key="l-cut")
                assert _clips(current["timeline"], "video") == videos_before
                assert _clips(current["timeline"], "subtitle") == subs_before
                extended = _clips(current["timeline"], "original")[0]
                assert (extended["source_out"], extended["duration_us"], extended["timeline_start"]) == (
                    2_500_000, 2_500_000, 0)
                revision = current["timeline"]["revision"]
                counts = _doc_counts(app, pid)
                bad = client.post(f"/api/projects/{pid}/commands", headers=_csrf(client), json={
                    "timeline_id": current["timeline"]["id"], "expected_revision": revision,
                    "idempotency_key": "lcut-beyond-source", "commands": [{
                        "type": "trim_clip", "clip_id": audio_a["id"],
                        "source_out": 3_200_000, "link_mode": "current",
                    }],
                })
                assert bad.status_code == 422 and bad.json()["code"] == "source_out_of_range"
                assert _doc_counts(app, pid) == counts
                ir, rendered, l_output = _render(app, current, tmp_path / "render-lcut")
                assert rendered["subtitles_vtt"] == (
                    "WEBVTT\n\n00:00:02.000 --> 00:00:05.000\n第二镜头字幕\n"
                )
                assert _frame_rgb(l_output, 2.1).mean((0, 1))[2] > _frame_rgb(l_output, 2.1).mean((0, 1))[0]
                a_tail = _tone_amplitude(l_output, start_s=2.10, duration_s=0.25, frequency=440)
                a_after = _tone_amplitude(l_output, start_s=2.70, duration_s=0.20, frequency=440)
                a_ref = _tone_amplitude(l_output, start_s=1.00, duration_s=0.20, frequency=440)
                assert a_ref > 1000 and a_tail > 300 and a_after / a_ref < 0.08
                assert float(_probe(l_output)["format"]["duration"]) == pytest.approx(5.0, abs=0.07)


def test_du07_audio_fade_policy_agent_equivalence_authorization_and_atomicity(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU07Protect", videos=1,
        )
        with client:
            current = _add(client, pid, current, assets[0], key="add-video")
            original = _clips(current["timeline"], "original")[0]
            # Manual static volume protects physical gain; Agent fade is an equivalent override.
            current = _command(client, pid, current, [
                {"type": "set_audio", "clip_id": original["id"], "volume": 0.4},
            ], key="manual-volume")
            assert _clips(current["timeline"], "original")[0]["protected_properties"] == ["volume"]
            job = _task(client, worker, pid, provider, current, [
                _set_fade(original["id"], "fade_in", 0, 500_000),
            ], "fade-bypass", selected=[original["id"]])
            assert job["status"] == "waiting_approval", job
            assert [c["property"] for c in job["result"]["conflicts"]] == ["audio_gain_policy"]
            _approve(client, pid, current, job)
            current = _timeline(client, pid)
            assert any(e["registry_id"] == "fade_in" for e in _clips(current["timeline"], "original")[0]["effects"])
            undone = _command(client, pid, current, [{"type": "undo"}], key="undo-agent-fade")
            assert _clips(undone["timeline"], "original")[0]["effects"] == []
            assert _clips(undone["timeline"], "original")[0]["volume"] == 0.4
            redo = _command(client, pid, undone, [{"type": "redo"}], key="redo-agent-fade")
            assert any(e["registry_id"] == "fade_in" for e in _clips(redo["timeline"], "original")[0]["effects"])

        with AgentProvider() as provider:
            app, client, worker, pid, assets, current = _prepare_stack(
                tmp_path / "reverse", monkeypatch, provider, name="DU07ProtectReverse", videos=1,
            )
            with client:
                current = _add(client, pid, current, assets[0], key="add-video")
                original = _clips(current["timeline"], "original")[0]
                current = _command(client, pid, current, [
                    _set_fade(original["id"], "fade_in", 0, 400_000),
                ], key="manual-fades")
                protected = set(_clips(current["timeline"], "original")[0]["protected_properties"])
                assert {"effects.fade_in.start_us", "effects.fade_in.duration_us"} <= protected
                # Static volume override of manually protected fades needs policy authorization.
                job = _task(client, worker, pid, provider, current, [
                    {"type": "set_audio", "clip_id": original["id"], "volume": 0.5},
                ], "volume-bypass", selected=[original["id"]])
                assert job["status"] == "waiting_approval", job
                assert [c["property"] for c in job["result"]["conflicts"]] == ["audio_gain_policy"]
                # Agent editing the protected fade directly still produces exact field conflict.
                direct = _task(client, worker, pid, provider, current, [
                    _set_fade(original["id"], "fade_in", 0, 600_000),
                ], "fade-direct", selected=[original["id"]])
                assert direct["status"] == "waiting_approval"
                assert [c["property"] for c in direct["result"]["conflicts"]] == [
                    "effects.fade_in.duration_us"]
                # Unprotected other fade is not a silent bypass of a protected fade envelope.
                other = _task(client, worker, pid, provider, current, [
                    _set_fade(original["id"], "fade_out", 1_700_000, 300_000),
                ], "fade-other", selected=[original["id"]])
                assert other["status"] == "waiting_approval"
                assert [c["property"] for c in other["result"]["conflicts"]] == ["audio_gain_policy"]
                # Whole batch rollback on second invalid fade, no revision/doc mutation.
                revision = current["timeline"]["revision"]
                counts = _doc_counts(app, pid)
                _command(client, pid, current, [
                    _set_fade(original["id"], "fade_in", 0, 250_000),
                    _set_fade(original["id"], "fade_out", 1_900_000, 300_000),
                ], key="atomic-fail", expected_status=422)
                assert _doc_counts(app, pid) == counts
                assert _timeline(client, pid)["timeline"]["revision"] == revision
                # Locked audio rejects move + fades as one batch with no partial state.
                current = _command(client, pid, current, [{"type": "undo"}], key="undo-manual-fades")
                assert _clips(current["timeline"], "original")[0]["protected_properties"] == []
                fresh = _clips(current["timeline"], "original")[0]
                locked = Timeline.model_validate(current["timeline"])
                locked.revision += 1
                for track in locked.tracks:
                    for c in track.clips:
                        if c.id == fresh["id"]:
                            c.locked = True
                _persist_timeline(app, pid, locked)
                snapshot = _timeline(client, pid)
                revision = snapshot["timeline"]["revision"]
                project_revision = _project_get(client, pid)["project_revision"]
                counts = _doc_counts(app, pid)
                rejected = client.post(f"/api/projects/{pid}/commands", headers=_csrf(client), json={
                    "timeline_id": snapshot["timeline"]["id"], "expected_revision": revision,
                    "idempotency_key": "locked-fades",
                    "commands": [
                        _set_fade(fresh["id"], "fade_in", 0, 250_000),
                        {"type": "move_clip", "clip_id": fresh["id"],
                         "timeline_start": 200_000, "link_mode": "current"},
                    ],
                })
                assert rejected.status_code == 409 and rejected.json()["code"] == "clip_locked"
                assert _doc_counts(app, pid) == counts
                assert _project_get(client, pid)["project_revision"] == project_revision


def test_du07_mixed_rate_mono_loop_muted_silence_and_overload_limiter(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU07Mix", videos=0,
        )
        with client:
            video = _upload(client, pid, _video_audio(tmp_path / "red.mp4", color="red",
                                                       frequency=440, seconds=2, amplitude=0.5),
                            _project_get(client, pid)["project_revision"], key="upload-v")
            music = _upload(client, pid, _wav(tmp_path / "music.wav",
                                                "0.4*sin(2*PI*330*t)", seconds=2.0, rate=44_100, channels=1),
                            _project_get(client, pid)["project_revision"],
                            media_type="audio", key="upload-mono")
            current = _add(client, pid, current, video, key="add-video")
            current = _add(client, pid, current, music, track="audio-music", key="add-music")
            current = _command(client, pid, current, [
                _set_fade(_clips(current["timeline"], "music")[0]["id"], "fade_in", 0, 500_000),
                _set_fade(_clips(current["timeline"], "music")[0]["id"], "fade_out", 1_500_000, 500_000),
                _set_fade(_clips(current["timeline"], "original")[0]["id"], "fade_in", 0, 500_000),
                _set_fade(_clips(current["timeline"], "original")[0]["id"], "fade_out", 1_500_000, 500_000),
            ], key="mix-fades")
            _, rendered, output = _render(app, current, tmp_path / "render-mix")
            _decode(output)
            pcm = _decode_f32(output)
            assert float(np.max(np.abs(pcm))) <= 1.0
            assert float(np.sqrt(np.mean(pcm[:round(0.05 * 48_000)] ** 2))) < 0.08 * float(
                np.sqrt(np.mean(pcm[round(0.9 * 48_000):round(1.1 * 48_000)] ** 2)))
            assert float(np.sqrt(np.mean(pcm[-round(0.05 * 48_000):] ** 2))) < 0.08 * float(
                np.sqrt(np.mean(pcm[round(0.9 * 48_000):round(1.1 * 48_000)] ** 2)))
            assert np.max(np.abs(pcm[:, 0] - pcm[:, 1])) < 0.01

            # Both tracks muted: genuine silence, no leaked fade/loop signal.
            originals = _clips(current["timeline"], "original")[0]
            music_clip = _clips(current["timeline"], "music")[0]
            muted = _command(client, pid, current, [
                {"type": "set_audio", "clip_id": originals["id"], "muted": True},
                {"type": "set_audio", "clip_id": music_clip["id"], "muted": True},
                _set_fade(originals["id"], "fade_in", 0, 500_000),
            ], key="mute-all")
            _, _, muted_out = _render(app, muted, tmp_path / "render-muted")
            _decode(muted_out)
            muted_pcm = _decode_f32(muted_out)
            assert float(np.max(np.abs(muted_pcm))) < 1e-4

        # Overload: two 0.8 waveforms overlap across crossfade -> bus limiter bounds peak.
        with AgentProvider() as provider:
            app, client, worker, pid, _assets, current = _prepare_stack(
                tmp_path / "overload", monkeypatch, provider, name="DU07Overload", videos=0,
            )
            with client:
                a = _upload(client, pid, _video_audio(tmp_path / "overload/red.mp4", color="red",
                                                       frequency=440, seconds=2, amplitude=0.8),
                            _project_get(client, pid)["project_revision"], key="upload-red")
                b = _upload(client, pid, _video_audio(tmp_path / "overload/blue.mp4", color="blue",
                                                       frequency=880, seconds=2, amplitude=0.8),
                            _project_get(client, pid)["project_revision"], key="upload-blue")
                current = _add(client, pid, current, a, key="add-red")
                current = _add(client, pid, current, b, key="add-blue")
                originals = _clips(current["timeline"], "original")
                current = _command(client, pid, current, [
                    {"type": "move_clip", "clip_id": originals[1]["id"], "timeline_start": 1_500_000,
                     "link_mode": "current"},
                    _set_fade(originals[0]["id"], "fade_out", 1_500_000, 500_000),
                    _set_fade(originals[1]["id"], "fade_in", 0, 500_000),
                ], key="overload-crossfade")
                _, _, overload_out = _render(app, current, tmp_path / "render-overload")
                _decode(overload_out)
                overload_pcm = _decode_f32(overload_out)
                # Linear sum before limiter reaches ~1.6; output must be bounded not clipped.
                peak = float(np.max(np.abs(overload_pcm)))
                assert 0.80 < peak <= 1.0
                mid = overload_pcm[round(1.70 * 48_000):round(1.80 * 48_000)]
                assert float(np.sqrt(np.mean(mid ** 2))) > 0.3
                assert math.isfinite(peak)


def test_du07_loop_fade_is_once_over_clip_local_time_not_each_loop(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU07Loop", videos=0,
        )
        with client:
            asset = _upload(client, pid, _wav(tmp_path / "loop.wav", "0.4*sin(2*PI*440*t)",
                                               seconds=0.5, rate=48_000, channels=1),
                            _project_get(client, pid)["project_revision"],
                            media_type="audio", key="upload-loop")
            current = _command(client, pid, current, [{
                "type": "add_clip", "track_id": "audio-music", "asset_id": asset["asset_id"],
                "loop": True, "timeline_start": 0,
            }], key="add-loop")
            loop = _clips(current["timeline"], "music")[0]
            current = _command(client, pid, current, [
                {"type": "trim_clip", "clip_id": loop["id"], "source_out": 500_000,
                 "timeline_end_us": 2_000_000, "link_mode": "current"},
                _set_fade(loop["id"], "fade_in", 0, 1_000_000),
                _set_fade(loop["id"], "fade_out", 1_500_000, 500_000),
            ], key="loop-fades")
            ir = Timeline.model_validate(current["timeline"])
            directory = tmp_path / "loop-pcm"
            directory.mkdir()
            rendered = app.state.timeline_service.renderer()._audio(ir, directory, {}, RenderContext(), [], [])
            pcm = _decode_f32(rendered[0][0])
            assert len(pcm) == 96_000
            # Music loops every 0.5s, but the fade is once over 2s local clip time:
            # second loop at 0.75s must be at 0.75 gain rather than reset near 0.5.
            for sample_index, expected_gain in ((12_000, 0.25), (24_000, 0.5), (36_000, 0.75), (48_000, 1.0)):
                window = pcm[sample_index - 240:sample_index + 240, 0]
                peak = float(np.max(np.abs(window)))
                # source amplitude 0.4; fade gain applies; quantized s16 tolerance.
                assert abs(peak - 0.4 * expected_gain) < 0.01, (sample_index, peak, expected_gain)
