"""R2-F01: real API/history, offline HTTP ASR and FFmpeg, no private media."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.p3 import test_du05 as h
from tests.p3.test_du03_workflow import _approve
from tests.p3.test_du04 import _frame, _probe
from tests.p3.test_du04_legacy_subtitles import _legacy_project, provider_app


def _recover(c: Any, p: str, current: dict, w: Any, key: str) -> dict:
    response = c.post(f"/api/projects/{p}/subtitle-recovery-jobs", headers=h._csrf(c), json={
        "timeline_id": current["timeline"]["id"],
        "expected_revision": current["timeline"]["revision"], "idempotency_key": key,
    })
    assert response.status_code == 202, response.text
    jid = response.json()["job"]["job_id"]
    # A previous recovery's automatic render may precede this job.
    while w.run_once():
        pass
    job = c.get(f"/api/projects/{p}/jobs/{jid}").json()
    assert job["status"] == "succeeded", job
    return h._timeline(c, p)


def _export(c: Any, p: str, current: dict, w: Any, root: Path, key: str) -> tuple[Path, dict]:
    response = c.post(f"/api/projects/{p}/export-jobs", headers=h._csrf(c), json={
        "timeline_id": current["timeline"]["id"],
        "expected_revision": current["timeline"]["revision"], "idempotency_key": key,
    })
    assert response.status_code == 202, response.text
    jid = response.json()["job"]["job_id"]
    while w.run_once():
        pass
    ws = h._workspace(c, p)
    job = next(j for j in ws["jobs"] if j["job_id"] == jid)
    assert job["status"] == "succeeded", job
    artifact = next(a for a in ws["artifacts"] if a["job_id"] == jid)
    output = root / f"{key}.mp4"
    output.write_bytes(c.get(artifact["download_url"]).content)
    h._decode(output)
    duration = float(_probe(output)["format"]["duration"])
    assert abs(duration - current["timeline"]["duration_us"] / 1e6) <= 2 / 30
    return output, job


def _aligned(timeline: dict) -> None:
    videos = h._clips(timeline, "video")
    for cue in h._clips(timeline, "subtitle"):
        if cue["provenance"] != "asr":
            continue
        parents = [v for v in videos if v["asset_id"] == cue["asset_id"]
                   and v["linked_group_id"] == cue["linked_group_id"]]
        assert len(parents) == 1, (cue, videos)
        v = parents[0]
        assert v["source_in"] <= cue["source_in"] < cue["source_out"] <= v["source_out"]
        assert cue["timeline_start"] == v["timeline_start"] + cue["source_in"] - v["source_in"]
        assert cue["timeline_start"] + cue["duration_us"] <= v["timeline_start"] + v["duration_us"]


@pytest.mark.parametrize("mode", ["move", "trim", "replace", "delete", "redo", "manual", "multi"])
def test_history_maps_each_instance_and_marks_unavailable_source(
    tmp_path: Path, provider_app: Any, mode: str,
) -> None:
    provider, app = provider_app
    with h._client(app) as c:
        p = _legacy_project(app, c, tmp_path)
        cur = h._timeline(c, p)
        video = h._clips(cur["timeline"], "video")[0]
        _approve(c, p, "cut")
        extra = None
        if mode in ("replace", "delete", "redo"):
            extra = h._upload(c, p, h._video(tmp_path / "blue.mp4", color="blue", duration=1),
                              h._project_get(c, p)["project_revision"])
        if mode in ("delete", "redo", "multi"):
            cur = h._command(c, p, cur, [{
                "type": "add_clip", "track_id": "video-v1",
                "asset_id": video["asset_id"] if mode == "multi" else extra["asset_id"],
                **({"source_in": 500_000, "source_out": 1_000_000} if mode == "multi" else {}),
            }], key="add-second")
        if mode == "move":
            commands = [{"type": "move_clip", "clip_id": video["id"], "timeline_start": 1_000_000}]
        elif mode == "multi":
            second = h._clips(cur["timeline"], "video")[1]
            commands = [{"type": "move_clip", "clip_id": second["id"], "timeline_start": 2_000_000}]
        elif mode == "trim":
            commands = [{"type": "trim_clip", "clip_id": video["id"],
                         "source_in": 500_000, "source_out": 1_000_000}]
        elif mode == "replace":
            commands = [{"type": "replace_clip", "clip_id": video["id"], "asset_id": extra["asset_id"]}]
        elif mode in ("delete", "redo"):
            commands = [{"type": "delete_clip", "clip_id": video["id"]}]
        else:
            commands = [{"type": "subtitle", "text": "MANUAL", "timeline_start": 100_000,
                         "timeline_end": 600_000}]
        edited = h._command(c, p, cur, commands, key="edit")
        w = h._worker(app)
        assert w.run_once()  # first frozen job conflicts, before ASR
        assert provider.asr_calls == 0
        if mode == "redo":
            edited = h._command(c, p, edited, [{"type": "undo"}], key="undo-delete")
        with app.state.database.read() as conn:
            original = [tuple(r) for r in conn.execute(
                "SELECT kind, revision, payload_hash, payload_json FROM project_documents "
                "WHERE project_id=? ORDER BY kind,revision", (p,))]
        restored = _recover(c, p, edited, w, "recover")
        asr_before = provider.asr_calls
        assert asr_before == (2 if mode == "redo" else 1)
        assert restored["timeline"]["metadata"]["legacy_subtitles_pending"] is False
        _aligned(restored["timeline"])
        direction = "redo" if mode == "redo" else "undo"
        after = h._command(c, p, restored, [{"type": direction}], key="after")
        timeline = after["timeline"]
        _aligned(timeline)
        subs = h._clips(timeline, "subtitle")
        pending = mode in ("trim", "replace", "delete")
        assert timeline["metadata"]["legacy_subtitles_pending"] is pending
        if mode == "move":
            assert [(s["timeline_start"], s["duration_us"]) for s in subs] == [(0, 900_000)]
            assert timeline["duration_us"] == 1_000_000
        if mode == "trim":
            assert [(s["source_in"], s["timeline_start"]) for s in subs] == [(500_000, 500_000)]
        if mode == "replace":
            assert subs == []  # B transcript cannot describe A.
        if mode == "redo":
            assert all(s["asset_id"] == extra["asset_id"] for s in subs)
            assert [s["timeline_start"] for s in subs] == [1_000_000]
        if mode == "manual":
            assert all(s["text"] != "MANUAL" for s in subs)
        if mode == "multi":
            assert sorted((s["timeline_start"], s["source_in"], s["source_out"]) for s in subs) == [
                (0, 0, 900_000), (1_000_000, 500_000, 900_000)]
        assert provider.asr_calls == asr_before  # undo does no ASR.
        if pending:
            assert timeline["metadata"]["legacy_subtitle_recovery_gaps"]
            denied = c.post(f"/api/projects/{p}/export-jobs", headers=h._csrf(c), json={
                "timeline_id": timeline["id"], "expected_revision": timeline["revision"],
                "idempotency_key": "gap-export",
            })
            assert denied.status_code == 409 and denied.json()["code"] == "legacy_subtitles_pending"
            after = _recover(c, p, after, w, "recover-history-gap")
            assert after["timeline"]["metadata"]["legacy_subtitles_pending"] is False
            _aligned(after["timeline"])
        output, job = _export(c, p, after, w, tmp_path, "mapped")
        if mode == "move":
            assert "00:00:00.000 --> 00:00:00.900" in job["result"]["subtitles_vtt"]
        if mode == "redo":
            assert "00:00:01.000 --> 00:00:01.900" in job["result"]["subtitles_vtt"]
            assert "00:00:00.000" not in job["result"]["subtitles_vtt"]
        # Check actual non-subtitle pixels, not only JSON. Move cannot leave a black tail;
        # linked delete leaves an intentional 1s black gap followed by blue.
        frame = _frame(output, 1.2 if mode == "redo" else 0.2)
        rgb = frame[:frame.shape[0] // 2].mean(axis=(0, 1))
        assert rgb[2 if mode == "redo" else 0] > 150, rgb
        if mode == "redo":
            assert _frame(output, 0.2).mean() < 10
        with app.state.database.read() as conn:
            for kind, revision, digest, payload in original:
                row = conn.execute(
                    "SELECT payload_hash,payload_json FROM project_documents "
                    "WHERE project_id=? AND kind=? AND revision=?", (p, kind, revision)).fetchone()
                assert tuple(row) == (digest, payload)
        # Redo/undo manual text continues to obey the original transaction.
        if mode == "manual":
            redone = h._command(c, p, after, [{"type": "redo"}], key="redo-manual")
            assert [s["text"] for s in h._clips(redone["timeline"], "subtitle")].count("MANUAL") == 1
            cue = next(s for s in h._clips(redone["timeline"], "subtitle") if s["provenance"] == "asr")
            changed = h._command(c, p, redone, [{"type": "subtitle", "clip_id": cue["id"],
                                              "text": "EXPLICIT EDIT"}], key="explicit-text")
            undone = h._command(c, p, changed, [{"type": "undo"}], key="undo-explicit")
            assert any(s["text"] == cue["text"] for s in h._clips(undone["timeline"], "subtitle"))
            redone = h._command(c, p, undone, [{"type": "redo"}], key="redo-explicit")
            assert any(s["text"] == "EXPLICIT EDIT" for s in h._clips(redone["timeline"], "subtitle"))
            assert provider.asr_calls == asr_before
        (tmp_path / "mapping-result.json").write_text(json.dumps({
            "mode": mode, "after": timeline, "final": after["timeline"],
            "export": job, "asr_calls": provider.asr_calls,
        }, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.mark.parametrize("failed", [False, True])
def test_successful_silence_is_covered_but_failed_asr_remains_recoverable(
    tmp_path: Path, provider_app: Any, failed: bool,
) -> None:
    provider, app = provider_app
    # A completed HTTP response with no completed utterance, not a fake caption.
    provider.asr_sentences = [{"sentence_end": False}]
    provider.asr_failures = int(failed)
    with h._client(app) as c:
        p = _legacy_project(app, c, tmp_path)
        h._timeline(c, p)
        _approve(c, p, "cut")
        w = h._worker(app)
        assert w.run_once()
        cur = h._timeline(c, p)
        assert h._clips(cur["timeline"], "subtitle") == []
        assert cur["timeline"]["metadata"]["legacy_subtitles_pending"] is failed
        assert bool(cur["timeline"]["metadata"]["legacy_subtitle_recovery_gaps"]) is failed
        assert provider.asr_calls == 1
        if failed:
            assert not any(j["type"] == "render" for j in h._workspace(c, p)["jobs"])
            cur = _recover(c, p, cur, w, "retry-failed-coverage")
            assert cur["timeline"]["metadata"]["legacy_subtitles_pending"] is False
            assert h._clips(cur["timeline"], "subtitle") == []
            assert provider.asr_calls == 2
        _export(c, p, cur, w, tmp_path, "silent")


def test_recovery_history_write_failure_rolls_back_all_snapshots_and_stack_refs(
    tmp_path: Path, provider_app: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider, app = provider_app
    with h._client(app) as c:
        p = _legacy_project(app, c, tmp_path)
        cur = h._timeline(c, p)
        _approve(c, p, "cut")
        video = h._clips(cur["timeline"], "video")[0]
        cur = h._command(c, p, cur, [{
            "type": "move_clip", "clip_id": video["id"], "timeline_start": 1_000_000,
        }], key="move-before-failure")
        w = h._worker(app)
        assert w.run_once()
        response = c.post(f"/api/projects/{p}/subtitle-recovery-jobs", headers=h._csrf(c), json={
            "timeline_id": cur["timeline"]["id"], "expected_revision": cur["timeline"]["revision"],
            "idempotency_key": "atomic-recover",
        })
        assert response.status_code == 202, response.text
        def documents() -> list:
            with app.state.database.read() as conn:
                return [tuple(r) for r in conn.execute(
                    "SELECT kind,revision,payload_hash,payload_json FROM project_documents "
                    "WHERE project_id=? ORDER BY kind,revision", (p,))]
        before = documents()
        history_before = c.get(f"/api/projects/{p}/timeline/history").json()
        original_store = app.state.timeline_service._store_history_snapshot
        calls = 0
        def fail_second(*args: Any, **kwargs: Any) -> dict:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("injected second immutable history write failure")
            return original_store(*args, **kwargs)
        monkeypatch.setattr(app.state.timeline_service, "_store_history_snapshot", fail_second)
        assert w.run_once()
        assert calls == 2 and provider.asr_calls == 1
        job = c.get(f"/api/projects/{p}/jobs/{response.json()['job']['job_id']}").json()
        assert job["status"] == "failed", job
        assert documents() == before
        assert h._timeline(c, p)["timeline"] == cur["timeline"]
        assert c.get(f"/api/projects/{p}/timeline/history").json() == history_before
        monkeypatch.setattr(app.state.timeline_service, "_store_history_snapshot", original_store)
        recovered = _recover(c, p, cur, w, "after-rollback-explicit-retry")
        assert recovered["timeline"]["metadata"]["legacy_subtitles_pending"] is False
        undone = h._command(c, p, recovered, [{"type": "undo"}], key="undo-after-rollback")
        _aligned(undone["timeline"])
        _export(c, p, undone, w, tmp_path, "rollback-recovered")


@pytest.mark.parametrize("manual", ["text", "time", "delete"])
def test_partial_history_recovery_keeps_explicit_cue_edits_and_their_undo(
    tmp_path: Path, provider_app: Any, manual: str,
) -> None:
    provider, app = provider_app
    with h._client(app) as c:
        p = _legacy_project(app, c, tmp_path)
        cur = h._timeline(c, p)
        _approve(c, p, "cut")
        video = h._clips(cur["timeline"], "video")[0]
        cur = h._command(c, p, cur, [{
            "type": "trim_clip", "clip_id": video["id"], "source_in": 500_000,
        }], key="narrow-selection")
        w = h._worker(app)
        assert w.run_once()
        restored = _recover(c, p, cur, w, "recover-narrow")
        partial = h._command(c, p, restored, [{"type": "undo"}], key="undo-narrow")
        assert partial["timeline"]["metadata"]["legacy_subtitles_pending"] is True
        cue = h._clips(partial["timeline"], "subtitle")[0]
        edit = {"type": "subtitle", "clip_id": cue["id"], **(
            {"text": "HUMAN WORDS"} if manual == "text" else
            {"text": cue["text"], "timeline_start": 600_000, "timeline_end": 900_000}
        )}
        if manual == "delete":
            edit = {"type": "delete_clip", "clip_id": cue["id"], "link_mode": "current"}
        modified = h._command(c, p, partial, [edit], key="explicit-cue-change")
        fixed = _recover(c, p, modified, w, "recover-gap-with-user-edit")
        assert fixed["timeline"]["metadata"]["legacy_subtitles_pending"] is False
        actual = next((s for s in h._clips(fixed["timeline"], "subtitle") if s["id"] == cue["id"]), None)
        expected = next((s for s in h._clips(modified["timeline"], "subtitle") if s["id"] == cue["id"]), None)
        assert actual == expected  # entire Clip/protection, not only displayed text
        undone = h._command(c, p, fixed, [{"type": "undo"}], key="undo-explicit-change")
        old = next(s for s in h._clips(undone["timeline"], "subtitle") if s["id"] == cue["id"])
        assert old == cue
        assert undone["timeline"]["metadata"]["legacy_subtitles_pending"] is False
        redone = h._command(c, p, undone, [{"type": "redo"}], key="redo-explicit-change")
        actual = next((s for s in h._clips(redone["timeline"], "subtitle") if s["id"] == cue["id"]), None)
        assert actual == expected
        assert provider.asr_calls == 2
        _export(c, p, redone, w, tmp_path, f"manual-{manual}")


def test_projection_uses_each_source_window_rate_and_half_open_intersection() -> None:
    from server.timeline import default_tracks
    from server.timeline_models import Timeline, TimelineClip, Rational
    from server.timeline_recovery import project_recovery

    tracks = default_tracks()
    video_track = next(t for t in tracks if t.kind == "video")
    video_track.clips = [
        TimelineClip(id="v1", track_id=video_track.id, asset_id="asset",
                     source_in=0, source_out=1_000_000, timeline_start=0,
                     duration_us=1_000_000, linked_group_id="g1"),
        TimelineClip(id="v2", track_id=video_track.id, asset_id="asset",
                     source_in=1_000_000, source_out=2_000_000, timeline_start=2_000_000,
                     duration_us=500_000, playback_rate=Rational(num=2, den=1),
                     linked_group_id="g2"),
    ]
    original = Timeline(id="timeline", project_id="project", revision=1, tracks=tracks,
                        metadata={"legacy_subtitles_pending": True})
    result = project_recovery(original, {
        "coverage": {"asset": [[0, 2_000_000]]},
        "captions": [{"asset_id": "asset", "start": 500_000, "end": 1_500_000, "text": "raw words"}],
    }, {})
    cues = next(t for t in result.tracks if t.kind == "subtitle").clips
    assert [(s.source_in, s.source_out, s.timeline_start, s.duration_us, s.linked_group_id) for s in cues] == [
        (500_000, 1_000_000, 500_000, 500_000, "g1"),
        (1_000_000, 1_500_000, 2_000_000, 250_000, "g2"),
    ]
    assert original.metadata == {"legacy_subtitles_pending": True}
    assert next(t for t in original.tracks if t.kind == "subtitle").clips == []
    # Round the source duration once, not a subtraction of rounded offsets.
    # At rate2, source[2,9) has duration4us, despite rounded local endpoints1/4.
    video_track.clips = [TimelineClip(
        id="v3", track_id=video_track.id, asset_id="asset", source_in=1, source_out=10,
        timeline_start=0, duration_us=5, playback_rate=Rational(num=2, den=1),
    )]
    odd = Timeline(id="odd", project_id="project", revision=1, tracks=tracks)
    result = project_recovery(odd, {
        "coverage": {"asset": [[1, 10]]},
        "captions": [{"asset_id": "asset", "start": 2, "end": 9, "text": "microseconds"}],
    }, {})
    cue = next(t for t in result.tracks if t.kind == "subtitle").clips[0]
    assert (cue.timeline_start, cue.duration_us) == (1, 4)
