"""Independent R030 product reviewer checks; synthetic media, no product edits."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import subprocess
import sys
import threading

import numpy as np
import pytest

REVIEW_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REVIEW_ROOT / "tests" / "p3"))
from server.app import create_app
from tests.p3 import test_du05 as h
from tests.p3.test_du07 import _set_fade, _render, _wav, RenderContext

RECORD_DIR = Path(os.environ.get("AICLIP_R030_REVIEW_RECORDS", Path(__file__).resolve().parent / "independent-01-records"))
RECORD_DIR.mkdir(parents=True, exist_ok=True)


def emit(name, **facts):
    (RECORD_DIR / f"{name}.json").write_text(json.dumps(facts, indent=2, allow_nan=False), encoding="utf-8")


def decode_float(path: Path) -> np.ndarray:
    raw = subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-vn",
        "-ac", "2", "-ar", "48000", "-f", "f32le", "pipe:1",
    ], timeout=120)
    return np.frombuffer(raw, dtype="<f4").reshape(-1, 2).astype(np.float64)


def tone(pcm: np.ndarray, channel: int, frequency: float, start: float, duration: float) -> float:
    begin, stop = round(start * 48000), round((start + duration) * 48000)
    x = pcm[begin:stop, channel]
    t = np.arange(begin, stop) / 48000.0
    return float(2 * math.hypot(np.sum(x * np.cos(2 * math.pi * frequency * t)),
                               np.sum(x * np.sin(2 * math.pi * frequency * t))) / len(x))


def rms_window(pcm, start, stop):
    seg = pcm[round(start * 48000):round(stop * 48000)]
    return float(np.sqrt(np.mean(seg ** 2)))


def test_review_crossfade_non_equal_stereo_linear_weights_full_tail_and_subtitle(tmp_path, monkeypatch):
    with h.AgentProvider() as provider:
        app, client, _worker, pid, assets, current = h._prepare_stack(
            tmp_path, monkeypatch, provider, name="ReviewCrossfade", videos=2)
        with client:
            current = h._add(client, pid, current, assets[0], key="add-video-a", start=0)
            current = h._add(client, pid, current, assets[1], key="add-video-b", start=2_000_000)
            a = h._upload(client, pid, _wav(tmp_path / "a.wav",
                           "0.30*sin(2*PI*440*t)|0.15*sin(2*PI*1100*t)", seconds=2.0),
                          h._project_get(client, pid)["project_revision"], media_type="audio", key="upload-a")
            b = h._upload(client, pid, _wav(tmp_path / "b.wav",
                           "0.20*sin(2*PI*880*t)|0.25*sin(2*PI*660*t)", seconds=3.0),
                          h._project_get(client, pid)["project_revision"], media_type="audio", key="upload-b")
            current = h._add(client, pid, current, a, key="add-music-a", track="audio-music", start=0)
            current = h._add(client, pid, current, b, key="add-music-b", track="audio-music", start=2_000_000)
            originals = h._clips(current["timeline"], "original")
            current = h._command(client, pid, current, [
                {"type": "set_audio", "clip_id": clip["id"], "muted": True} for clip in originals
            ] + [{"type": "subtitle", "text": "独立字幕不随音频移动",
                  "timeline_start": 2_000_000, "timeline_end": 3_000_000}], key="mute-and-subtitle")
            videos_before = h._clips(current["timeline"], "video")
            subtitles_before = h._clips(current["timeline"], "subtitle")
            music = h._clips(current["timeline"], "music")
            assert [clip["timeline_start"] for clip in music] == [0, 2_000_000]
            D = 750_000
            current = h._command(client, pid, current, [
                {"type": "move_clip", "clip_id": music[1]["id"], "timeline_start": 2_000_000 - D,
                 "link_mode": "current"},
                _set_fade(music[0]["id"], "fade_out", music[0]["duration_us"] - D, D),
                _set_fade(music[1]["id"], "fade_in", 0, D),
            ], key="independent-crossfade")
            after_music = h._clips(current["timeline"], "music")
            assert h._clips(current["timeline"], "video") == videos_before
            assert h._clips(current["timeline"], "subtitle") == subtitles_before
            assert after_music[1]["timeline_start"] == 1_250_000
            ir, rendered, output = _render(app, current, tmp_path / "render")
            h._decode(output)
            pcm = decode_float(output)
            probe = h._probe(output)
            assert rendered["subtitles_vtt"] == "WEBVTT\n\n00:00:02.000 --> 00:00:03.000\n独立字幕不随音频移动\n"
            full_a = tone(pcm, 0, 440, 0.75, 0.05)
            full_b = tone(pcm, 0, 880, 3.0, 0.05)
            weights = {}
            for center in (1.35, 1.625, 1.90):
                u = (center - 1.25) / 0.75
                weights[str(center)] = {
                    "u": u,
                    "a_left_440": tone(pcm, 0, 440, center - 0.025, 0.05) / full_a,
                    "b_left_880": tone(pcm, 0, 880, center - 0.025, 0.05) / full_b,
                    "expected_a": 1 - u, "expected_b": u,
                }
            # Timeline duration is frame-quantized: round(4.25*30)=128 frames=4.266667s.
            expected_samples = 128 * (48_000 // 30)
            facts = dict(
                pcm_samples=len(pcm), expected_samples=expected_samples, quantized_frames=128,
                duration_s=float(probe["format"]["duration"]),
                video_rfps=next(s for s in probe["streams"] if s["codec_type"] == "video")["r_frame_rate"],
                full_a=full_a, full_b=full_b, weights=weights,
                seam_rms=rms_window(pcm, 1.60, 1.65),
                before_b_880=tone(pcm, 0, 880, 0.75, 0.05) / full_b,
                after_a_440=tone(pcm, 0, 440, 2.20, 0.05) / full_a,
                tail_b_880=tone(pcm, 0, 880, 4.05, 0.05) / full_b,
                right_channel_a_1100=tone(pcm, 1, 1100, 0.75, 0.05),
                right_channel_b_660=tone(pcm, 1, 660, 3.00, 0.05),
                output=str(output), video_and_subtitles_unchanged=True,
            )
            emit("independent-crossfade", **facts)
            assert full_a > 0.2 and full_b > 0.13
            for row in weights.values():
                assert abs(row["a_left_440"] - row["expected_a"]) < 0.04, row
                assert abs(row["b_left_880"] - row["expected_b"]) < 0.04, row
            assert facts["before_b_880"] < 0.05 and facts["after_a_440"] < 0.05
            assert facts["tail_b_880"] > 0.85 and facts["seam_rms"] > 0.03
            assert facts["right_channel_a_1100"] > 0.1 and facts["right_channel_b_660"] > 0.18
            assert abs(facts["duration_s"] - 128 / 30) < 0.03
            # Exact quantized timeline sample expectation, NOT truncated to a common prefix.
            assert len(pcm) == expected_samples, (len(pcm), expected_samples)


@pytest.mark.skipif(os.name != "nt", reason="Windows deep-root execution check")
def test_review_deep_ordinary_root_preview_export_crop_opacity_fade(tmp_path, monkeypatch):
    with h.AgentProvider() as provider:
        h._prepare_stack(tmp_path, monkeypatch, provider, name="ReviewDeepSetup", videos=0)
        data = tmp_path / "quote's [bracket];commands"
        while len(str(data)) < 348:
            data /= "ordinary-directory-segment"
        assert not str(data).startswith("\\\\?\\")
        app = create_app(web_dist=tmp_path / "no-dist-deep", data_dir=data, secure_cookies=False)
        with h._client(app) as client:
            h._register(client, "ReviewDeepOwner")
            pid = h._project(client, "ReviewDeep")["project_id"]
            h._set_stage(client, pid, "editing")
            current = h._timeline(client, pid)
            video = h._upload(client, pid, h._video(tmp_path / "deep-source.mp4", color="red", duration=2, frequency=440),
                              h._project_get(client, pid)["project_revision"], key="upload-deep")
            current = h._add(client, pid, current, video, key="add-deep")
            vclip = h._clips(current["timeline"], "video")[0]
            aclip = h._clips(current["timeline"], "original")[0]
            transform = {"registry_id": "transform", "version": 1, "params": {}, "keyframes": [
                {"property": "opacity", "time_us": 0, "value": 0, "interpolation": "linear"},
                {"property": "opacity", "time_us": 1_000_000, "value": 1, "interpolation": "linear"},
                {"property": "crop_left", "time_us": 0, "value": 0, "interpolation": "linear"},
                {"property": "crop_left", "time_us": 2_000_000, "value": 0.2, "interpolation": "linear"},
            ]}
            current = h._command(client, pid, current, [
                {"type": "set_effect", "clip_id": vclip["id"], "effect": transform},
                _set_fade(aclip["id"], "fade_in", 0, 500_000),
                _set_fade(aclip["id"], "fade_out", 1_500_000, 500_000),
            ], key="deep-effects-and-audio-fade")
            worker = h._worker(app)
            export = h._export(client, pid, current, key="deep-formal")
            assert worker.run_once()
            state = h._workspace(client, pid)
            final_job = h._job_by_id(state, export["job"]["job_id"])
            assert final_job["status"] == "succeeded", final_job
            final_path = tmp_path / "review-final.mp4"
            final_path.write_bytes(client.get(
                f"/api/projects/{pid}/artifacts/{final_job['result']['artifact_id']}/download").content)
            preview_body = {"timeline_id": current["timeline"]["id"], "expected_revision": current["timeline"]["revision"],
                            "idempotency_key": "deep-preview-new"}
            response = client.post(f"/api/projects/{pid}/preview-jobs", json=preview_body, headers=h._csrf(client))
            assert response.status_code == 202, response.text
            assert worker.run_once()
            state = h._workspace(client, pid)
            preview_job = h._job_by_id(state, response.json()["job"]["job_id"])
            assert preview_job["status"] == "succeeded", preview_job
            preview_path = tmp_path / "review-preview.mp4"
            preview_path.write_bytes(client.get(
                f"/api/projects/{pid}/artifacts/{preview_job['result']['artifact_id']}/download").content)
            h._decode(final_path)
            h._decode(preview_path)
            fp, pp = h._probe(final_path), h._probe(preview_path)
            fv = next(s for s in fp["streams"] if s["codec_type"] == "video")
            pv = next(s for s in pp["streams"] if s["codec_type"] == "video")
            final_pcm = decode_float(final_path)
            preview_pcm = decode_float(preview_path)
            frame0 = h._frame_rgb(final_path, 0)
            mid = h._frame_rgb(final_path, 1)
            late = h._frame_rgb(final_path, 1.8)
            facts = dict(
                data_dir_chars=len(str(data)), job_id_data_root_succeeded=True,
                final_duration=float(fp["format"]["duration"]), preview_duration=float(pp["format"]["duration"]),
                final_video=[fv.get("width"), fv.get("height"), int(fv.get("nb_read_frames", 0))],
                preview_video=[pv.get("width"), pv.get("height"), int(pv.get("nb_read_frames", 0))],
                final_pcm_samples=len(final_pcm), preview_pcm_samples=len(preview_pcm),
                expected_samples=96_000,
                final_rms=[rms_window(final_pcm, 0, 0.04), rms_window(final_pcm, 0.8, 1.2), rms_window(final_pcm, 1.96, 2.0)],
                preview_rms=[rms_window(preview_pcm, 0, 0.04), rms_window(preview_pcm, 0.8, 1.2), rms_window(preview_pcm, 1.96, 2.0)],
                frame0_mean=float(frame0.mean()), frame1_mean=float(mid.mean()),
                late_left_mean=float(late[:, :200].mean()), late_center_mean=float(late[:, 560:720].mean()),
                formal_artifacts=len(state["artifacts"]),
            )
            emit("deep-preview-export", **facts)
            assert (facts["final_video"][:2], facts["preview_video"][:2]) == ([1280, 720], [640, 360])
            assert facts["final_video"][2] == facts["preview_video"][2] == 60
            assert facts["final_rms"][0] < facts["final_rms"][1] * 0.4
            assert facts["final_rms"][2] < facts["final_rms"][1] * 0.4
            assert facts["frame0_mean"] < facts["frame1_mean"] * 0.5
            assert facts["late_left_mean"] < facts["late_center_mean"] * 0.25
            assert facts["formal_artifacts"] == 1
            assert facts["final_pcm_samples"] == facts["preview_pcm_samples"] == facts["expected_samples"], facts


def test_review_namespace_stale_rollback_and_registry_preview_contract(tmp_path, monkeypatch):
    with h.AgentProvider() as provider:
        app, client, _worker, pid, assets, current = h._prepare_stack(
            tmp_path, monkeypatch, provider, name="ReviewBoundary", videos=1)
        with client:
            current = h._add(client, pid, current, assets[0], key="add")
            audio = h._clips(current["timeline"], "original")[0]
            revision = current["timeline"]["revision"]
            before = h._doc_counts(app, pid)
            stale = client.post(f"/api/projects/{pid}/commands", headers=h._csrf(client), json={
                "timeline_id": current["timeline"]["id"], "expected_revision": revision - 1,
                "idempotency_key": "stale-fade", "commands": [_set_fade(audio["id"], "fade_in", 0, 200_000)],
            })
            assert stale.status_code == 409 and stale.json()["code"] == "revision_conflict"
            assert h._doc_counts(app, pid) == before
            bad = client.post(f"/api/projects/{pid}/commands", headers=h._csrf(client), json={
                "timeline_id": current["timeline"]["id"], "expected_revision": revision,
                "idempotency_key": "rollback-fade", "commands": [
                    _set_fade(audio["id"], "fade_in", 0, 200_000),
                    _set_fade(audio["id"], "fade_out", 1_900_000, 200_000),
                ],
            })
            assert bad.status_code == 422 and bad.json()["code"] == "invalid_fade"
            assert h._doc_counts(app, pid) == before
            assert h._timeline(client, pid)["timeline"]["revision"] == revision
            other = h._client(app)
            with other:
                h._register(other, "ReviewOtherOwner")
                forbidden = other.post(f"/api/projects/{pid}/commands", headers=h._csrf(other), json={
                    "timeline_id": current["timeline"]["id"], "expected_revision": revision,
                    "idempotency_key": "other-fade", "commands": [_set_fade(audio["id"], "fade_in", 0, 200_000)],
                })
                assert forbidden.status_code == 404
            assert h._doc_counts(app, pid) == before
            registry_response = client.get("/api/effects")
            assert registry_response.status_code == 200
            effects = {effect["id"]: effect for effect in registry_response.json()["effects"]}
            emit("boundary-and-registry", stale_code=stale.json()["code"], rollback_code=bad.json()["code"],
                 other_status=forbidden.status_code, registry_preview={k: effects[k]["preview"] for k in effects},
                 fade_tests={k: effects[k]["tests"] for k in ("fade_in", "fade_out")},
                 fade_renderer={k: effects[k]["renderer"] for k in ("fade_in", "fade_out")})
            assert effects["fade_in"]["preview"] == "approximate", effects["fade_in"]
