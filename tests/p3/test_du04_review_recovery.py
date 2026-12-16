"""Explicit recovery of cancelled/stale legacy subtitles and API error shapes."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from server.models import ErrorResponse, TimelineErrorResponse
from server.timeline_models import MAX_TIMELINE_US
from tests.p3.test_du03_workflow import _approve
from tests.p3.test_du04_legacy_subtitles import _legacy_project, provider_app
from tests.p3.test_du04_boundaries import (
    _client, _clips, _command, _command_raw, _csrf, _decode,
    _export_raw, _register, _timeline, _worker, _workspace,
)


def _recover(client: Any, pid: str, timeline: dict[str, Any], key: str):
    return client.post(
        f"/api/projects/{pid}/subtitle-recovery-jobs",
        json={"timeline_id": timeline["id"], "expected_revision": timeline["revision"], "idempotency_key": key},
        headers=_csrf(client),
    )


@pytest.mark.parametrize("interruption", ["edit_before", "edit_during", "cancel_before", "cancel_during"])
def test_explicit_recovery_after_edit_or_cancel_preserves_edits_and_renders(
    tmp_path: Path, provider_app: Any, monkeypatch: pytest.MonkeyPatch, interruption: str,
) -> None:
    provider, app = provider_app
    with _client(app) as client:
        pid = _legacy_project(app, client, tmp_path)
        first = _timeline(client, pid)
        _approve(client, pid, "cut")
        original_job = next(job for job in _workspace(client, pid)["jobs"] if job["type"] == "timeline_subtitles")
        edited = None
        def interrupt():
            nonlocal edited
            if interruption.startswith("edit"):
                edited = _command(client, pid, first, [{
                    "type": "subtitle", "text": "Keep my manual edit", "timeline_start": 100_000, "timeline_end": 500_000,
                }], key="manual-edit")
            else:
                cancelled = client.post(
                    f"/api/projects/{pid}/jobs/{original_job['job_id']}/cancel", headers=_csrf(client),
                )
                assert cancelled.status_code == 200, cancelled.text
        if interruption.endswith("before"):
            interrupt()
        else:
            import server.timeline_subtitles as restoration
            real_transcribe = restoration.transcribe_selected
            def transcribe_then_interrupt(*args: Any, **kwargs: Any):
                result = real_transcribe(*args, **kwargs)
                interrupt()
                return result
            monkeypatch.setattr(restoration, "transcribe_selected", transcribe_then_interrupt)
        worker = _worker(app)
        if interruption != "cancel_before":
            assert worker.run_once()
        current = _timeline(client, pid)
        assert current["timeline"]["metadata"]["legacy_subtitles_pending"] is True
        if edited:
            assert current["timeline"] == edited["timeline"]
        assert provider.asr_calls == int(interruption.endswith("during"))
        original_state = next(job for job in _workspace(client, pid)["jobs"] if job["job_id"] == original_job["job_id"])
        assert original_state["status"] == ("failed" if interruption.startswith("edit") else "cancelled")
        if interruption.startswith("edit"):
            assert original_state["error_code"] == "timeline_conflict"
        denied = _export_raw(client, pid, current, "pending-export")
        assert denied.status_code == 409 and denied.json()["code"] == "legacy_subtitles_pending"
        # Replaying the original approval remains idempotent; recovery is an
        # explicit new action against the current revision, never a stale retry.
        jobs_before = len(_workspace(client, pid)["jobs"])
        _approve(client, pid, "cut")
        assert len(_workspace(client, pid)["jobs"]) == jobs_before
        monkeypatch.undo()
        recovered = _recover(client, pid, current["timeline"], "explicit-recovery")
        assert recovered.status_code == 202, recovered.text
        assert recovered.json()["created"] is True
        replay = _recover(client, pid, current["timeline"], "explicit-recovery")
        assert replay.status_code == 200 and replay.json()["job"]["job_id"] == recovered.json()["job"]["job_id"]
        duplicate = _recover(client, pid, current["timeline"], "another-active-key")
        assert duplicate.status_code == 200 and duplicate.json()["job"]["job_id"] == recovered.json()["job"]["job_id"]
        assert worker.run_once()
        restored = _timeline(client, pid)["timeline"]
        assert restored["revision"] == current["timeline"]["revision"] + 1
        assert restored["metadata"]["legacy_subtitles_pending"] is False
        texts = [cue["text"] for cue in _clips(restored, "subtitle")]
        assert "Restored legacy dialogue" in texts
        if edited:
            assert "Keep my manual edit" in texts
        assert provider.asr_calls == 1 + int(interruption.endswith("during"))
        assert worker.run_once()
        workspace = _workspace(client, pid)
        render = next(job for job in workspace["jobs"] if job["type"] == "render")
        assert render["status"] == "succeeded", render
        assert render["result"]["timeline_revision"] == restored["revision"]
        artifact = next(item for item in workspace["artifacts"] if item["job_id"] == render["job_id"])
        output = tmp_path / "recovered.mp4"
        output.write_bytes(client.get(artifact["download_url"]).content)
        _decode(output)
        # Replay after commit returns the same receipt without another ASR.
        done_replay = _recover(client, pid, current["timeline"], "explicit-recovery")
        assert done_replay.status_code == 200
        assert provider.asr_calls == 1 + int(interruption.endswith("during"))
        assert next(job for job in workspace["jobs"] if job["job_id"] == original_job["job_id"])["status"] == original_state["status"]


def test_recovery_requires_cut_csrf_owner_and_exact_revision(tmp_path: Path, provider_app: Any) -> None:
    provider, app = provider_app
    with _client(app) as owner, _client(app) as other, _client(app) as anonymous:
        pid = _legacy_project(app, owner, tmp_path)
        current = _timeline(owner, pid)["timeline"]
        denied = _recover(owner, pid, current, "before-approval")
        assert denied.status_code == 409 and denied.json()["code"] == "approval_required"
        assert _workspace(owner, pid)["jobs"] == []
        _approve(owner, pid, "cut")
        body = {"timeline_id": current["id"], "expected_revision": current["revision"], "idempotency_key": "guarded"}
        path = f"/api/projects/{pid}/subtitle-recovery-jobs"
        assert owner.post(path, json=body, headers={"Origin": "http://testserver"}).status_code == 403
        _register(other, "OtherSubtitleOwner")
        assert other.post(path, json=body, headers=_csrf(other)).status_code == 404
        assert anonymous.post(path, json=body).status_code == 401
        stale = _recover(owner, pid, {**current, "revision": current["revision"] + 1}, "stale")
        assert stale.status_code == 409 and stale.json()["current_revision"] == current["revision"]
        assert provider.asr_calls == 0
        assert len(_workspace(owner, pid)["jobs"]) == 1


def test_timeline_error_responses_match_declared_models(tmp_path: Path, provider_app: Any) -> None:
    _, app = provider_app
    with _client(app) as client:
        pid = _legacy_project(app, client, tmp_path)
        current = _timeline(client, pid)
        video = _clips(current, "video")[0]
        edited = _command(client, pid, current, [{
            "type": "move_clip", "clip_id": video["id"], "timeline_start": 1_000_000,
        }], key="move-once")
        conflict = _command_raw(client, pid, current, [{
            "type": "delete_clip", "clip_id": video["id"],
        }], "move-once")
        assert conflict.status_code == 409 and conflict.json()["code"] == "idempotency_conflict"
        assert "current_revision" not in conflict.json()
        TimelineErrorResponse.model_validate(conflict.json())
        export_conflict = _export_raw(client, pid, current, "old-export")
        assert export_conflict.status_code == 409 and export_conflict.json()["current_revision"] == edited["new_revision"]
        TimelineErrorResponse.model_validate(export_conflict.json())
        limited = _command_raw(client, pid, edited, [{
            "type": "move_clip", "clip_id": video["id"], "timeline_start": MAX_TIMELINE_US,
        }], "over-limit")
        assert limited.status_code == 413 and limited.json()["code"] == "timeline_limit"
        ErrorResponse.model_validate(limited.json())
        paths = app.openapi()["paths"]
        for path, method in (
            ("/api/projects/{project_id}/timeline", "get"),
            ("/api/projects/{project_id}/commands", "post"),
            ("/api/projects/{project_id}/export-jobs", "post"),
            ("/api/projects/{project_id}/subtitle-recovery-jobs", "post"),
        ):
            responses = paths[path][method]["responses"]
            assert responses["409"]["content"]["application/json"]["schema"]["$ref"].endswith("/TimelineErrorResponse")
            assert "413" in responses
