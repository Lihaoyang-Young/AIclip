"""Upgrade real DU-03 snapshot shapes without dropping requested subtitles."""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

from core.scene import load_skills
from server.app import create_app
from server.services import _now_text
from tests.p3.test_du03_workflow import Provider, _approve
from tests.p3.test_du04_boundaries import (
    _artifact, _client, _clips, _command, _csrf, _decode, _export_raw,
    _install_legacy_plan, _job, _legacy_payload, _project, _register, _timeline,
    _upload, _video, _worker, _workspace,
)


def _legacy_project(app: Any, client: Any, tmp_path: Path) -> str:
    _register(client, "DU04UpgradeSubtitles")
    project = _project(client, "UpgradeSubtitles")
    pid = project["project_id"]
    asset = _upload(client, pid, _video(tmp_path / "legacy-source.mp4", duration=1))
    payload = _legacy_payload(asset)
    assert "captions" not in json.loads(payload["raw_plan"]) or not json.loads(payload["raw_plan"])["captions"]
    # DU-03 stored the raw selector reply. ASR captions existed only in the
    # finished render, never in this document.
    raw = json.loads(payload["raw_plan"])
    raw.pop("captions", None)
    payload["raw_plan"] = json.dumps(raw)
    options = {"subtitles": True, "keep_original": True, "fade": False, "music_asset_id": None}
    _install_legacy_plan(app, pid, payload, export_settings=options)
    with app.state.database.write() as connection:
        row = connection.execute("SELECT * FROM projects WHERE project_id = ?", (pid,)).fetchone()
        app.state.project_service._commit_index_and_state(
            connection, row, name=row["name"], active_stage=row["active_stage"],
            status=row["status"], now=_now_text(), state_changes={
                "workflow_mode": "collaborative", "workflow_stage": "cut_review",
                "analysis_settings": {
                    "asset_ids": [asset["asset_id"]],
                    "skill_snapshot": asdict(load_skills()["campus"].customize(target_s=1)),
                    "render_options": options, "mode": "collaborative",
                    "goal": "restore legacy dialogue", "target_duration_us": 1_000_000,
                },
            },
        )
    return pid


@pytest.fixture
def provider_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    with Provider() as provider:
        provider.asr_sentences = [{
            "begin_time": 0, "end_time": 900, "text": "Restored legacy dialogue", "sentence_end": True,
        }]
        monkeypatch.setenv("DASHSCOPE_API_KEY", "offline-test-key")
        monkeypatch.setenv("AICLIP_API_URL", provider.analysis_url)
        monkeypatch.setenv("AICLIP_ASR_API_URL", provider.asr_url)
        monkeypatch.setenv("AICLIP_PROVIDER_ALLOW_LOOPBACK", "1")
        app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
        yield provider, app


def test_legacy_cut_restores_subtitles_before_frozen_ir_render(
    tmp_path: Path, provider_app: Any,
) -> None:
    provider, app = provider_app
    with _client(app) as client:
        pid = _legacy_project(app, client, tmp_path)
        migrated = _timeline(client, pid)
        assert migrated["migrated"] is True
        assert migrated["timeline"]["metadata"]["legacy_subtitles_pending"] is True
        assert provider.asr_calls == 0  # GET never incurs Provider work.
        denied = _export_raw(client, pid, migrated, "pending-manual-export")
        assert denied.status_code == 409 and denied.json()["code"] == "legacy_subtitles_pending"
        _approve(client, pid, "cut")
        worker = _worker(app)
        assert worker.run_once()
        restored = _timeline(client, pid)["timeline"]
        assert restored["revision"] == 2
        assert restored["metadata"]["legacy_subtitles_pending"] is False
        cues = _clips(restored, "subtitle")
        assert len(cues) == 1 and cues[0]["text"] == "Restored legacy dialogue"
        assert (cues[0]["source_in"], cues[0]["source_out"], cues[0]["timeline_start"]) == (0, 900_000, 0)
        assert provider.asr_calls == 1 and provider.analysis_calls == 0
        assert worker.run_once()
        workspace = _workspace(client, pid)
        rendered = next(job for job in workspace["jobs"] if job["type"] == "render")
        assert rendered["status"] == "succeeded", rendered
        assert rendered["result"]["timeline_revision"] == restored["revision"]
        assert "Restored legacy dialogue" in rendered["result"]["subtitles_vtt"]
        artifact = _artifact(workspace, rendered["job_id"])
        output = tmp_path / "restored-subtitles.mp4"
        output.write_bytes(client.get(artifact["download_url"]).content)
        _decode(output)
        assert _timeline(client, pid)["timeline"] == restored
        assert provider.asr_calls == 1


@pytest.mark.parametrize("edit_during_asr", [False, True])
def test_legacy_restore_rejects_edit_before_provider_and_during_asr(
    tmp_path: Path, provider_app: Any, monkeypatch: pytest.MonkeyPatch, edit_during_asr: bool,
) -> None:
    provider, app = provider_app
    with _client(app) as client:
        pid = _legacy_project(app, client, tmp_path)
        migrated = _timeline(client, pid)
        _approve(client, pid, "cut")
        def edit():
            return _command(client, pid, migrated, [{
                "type": "subtitle", "text": "Keep my manual subtitle", "timeline_start": 0, "timeline_end": 500_000,
            }], key="edit-during-restoration")
        edited = None
        if edit_during_asr:
            import server.timeline_subtitles as restoration
            original = restoration.transcribe_selected
            def transcribe_then_edit(*args: Any, **kwargs: Any):
                nonlocal edited
                result = original(*args, **kwargs)
                edited = edit()
                return result
            monkeypatch.setattr(restoration, "transcribe_selected", transcribe_then_edit)
        else:
            edited = edit()
        assert _worker(app).run_once()
        workspace = _workspace(client, pid)
        failed = next(job for job in workspace["jobs"] if job["type"] == "timeline_subtitles")
        assert failed["status"] == "failed" and failed["error_code"] == "timeline_conflict"
        assert provider.asr_calls == int(edit_during_asr)
        assert edited is not None
        assert _timeline(client, pid)["timeline"] == edited["timeline"]


def test_retry_after_subtitle_commit_resumes_render_without_second_asr(
    tmp_path: Path, provider_app: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider, app = provider_app
    with _client(app) as client:
        pid = _legacy_project(app, client, tmp_path)
        _timeline(client, pid)
        _approve(client, pid, "cut")
        original = app.state.plan_service._queue_next
        def fail_continuation(**_kwargs: Any):
            raise RuntimeError("injected crash after subtitle IR commit")
        monkeypatch.setattr(app.state.plan_service, "_queue_next", fail_continuation)
        worker = _worker(app)
        assert worker.run_once()
        workspace = _workspace(client, pid)
        failed = next(job for job in workspace["jobs"] if job["type"] == "timeline_subtitles")
        assert failed["status"] == "failed", failed
        assert _timeline(client, pid)["timeline"]["revision"] == 2
        assert provider.asr_calls == 1
        monkeypatch.setattr(app.state.plan_service, "_queue_next", original)
        retry = client.post(
            f"/api/projects/{pid}/jobs/{failed['job_id']}/retry",
            json={"expected_revision": workspace["project"]["project_revision"], "idempotency_key": "retry-subtitle-continuation"},
            headers=_csrf(client),
        )
        assert retry.status_code == 201, retry.text
        assert worker.run_once()
        assert _job(_workspace(client, pid), retry.json()["job_id"])["status"] == "succeeded"
        assert provider.asr_calls == 1
        assert worker.run_once()
        rendered = next(job for job in _workspace(client, pid)["jobs"] if job["type"] == "render")
        assert rendered["status"] == "succeeded", rendered
        assert provider.asr_calls == 1
