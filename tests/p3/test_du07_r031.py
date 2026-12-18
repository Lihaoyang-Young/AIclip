"""DU-07 R031 automatic music ducking and final-mix loudness normalization.

D1 contract: docs/evidence/DU-07/r031-20261216/contract-d1.md and d1-addendum-01.md.
These tests use real FFmpeg/audited DSP and loopback provider only; never a
formal model/HC acceptance.
"""
from __future__ import annotations

import hashlib
import json
import math
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from server.effects import (
    EFFECT_PROPERTIES, GLOBAL_POLICY_PROPERTIES, POLICY_PROPERTIES, Effect, REGISTRY_VERSION,
    defaults, registry,
)
from server.jobs import JobService
from server.timeline import TimelineService, _json_dumps
from server.timeline_models import (
    MAX_AUTHORIZATION_GRANTS, PROTECTED_PROPERTIES, Timeline, TimelineCommandRequest,
    TimelineExportRequest,
)
from test_du05 import (
    AgentProvider, _add, _clips, _command, _csrf, _decode, _doc_payloads, _export,
    _history, _job_by_id, _prepare_stack, _project_get, _timeline, _upload, _workspace,
)
from test_du07 import RenderContext, _approve, _set_fade, _task, _tone_amplitude, _video_audio, _wav
from test_du07_r030_review_fixes import audit_aac_output

FIXTURE = Path(__file__).with_name("fixtures") / "du07_r031_old_raw.json"


def _fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_baseline_old_raw_document_and_frozen_jobs_canonical_compatibility():
    fixture = _fixture()
    raw = fixture["timeline_raw"]
    # This is the exact pre-R031 raw payload shape (no audio_master/protected_properties).
    assert "audio_master" not in raw and "protected_properties" not in raw
    timeline = Timeline.model_validate(raw)
    serialized = TimelineService._timeline_serialized(timeline)
    assert serialized == _json_dumps(raw), "legacy default fields must be omitted from canonical JSON"
    assert hashlib.sha256(serialized.encode("utf-8")).hexdigest() == fixture["timeline_hash"]
    assert TimelineService._ref(timeline.revision, timeline) == fixture["timeline_ref"]
    assert JobService.input_digest("timeline_export", fixture["export_input"]) == fixture["export_input_hash"]
    assert JobService.input_digest("timeline_preview", fixture["preview_input"]) == fixture["preview_input_hash"]
    assert JobService.input_digest("timeline_subtitles", fixture["subtitle_input"]) == fixture["subtitle_input_hash"]


SR = 48_000


def _write_wav_from_arrays(path: Path, left: np.ndarray, right: np.ndarray) -> Path:
    stereo = np.stack([left, right], axis=1)
    pcm = np.clip(np.round(stereo * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(SR)
        handle.writeframes(pcm.tobytes())
    return path


def _music_wav(path: Path, seconds: float = 6.0, freq: float = 440.0,
               amplitude: float = 0.20, rate: int = SR) -> Path:
    n = round(seconds * rate)
    t = np.arange(n, dtype=np.float64) / rate
    tone = amplitude * np.sin(2 * np.pi * freq * t)
    return _write_wav_from_arrays(path, tone, tone)


def _dialogue_wav(path: Path, seconds: float = 6.0) -> Path:
    n = round(seconds * SR)
    t = np.arange(n, dtype=np.float64) / SR
    gate = ((t >= 0.5) & (t < 1.5)) | ((t >= 3.0) & (t < 4.0))
    tone = 0.80 * np.sin(2 * np.pi * 1000 * t) * gate
    return _write_wav_from_arrays(path, tone, tone)


def _linear_mix_wav(path: Path, seconds: float = 5.0) -> Path:
    n = round(seconds * SR)
    t = np.arange(n, dtype=np.float64) / SR
    tone = 0.025 * np.sin(2 * np.pi * 440 * t) + 0.015 * np.sin(2 * np.pi * 1000 * t)
    return _write_wav_from_arrays(path, tone, tone)


def _high_crest_wav(path: Path, seconds: float = 4.0) -> Path:
    n = round(seconds * SR)
    t = np.arange(n, dtype=np.float64) / SR
    burst = ((np.mod(t, 2.0) >= 1.0) & (np.mod(t, 2.0) < 1.002)).astype(np.float64)
    tone = 0.005 * np.sin(2 * np.pi * 440 * t) + 0.8 * np.sin(2 * np.pi * 11000 * t) * burst
    return _write_wav_from_arrays(path, tone, tone)


@pytest.mark.parametrize("last_duration,tail_mode", [(1024, "full_with_discard"), (768, "trimmed")])
def test_r031_aac_tail_duration_exact_full_or_trimmed(last_duration, tail_mode, tmp_path, monkeypatch):
    """AAC tail metadata may be full+discard or already trimmed, never arbitrary."""
    import server.timeline_render as timeline_render

    expected_samples = 96_000
    data_packets = math.ceil(expected_samples / 1024)
    expected_discard = data_packets * 1024 - expected_samples
    packets = []
    for index in range(data_packets + 1):
        packet = {
            "pts": -1024 if index == 0 else (index - 1) * 1024,
            "duration": last_duration if index == data_packets else 1024,
        }
        if index == 0:
            packet["side_data_list"] = [{"skip_samples": 1024, "discard_padding": 0}]
        elif index == data_packets:
            packet["side_data_list"] = [{"skip_samples": 0, "discard_padding": expected_discard}]
        packets.append(packet)

    def fake_run(program, stage, args, **kwargs):
        assert program == "ffprobe"
        if stage == "核验归一化音频包":
            return json.dumps({"streams": [{
                "codec_type": "audio", "codec_name": "aac", "sample_rate": "48000",
                "channels": 2, "initial_padding": 1024, "duration_ts": expected_samples,
            }]})
        assert stage == "核验归一化AAC包时序"
        return json.dumps({"packets": packets})

    renderer = object.__new__(timeline_render.TimelineRenderer)
    monkeypatch.setattr(renderer, "_decode_stream_facts", lambda path, cancel: (expected_samples, "same-pcm"))
    monkeypatch.setattr(timeline_render, "_run", fake_run)
    facts = renderer._audit_normalized_output(
        tmp_path / "final.mp4", tmp_path / "source.m4a", expected_samples,
        type("Context", (), {"cancel_event": None})(),
    )
    assert facts["decoded_samples"] == facts["presented_end_samples"] == expected_samples
    assert facts["last_packet_duration"] == last_duration
    assert facts["last_packet_duration_mode"] == tail_mode
    assert facts["last_discard_padding"] == expected_discard
    assert facts["all_packets_duration_1024"] is (last_duration == 1024)


@pytest.mark.parametrize("last_duration", [0, 1, 767, 769, 1023, 1025])
def test_r031_aac_tail_duration_rejects_nonexact_or_double_trim(last_duration, tmp_path, monkeypatch):
    import server.timeline_render as timeline_render
    from server.services import ServiceError

    expected_samples = 96_000
    data_packets = math.ceil(expected_samples / 1024)
    expected_discard = data_packets * 1024 - expected_samples
    packets = [{"pts": -1024, "duration": 1024,
                "side_data_list": [{"skip_samples": 1024, "discard_padding": 0}]}]
    for index in range(1, data_packets + 1):
        packets.append({
            "pts": (index - 1) * 1024,
            "duration": last_duration if index == data_packets else 1024,
            **({"side_data_list": [{"skip_samples": 0, "discard_padding": expected_discard}]}
               if index == data_packets else {}),
        })

    def fake_run(program, stage, args, **kwargs):
        payload = {"streams": [{
            "codec_type": "audio", "codec_name": "aac", "sample_rate": "48000",
            "channels": 2, "initial_padding": 1024, "duration_ts": expected_samples,
        }]} if stage == "核验归一化音频包" else {"packets": packets}
        return json.dumps(payload)

    renderer = object.__new__(timeline_render.TimelineRenderer)
    monkeypatch.setattr(renderer, "_decode_stream_facts", lambda path, cancel: (expected_samples, "same-pcm"))
    monkeypatch.setattr(timeline_render, "_run", fake_run)
    with pytest.raises(ServiceError, match="AAC"):
        renderer._audit_normalized_output(
            tmp_path / "final.mp4", tmp_path / "source.m4a", expected_samples,
            type("Context", (), {"cancel_event": None})(),
        )


def _video_with_wav(path: Path, wav_path: Path, *, seconds: float = 6.0, color: str = "red") -> Path:
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=30:d={seconds}",
        "-i", str(wav_path), "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", str(path),
    ], check=True, capture_output=True, timeout=120)
    return path


def _video_only(path: Path, *, seconds: float = 5.0, color: str = "blue") -> Path:
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=30:d={seconds}",
        "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", str(path),
    ], check=True, capture_output=True, timeout=120)
    return path


def _decode_pcm(path: Path) -> np.ndarray:
    raw = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-vn",
        "-ac", "2", "-ar", "48000", "-f", "f32le", "pipe:1",
    ], check=True, capture_output=True, timeout=120).stdout
    return np.frombuffer(raw, dtype="<f4").reshape(-1, 2).astype(np.float64)


def _tone_amp(pcm: np.ndarray, start: float, duration: float, frequency: float) -> float:
    segment = pcm[round(start * SR):round((start + duration) * SR), 0]
    t = np.arange(len(segment), dtype=np.float64) / SR
    return float(2.0 * abs(np.mean(segment * np.exp(-2j * np.pi * frequency * t))))


def _duck_effect(**overrides) -> dict:
    params = {
        "enabled": True, "threshold_db": -45.0, "ratio": 8.0,
        "attack_ms": 20.0, "release_ms": 250.0, "amount_db": 12.0,
    }
    params.update(overrides)
    return {"registry_id": "ducking", "version": 1, "params": params, "keyframes": []}


def test_r031_registry_ducking_schema_normalization_metadata_and_protected_upper_bound():
    actual = registry()
    assert actual["version"] == REGISTRY_VERSION == "du08.1"
    definitions = {e["id"]: e for e in actual["effects"]}
    duck = definitions["ducking"]
    assert duck["preview"] == "rendered" and duck["renderer"] == "ffmpeg-du07"
    assert duck["dynamic_properties"] == []
    assert set(duck["parameters"]["properties"]) == {
        "enabled", "threshold_db", "ratio", "attack_ms", "release_ms", "amount_db",
    }
    assert duck["units"]["enabled"] == "boolean"
    assert duck["units"]["threshold_db"] == "dBFS"
    assert duck["units"]["attack_ms"] == "ms"
    assert "tests/p3/test_du07_r031.py" in duck["tests"]
    norm = actual["normalization"]
    assert norm["scope"] == "full_final_mix"
    assert norm["preset_id"] == "du07_frozen_v1"
    assert norm["algorithm_version"] == "bounded_crest_normalizer_v2"
    assert norm["target_i_lufs"] == -16.0 and norm["aac_i_tolerance_lu"] == 0.5
    assert norm["pcm_i_tolerance_lu"] == 0.3 and norm["aac_tp_max_dbtp"] == -1.0
    assert norm["max_attempts"] == 6
    assert norm["allow_dynamic_is_internal_capability_only"] is True
    assert norm["allow_dynamic_requires_single_use_authorization"] is True
    assert len(PROTECTED_PROPERTIES) == 60 and len(set(PROTECTED_PROPERTIES)) == 60
    assert MAX_AUTHORIZATION_GRANTS == 60_000
    from typing import get_args
    assert set(get_args(__import__("server.timeline_models", fromlist=["ProtectedProperty"]).ProtectedProperty)) == set(PROTECTED_PROPERTIES)
    assert set(EFFECT_PROPERTIES) | set(POLICY_PROPERTIES) | set(GLOBAL_POLICY_PROPERTIES) <= set(PROTECTED_PROPERTIES)
    valid = Effect.model_validate({"registry_id": "ducking", "version": 1})
    assert defaults(valid) == {
        "enabled": True, "threshold_db": -30.0, "ratio": 4.0,
        "attack_ms": 20.0, "release_ms": 250.0, "amount_db": 12.0,
    }
    for bad in [
        {"enabled": 1}, {"threshold_db": -61}, {"threshold_db": -5}, {"threshold_db": float("nan")},
        {"ratio": 1}, {"ratio": 21}, {"attack_ms": 0.9}, {"attack_ms": 501},
        {"release_ms": 19}, {"release_ms": 2001}, {"amount_db": 0}, {"amount_db": 25},
        {"unknown": 1}, {"enabled": "true"},
    ]:
        with pytest.raises(ValidationError):
            Effect.model_validate({"registry_id": "ducking", "version": 1, "params": bad})
    with pytest.raises(ValidationError):
        Effect.model_validate({"registry_id": "ducking", "version": 1,
                               "keyframes": [{"property": "enabled", "time_us": 0, "value": True}]})
    with pytest.raises(ValidationError):
        Effect.model_validate({"registry_id": "ducking", "version": True})
    with pytest.raises(ValidationError):
        TimelineCommandRequest.model_validate({
            "timeline_id": "tl-main", "expected_revision": 1, "idempotency_key": "x",
            "commands": [{"type": "set_audio_master", "normalization": "normalize", "allow_dynamic": True}],
        })
    with pytest.raises(ValidationError):
        TimelineCommandRequest.model_validate({
            "timeline_id": "tl-main", "expected_revision": 1, "idempotency_key": "x",
            "commands": [{"type": "set_audio_master", "normalization": "dynamic"}],
        })


def test_r031_ducking_real_6s_preview_final_envelope_and_exact_packets(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, _worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031Duck", videos=0,
        )
        with client:
            dialogue_wav = _dialogue_wav(tmp_path / "dialogue.wav")
            video = _upload(
                client, pid, _video_with_wav(tmp_path / "dialogue.mp4", dialogue_wav, seconds=6.0),
                _project_get(client, pid)["project_revision"], key="upload-dialogue",
            )
            music = _upload(
                client, pid, _music_wav(tmp_path / "music.wav", seconds=6.0),
                _project_get(client, pid)["project_revision"], media_type="audio", key="upload-music",
            )
            current = _add(client, pid, current, video, key="add-dialogue")
            current = _add(client, pid, current, music, track="audio-music", key="add-music")
            renderer = app.state.timeline_service.renderer()
            # Baseline: same timeline without ducking.
            base_dir = tmp_path / "baseline-render" / "final"
            base_dir.mkdir(parents=True)
            base_ir = Timeline.model_validate(current["timeline"])
            baseline = renderer._render(base_ir, base_dir, RenderContext())
            base_pcm = _decode_pcm(Path(baseline["output"]))
            # Manual music-only ducking on/off protects ducking fields.
            music_clip = _clips(current["timeline"], "music")[0]
            current = _command(client, pid, current, [{
                "type": "set_effect", "clip_id": music_clip["id"], "effect": _duck_effect(),
            }], key="duck-on")
            protected = set(_clips(current["timeline"], "music")[0]["protected_properties"])
            assert {f"effects.ducking.{p}" for p in (
                "enabled", "threshold_db", "ratio", "attack_ms", "release_ms", "amount_db",
            )} <= protected
            ir = Timeline.model_validate(current["timeline"])
            outputs = []
            for kind, canvas_value in (("preview", 640), ("final", 1280)):
                for repeat in range(2):
                    directory = tmp_path / "renders" / f"{kind}-{repeat}"
                    directory.mkdir(parents=True, exist_ok=True)
                    candidate = ir.model_copy(deep=True)
                    candidate.canvas.width = canvas_value
                    candidate.canvas.height = canvas_value * 9 // 16
                    result = renderer._render(candidate, directory, RenderContext())
                    outputs.append((kind, Path(result["output"])))
            records = []
            preview_pcms, final_pcms = [], []
            for kind, path in outputs:
                pcm, facts = audit_aac_output(path, 288_000)
                records.append(facts)
                assert facts["packet_count"] == 283 and facts["last_discard_padding"] == 768
                assert facts["first_pts"] == -1024 and facts["last_pts"] == 287_744
                (preview_pcms if kind == "preview" else final_pcms).append(pcm)
            assert max(float(np.max(np.abs(a - b))) for a in preview_pcms for b in final_pcms) <= 1e-5
            ducked = preview_pcms[0]
            # Fixture: music 440Hz; original dialogue 1000Hz bursts at 0.5-1.5 and 3.0-4.0.
            def gain(start: float, duration: float) -> float:
                a = _tone_amp(ducked, start, duration, 440.0)
                b = _tone_amp(base_pcm, start, duration, 440.0)
                return 20.0 * math.log10(max(a, 1e-15) / max(b, 1e-15))
            g_dialogue_1 = gain(0.8, 0.6)
            g_dialogue_2 = gain(3.3, 0.6)
            g_gap = gain(2.4, 0.5)
            g_tail = gain(5.0, 0.9)
            g_initial = gain(0.05, 0.35)
            assert -12.6 <= g_dialogue_1 <= -6.0, g_dialogue_1
            assert -12.6 <= g_dialogue_2 <= -6.0, g_dialogue_2
            assert abs(g_gap) <= 0.5, g_gap
            assert abs(g_tail) <= 0.3, g_tail
            assert abs(g_initial) <= 0.3, g_initial
            # Video/subtitles/timeline fields were not changed by ducking.
            after = _timeline(client, pid)["timeline"]
            assert _clips(after, "video")[0]["source_in"] == 0
            assert _clips(after, "original")[0]["source_in"] == 0


def test_r031_ducking_silent_muted_no_original_and_loop_still_exact(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, _worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031DuckSilent", videos=0,
        )
        with client:
            video = _upload(
                client, pid, _video_only(tmp_path / "video-loop.mp4", seconds=4.0),
                _project_get(client, pid)["project_revision"], key="upload-video",
            )
            music = _upload(
                client, pid, _music_wav(tmp_path / "music-loop.wav", seconds=2.0, freq=440.0),
                _project_get(client, pid)["project_revision"], media_type="audio", key="upload-music",
            )
            current = _add(client, pid, current, video, key="add-video")
            current = _command(client, pid, current, [{
                "type": "add_clip", "track_id": "audio-music", "asset_id": music["asset_id"], "loop": True,
            }], key="add-music-loop")
            clip = _clips(current["timeline"], "music")[0]
            current = _command(client, pid, current, [
                {"type": "set_effect", "clip_id": clip["id"], "effect": _duck_effect()},
                {"type": "trim_clip", "clip_id": clip["id"], "timeline_end_us": 4_000_000,
                 "link_mode": "current"},
            ], key="duck-loop")
            assert _clips(current["timeline"], "music")[0]["loop"] is True
            ir = Timeline.model_validate(current["timeline"])
            renderer = app.state.timeline_service.renderer()
            preview_dir = tmp_path / "loop-preview"
            preview_dir.mkdir()
            preview = renderer._render(ir, preview_dir, RenderContext())
            final_dir = tmp_path / "loop-final"
            final_dir.mkdir()
            final_ir = ir.model_copy(deep=True)
            final_ir.canvas.width, final_ir.canvas.height = 1280, 720
            final = renderer._render(final_ir, final_dir, RenderContext())
            p_pcm, p_facts = audit_aac_output(Path(preview["output"]), 192_000)
            f_pcm, f_facts = audit_aac_output(Path(final["output"]), 192_000)
            assert p_facts["packet_count"] == 189 and p_facts["last_discard_padding"] == 512
            assert float(np.max(np.abs(p_pcm - f_pcm))) <= 1e-5
            assert float(np.sqrt(np.mean(p_pcm ** 2))) > 0.1


def test_r031_normalization_linear_final_export_preview_aac_copy_and_dsp_audit(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031Linear", videos=0,
        )
        with client:
            video = _upload(
                client, pid, _video_only(tmp_path / "video.mp4", seconds=5.0),
                _project_get(client, pid)["project_revision"], key="upload-video",
            )
            audio = _upload(
                client, pid, _linear_mix_wav(tmp_path / "linear.wav", seconds=5.0),
                _project_get(client, pid)["project_revision"], media_type="audio", key="upload-audio",
            )
            current = _add(client, pid, current, video, key="add-video")
            current = _add(client, pid, current, audio, track="audio-music", key="add-audio")
            current = _command(client, pid, current, [
                {"type": "set_audio_master", "normalization": "normalize"},
            ], key="normalize-on")
            assert current["timeline"]["audio_master"] == {"normalization": "normalize"}
            assert "audio_master_policy" in current["timeline"]["protected_properties"]
            preview_resp = client.post(
                f"/api/projects/{pid}/preview-jobs",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "idempotency_key": "preview-linear"},
                headers=_csrf(client),
            )
            assert preview_resp.status_code == 202, preview_resp.text
            export = _export(client, pid, current, key="export-linear")
            # Worker renders queued jobs in creation order.
            assert worker.run_once() and worker.run_once()
            state = _workspace(client, pid)
            preview_job = _job_by_id(state, preview_resp.json()["job"]["job_id"])
            export_job = _job_by_id(state, export["job"]["job_id"])
            assert preview_job["status"] == "succeeded", preview_job
            assert export_job["status"] == "succeeded", export_job
            for job, kind in ((preview_job, "preview"), (export_job, "render")):
                norm = job["result"]["normalization"]
                assert norm["status"] == "target_met" and norm["mode"] == "linear_gain"
                assert norm["target_met"] is True and norm["attempts_used"] == 1
                assert norm["output_pcm_samples"] == 240_000
                assert norm["output_aac_decoded_samples"] == 240_000
                aac = norm["final_validation"]
                assert aac["decoded_samples"] == 240_000
                assert aac["packet_count"] == 236 and aac["last_discard_padding"] == 640
                assert aac["first_pts"] == -1024 and aac["last_pts"] == 239_616
                assert aac["decoded_pcm_sha256"] == norm["output_aac_sha256"] or \
                    aac["decoded_pcm_sha256"] == aac["matches_dsp_aac_decoded_sha256"]
                assert -16.5 <= norm["aac_measurement"]["input_i"] <= -15.5
                assert norm["aac_measurement"]["input_tp"] <= -1.0
                artifact = next(a for a in (state["preview_artifacts"] if kind == "preview" else state["artifacts"])
                                if a["job_id"] == job["job_id"])
                downloaded = client.get(artifact["download_url"])
                assert downloaded.status_code == 200
                path = tmp_path / f"{kind}.mp4"
                path.write_bytes(downloaded.content)
                pcm, facts = audit_aac_output(path, 240_000)
                assert facts["last_discard_padding"] == 640
            # Receipt is bound to artifact hash/job/authorization requirements.
            receipts = _doc_payloads(app, pid, "normalization_render_receipt")
            assert len(receipts) == 2
            assert {r["artifact_kind"] for r in receipts} == {"preview", "render"}
            assert all(r["normalization"]["status"] == "target_met" for r in receipts)
            # Preview and final decoded audio represent the same normalized signal.
            preview_art = next(a for a in state["preview_artifacts"] if a["job_id"] == preview_job["job_id"])
            final_art = next(a for a in state["artifacts"] if a["job_id"] == export_job["job_id"])
            p1 = tmp_path / "preview-check.mp4"
            f1 = tmp_path / "final-check.mp4"
            p1.write_bytes(client.get(preview_art["download_url"]).content)
            f1.write_bytes(client.get(final_art["download_url"]).content)
            pcm_p = _decode_pcm(p1)
            pcm_f = _decode_pcm(f1)
            assert float(np.max(np.abs(pcm_p - pcm_f))) <= 1e-5
            # Old off path / normalization toggle off restores original path and remains usable.
            current = _timeline(client, pid)
            current = _command(client, pid, current, [
                {"type": "set_audio_master", "normalization": "off"},
            ], key="normalize-off")
            assert current["timeline"]["audio_master"]["normalization"] == "off"
            off_export = _export(client, pid, current, key="export-off")
            assert worker.run_once()
            off_job = _job_by_id(_workspace(client, pid), off_export["job"]["job_id"])
            assert off_job["status"] == "succeeded" and "normalization" not in off_job["result"]


def test_r031_dynamic_denied_then_single_use_scope_consent_dynamic_and_no_replay(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031Dynamic", videos=0,
        )
        with client:
            video = _upload(
                client, pid, _video_only(tmp_path / "video4.mp4", seconds=4.0),
                _project_get(client, pid)["project_revision"], key="upload-video",
            )
            audio = _upload(
                client, pid, _high_crest_wav(tmp_path / "crest.wav", seconds=4.0),
                _project_get(client, pid)["project_revision"], media_type="audio", key="upload-crest",
            )
            current = _add(client, pid, current, video, key="add-video")
            current = _add(client, pid, current, audio, track="audio-music", key="add-audio")
            # Old successful off artifact must survive later normalized failures.
            old_export = _export(client, pid, current, key="old-off-export")
            assert worker.run_once()
            old_state = _workspace(client, pid)
            old_job = _job_by_id(old_state, old_export["job"]["job_id"])
            assert old_job["status"] == "succeeded"
            old_artifact = next(a for a in old_state["artifacts"] if a["job_id"] == old_job["job_id"])
            old_bytes = client.get(old_artifact["download_url"]).content
            current = _command(client, pid, current, [
                {"type": "set_audio_master", "normalization": "normalize"},
            ], key="normalize-on")
            # Missing dynamic authorization: linear infeasible, worker fails, no new artifact.
            denied = _export(client, pid, current, key="denied")
            assert worker.run_once()
            denied_job = _job_by_id(_workspace(client, pid), denied["job"]["job_id"])
            assert denied_job["status"] == "failed", denied_job
            assert denied_job["error_code"] == "normalization_dynamic_authorization_required"
            after_denied = _workspace(client, pid)
            assert len(after_denied["artifacts"]) == 1
            assert client.get(old_artifact["download_url"]).content == old_bytes
            assert after_denied["last_success_artifact_id"] == old_artifact["artifact_id"]
            assert _doc_payloads(app, pid, "normalization_render_receipt") == []
            # Scope preview must show exact current scope; ack digest required.
            scope_resp = client.post(
                f"/api/projects/{pid}/normalization-scope-previews",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "purpose": "export", "allow_dynamic": True},
                headers=_csrf(client),
            )
            assert scope_resp.status_code == 200, scope_resp.text
            scope = scope_resp.json()
            assert scope["authorization_required"] is True
            assert scope["allow_dynamic"] is True and scope["overrides_protected_audio"] is False
            bad_ack = client.post(
                f"/api/projects/{pid}/normalization-authorizations",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "purpose": "export", "allow_dynamic": True,
                      "ack_scope_digest": "0" * 64, "idempotency_key": "bad-ack"},
                headers=_csrf(client),
            )
            assert bad_ack.status_code == 409 and bad_ack.json()["code"] == "normalization_scope_mismatch"
            auth_resp = client.post(
                f"/api/projects/{pid}/normalization-authorizations",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "purpose": "export", "allow_dynamic": True,
                      "ack_scope_digest": scope["scope_digest"],
                      "idempotency_key": "dyn-auth-1"},
                headers=_csrf(client),
            )
            assert auth_resp.status_code == 201, auth_resp.text
            auth = auth_resp.json()
            assert auth["authorization_id"].startswith("norm-auth-")
            assert auth["candidate_fingerprint"] == scope["candidate_fingerprint"]
            replay_auth = client.post(
                f"/api/projects/{pid}/normalization-authorizations",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "purpose": "export", "allow_dynamic": True,
                      "ack_scope_digest": scope["scope_digest"],
                      "idempotency_key": "dyn-auth-1"},
                headers=_csrf(client),
            )
            assert replay_auth.status_code == 200 and replay_auth.json()["created"] is False
            # Wrong purpose cannot consume export token.
            preview_wrong = client.post(
                f"/api/projects/{pid}/preview-jobs",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "idempotency_key": "wrong-purpose-preview",
                      "normalization_authorization_id": auth["authorization_id"]},
                headers=_csrf(client),
            )
            assert preview_wrong.status_code == 409
            assert preview_wrong.json()["code"] == "normalization_authorization_scope_mismatch"
            export_resp = client.post(
                f"/api/projects/{pid}/export-jobs",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "idempotency_key": "dynamic-export-1",
                      "normalization_authorization_id": auth["authorization_id"]},
                headers=_csrf(client),
            )
            assert export_resp.status_code == 202, export_resp.text
            assert worker.run_once()
            state = _workspace(client, pid)
            job = _job_by_id(state, export_resp.json()["job"]["job_id"])
            assert job["status"] == "succeeded", job
            norm = job["result"]["normalization"]
            assert norm["status"] == "target_met" and norm["mode"] == "bounded_dynamic_crest"
            assert norm["overrides_protected_audio"] is False and norm["allow_dynamic"] is True
            assert 1 <= norm["attempts_used"] <= 6
            assert norm["dynamic_processing"]["max_sample_reduction_db"] > 25.0
            assert norm["aac_measurement"]["input_tp"] <= -1.0
            assert norm["final_validation"]["packet_count"] == 189
            assert norm["final_validation"]["last_discard_padding"] == 512
            assert job["result"]["normalization_authorization_id"] == auth["authorization_id"]
            consumed = _doc_payloads(app, pid, "normalization_authorization_consumption")
            assert len(consumed) == 1
            assert consumed[0]["authorization_id"] == auth["authorization_id"]
            assert consumed[0]["job_id"] == job["job_id"]
            # Same token cannot create a second job.
            reuse = client.post(
                f"/api/projects/{pid}/export-jobs",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "idempotency_key": "dynamic-export-reuse",
                      "normalization_authorization_id": auth["authorization_id"]},
                headers=_csrf(client),
            )
            assert reuse.status_code == 409 and reuse.json()["code"] == "normalization_authorization_consumed"
            # Generic retry cannot duplicate dynamic permission.
            retry = client.post(
                f"/api/projects/{pid}/jobs/{denied['job']['job_id']}/retry",
                json={"expected_revision": _project_get(client, pid)["project_revision"],
                      "idempotency_key": "retry-denied"},
                headers=_csrf(client),
            )
            # Denied normalized job cannot copy allow_dynamic=false into a retry
            # after dynamic authorization failure; user must create a new grant.
            assert retry.status_code == 409
            assert retry.json()["code"] == "normalization_authorization_required"
            # Old artifact still downloadable/hash unchanged despite new success/failure.
            assert client.get(old_artifact["download_url"]).content == old_bytes


def test_r031_protection_agent_ducking_equivalence_sidechain_control_and_global_master_grant(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031Protect", videos=1,
        )
        with client:
            current = _add(client, pid, current, assets[0], key="add-video")
            original = _clips(current["timeline"], "original")[0]
            music = _upload(
                client, pid, _music_wav(tmp_path / "protect-music.wav", seconds=2.0),
                _project_get(client, pid)["project_revision"], media_type="audio", key="upload-music",
            )
            current = _add(client, pid, current, music, track="audio-music", key="add-music")
            music_clip = _clips(current["timeline"], "music")[0]
            current = _command(client, pid, current, [{
                "type": "set_effect", "clip_id": music_clip["id"], "effect": _duck_effect(),
            }], key="duck-manual")
            fields = {f"effects.ducking.{p}" for p in (
                "enabled", "threshold_db", "ratio", "attack_ms", "release_ms", "amount_db",
            )}
            assert fields <= set(_clips(current["timeline"], "music")[0]["protected_properties"])
            # Manual off keeps the effect record and its protection.
            current = _command(client, pid, current, [{
                "type": "set_effect", "clip_id": music_clip["id"],
                "effect": {"registry_id": "ducking", "version": 1, "params": {"enabled": False}},
            }], key="duck-off")
            duck_effect = next(e for e in _clips(current["timeline"], "music")[0]["effects"]
                               if e["registry_id"] == "ducking")
            assert duck_effect["params"]["enabled"] is False
            assert fields <= set(_clips(current["timeline"], "music")[0]["protected_properties"])
            # Agent removal of protected ducking still requires exact field grants.
            remove_job = _task(client, worker, pid, provider, current, [{
                "type": "remove_effect", "clip_id": music_clip["id"], "registry_id": "ducking",
            }], "remove-duck", selected=[music_clip["id"]])
            assert remove_job["status"] == "waiting_approval", remove_job
            assert {c["property"] for c in remove_job["result"]["conflicts"]} == fields
            # Agent volume/fade on the same protected music clip is a policy bypass.
            vol_job = _task(client, worker, pid, provider, current, [{
                "type": "set_audio", "clip_id": music_clip["id"], "volume": 0.3,
            }], "bypass-music-volume", selected=[music_clip["id"]])
            assert vol_job["status"] == "waiting_approval"
            assert [c["property"] for c in vol_job["result"]["conflicts"]] == ["audio_gain_policy"]
            current = _command(client, pid, current, [{
                "type": "set_effect", "clip_id": music_clip["id"],
                "effect": {"registry_id": "ducking", "version": 1, "params": {"enabled": True}},
            }], key="duck-on-again")
            # Changing processed original sidechain volume while music ducking is protected
            # must not silently change the duck envelope.
            side_job = _task(client, worker, pid, provider, current, [{
                "type": "set_audio", "clip_id": original["id"], "volume": 0.2,
            }], "bypass-sidechain", selected=[original["id"]])
            assert side_job["status"] == "waiting_approval", side_job
            assert any(c["clip_id"] == music_clip["id"] and c["property"] == "audio_gain_policy"
                       for c in side_job["result"]["conflicts"])
            # Manual original volume is a protected audio clip too; Agent global master
            # normalization needs ONE global audio_master_policy grant, not per-clip grants.
            current = _command(client, pid, current, [{
                "type": "set_audio", "clip_id": original["id"], "volume": 0.6,
            }], key="manual-original-volume")
            assert "volume" in _clips(current["timeline"], "original")[0]["protected_properties"]
            master_job = _task(client, worker, pid, provider, current, [{
                "type": "set_audio_master", "normalization": "normalize",
            }], "agent-master", selected=None)
            assert master_job["status"] == "waiting_approval", master_job
            conflicts = master_job["result"]["conflicts"]
            assert conflicts and all(c["clip_id"] == current["timeline"]["id"] and
                                     c["property"] == "audio_master_policy" for c in conflicts)
            assert len(conflicts) == 1
            # Wrong-target grants are rejected without mutation/consumption.
            wrong_grant = client.post(
                f"/api/projects/{pid}/authorizations",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "job_id": master_job["job_id"], "idempotency_key": "wrong-master-grant",
                      "grants": [{"clip_id": original["id"], "property": "audio_master_policy"}]},
                headers=_csrf(client),
            )
            assert wrong_grant.status_code == 409
            assert wrong_grant.json()["code"] == "authorization_scope_mismatch"
            approved = _approve(client, pid, current, master_job)
            assert approved["job"]["status"] == "succeeded"
            assert approved["authorizations"][0]["clip_id"] == current["timeline"]["id"]
            assert approved["authorizations"][0]["property"] == "audio_master_policy"
            current = _timeline(client, pid)
            assert current["timeline"]["audio_master"]["normalization"] == "normalize"
            # Manual master toggle protects audio_master_policy; Agent turning it off needs one grant.
            manual_off = _command(client, pid, current, [{
                "type": "set_audio_master", "normalization": "off",
            }], key="manual-master-off")
            assert "audio_master_policy" in manual_off["timeline"]["protected_properties"]
            off_job = _task(client, worker, pid, provider, manual_off, [{
                "type": "set_audio_master", "normalization": "normalize",
            }], "agent-master-on", selected=None)
            assert off_job["status"] == "waiting_approval"
            assert [c["property"] for c in off_job["result"]["conflicts"]] == ["audio_master_policy"]
            assert off_job["result"]["conflicts"][0]["clip_id"] == manual_off["timeline"]["id"]
            # Global change with a selected clip scope is rejected.
            from test_du05 import _agent_task, _context
            response = client.post(
                f"/api/projects/{pid}/agent-tasks",
                json={"instruction": "全片归一化", "expected_revision": _project_get(client, pid)["project_revision"],
                      "idempotency_key": "selected-global",
                      "context": _context(pid, manual_off["timeline"]["revision"], selected=[music_clip["id"]])},
                headers=_csrf(client),
            )
            assert response.status_code == 202
            provider.agent_commands = [{"type": "set_audio_master", "normalization": "normalize"}]
            assert worker.run_once()
            selected_job = _job_by_id(_workspace(client, pid), response.json()["job"]["job_id"])
            assert selected_job["status"] == "failed"
            assert selected_job["error_code"] == "outside_selected_scope"
            # Undo/redo keeps old revisions and history valid; new fields survive redo.
            current = _timeline(client, pid)
            undone = _command(client, pid, current, [{"type": "undo"}], key="undo-master-off")
            assert undone["timeline"]["audio_master"]["normalization"] == "normalize"
            assert "audio_master_policy" not in undone["timeline"].get("protected_properties", [])
            redone = _command(client, pid, undone, [{"type": "redo"}], key="redo-master-off")
            assert redone["timeline"]["audio_master"]["normalization"] == "off"
            assert "audio_master_policy" in redone["timeline"]["protected_properties"]


def test_r031_override_protected_audio_scope_ack_single_use_and_cache_token_not_consumed(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031Override", videos=1,
        )
        with client:
            current = _add(client, pid, current, assets[0], key="add-video")
            original = _clips(current["timeline"], "original")[0]
            # Manual volume is protected; global normalization changes its effective output.
            current = _command(client, pid, current, [
                {"type": "set_audio", "clip_id": original["id"], "volume": 0.6},
            ], key="protect-volume")
            current = _command(client, pid, current, [
                {"type": "set_audio_master", "normalization": "normalize"},
            ], key="normalize-on")
            scope_resp = client.post(
                f"/api/projects/{pid}/normalization-scope-previews",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "purpose": "export", "allow_dynamic": False},
                headers=_csrf(client),
            )
            assert scope_resp.status_code == 200, scope_resp.text
            scope = scope_resp.json()
            assert scope["overrides_protected_audio"] is True and scope["allow_dynamic"] is False
            assert any(c["clip_id"] == original["id"] and "volume" in c["protected_properties"]
                       for c in scope["affected_protected_clips"])
            # No implicit override: export/preview without the acknowledged grant are rejected.
            denied_export = client.post(
                f"/api/projects/{pid}/export-jobs",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "idempotency_key": "denied-override-export"},
                headers=_csrf(client),
            )
            assert denied_export.status_code == 409
            assert denied_export.json()["code"] == "normalization_override_authorization_required"
            denied_preview = client.post(
                f"/api/projects/{pid}/preview-jobs",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "idempotency_key": "denied-override-preview"},
                headers=_csrf(client),
            )
            assert denied_preview.status_code == 409
            assert denied_preview.json()["code"] == "normalization_override_authorization_required"
            wrong_ack = client.post(
                f"/api/projects/{pid}/normalization-authorizations",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "purpose": "export", "allow_dynamic": False,
                      "ack_scope_digest": "f" * 64, "idempotency_key": "wrong-ack"},
                headers=_csrf(client),
            )
            assert wrong_ack.status_code == 409 and wrong_ack.json()["code"] == "normalization_scope_mismatch"
            # Exact scope ack is required and yields one single-use grant.
            auth1 = client.post(
                f"/api/projects/{pid}/normalization-authorizations",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "purpose": "export", "allow_dynamic": False,
                      "ack_scope_digest": scope["scope_digest"], "idempotency_key": "override-auth-1"},
                headers=_csrf(client),
            )
            assert auth1.status_code == 201, auth1.text
            auth1 = auth1.json()
            assert auth1["overrides_protected_audio"] is True
            assert auth1["affected_protected_clips"] == scope["affected_protected_clips"]
            wrong_purpose = client.post(
                f"/api/projects/{pid}/preview-jobs",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "idempotency_key": "wrong-purpose",
                      "normalization_authorization_id": auth1["authorization_id"]},
                headers=_csrf(client),
            )
            assert wrong_purpose.status_code == 409
            assert wrong_purpose.json()["code"] == "normalization_authorization_scope_mismatch"
            exported = client.post(
                f"/api/projects/{pid}/export-jobs",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "idempotency_key": "override-export",
                      "normalization_authorization_id": auth1["authorization_id"]},
                headers=_csrf(client),
            )
            assert exported.status_code == 202, exported.text
            assert worker.run_once()
            job = _job_by_id(_workspace(client, pid), exported.json()["job"]["job_id"])
            assert job["status"] == "succeeded", job
            norm = job["result"]["normalization"]
            assert norm["target_met"] is True and norm["overrides_protected_audio"] is True
            assert norm["final_validation"]["decoded_samples"] == 96_000
            assert job["result"]["normalization_authorization_id"] == auth1["authorization_id"]
            receipt = _doc_payloads(app, pid, "normalization_render_receipt")[-1]
            assert receipt["overrides_protected_audio"] is True
            assert receipt["authorization_id"] == auth1["authorization_id"]
            assert receipt["artifact_id"] == job["result"]["artifact_id"]
            assert len(receipt["artifact_content_hash"]) == 64
            # A second grant for the same preview scope: cache hit must not consume it
            # or echo it as if this cached preview had adopted it.
            pscope = client.post(
                f"/api/projects/{pid}/normalization-scope-previews",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "purpose": "preview", "allow_dynamic": False},
                headers=_csrf(client),
            ).json()
            auth_preview_1 = client.post(
                f"/api/projects/{pid}/normalization-authorizations",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "purpose": "preview", "allow_dynamic": False,
                      "ack_scope_digest": pscope["scope_digest"], "idempotency_key": "preview-auth-1"},
                headers=_csrf(client),
            )
            assert auth_preview_1.status_code == 201
            preview1 = client.post(
                f"/api/projects/{pid}/preview-jobs",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "idempotency_key": "override-preview-1",
                      "normalization_authorization_id": auth_preview_1.json()["authorization_id"]},
                headers=_csrf(client),
            )
            assert preview1.status_code == 202, preview1.text
            assert worker.run_once()
            pjob1 = _job_by_id(_workspace(client, pid), preview1.json()["job"]["job_id"])
            assert pjob1["status"] == "succeeded"
            assert pjob1["result"]["normalization_authorization_id"] == auth_preview_1.json()["authorization_id"]
            auth_preview_2 = client.post(
                f"/api/projects/{pid}/normalization-authorizations",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "purpose": "preview", "allow_dynamic": False,
                      "ack_scope_digest": pscope["scope_digest"], "idempotency_key": "preview-auth-2"},
                headers=_csrf(client),
            )
            assert auth_preview_2.status_code == 201
            cached = client.post(
                f"/api/projects/{pid}/preview-jobs",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "idempotency_key": "override-preview-2",
                      "normalization_authorization_id": auth_preview_2.json()["authorization_id"]},
                headers=_csrf(client),
            )
            assert cached.status_code == 200, cached.text
            assert cached.json()["created"] is False
            assert cached.json()["job"]["job_id"] == pjob1["job_id"]
            result_json = json.dumps(cached.json())
            assert auth_preview_2.json()["authorization_id"] not in result_json
            consumed = _doc_payloads(app, pid, "normalization_authorization_consumption")
            assert [c["authorization_id"] for c in consumed] == [
                auth1["authorization_id"], auth_preview_1.json()["authorization_id"],
            ]
            # Editing after scope preview invalidates old digest/revision.
            current = _timeline(client, pid)
            current = _command(client, pid, current, [
                {"type": "set_audio", "clip_id": original["id"], "volume": 0.5},
            ], key="change-protected-scope")
            stale_ack = client.post(
                f"/api/projects/{pid}/normalization-authorizations",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "purpose": "export", "allow_dynamic": False,
                      "ack_scope_digest": scope["scope_digest"], "idempotency_key": "stale-scope"},
                headers=_csrf(client),
            )
            assert stale_ack.status_code == 409
            assert stale_ack.json()["code"] == "normalization_scope_mismatch"


def _advance_timeline_direct(app, pid):
    with app.state.database.read() as connection:
        owner = connection.execute(
            "SELECT owner_id FROM projects WHERE project_id = ?", (pid,)
        ).fetchone()["owner_id"]
    timeline, _ref, _rev = app.state.timeline_service.current(owner, pid)
    request = TimelineCommandRequest.model_validate({
        "timeline_id": timeline.id, "expected_revision": timeline.revision,
        "idempotency_key": f"stale-edit-{timeline.revision}",
        "commands": [{"type": "subtitle", "text": f"编辑推进 {timeline.revision}",
                      "timeline_start": 0, "timeline_end": 100_000}],
    })
    app.state.timeline_service.execute(owner, pid, request)


def test_r031_publish_fence_advances_during_mix_dsp_and_before_publish(tmp_path, monkeypatch):
    import server.timeline_render as timeline_render
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031Fence", videos=0,
        )
        with client:
            video = _upload(
                client, pid, _video_only(tmp_path / "video2.mp4", seconds=2.0),
                _project_get(client, pid)["project_revision"], key="upload-video",
            )
            audio = _upload(
                client, pid, _linear_mix_wav(tmp_path / "linear2.wav", seconds=2.0),
                _project_get(client, pid)["project_revision"], media_type="audio", key="upload-audio",
            )
            current = _add(client, pid, current, video, key="add-video")
            current = _add(client, pid, current, audio, track="audio-music", key="add-audio")
            current = _command(client, pid, current, [
                {"type": "set_audio_master", "normalization": "normalize"},
            ], key="normalize-on")
            # Initial old successful normalized artifact.
            first = _export(client, pid, current, key="first-ok")
            assert worker.run_once()
            ws = _workspace(client, pid)
            old_job = _job_by_id(ws, first["job"]["job_id"])
            assert old_job["status"] == "succeeded", old_job
            old_artifact = next(a for a in ws["artifacts"] if a["job_id"] == old_job["job_id"])
            old_bytes = client.get(old_artifact["download_url"]).content
            old_success_id = ws["last_success_artifact_id"]
            old_ready_count = len(ws["artifacts"])

            phases = ["mix", "dsp", "before_publish"]
            for phase in phases:
                patched = None
                if phase == "mix":
                    orig = timeline_render.TimelineRenderer._build_mix
                    def mix_wrap(self, timeline, audio, mix_path, cwd, context):
                        out = orig(self, timeline, audio, mix_path, cwd, context)
                        _advance_timeline_direct(app, pid)
                        return out
                    monkeypatch.setattr(timeline_render.TimelineRenderer, "_build_mix", mix_wrap)
                    patched = (timeline_render.TimelineRenderer, "_build_mix", orig)
                elif phase == "dsp":
                    orig_norm = timeline_render.normalize_audio
                    def norm_wrap(*args, **kwargs):
                        out = orig_norm(*args, **kwargs)
                        _advance_timeline_direct(app, pid)
                        return out
                    monkeypatch.setattr(timeline_render, "normalize_audio", norm_wrap)
                    patched = (timeline_render, "normalize_audio", orig_norm)
                else:
                    orig_audit = timeline_render.TimelineRenderer._audit_normalized_output
                    def audit_wrap(self, *args, **kwargs):
                        out = orig_audit(self, *args, **kwargs)
                        _advance_timeline_direct(app, pid)
                        return out
                    monkeypatch.setattr(timeline_render.TimelineRenderer, "_audit_normalized_output", audit_wrap)
                    patched = (timeline_render.TimelineRenderer, "_audit_normalized_output", orig_audit)
                try:
                    current = _timeline(client, pid)
                    stale_export = _export(client, pid, current, key=f"stale-{phase}")
                    assert worker.run_once()
                finally:
                    if patched is not None:
                        target, name, original = patched
                        monkeypatch.setattr(target, name, original)
                state = _workspace(client, pid)
                failed = _job_by_id(state, stale_export["job"]["job_id"])
                assert failed["status"] == "failed", (phase, failed)
                assert failed["error_code"] in {"stale_job", "revision_conflict"}, (phase, failed)
                assert len(state["artifacts"]) == old_ready_count, phase
                assert state["last_success_artifact_id"] == old_success_id, phase
                assert client.get(old_artifact["download_url"]).content == old_bytes, phase
                with app.state.database.read() as connection:
                    ready_for_failed = connection.execute(
                        "SELECT COUNT(*) FROM artifacts WHERE job_id = ? AND status = 'ready'",
                        (failed["job_id"],),
                    ).fetchone()[0]
                    assert ready_for_failed == 0, phase


def test_r031_silence_bypass_is_explicit_not_target_and_no_audio_exact(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031Silence", videos=0,
        )
        with client:
            video = _upload(
                client, pid, _video_only(tmp_path / "silent-video.mp4", seconds=2.0),
                _project_get(client, pid)["project_revision"], key="upload-video",
            )
            current = _add(client, pid, current, video, key="add-video")
            current = _command(client, pid, current, [
                {"type": "set_audio_master", "normalization": "normalize"},
            ], key="normalize-on")
            export = _export(client, pid, current, key="silent-export")
            assert worker.run_once()
            job = _job_by_id(_workspace(client, pid), export["job"]["job_id"])
            assert job["status"] == "succeeded", job
            norm = job["result"]["normalization"]
            assert norm["status"] == "silence_or_below_gate"
            assert norm["mode"] == "bypass_silence_or_below_gate"
            assert norm["target_met"] is False
            assert norm["output_aac_decoded_samples"] == 96_000
            assert any("旁路" in warning for warning in job["result"]["warnings"])
            artifact = _workspace(client, pid)["artifacts"][0]
            path = tmp_path / "silent-out.mp4"
            path.write_bytes(client.get(artifact["download_url"]).content)
            pcm, facts = audit_aac_output(path, 96_000)
            assert facts["last_discard_padding"] == 256
            assert float(np.max(np.abs(pcm))) == 0.0


def test_r031_old_raw_document_load_ref_frozen_jobs_and_tamper_reject(tmp_path, monkeypatch):
    fixture = _fixture()
    raw = fixture["timeline_raw"]
    ref = fixture["timeline_ref"]
    with AgentProvider() as provider:
        app, client, _worker, pid, _assets, _current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031Compat", videos=0,
        )
        with client:
            with app.state.database.write(immediate=True) as connection:
                owner = connection.execute(
                    "SELECT owner_id FROM projects WHERE project_id = ?", (pid,)
                ).fetchone()["owner_id"]
                payload_text = json.dumps(raw, ensure_ascii=False, separators=(",", ":"))
                # Insert actual pre-R031 raw shape as a historical snapshot and load it.
                history_ref = {
                    "kind": "timeline_history", "revision": 1,
                    "hash": hashlib.sha256(payload_text.encode("utf-8")).hexdigest(),
                }
                assert history_ref["hash"] == ref["hash"]
                connection.execute(
                    "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, "
                    "payload_json, payload_hash, created_at, updated_at) "
                    "VALUES (?, ?, 'timeline_history', 1, 1, ?, ?, '2026-12-16T00:00:00Z', '2026-12-16T00:00:00Z')",
                    (pid, owner, payload_text, history_ref["hash"]),
                )
                loaded = app.state.timeline_service._load_ref(connection, pid, history_ref)
                assert loaded.audio_master.normalization == "off"
                assert loaded.protected_properties == []
                assert TimelineService._ref(loaded.revision, loaded) == fixture["timeline_ref"]
                # Tampered stored bytes / hash mismatch / unknown field / bad ObjectId reject.
                tampered_payload = raw.copy()
                tampered_payload["audio_master"] = {"normalization": "off"}
                tampered_text = json.dumps(tampered_payload, ensure_ascii=False, separators=(",", ":"))
                bad_ref = {"kind": "timeline_history", "revision": 2, "hash": ref["hash"]}
                connection.execute(
                    "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, "
                    "payload_json, payload_hash, created_at, updated_at) "
                    "VALUES (?, ?, 'timeline_history', 2, 1, ?, ?, '2026-12-16T00:00:00Z', '2026-12-16T00:00:00Z')",
                    (pid, owner, tampered_text, ref["hash"]),
                )
                from server.services import ServiceError
                with pytest.raises(ServiceError) as bad_hash:
                    app.state.timeline_service._load_ref(connection, pid, bad_ref)
                assert bad_hash.value.code == "timeline_invalid"
            # Old export job raw payload frozen hash still validates and opens.
            class Claimed:
                input = fixture["export_input"]
            frozen = app.state.timeline_service.renderer()._frozen_timeline(Claimed())
            assert frozen.id == raw["id"] and frozen.revision == raw["revision"]
            assert TimelineService._ref(frozen.revision, frozen) == fixture["timeline_ref"]
            # Old subtitle recovery frozen input uses the same canonical boundary.
            sub = Timeline.model_validate(fixture["subtitle_input"]["timeline"])
            assert TimelineService._ref(sub.revision, sub) == fixture["subtitle_input"]["timeline_ref"]
            # Unknown fields on a raw frozen job are rejected, not silently ignored.
            bad_raw = dict(raw)
            bad_raw["unknown_future_field"] = True
            class BadClaimed:
                input = {"timeline_ref": ref, "timeline": bad_raw}
            with pytest.raises(Exception):
                app.state.timeline_service.renderer()._frozen_timeline(BadClaimed())


def test_r031_deep_data_root_quote_bracket_semicolon_preview_export(tmp_path, monkeypatch):
    deep = tmp_path
    for index in range(3):
        deep = deep / (f"deep-[r031]'quote';semi-{index}-" + ("x" * 32))
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            deep, monkeypatch, provider, name="R031Deep", videos=0,
        )
        with client:
            video = _upload(
                client, pid, _video_only(tmp_path / "short-video.mp4", seconds=2.0),
                _project_get(client, pid)["project_revision"], key="upload-video",
            )
            audio = _upload(
                client, pid, _linear_mix_wav(tmp_path / "short-linear.wav", seconds=2.0),
                _project_get(client, pid)["project_revision"], media_type="audio", key="upload-audio",
            )
            current = _add(client, pid, current, video, key="add-video")
            current = _add(client, pid, current, audio, track="audio-music", key="add-audio")
            current = _command(client, pid, current, [
                {"type": "set_audio_master", "normalization": "normalize"},
            ], key="normalize-on")
            preview = client.post(
                f"/api/projects/{pid}/preview-jobs",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "idempotency_key": "deep-preview"},
                headers=_csrf(client),
            )
            assert preview.status_code == 202, preview.text
            export = _export(client, pid, current, key="deep-export")
            assert worker.run_once() and worker.run_once()
            state = _workspace(client, pid)
            pjob = _job_by_id(state, preview.json()["job"]["job_id"])
            ejob = _job_by_id(state, export["job"]["job_id"])
            assert pjob["status"] == "succeeded", pjob
            assert ejob["status"] == "succeeded", ejob
            assert pjob["result"]["normalization"]["final_validation"]["decoded_samples"] == 96_000
            assert ejob["result"]["normalization"]["final_validation"]["decoded_samples"] == 96_000


def test_r031_ducking_multiple_music_extreme_release_and_44k1_source_exact(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, _worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031DuckExtreme", videos=0,
        )
        with client:
            # 4s dialogue with a single short burst at 0.5-1.0s; long 3s tail tests release=2000ms.
            n = round(4.0 * SR)
            t = np.arange(n, dtype=np.float64) / SR
            gate = (t >= 0.5) & (t < 1.0)
            d_tone = 0.8 * np.sin(2 * np.pi * 1000 * t) * gate
            d_wav = _write_wav_from_arrays(tmp_path / "d4.wav", d_tone, d_tone)
            video = _upload(
                client, pid, _video_with_wav(tmp_path / "d4.mp4", d_wav, seconds=4.0),
                _project_get(client, pid)["project_revision"], key="upload-dialogue",
            )
            music1 = _upload(
                client, pid, _music_wav(tmp_path / "m1.wav", seconds=4.0, freq=440.0, amplitude=0.2),
                _project_get(client, pid)["project_revision"], media_type="audio", key="upload-m1",
            )
            music2 = _upload(
                client, pid, _music_wav(tmp_path / "m2.wav", seconds=4.0, freq=660.0, amplitude=0.2,
                                        rate=44_100),
                _project_get(client, pid)["project_revision"], media_type="audio", key="upload-m2",
            )
            current = _add(client, pid, current, video, key="add-video")
            current = _add(client, pid, current, music1, track="audio-music", key="add-m1", start=0)
            current = _add(client, pid, current, music2, track="audio-music", key="add-m2", start=0)
            m1, m2 = _clips(current["timeline"], "music")
            current = _command(client, pid, current, [
                {"type": "set_effect", "clip_id": m1["id"], "effect": _duck_effect()},
                {"type": "set_effect", "clip_id": m2["id"], "effect": _duck_effect(
                    threshold_db=-45.0, ratio=20.0, attack_ms=500.0, release_ms=2000.0, amount_db=24.0,
                )},
            ], key="duck-extreme")
            ir = Timeline.model_validate(current["timeline"])
            renderer = app.state.timeline_service.renderer()
            pdir = tmp_path / "ext-preview"; pdir.mkdir()
            preview = renderer._render(ir, pdir, RenderContext())
            fdir = tmp_path / "ext-final"; fdir.mkdir()
            final_ir = ir.model_copy(deep=True)
            final_ir.canvas.width, final_ir.canvas.height = 1280, 720
            final = renderer._render(final_ir, fdir, RenderContext())
            p_pcm, p_facts = audit_aac_output(Path(preview["output"]), 192_000)
            f_pcm, f_facts = audit_aac_output(Path(final["output"]), 192_000)
            assert p_facts["packet_count"] == 189 and p_facts["last_discard_padding"] == 512
            assert f_facts["packet_count"] == 189 and f_facts["last_discard_padding"] == 512
            assert float(np.max(np.abs(p_pcm - f_pcm))) <= 1e-5
            # Both music stems (one 44.1k source) are attenuated during dialogue; tail is not zero-padded.
            a1 = _tone_amp(p_pcm, 0.65, 0.3, 440.0)
            a2 = _tone_amp(p_pcm, 0.65, 0.3, 660.0)
            assert a1 < 0.10 and a2 < 0.10
            tail_rms = float(np.sqrt(np.mean(p_pcm[round(3.5 * SR):round(3.95 * SR)] ** 2)))
            assert tail_rms > 0.001, tail_rms


def test_r031_ducking_muted_original_does_not_duck(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, _worker, pid, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031DuckMuted", videos=1,
        )
        with client:
            current = _add(client, pid, current, assets[0], key="add-video")
            music = _upload(
                client, pid, _music_wav(tmp_path / "muted-music.wav", seconds=2.0, freq=440.0),
                _project_get(client, pid)["project_revision"], media_type="audio", key="upload-music",
            )
            current = _add(client, pid, current, music, track="audio-music", key="add-music")
            original = _clips(current["timeline"], "original")[0]
            music_clip = _clips(current["timeline"], "music")[0]
            current = _command(client, pid, current, [
                {"type": "set_audio", "clip_id": original["id"], "muted": True},
                {"type": "set_effect", "clip_id": music_clip["id"], "effect": _duck_effect()},
            ], key="mute-and-duck")
            ir = Timeline.model_validate(current["timeline"])
            outdir = tmp_path / "muted-render"; outdir.mkdir()
            out = app.state.timeline_service.renderer()._render(ir, outdir, RenderContext())
            pcm, facts = audit_aac_output(Path(out["output"]), 96_000)
            assert facts["packet_count"] == 95 and facts["last_discard_padding"] == 256
            amp = _tone_amp(pcm, 0.5, 1.0, 440.0)
            assert abs(20.0 * math.log10(amp / 0.20)) <= 0.3, amp


def test_r031_normalized_cancel_resource_failure_keep_old_and_retry_guard(tmp_path, monkeypatch):
    import server.timeline_render as timeline_render
    from server.audio_dsp import MAX_QUOTA_BYTES
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031Cancel", videos=0,
        )
        with client:
            video = _upload(
                client, pid, _video_only(tmp_path / "video2.mp4", seconds=2.0),
                _project_get(client, pid)["project_revision"], key="upload-video",
            )
            audio = _upload(
                client, pid, _linear_mix_wav(tmp_path / "linear2.wav", seconds=2.0),
                _project_get(client, pid)["project_revision"], media_type="audio", key="upload-audio",
            )
            current = _add(client, pid, current, video, key="add-video")
            current = _add(client, pid, current, audio, track="audio-music", key="add-audio")
            current = _command(client, pid, current, [
                {"type": "set_audio_master", "normalization": "normalize"},
            ], key="normalize-on")
            old = _export(client, pid, current, key="norm-old")
            assert worker.run_once()
            state = _workspace(client, pid)
            old_job = _job_by_id(state, old["job"]["job_id"])
            assert old_job["status"] == "succeeded"
            old_art = next(a for a in state["artifacts"] if a["job_id"] == old_job["job_id"])
            old_bytes = client.get(old_art["download_url"]).content
            # Cancel after exact mix before DSP/package.
            orig_run = timeline_render._run

            def cancel_after_mix(program, stage, args, *, cwd=None, cancel_event=None):
                out = orig_run(program, stage, args, cwd=cwd, cancel_event=cancel_event)
                if stage == "混合Timeline音频" and cancel_event is not None:
                    cancel_event.set()
                return out

            monkeypatch.setattr(timeline_render, "_run", cancel_after_mix)
            try:
                cancelled = _export(client, pid, current, key="norm-cancel")
                assert worker.run_once()
            finally:
                monkeypatch.setattr(timeline_render, "_run", orig_run)
            cjob = _job_by_id(_workspace(client, pid), cancelled["job"]["job_id"])
            assert cjob["status"] in {"failed", "cancelled"}, cjob
            assert cjob.get("error_code") in {"cancelled", None}
            state = _workspace(client, pid)
            assert len(state["artifacts"]) == 1
            assert client.get(old_art["download_url"]).content == old_bytes
            # Resource precheck failure must not invoke DSP or replace old artifact.
            monkeypatch.setattr(timeline_render, "estimate_work_bytes", lambda *a, **k: MAX_QUOTA_BYTES + 1)
            try:
                oversized = _export(client, pid, current, key="norm-resource")
                assert worker.run_once()
            finally:
                monkeypatch.setattr(timeline_render, "estimate_work_bytes", __import__("server.audio_dsp", fromlist=["estimate_work_bytes"]).estimate_work_bytes)
            rjob = _job_by_id(_workspace(client, pid), oversized["job"]["job_id"])
            assert rjob["status"] == "failed" and rjob["error_code"] == "normalization_resource_limit"
            state = _workspace(client, pid)
            assert len(state["artifacts"]) == 1 and state["last_success_artifact_id"] == old_art["artifact_id"]
            assert client.get(old_art["download_url"]).content == old_bytes
            # Permission-required denials can't be retried; normal failed normalized jobs
            # also cannot be retried copying stale permission flags.
            retry = client.post(
                f"/api/projects/{pid}/jobs/{cancelled['job']['job_id']}/retry",
                json={"expected_revision": _project_get(client, pid)["project_revision"],
                      "idempotency_key": "retry-cancelled"},
                headers=_csrf(client),
            )
            assert retry.status_code == 409
            assert retry.json()["code"] == "normalization_authorization_required"


def test_r031_dynamic_12s_preview_and_export_exact_aac_tail(tmp_path, monkeypatch):
    """HC07 regression: Windows 9.0.2 exposes the 12s AAC tail as 512+discard512."""
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031HC07Dynamic12", videos=0,
        )
        with client:
            video = _upload(
                client, pid, _video_only(tmp_path / "video12.mp4", seconds=12.0),
                _project_get(client, pid)["project_revision"], key="upload-video12",
            )
            audio = _upload(
                client, pid, _high_crest_wav(tmp_path / "crest12.wav", seconds=12.0),
                _project_get(client, pid)["project_revision"], media_type="audio", key="upload-crest12",
            )
            current = _add(client, pid, current, video, key="add-video12")
            current = _add(client, pid, current, audio, track="audio-music", key="add-crest12")
            current = _command(client, pid, current, [
                {"type": "set_audio_master", "normalization": "normalize"},
            ], key="normalize12-on")
            outputs = {}
            authorizations = []
            for purpose in ("preview", "export"):
                scope_resp = client.post(
                    f"/api/projects/{pid}/normalization-scope-previews",
                    json={"timeline_id": current["timeline"]["id"],
                          "expected_revision": current["timeline"]["revision"],
                          "purpose": purpose, "allow_dynamic": True},
                    headers=_csrf(client),
                )
                assert scope_resp.status_code == 200, scope_resp.text
                scope = scope_resp.json()
                auth_resp = client.post(
                    f"/api/projects/{pid}/normalization-authorizations",
                    json={"timeline_id": current["timeline"]["id"],
                          "expected_revision": current["timeline"]["revision"],
                          "purpose": purpose, "allow_dynamic": True,
                          "ack_scope_digest": scope["scope_digest"],
                          "idempotency_key": f"dynamic12-{purpose}-auth"},
                    headers=_csrf(client),
                )
                assert auth_resp.status_code == 201, auth_resp.text
                authorization_id = auth_resp.json()["authorization_id"]
                authorizations.append(authorization_id)
                endpoint = "preview-jobs" if purpose == "preview" else "export-jobs"
                job_resp = client.post(
                    f"/api/projects/{pid}/{endpoint}",
                    json={"timeline_id": current["timeline"]["id"],
                          "expected_revision": current["timeline"]["revision"],
                          "idempotency_key": f"dynamic12-{purpose}",
                          "normalization_authorization_id": authorization_id},
                    headers=_csrf(client),
                )
                assert job_resp.status_code == 202, job_resp.text
                assert worker.run_once()
                state = _workspace(client, pid)
                job = _job_by_id(state, job_resp.json()["job"]["job_id"])
                assert job["status"] == "succeeded", job
                norm = job["result"]["normalization"]
                assert norm["status"] == "target_met" and norm["mode"] == "bounded_dynamic_crest"
                assert norm["allow_dynamic"] is True and norm["target_met"] is True
                assert norm["output_aac_decoded_samples"] == 576_000
                final = norm["final_validation"]
                assert final["decoded_samples"] == final["presented_end_samples"] == 576_000
                assert final["packet_count"] == 564 and final["last_discard_padding"] == 512
                assert final["last_packet_duration"] in {512, 1024}
                assert final["last_pts"] == 575_488
                artifact = next(a for a in state["preview_artifacts" if purpose == "preview" else "artifacts"]
                                if a["job_id"] == job["job_id"])
                path = tmp_path / f"dynamic12-{purpose}.mp4"
                path.write_bytes(client.get(artifact["download_url"]).content)
                pcm, facts = audit_aac_output(path, 576_000)
                assert facts["last_packet_duration"] in {512, 1024}
                assert facts["presented_end_samples"] == 576_000
                assert facts["last_discard_padding"] == 512
                probe = json.loads(subprocess.run([
                    "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path),
                ], check=True, capture_output=True, timeout=60).stdout)
                video_stream = next(s for s in probe["streams"] if s["codec_type"] == "video")
                assert (video_stream["width"], video_stream["height"]) == (
                    (640, 360) if purpose == "preview" else (1280, 720)
                )
                outputs[purpose] = pcm
            assert len(set(authorizations)) == 2
            assert float(np.max(np.abs(outputs["preview"] - outputs["export"]))) <= 1e-5


def _measure_loudnorm(path: Path) -> dict:
    import re
    proc = subprocess.run([
        "ffmpeg", "-hide_banner", "-nostdin", "-v", "info", "-i", str(path), "-vn",
        "-sn", "-dn", "-af", "loudnorm=I=-16.0:TP=-1.5:LRA=11.0:print_format=json",
        "-f", "null", "-",
    ], capture_output=True, timeout=180)
    assert proc.returncode == 0
    matches = re.findall(r"\{\s*\"input_i\".*?\}", proc.stderr.decode("utf-8", "replace"), flags=re.S)
    assert matches
    return json.loads(matches[-1])


def test_r031_dynamic_20s_real_final_mp4_lufs_tp_packets_and_dsp_aac_hash(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031Dyn20", videos=0,
        )
        with client:
            video = _upload(
                client, pid, _video_only(tmp_path / "video20.mp4", seconds=20.0),
                _project_get(client, pid)["project_revision"], key="upload-video",
            )
            audio = _upload(
                client, pid, _high_crest_wav(tmp_path / "crest20.wav", seconds=20.0),
                _project_get(client, pid)["project_revision"], media_type="audio", key="upload-crest20",
            )
            current = _add(client, pid, current, video, key="add-video")
            current = _add(client, pid, current, audio, track="audio-music", key="add-audio")
            current = _command(client, pid, current, [
                {"type": "set_audio_master", "normalization": "normalize"},
            ], key="normalize-on")
            scope = client.post(
                f"/api/projects/{pid}/normalization-scope-previews",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "purpose": "export", "allow_dynamic": True},
                headers=_csrf(client),
            ).json()
            auth = client.post(
                f"/api/projects/{pid}/normalization-authorizations",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "purpose": "export", "allow_dynamic": True,
                      "ack_scope_digest": scope["scope_digest"], "idempotency_key": "dyn20-auth"},
                headers=_csrf(client),
            )
            assert auth.status_code == 201, auth.text
            export = client.post(
                f"/api/projects/{pid}/export-jobs",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "idempotency_key": "dyn20-export",
                      "normalization_authorization_id": auth.json()["authorization_id"]},
                headers=_csrf(client),
            )
            assert export.status_code == 202, export.text
            assert worker.run_once()
            state = _workspace(client, pid)
            job = _job_by_id(state, export.json()["job"]["job_id"])
            assert job["status"] == "succeeded", job
            norm = job["result"]["normalization"]
            assert norm["status"] == "target_met"
            assert norm["mode"] == "bounded_dynamic_crest"
            assert norm["target_met"] is True
            assert 1 <= norm["attempts_used"] <= 6
            assert norm["dynamic_processing"]["max_sample_reduction_db"] > 25.0
            assert norm["output_pcm_samples"] == 960_000
            assert norm["output_aac_decoded_samples"] == 960_000
            assert norm["aac_measurement"]["input_tp"] <= -1.0
            assert -16.5 <= norm["aac_measurement"]["input_i"] <= -15.5
            assert norm["pcm_measurement"]["input_tp"] <= -1.4
            final = norm["final_validation"]
            assert final["decoded_samples"] == 960_000
            assert final["decoded_pcm_sha256"] == final["matches_dsp_aac_decoded_sha256"]
            assert final["packet_count"] == 939
            assert final["first_pts"] == -1024 and final["last_pts"] == 959_488
            assert final["last_discard_padding"] == 512
            artifact = next(a for a in state["artifacts"] if a["job_id"] == job["job_id"])
            path = tmp_path / "dynamic20-final.mp4"
            path.write_bytes(client.get(artifact["download_url"]).content)
            assert hashlib.sha256(path.read_bytes()).hexdigest() == artifact["content_hash"]
            pcm, facts = audit_aac_output(path, 960_000)
            assert facts["packet_count"] == 939 and facts["last_discard_padding"] == 512
            measured = _measure_loudnorm(path)
            assert -16.5 <= float(measured["input_i"]) <= -15.5
            assert float(measured["input_tp"]) <= -1.0
            assert abs(float(measured["input_i"]) - norm["aac_measurement"]["input_i"]) <= 0.1
            assert abs(float(measured["input_tp"]) - norm["aac_measurement"]["input_tp"]) <= 0.2
            receipt = _doc_payloads(app, pid, "normalization_render_receipt")[-1]
            assert receipt["algorithm_version"] == "bounded_crest_normalizer_v2"
            assert receipt["preset_id"] == "du07_frozen_v1"
            assert receipt["artifact_content_hash"] == artifact["content_hash"]
            assert receipt["audio_mix_sha256"] == job["result"]["audio"]["audio_mix_sha256"]
            assert receipt["normalization"]["mode"] == "bounded_dynamic_crest"


def test_r031_normalization_target_unmet_keeps_old_no_diagnostic_paths_and_retry_guard(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031Unmet", videos=0,
        )
        with client:
            video = _upload(
                client, pid, _video_only(tmp_path / "video4.mp4", seconds=4.0),
                _project_get(client, pid)["project_revision"], key="upload-video",
            )
            # -60 dBFS tone: required gain exceeds the frozen +36 dB bound; dynamic also fails safely.
            tone = 0.001 * np.sin(2 * np.pi * 997 * np.arange(4 * SR) / SR)
            quiet_wav = _write_wav_from_arrays(tmp_path / "quiet.wav", tone, tone)
            audio = _upload(
                client, pid, quiet_wav,
                _project_get(client, pid)["project_revision"], media_type="audio", key="upload-quiet",
            )
            current = _add(client, pid, current, video, key="add-video")
            current = _add(client, pid, current, audio, track="audio-music", key="add-audio")
            old = _export(client, pid, current, key="old-off")
            assert worker.run_once()
            old_ws = _workspace(client, pid)
            old_art = old_ws["artifacts"][0]
            old_bytes = client.get(old_art["download_url"]).content
            current = _command(client, pid, current, [
                {"type": "set_audio_master", "normalization": "normalize"},
            ], key="normalize-on")
            scope = client.post(
                f"/api/projects/{pid}/normalization-scope-previews",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "purpose": "export", "allow_dynamic": True},
                headers=_csrf(client),
            ).json()
            auth = client.post(
                f"/api/projects/{pid}/normalization-authorizations",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "purpose": "export", "allow_dynamic": True,
                      "ack_scope_digest": scope["scope_digest"], "idempotency_key": "unmet-auth"},
                headers=_csrf(client),
            )
            assert auth.status_code == 201
            export = client.post(
                f"/api/projects/{pid}/export-jobs",
                json={"timeline_id": current["timeline"]["id"],
                      "expected_revision": current["timeline"]["revision"],
                      "idempotency_key": "unmet-export",
                      "normalization_authorization_id": auth.json()["authorization_id"]},
                headers=_csrf(client),
            )
            assert export.status_code == 202
            assert worker.run_once()
            state = _workspace(client, pid)
            job = _job_by_id(state, export.json()["job"]["job_id"])
            assert job["status"] == "failed"
            assert job["error_code"] == "normalization_target_unmet"
            message = job["error_message"] or ""
            assert "gain_bound_reached_or_no_change" in message or "max_attempts_exhausted" in message
            assert "C:\\" not in message and "\\" not in message and "/" not in message
            assert len(state["artifacts"]) == 1
            assert state["last_success_artifact_id"] == old_art["artifact_id"]
            assert client.get(old_art["download_url"]).content == old_bytes
            assert _doc_payloads(app, pid, "normalization_render_receipt") == []
            retry = client.post(
                f"/api/projects/{pid}/jobs/{job['job_id']}/retry",
                json={"expected_revision": _project_get(client, pid)["project_revision"],
                      "idempotency_key": "retry-unmet"},
                headers=_csrf(client),
            )
            assert retry.status_code == 409
            assert retry.json()["code"] == "normalization_authorization_required"


def test_r031_normalized_preview_publish_fence_stale_not_ready(tmp_path, monkeypatch):
    import server.timeline_render as timeline_render
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031PreviewFence", videos=0,
        )
        with client:
            video = _upload(
                client, pid, _video_only(tmp_path / "video2.mp4", seconds=2.0),
                _project_get(client, pid)["project_revision"], key="upload-video",
            )
            audio = _upload(
                client, pid, _linear_mix_wav(tmp_path / "linear2.wav", seconds=2.0),
                _project_get(client, pid)["project_revision"], media_type="audio", key="upload-audio",
            )
            current = _add(client, pid, current, video, key="add-video")
            current = _add(client, pid, current, audio, track="audio-music", key="add-audio")
            current = _command(client, pid, current, [
                {"type": "set_audio_master", "normalization": "normalize"},
            ], key="normalize-on")
            orig_audit = timeline_render.TimelineRenderer._audit_normalized_output
            def audit_wrap(self, *args, **kwargs):
                out = orig_audit(self, *args, **kwargs)
                _advance_timeline_direct(app, pid)
                return out
            monkeypatch.setattr(timeline_render.TimelineRenderer, "_audit_normalized_output", audit_wrap)
            try:
                preview = client.post(
                    f"/api/projects/{pid}/preview-jobs",
                    json={"timeline_id": current["timeline"]["id"],
                          "expected_revision": current["timeline"]["revision"],
                          "idempotency_key": "preview-stale"},
                    headers=_csrf(client),
                )
                assert preview.status_code == 202
                assert worker.run_once()
            finally:
                monkeypatch.setattr(timeline_render.TimelineRenderer, "_audit_normalized_output", orig_audit)
            state = _workspace(client, pid)
            job = _job_by_id(state, preview.json()["job"]["job_id"])
            assert job["status"] == "failed" and job["error_code"] == "stale_job"
            assert state["preview_artifacts"] == []
            assert _doc_payloads(app, pid, "normalization_render_receipt") == []
            with app.state.database.read() as connection:
                ready = connection.execute(
                    "SELECT COUNT(*) FROM artifacts WHERE job_id = ? AND status = 'ready'",
                    (job["job_id"],),
                ).fetchone()[0]
                assert ready == 0


def _r031_work_files(app, job_id: str) -> list[str]:
    root = app.state.database.settings.work_root
    if not root.exists():
        return []
    files: list[str] = []
    for job_dir in root.glob(f"{job_id}-*"):
        if job_dir.is_dir():
            files.extend(
                str(path.relative_to(job_dir)) for path in job_dir.rglob("*") if path.is_file()
            )
    return sorted(files)


def _r031_upload_normalized_2s(client, pid: str, tmp_path: Path, name: str):
    current = _timeline(client, pid)
    video = _upload(
        client, pid, _video_only(tmp_path / f"{name}-video.mp4", seconds=2.0),
        _project_get(client, pid)["project_revision"], key=f"{name}-upload-video",
    )
    audio = _upload(
        client, pid, _linear_mix_wav(tmp_path / f"{name}-linear.wav", seconds=2.0),
        _project_get(client, pid)["project_revision"], media_type="audio",
        key=f"{name}-upload-audio",
    )
    current = _add(client, pid, current, video, key=f"{name}-add-video")
    current = _add(client, pid, current, audio, track="audio-music", key=f"{name}-add-audio")
    return _command(client, pid, current, [
        {"type": "set_audio_master", "normalization": "normalize"},
    ], key=f"{name}-normalize-on")


def test_r031_r2_precheck_rejects_before_media_writes_and_preserves_old(tmp_path, monkeypatch):
    import server.timeline_render as timeline_render
    from server.audio_dsp import MAX_QUOTA_BYTES
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, _current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031R2Precheck", videos=0,
        )
        with client:
            current = _r031_upload_normalized_2s(client, pid, tmp_path, "pre")
            old = _export(client, pid, current, key="pre-old")
            assert worker.run_once()
            old_ws = _workspace(client, pid)
            old_job = _job_by_id(old_ws, old["job"]["job_id"])
            assert old_job["status"] == "succeeded", old_job
            old_art = next(a for a in old_ws["artifacts"] if a["job_id"] == old_job["job_id"])
            old_bytes = client.get(old_art["download_url"]).content
            old_sha = hashlib.sha256(old_bytes).hexdigest()

            stages: list[str] = []
            original_run = timeline_render._run

            def record_run(program, stage, args, *, cwd=None, cancel_event=None):
                stages.append(stage)
                return original_run(program, stage, args, cwd=cwd, cancel_event=cancel_event)

            monkeypatch.setattr(timeline_render, "_run", record_run)
            original_estimate = timeline_render.estimate_work_bytes
            monkeypatch.setattr(
                timeline_render, "estimate_work_bytes",
                lambda *a, **k: MAX_QUOTA_BYTES + 1,
            )
            try:
                oversized = _export(client, pid, current, key="pre-oversized")
                assert worker.run_once()
            finally:
                monkeypatch.setattr(timeline_render, "estimate_work_bytes", original_estimate)
            state = _workspace(client, pid)
            job = _job_by_id(state, oversized["job"]["job_id"])
            assert job["status"] == "failed" and job["error_code"] == "normalization_resource_limit", job
            assert stages == [], stages
            assert _r031_work_files(app, job["job_id"]) == []
            assert len(state["artifacts"]) == 1
            assert state["last_success_artifact_id"] == old_art["artifact_id"]
            assert client.get(old_art["download_url"]).content == old_bytes
            assert hashlib.sha256(old_bytes).hexdigest() == old_sha


def test_r031_r2_frozen_quota_and_low_disk_reject_before_writes_and_preserve_old(tmp_path, monkeypatch):
    import server.timeline_render as timeline_render
    from server.audio_dsp import DISK_RESERVE_BYTES
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, _current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031R2QuotaDisk", videos=0,
        )
        with client:
            current = _r031_upload_normalized_2s(client, pid, tmp_path, "qd")
            old = _export(client, pid, current, key="qd-old")
            assert worker.run_once()
            old_ws = _workspace(client, pid)
            old_job = _job_by_id(old_ws, old["job"]["job_id"])
            assert old_job["status"] == "succeeded", old_job
            old_art = next(a for a in old_ws["artifacts"] if a["job_id"] == old_job["job_id"])
            old_bytes = client.get(old_art["download_url"]).content

            stages: list[str] = []
            original_run = timeline_render._run

            def record_run(program, stage, args, *, cwd=None, cancel_event=None):
                stages.append(stage)
                return original_run(program, stage, args, cwd=cwd, cancel_event=cancel_event)

            monkeypatch.setattr(timeline_render, "_run", record_run)

            # Freeze a too-small quota into the job at enqueue time, then restore the
            # runtime default before execution. The job must use its frozen quota.
            original_quota_fn = timeline_render.normalization_job_quota_bytes
            monkeypatch.setattr(timeline_render, "normalization_job_quota_bytes", lambda: 1_000_000)
            try:
                small_quota = _export(client, pid, current, key="qd-small-quota")
            finally:
                monkeypatch.setattr(timeline_render, "normalization_job_quota_bytes", original_quota_fn)
            with app.state.database.read() as connection:
                frozen_input = json.loads(connection.execute(
                    "SELECT input_json FROM jobs WHERE job_id = ?",
                    (small_quota["job"]["job_id"],),
                ).fetchone()["input_json"])
            assert frozen_input["normalization_quota_bytes"] == 1_000_000
            assert worker.run_once()
            qstate = _workspace(client, pid)
            qjob = _job_by_id(qstate, small_quota["job"]["job_id"])
            assert qjob["status"] == "failed" and qjob["error_code"] == "normalization_resource_limit", qjob
            assert stages == [], stages
            assert _r031_work_files(app, qjob["job_id"]) == []
            assert len(qstate["artifacts"]) == 1
            assert qstate["last_success_artifact_id"] == old_art["artifact_id"]
            assert client.get(old_art["download_url"]).content == old_bytes

            # Low free disk must also reject before any video/audio/mix write.
            monkeypatch.setattr(
                timeline_render, "_disk_free_bytes",
                lambda _path: DISK_RESERVE_BYTES - 1,
            )
            low_disk = _export(client, pid, current, key="qd-low-disk")
            assert worker.run_once()
            dstate = _workspace(client, pid)
            djob = _job_by_id(dstate, low_disk["job"]["job_id"])
            assert djob["status"] == "failed" and djob["error_code"] == "normalization_resource_limit", djob
            assert stages == [], stages
            assert _r031_work_files(app, djob["job_id"]) == []
            assert len(dstate["artifacts"]) == 1
            assert dstate["last_success_artifact_id"] == old_art["artifact_id"]
            assert client.get(old_art["download_url"]).content == old_bytes


def test_r031_r2_budget_covers_multitrack_loop_and_2h_boundary():
    import server.timeline_render as timeline_render
    from server.audio_dsp import estimate_work_bytes
    max_us = 2 * 60 * 60 * 1_000_000
    max_samples = 2 * 60 * 60 * 48_000
    source_out = 30_000_000

    def clip(identifier, track, *, loop=False, source_end=max_us):
        return {
            "id": identifier, "asset_id": "asset-a", "track_id": track,
            "source_in": 0, "source_out": source_end, "timeline_start": 0,
            "duration_us": max_us, "playback_rate": {"num": 1, "den": 1},
            "loop": loop, "muted": False, "volume": 1.0,
        }

    timeline = Timeline.model_validate({
        "schema_version": 1, "id": "tl-budget", "project_id": "project-budget",
        "revision": 1, "fps": {"num": 30, "den": 1}, "canvas": {"width": 1280, "height": 720},
        "audio_sample_rate": 48_000,
        "tracks": [
            {"id": "video-v1", "kind": "video", "role": "video", "name": "视频 V1", "clips": [
                {"id": "v1", "asset_id": "video-asset", "track_id": "video-v1",
                 "source_in": 0, "source_out": max_us, "timeline_start": 0,
                 "duration_us": max_us, "playback_rate": {"num": 1, "den": 1}},
            ]},
            {"id": "audio-original", "kind": "audio", "role": "original", "name": "原声 A1",
             "clips": [clip("original-1", "audio-original")]},
            {"id": "audio-music", "kind": "audio", "role": "music", "name": "音乐 M1", "z_order": 1,
             "clips": [
                 clip("music-loop", "audio-music", loop=True, source_end=source_out),
                 clip("music-full", "audio-music"),
             ]},
            {"id": "subtitle-s1", "kind": "subtitle", "role": "subtitle", "name": "字幕 S1", "clips": []},
        ],
    })
    budget = timeline_render.estimate_normalization_budget(
        timeline, existing_bytes=12_345, source_sizes={"video-asset": 400_000_000},
    )
    assert budget.total_samples == max_samples
    assert budget.effective_audio_clips == 3 and budget.loop_audio_clips == 1
    assert budget.mix_bytes >= max_samples * 8 + 1024
    assert budget.dsp_estimate_bytes >= estimate_work_bytes(
        max_samples, input_bytes=budget.mix_bytes,
    )
    expected_stems = (
        3 * (1024 + max_samples * 4)
        + (1024 + (source_out * 48_000 // 1_000_000) * 4)
    )
    assert budget.stems_bytes >= expected_stems, (budget.stems_bytes, expected_stems)
    assert budget.video_estimate_bytes > 0 and budget.overhead_bytes > 0
    assert budget.peak_growth_bytes == (
        budget.stems_bytes + budget.mix_bytes + budget.dsp_estimate_bytes
        + budget.video_estimate_bytes + budget.overhead_bytes
    )
    assert budget.peak_total_bytes == 12_345 + budget.peak_growth_bytes


def test_r031_r2_exact_budget_boundary_still_renders_real_normalization(tmp_path, monkeypatch):
    import server.timeline_render as timeline_render
    from server.audio_dsp import DISK_RESERVE_BYTES
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, _current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R031R2Boundary", videos=0,
        )
        with client:
            current = _r031_upload_normalized_2s(client, pid, tmp_path, "edge")
            ir = Timeline.model_validate(current["timeline"])
            renderer = app.state.timeline_service.renderer()
            source_sizes = renderer._source_size_map(ir)
            budget = timeline_render.estimate_normalization_budget(
                ir, existing_bytes=0, source_sizes=source_sizes,
            )
            original_quota_fn = timeline_render.normalization_job_quota_bytes
            monkeypatch.setattr(
                timeline_render, "normalization_job_quota_bytes",
                lambda: budget.peak_total_bytes,
            )
            try:
                export = _export(client, pid, current, key="edge-export")
            finally:
                monkeypatch.setattr(timeline_render, "normalization_job_quota_bytes", original_quota_fn)
            with app.state.database.read() as connection:
                frozen_input = json.loads(connection.execute(
                    "SELECT input_json FROM jobs WHERE job_id = ?",
                    (export["job"]["job_id"],),
                ).fetchone()["input_json"])
            assert frozen_input["normalization_quota_bytes"] == budget.peak_total_bytes
            monkeypatch.setattr(
                timeline_render, "_disk_free_bytes",
                lambda _path: budget.peak_growth_bytes + DISK_RESERVE_BYTES,
            )
            stages: list[str] = []
            original_run = timeline_render._run

            def record_run(program, stage, args, *, cwd=None, cancel_event=None):
                stages.append(stage)
                return original_run(program, stage, args, cwd=cwd, cancel_event=cancel_event)

            monkeypatch.setattr(timeline_render, "_run", record_run)
            assert worker.run_once()
            state = _workspace(client, pid)
            job = _job_by_id(state, export["job"]["job_id"])
            assert job["status"] == "succeeded", job
            assert any(stage.startswith("渲染Timeline片段 ") for stage in stages), stages
            assert any(stage.startswith("渲染音频片段 ") for stage in stages), stages
            assert "混合Timeline音频" in stages
            norm = job["result"]["normalization"]
            assert norm["status"] == "target_met" and norm["target_met"] is True
            assert norm["final_validation"]["decoded_samples"] == 96_000
            artifact = next(a for a in state["artifacts"] if a["job_id"] == job["job_id"])
            body = client.get(artifact["download_url"]).content
            assert hashlib.sha256(body).hexdigest() == artifact["content_hash"]
            assert state["last_success_artifact_id"] == artifact["artifact_id"]
