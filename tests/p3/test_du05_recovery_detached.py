"""F02: recovered captions belong to a video instance, never to all nulls."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tests.p3 import test_du05 as h
from tests.p3.test_du03_workflow import _approve
from tests.p3.test_du04 import _frame
from tests.p3.test_du04_legacy_subtitles import _legacy_project, provider_app
from tests.p3.test_du05_recovery_mapping import _recover, _export


def _pcm(path: Path) -> np.ndarray:
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "48000",
        "-f", "f32le", "-",
    ])
    return np.frombuffer(raw, dtype=np.float32)


def _documents(app: Any, p: str) -> list:
    with app.state.database.read() as conn:
        return [tuple(r) for r in conn.execute(
            "SELECT kind,revision,payload_hash,payload_json FROM project_documents "
            "WHERE project_id=? ORDER BY kind,revision", (p,))]


def _unchanged_documents(app: Any, p: str, original: list) -> None:
    actual = {(r[0], r[1]): r[2:] for r in _documents(app, p)}
    for kind, revision, digest, payload in original:
        assert actual[kind, revision] == (digest, payload)


def _prepare(c: Any, app: Any, root: Path) -> tuple:
    p = _legacy_project(app, c, root)
    cur = h._timeline(c, p)
    _approve(c, p, "cut")
    v = h._clips(cur["timeline"], "video")[0]
    blue = h._upload(c, p, h._video(root / "blue.mp4", color="blue", duration=1, frequency=1700),
                     h._project_get(c, p)["project_revision"])
    replaced = h._command(c, p, cur, [{
        "type": "replace_clip", "clip_id": v["id"], "asset_id": blue["asset_id"],
        "link_mode": "current",
    }], key="replace-only-video")
    assert h._clips(replaced["timeline"], "video")[0]["linked_group_id"] is None
    assert h._clips(replaced["timeline"], "original") == h._clips(cur["timeline"], "original")
    w = h._worker(app)
    assert w.run_once()  # frozen old input conflicts before ASR
    return p, replaced, v["id"], blue, w


@pytest.mark.parametrize("action", ["move", "trim", "delete"])
def test_null_recovery_linked_edit_follows_parent_preserves_old_audio_and_history(
    tmp_path: Path, provider_app: Any, action: str,
) -> None:
    provider, app = provider_app
    with h._client(app) as c:
        p, cur, vid, blue, w = _prepare(c, app, tmp_path)
        if action == "delete":
            cur = h._command(c, p, cur, [{
                "type": "add_clip", "track_id": "video-v1", "asset_id": blue["asset_id"],
                "timeline_start": 2_000_000,
            }], key="keep-unrelated-video-for-real-delete-export")
        old_audio = h._clips(cur["timeline"], "original")
        cur = h._command(c, p, cur, [{
            "type": "subtitle", "text": "Independent manual", "timeline_start": 50_000,
            "timeline_end": 150_000,
        }], key="independent-subtitle")
        manual = h._clips(cur["timeline"], "subtitle")[0]
        originals = _documents(app, p)
        restored = _recover(c, p, cur, w, "recover-null")
        cue = next(s for s in h._clips(restored["timeline"], "subtitle") if s["asset_id"] == blue["asset_id"])
        baseline, _ = _export(c, p, restored, w, tmp_path, "baseline")
        command = {
            "move": {"type": "move_clip", "timeline_start": 1_000_000},
            "trim": {"type": "trim_clip", "source_in": 500_000, "source_out": 1_000_000},
            "delete": {"type": "delete_clip"},
        }[action]
        changed = h._command(c, p, restored, [{**command, "clip_id": vid, "link_mode": "linked"}], key="edit")
        subs = h._clips(changed["timeline"], "subtitle")
        actual = next((s for s in subs if s["id"] == cue["id"]), None)
        if action == "move":
            assert actual["timeline_start"] == 1_000_000
        elif action == "trim":
            assert (actual["timeline_start"], actual["source_in"], actual["source_out"],
                    actual["duration_us"]) == (0, 500_000, 900_000, 400_000)
        else:
            assert actual is None
        assert next(s for s in subs if s["id"] == manual["id"]) == manual
        assert h._clips(changed["timeline"], "original") == old_audio
        output, job = _export(c, p, changed, w, tmp_path, action)
        vtt = job["result"]["subtitles_vtt"] or ""
        if action == "move":
            assert "00:00:01.000 --> 00:00:01.900" in vtt
            assert "00:00:00.000 --> 00:00:00.900" not in vtt
            assert _frame(output, .2).max() < 5  # no burnt caption on intentional black gap
            rgb = _frame(output, 1.2)[:360].mean(axis=(0, 1))
            assert rgb[2] > 150 and rgb[0] < 10
        elif action == "delete":
            assert "00:00:00.000 --> 00:00:00.900" not in vtt
            assert "00:00:02.000 --> 00:00:02.900" in vtt
            assert _frame(output, .2).max() < 5
        before_pcm, after_pcm = _pcm(baseline), _pcm(output)
        # Existing A audio must not be rebound, shifted, resourced, muted or attenuated.
        left, right = before_pcm[4800:38400], after_pcm[4800:38400]
        assert left.shape == right.shape == (33600,)
        assert float(np.sqrt(np.mean(left ** 2))) > .05
        pcm_error = float(np.sqrt(np.mean((left - right) ** 2)))
        assert pcm_error < .0002
        undo = h._command(c, p, changed, [{"type": "undo"}], key="undo-edit")
        assert undo["timeline"]["tracks"] == restored["timeline"]["tracks"]
        redo = h._command(c, p, undo, [{"type": "redo"}], key="redo-edit")
        assert redo["timeline"]["tracks"] == changed["timeline"]["tracks"]
        assert provider.asr_calls == 1
        _unchanged_documents(app, p, originals)
        (tmp_path / "f02-result.json").write_text(json.dumps({
            "action": action, "restored": restored, "changed": changed, "undo": undo, "redo": redo,
            "export": job, "media": str(output), "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
            "pcm_rmse": pcm_error, "asr_calls": provider.asr_calls,
        }, ensure_ascii=False, indent=2), encoding="utf-8")


def test_multiple_null_instances_never_link_by_none_asset_or_interval(
    tmp_path: Path, provider_app: Any,
) -> None:
    provider, app = provider_app
    with h._client(app) as c:
        p, cur, first, blue, w = _prepare(c, app, tmp_path)
        green = h._upload(c, p, h._video(tmp_path / "green.mp4", color="green", duration=1, frequency=2400),
                          h._project_get(c, p)["project_revision"])
        for index, asset in enumerate((blue, green)):
            cur = h._command(c, p, cur, [{
                "type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"],
                "timeline_start": (index + 1) * 1_000_000,
            }], key=f"add-{index}")
            v = h._clips(cur["timeline"], "video")[-1]
            cur = h._command(c, p, cur, [{
                "type": "replace_clip", "clip_id": v["id"], "asset_id": asset["asset_id"],
                "link_mode": "current",
            }], key=f"detach-{index}")
        assert all(v["linked_group_id"] is None for v in h._clips(cur["timeline"], "video"))
        cur = h._command(c, p, cur, [{
            "type": "subtitle", "text": "All nulls are independent", "timeline_start": 0,
            "timeline_end": 100_000,
        }], key="standalone")
        old_audio = h._clips(cur["timeline"], "original")
        manual = h._clips(cur["timeline"], "subtitle")
        restored = _recover(c, p, cur, w, "recover-multiple-null")
        moved = h._command(c, p, restored, [{
            "type": "move_clip", "clip_id": first, "timeline_start": 4_000_000, "link_mode": "linked",
        }], key="move-first")
        assert h._clips(moved["timeline"], "original") == old_audio
        unrelated = [s for s in h._clips(restored["timeline"], "subtitle")
                     if s["timeline_start"] >= 1_000_000 or s["asset_id"] is None]
        actual = {s["id"]: s for s in h._clips(moved["timeline"], "subtitle")}
        for s in unrelated:
            assert actual[s["id"]] == s
        own = [s for s in actual.values() if s["asset_id"] == blue["asset_id"] and s["timeline_start"] == 4_000_000]
        assert len(own) == 1
        _export(c, p, moved, w, tmp_path, "multiple-moved")
        deleted = h._command(c, p, moved, [{
            "type": "delete_clip", "clip_id": first, "link_mode": "linked",
        }], key="delete-first")
        assert not any(s["id"] == own[0]["id"] for s in h._clips(deleted["timeline"], "subtitle"))
        assert all(s in h._clips(deleted["timeline"], "subtitle") for s in unrelated)
        assert all(s in h._clips(deleted["timeline"], "subtitle") for s in manual)
        assert h._clips(deleted["timeline"], "original") == old_audio
        groups = [v["linked_group_id"] for v in h._clips(restored["timeline"], "video")]
        assert all(groups) and len(set(groups)) == 3
        assert not set(groups) & {a["linked_group_id"] for a in old_audio}
        assert provider.asr_calls == 2
        _export(c, p, deleted, w, tmp_path, "multiple-deleted")
        (tmp_path / "f02-multi.json").write_text(json.dumps({
            "restored": restored, "moved": moved, "deleted": deleted,
            "old_audio": old_audio, "manual": manual, "asr_calls": provider.asr_calls,
        }, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.mark.parametrize("manual", ["text", "time", "delete"])
def test_null_history_gap_recovery_respects_manual_cue_state(
    tmp_path: Path, provider_app: Any, manual: str,
) -> None:
    provider, app = provider_app
    with h._client(app) as c:
        p, cur, vid, blue, w = _prepare(c, app, tmp_path)
        cur = h._command(c, p, cur, [{
            "type": "trim_clip", "clip_id": vid, "source_in": 500_000, "link_mode": "linked",
        }], key="trim-before-recovery")
        restored = _recover(c, p, cur, w, "recover-window")
        partial = h._command(c, p, restored, [{"type": "undo"}], key="undo-window")
        assert partial["timeline"]["metadata"]["legacy_subtitles_pending"] is True
        cue = next(s for s in h._clips(partial["timeline"], "subtitle") if s["asset_id"] == blue["asset_id"])
        if manual == "delete":
            edit = {"type": "delete_clip", "clip_id": cue["id"], "link_mode": "current"}
        else:
            edit = {"type": "subtitle", "clip_id": cue["id"], "text": "Human words",
                    **({"timeline_start": 600_000, "timeline_end": 900_000} if manual == "time" else {})}
        cur = h._command(c, p, partial, [edit], key="manual-cue")
        before = h._clips(cur["timeline"], "original")
        expected = next((s for s in h._clips(cur["timeline"], "subtitle") if s["id"] == cue["id"]), None)
        fixed = _recover(c, p, cur, w, "recover-gap")
        assert fixed["timeline"]["metadata"]["legacy_subtitles_pending"] is False
        actual = next((s for s in h._clips(fixed["timeline"], "subtitle") if s["id"] == cue["id"]), None)
        assert actual == expected
        moved = h._command(c, p, fixed, [{
            "type": "move_clip", "clip_id": vid, "timeline_start": 1_000_000, "link_mode": "linked",
        }], key="move-after-gap")
        actual = next((s for s in h._clips(moved["timeline"], "subtitle") if s["id"] == cue["id"]), None)
        if manual == "text":
            assert actual["text"] == expected["text"] and actual["timeline_start"] == 1_500_000
        else:
            assert actual == expected  # independent time edit or explicit removal
        assert h._clips(moved["timeline"], "original") == before
        _export(c, p, moved, w, tmp_path, f"gap-{manual}")
        undone = h._command(c, p, moved, [{"type": "undo"}], key="undo-move")
        undo_manual = h._command(c, p, undone, [{"type": "undo"}], key="undo-manual")
        original = next(s for s in h._clips(undo_manual["timeline"], "subtitle") if s["id"] == cue["id"])
        assert original == cue
        assert undo_manual["timeline"]["metadata"]["legacy_subtitles_pending"] is False
        assert provider.asr_calls == 2
        (tmp_path / f"f02-gap-{manual}.json").write_text(json.dumps({
            "restored": restored, "partial": partial, "fixed": fixed,
            "moved": moved, "undo_manual": undo_manual, "asr_calls": provider.asr_calls,
        }, ensure_ascii=False, indent=2), encoding="utf-8")


def test_null_normalization_is_idempotent_collision_safe_and_does_not_relink_independent_cues() -> None:
    from server.timeline import default_tracks
    from server.timeline_models import Timeline, TimelineClip
    from server.timeline_recovery import project_recovery

    tracks = default_tracks()
    videos = next(t for t in tracks if t.role == "video")
    subtitles = next(t for t in tracks if t.role == "subtitle")
    first_group = "link-" + hashlib.sha256(b"recovery:v:asset:0").hexdigest()[:24]
    videos.clips = [TimelineClip(
        id="v", track_id=videos.id, asset_id="asset", source_in=0, source_out=1_000_000,
        timeline_start=0, duration_us=1_000_000,
    )]
    subtitles.clips = [TimelineClip(
        id="independent", track_id=subtitles.id, source_in=0, source_out=100_000,
        timeline_start=0, duration_us=100_000, text="independent", linked_group_id=first_group,
    )]
    tl = Timeline(id="t", project_id="p", revision=1, tracks=tracks)
    raw = tl.model_dump(mode="json")
    covered = {"coverage": {"asset": [[0, 1_000_000]]}, "captions": []}
    silence = project_recovery(tl, covered, {})
    assert next(t for t in silence.tracks if t.role == "video").clips[0].linked_group_id is None
    incoming = {**covered, "captions": [{"asset_id": "asset", "start": 0, "end": 900_000, "text": "ASR"}]}
    result = project_recovery(tl, incoming, {})
    parent = next(t for t in result.tracks if t.role == "video").clips[0]
    cues = next(t for t in result.tracks if t.role == "subtitle").clips
    assert parent.linked_group_id is not None and parent.linked_group_id != first_group
    assert cues[1].linked_group_id == parent.linked_group_id
    assert cues[0] == subtitles.clips[0]
    assert project_recovery(result, incoming, {}).model_dump(mode="json") == result.model_dump(mode="json")
    assert tl.model_dump(mode="json") == raw
    # Even an existing ASR-looking null cue is not guessed into the new group.
    subtitles.clips.append(TimelineClip(
        id="detached-asr", track_id=subtitles.id, asset_id="asset", source_in=0, source_out=900_000,
        timeline_start=0, duration_us=900_000, text="explicitly detached", provenance="asr",
    ))
    result = project_recovery(Timeline(id="t", project_id="p", revision=1, tracks=tracks), incoming, {})
    existing = next(t for t in result.tracks if t.role == "subtitle").clips
    assert existing[:2] == subtitles.clips


def test_null_group_normalization_is_atomic_with_history_writes(
    tmp_path: Path, provider_app: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider, app = provider_app
    with h._client(app) as c:
        p, cur, vid, blue, w = _prepare(c, app, tmp_path)
        original = app.state.timeline_service._store_history_snapshot
        calls = 0
        def fail_second(*args: Any, **kwargs: Any) -> dict:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("F02 fault after one immutable history write")
            return original(*args, **kwargs)
        monkeypatch.setattr(app.state.timeline_service, "_store_history_snapshot", fail_second)
        response = c.post(f"/api/projects/{p}/subtitle-recovery-jobs", headers=h._csrf(c), json={
            "timeline_id": cur["timeline"]["id"], "expected_revision": cur["timeline"]["revision"],
            "idempotency_key": "null-fault",
        })
        assert response.status_code == 202, response.text
        documents = _documents(app, p)
        history = c.get(f"/api/projects/{p}/timeline/history").json()
        assert w.run_once()
        job = c.get(f"/api/projects/{p}/jobs/{response.json()['job']['job_id']}").json()
        assert job["status"] == "failed" and calls == 2
        assert _documents(app, p) == documents
        assert h._timeline(c, p)["timeline"] == cur["timeline"]
        assert c.get(f"/api/projects/{p}/timeline/history").json() == history
        assert h._clips(cur["timeline"], "video")[0]["linked_group_id"] is None
        monkeypatch.setattr(app.state.timeline_service, "_store_history_snapshot", original)
        recovered = _recover(c, p, cur, w, "recover-after-fault")
        moved = h._command(c, p, recovered, [{
            "type": "move_clip", "clip_id": vid, "timeline_start": 1_000_000, "link_mode": "linked",
        }], key="move-after-fault")
        cue = next(s for s in h._clips(moved["timeline"], "subtitle") if s["asset_id"] == blue["asset_id"])
        assert cue["timeline_start"] == 1_000_000
        assert provider.asr_calls == 2
