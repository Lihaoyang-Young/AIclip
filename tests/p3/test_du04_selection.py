"""DU-04 selection boundary regression tests (F01/F02/F03, local provider).

All model/ASR calls hit a deterministic loopback HTTP stub with explicit call
counters.  No paid provider, API key or private media is used.
"""
from __future__ import annotations

import json
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from server.app import CSRF_COOKIE, create_app
from server.services import _now_text
from server.worker import Worker

PASSWORD = "Correct-horse-12345"
ORIGIN = "http://testserver"


# ---------------------------------------------------------------------------
# Deterministic loopback Provider stub (offline only)
# ---------------------------------------------------------------------------


class Provider:
    def __init__(self) -> None:
        self.analysis_calls = 0
        self.asr_calls = 0
        self.analysis_payloads: list[dict[str, Any]] = []
        self.analysis_started: threading.Event | None = None
        self.analysis_release: threading.Event | None = None
        self.asr_sentences: list[dict[str, Any]] | None = None
        self.selection_responses: list[Any] = []
        self.clips: list[dict[str, Any]] | None = None
        self.server: ThreadingHTTPServer
        self.thread: threading.Thread

    def __enter__(self) -> "Provider":
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - stdlib HTTP callback
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length))
                if self.path == "/asr":
                    provider.asr_calls += 1
                    reply = {
                        "output": {
                            "sentences": provider.asr_sentences or [{
                                "begin_time": 0,
                                "end_time": 900,
                                "text": "Test dialogue",
                                "sentence_end": True,
                            }],
                        },
                        "usage": {"input_tokens": 5},
                    }
                else:
                    provider.analysis_calls += 1
                    provider.analysis_payloads.append(payload)
                    if provider.analysis_release is not None:
                        assert provider.analysis_started is not None
                        provider.analysis_started.set()
                        if not provider.analysis_release.wait(timeout=15):
                            body = b'{"error":"injected provider timeout"}'
                            self.send_response(500)
                            self.send_header("Content-Type", "application/json")
                            self.send_header("Content-Length", str(len(body)))
                            self.end_headers()
                            self.wfile.write(body)
                            return
                    text = json.dumps(payload, ensure_ascii=False)
                    if "只根据已确认的创作计划" in text:
                        content = provider.selection_responses.pop(0) if provider.selection_responses else {
                            "tool": "assemble",
                            "workflow_id": "campus_vlog_v1",
                            "clips": provider.clips or [{
                                "source_id": "video_01",
                                "start": 0,
                                "end": 1,
                                "reason": "保留完整测试动作",
                            }],
                        }
                    else:
                        content = {
                            "summary": "已识别开场、活动经过和结果",
                            "steps": [
                                {
                                    "node": node,
                                    "source_ids": ["video_01"],
                                    "evidence": evidence,
                                    "action": "",
                                    "purpose": "",
                                    "fallback": "",
                                }
                                for node, evidence in (
                                    ("开场交代", "场地与人物已入场"),
                                    ("活动经过", "机器人完成测试动作"),
                                    ("结果或收尾", "可见结果画面"),
                                )
                            ],
                        }
                    reply = {
                        "id": f"offline-{provider.analysis_calls}",
                        "choices": [{
                            "message": {"content": json.dumps(content, ensure_ascii=False)},
                        }],
                        "usage": {"total_tokens": 42},
                    }
                body = json.dumps(reply, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args: Any) -> None:
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_args: Any) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    @property
    def analysis_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}/analysis"

    @property
    def asr_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}/asr"

    @property
    def calls(self) -> tuple[int, int]:
        return self.analysis_calls, self.asr_calls


# ---------------------------------------------------------------------------
# Local app/media/API helpers
# ---------------------------------------------------------------------------


def _make_video(path: Path, duration: float = 1) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c=red:s=320x180:r=30:d={duration}",
        "-f", "lavfi", "-i", f"sine=frequency=1000:sample_rate=48000:duration={duration}",
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264",
        "-pix_fmt", "yuv420p", "-c:a", "aac", str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


def _stack(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, provider: Provider) -> Any:
    monkeypatch.setenv("DASHSCOPE_API_KEY", "offline-test-key")
    monkeypatch.setenv("AICLIP_API_URL", provider.analysis_url)
    monkeypatch.setenv("AICLIP_ASR_API_URL", provider.asr_url)
    monkeypatch.setenv("AICLIP_PROVIDER_ALLOW_LOOPBACK", "1")
    monkeypatch.setenv("AICLIP_JOB_HEARTBEAT_SECONDS", "0.1")
    monkeypatch.setenv("AICLIP_JOB_LEASE_SECONDS", "10")
    monkeypatch.setenv("AICLIP_WORKER_POLL_SECONDS", "0.05")
    return create_app(
        web_dist=tmp_path / "no-dist",
        data_dir=tmp_path / "data",
        secure_cookies=False,
    )


def _client(app: Any) -> TestClient:
    return TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)


def _csrf(client: TestClient) -> dict[str, str]:
    token = client.cookies.get(CSRF_COOKIE)
    assert token
    return {"Origin": ORIGIN, "X-CSRF-Token": token}


def _register(client: TestClient, username: str) -> None:
    response = client.post(
        "/api/auth/register", json={"username": username, "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 201, response.text


def _project(client: TestClient, name: str) -> dict[str, Any]:
    response = client.post(
        "/api/projects", json={"name": name, "start_mode": "assets", "idempotency_key": name},
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _upload(client: TestClient, project_id: str, path: Path) -> dict[str, Any]:
    response = client.post(
        f"/api/projects/{project_id}/assets",
        data={"expected_revision": "1", "idempotency_key": "video-1", "media_type": "video"},
        files={"file": (path.name, path.read_bytes(), "video/mp4")},
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _workspace(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}/workspace")
    assert response.status_code == 200, response.text
    return response.json()


def _timeline_get(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}/timeline")
    assert response.status_code == 200, response.text
    return response.json()


def _create_assessment(
    client: TestClient, project_id: str, asset_id: str, *, key: str,
    mode: str = "collaborative", subtitles: bool = True,
) -> dict[str, Any]:
    current = _workspace(client, project_id)["project"]
    response = client.post(
        f"/api/projects/{project_id}/assessment-jobs",
        json={
            "asset_ids": [asset_id],
            "goal": "完整展示测试事件",
            "target_duration_us": 1_000_000,
            "prompt": None,
            "skill_id": "campus",
            "mode": mode,
            "render_options": {
                "subtitles": subtitles,
                "keep_original": True,
                "fade": False,
                "music_asset_id": None,
            },
            "expected_revision": current["project_revision"],
            "idempotency_key": key,
        },
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _approve_raw(client: TestClient, project_id: str, milestone: str) -> Any:
    workspace = _workspace(client, project_id)
    ref = workspace["creation_plan_ref"] if milestone == "creation" else workspace["edit_plan_ref"]
    assert ref, json.dumps(workspace["jobs"], ensure_ascii=False)
    return client.post(
        f"/api/projects/{project_id}/plan-approvals",
        json={
            "milestone": milestone,
            "plan_revision": ref["revision"],
            "plan_hash": ref["hash"],
            "expected_revision": workspace["project"]["project_revision"],
        },
        headers=_csrf(client),
    )


def _approve(client: TestClient, project_id: str, milestone: str) -> dict[str, Any]:
    response = _approve_raw(client, project_id, milestone)
    assert response.status_code == 200, response.text
    return response.json()


def _worker(app: Any) -> Worker:
    return Worker(
        app.state.settings, app.state.database, app.state.project_service,
        {**app.state.analysis_service.handlers(), **app.state.timeline_service.handlers()},
    )


def _selection_jobs(workspace: dict[str, Any]) -> list[dict[str, Any]]:
    return [job for job in workspace["jobs"] if job["type"] == "selection"]


def _job(workspace: dict[str, Any], job_id: str) -> dict[str, Any]:
    return next(job for job in workspace["jobs"] if job["job_id"] == job_id)


def _track(timeline: dict[str, Any], role: str) -> dict[str, Any]:
    return next(track for track in timeline["tracks"] if track["role"] == role)


def _clips(timeline: dict[str, Any], role: str) -> list[dict[str, Any]]:
    return sorted(_track(timeline, role)["clips"], key=lambda clip: (clip["timeline_start"], clip["id"]))


def _doc_counts(app: Any, project_id: str) -> dict[str, int]:
    with app.state.database.read() as connection:
        rows = connection.execute(
            "SELECT kind, COUNT(*) AS n FROM project_documents WHERE project_id = ? GROUP BY kind",
            (project_id,),
        ).fetchall()
    return {row["kind"]: int(row["n"]) for row in rows}


def _selection_job_input(app: Any, job_id: str) -> dict[str, Any]:
    with app.state.database.read() as connection:
        row = connection.execute(
            "SELECT input_json FROM jobs WHERE job_id = ?", (job_id,),
        ).fetchone()
    assert row is not None and row["input_json"]
    return json.loads(row["input_json"])


def _prepare_queued_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, provider: Provider, name: str,
) -> tuple[Any, Any, Any, str, dict[str, Any]]:
    app = _stack(tmp_path, monkeypatch, provider)
    client = _client(app)
    worker = _worker(app)
    _register(client, name)
    project = _project(client, name)
    project_id = project["project_id"]
    video = _make_video(tmp_path / "one.mp4", duration=1)
    asset = _upload(client, project_id, video)
    _create_assessment(client, project_id, asset["asset_id"], key=f"{name}-assess")
    assert worker.run_once() is True
    assessment = _workspace(client, project_id)
    assert assessment["jobs"][0]["status"] == "waiting_approval"
    _approve(client, project_id, "creation")
    workspace = _workspace(client, project_id)
    selection = _selection_jobs(workspace)
    assert len(selection) == 1 and selection[0]["status"] == "queued"
    return app, client, worker, project_id, selection[0]


# ---------------------------------------------------------------------------
# F-01: read-only Timeline initialization and approval replay/retry
# ---------------------------------------------------------------------------


def test_f01_readonly_timeline_init_does_not_conflict_and_replay_is_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with Provider() as provider:
        app, client, worker, project_id, queued = _prepare_queued_selection(
            tmp_path, monkeypatch, provider, "SelectionInit",
        )
        with client:
            # Approval fixes the selection baseline without waiting for a page view.
            approved_ws = _workspace(client, project_id)
            assert approved_ws["timeline"] is not None
            assert approved_ws["timeline"]["revision"] == 1
            assert approved_ws["timeline_ref"] is not None
            assert _clips(approved_ws["timeline"], "video") == []
            selection_input = _selection_job_input(app, queued["job_id"])
            assert selection_input["base_timeline_ref"] == approved_ws["timeline_ref"]
            revision_before_read = approved_ws["project"]["project_revision"]
            jobs_before_read = len(approved_ws["jobs"])

            # Opening the editor is read-only: it returns the existing empty rev1.
            opened = _timeline_get(client, project_id)
            assert opened["migrated"] is False
            assert opened["timeline"]["revision"] == 1
            assert _clips(opened["timeline"], "video") == []
            opened_ws = _workspace(client, project_id)
            assert opened_ws["project"]["project_revision"] == revision_before_read
            assert len(opened_ws["jobs"]) == jobs_before_read

            # Approval replay after opening the editor stays 200/idempotent and
            # does not recapture a new base or create another Job.
            replay_before = _approve_raw(client, project_id, "creation")
            assert replay_before.status_code == 200, replay_before.text
            ws_after_replay = _workspace(client, project_id)
            assert len(ws_after_replay["jobs"]) == jobs_before_read
            assert ws_after_replay["project"]["project_revision"] == revision_before_read
            assert [job["job_id"] for job in _selection_jobs(ws_after_replay)] == [queued["job_id"]]
            assert provider.calls == (1, 0)

            # The selection now actually runs (analysis + ASR exactly once each).
            assert worker.run_once() is True
            ws_after_selection = _workspace(client, project_id)
            selection = _job(ws_after_selection, queued["job_id"])
            assert selection["status"] == "waiting_approval", json.dumps(selection, ensure_ascii=False)
            assert provider.calls == (2, 1)
            timeline = ws_after_selection["timeline"]
            assert timeline["revision"] == 2
            videos = _clips(timeline, "video")
            assert len(videos) == 1
            assert (videos[0]["source_in"], videos[0]["source_out"], videos[0]["duration_us"]) == (
                0, 1_000_000, 1_000_000,
            )
            subtitles = _clips(timeline, "subtitle")
            assert len(subtitles) == 1 and subtitles[0]["text"] == "Test dialogue"
            assert ws_after_selection["edit_plan_ref"] is not None
            assert ws_after_selection["workflow_stage"] == "cut_review"
            assert timeline["metadata"]["warnings"] == []

            # Replaying the approval after selection completed stays idempotent.
            replay_after = _approve_raw(client, project_id, "creation")
            assert replay_after.status_code == 200, replay_after.text
            ws_after_replay = _workspace(client, project_id)
            assert ws_after_replay["jobs"] == ws_after_selection["jobs"]
            assert ws_after_replay["project"] == ws_after_selection["project"]
            assert ws_after_replay["timeline"] == timeline
            assert provider.calls == (2, 1)


def test_f02_manual_edit_before_selection_rejects_attempt_and_retry_without_provider_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with Provider() as provider:
        app, client, worker, project_id, queued = _prepare_queued_selection(
            tmp_path, monkeypatch, provider, "SelectionManualEarly",
        )
        with client:
            asset = _workspace(client, project_id)["assets"][0]
            timeline = _timeline_get(client, project_id)
            edited = client.post(
                f"/api/projects/{project_id}/commands",
                json={
                    "timeline_id": timeline["timeline"]["id"],
                    "expected_revision": timeline["timeline"]["revision"],
                    "idempotency_key": "manual-before-selection",
                    "commands": [{
                        "type": "add_clip", "track_id": "video-v1",
                        "asset_id": asset["asset_id"],
                    }],
                },
                headers=_csrf(client),
            )
            assert edited.status_code == 200, edited.text
            edited_timeline = edited.json()["timeline"]
            assert edited_timeline["revision"] == 2
            assert len(_clips(edited_timeline, "video")) == 1
            calls_before = provider.calls
            assert calls_before == (1, 0)

            assert worker.run_once() is True
            workspace = _workspace(client, project_id)
            failed = _job(workspace, queued["job_id"])
            assert failed["status"] == "failed", failed
            assert failed["error_code"] == "timeline_conflict"
            assert provider.calls == calls_before

            retry = client.post(
                f"/api/projects/{project_id}/jobs/{queued['job_id']}/retry",
                json={
                    "expected_revision": workspace["project"]["project_revision"],
                    "idempotency_key": "retry-conflicting-selection",
                },
                headers=_csrf(client),
            )
            assert retry.status_code == 201, retry.text
            retried_id = retry.json()["job_id"]
            assert retry.json()["retry_of_job_id"] == queued["job_id"]
            assert worker.run_once() is True
            workspace = _workspace(client, project_id)
            retried = _job(workspace, retried_id)
            assert retried["status"] == "failed" and retried["error_code"] == "timeline_conflict", retried
            assert provider.calls == calls_before

            # Manual edit survives both attempts; no edit plan/timeline overwrite.
            final = _workspace(client, project_id)
            assert final["timeline"] == edited_timeline
            assert final["edit_plan_ref"] is None
            docs = _doc_counts(app, project_id)
            assert docs.get("edit_plan", 0) == 0
            assert docs.get("timeline_command", 0) == 1

            # Replaying the approval after a manual edit must not capture the new
            # timeline revision nor raise idempotency_conflict for the queued job.
            replay = _approve_raw(client, project_id, "creation")
            assert replay.status_code == 200, replay.text
            after_replay = _workspace(client, project_id)
            assert len(_selection_jobs(after_replay)) == 2
            assert _job(after_replay, queued["job_id"])["error_code"] == "timeline_conflict"
            assert _job(after_replay, retried_id)["error_code"] == "timeline_conflict"
            assert after_replay["timeline"] == edited_timeline
            assert provider.calls == calls_before


def test_f02_manual_edit_during_model_call_blocks_asr_before_it_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with Provider() as provider:
        app, client, worker, project_id, queued = _prepare_queued_selection(
            tmp_path, monkeypatch, provider, "SelectionManualDuringModel",
        )
        with client:
            provider.analysis_started = threading.Event()
            provider.analysis_release = threading.Event()
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(worker.run_once)
                try:
                    assert provider.analysis_started.wait(timeout=15), "selection model call never started"
                    assert provider.calls == (2, 0)
                    asset = _workspace(client, project_id)["assets"][0]
                    timeline = _timeline_get(client, project_id)
                    edited = client.post(
                        f"/api/projects/{project_id}/commands",
                        json={
                            "timeline_id": timeline["timeline"]["id"],
                            "expected_revision": timeline["timeline"]["revision"],
                            "idempotency_key": "manual-during-selection-model",
                            "commands": [{
                                "type": "add_clip", "track_id": "video-v1",
                                "asset_id": asset["asset_id"],
                            }],
                        },
                        headers=_csrf(client),
                    )
                    assert edited.status_code == 200, edited.text
                    edited_timeline = edited.json()["timeline"]
                    provider.analysis_release.set()
                    assert future.result(timeout=30) is True
                finally:
                    provider.analysis_release.set()

            workspace = _workspace(client, project_id)
            failed = _job(workspace, queued["job_id"])
            assert failed["status"] == "failed" and failed["error_code"] == "timeline_conflict", failed
            # Analysis was already in flight (unavoidable), but ASR must never start.
            assert provider.calls == (2, 0)
            assert workspace["timeline"] == edited_timeline
            assert workspace["edit_plan_ref"] is None
            assert _doc_counts(app, project_id).get("edit_plan", 0) == 0


# ---------------------------------------------------------------------------
# F-03: ASR caption validation, discard warnings, no "None"/internal_error
# ---------------------------------------------------------------------------


def test_f03_asr_rows_are_validated_and_invalid_rows_discarded_with_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with Provider() as provider:
        app, client, worker, project_id, queued = _prepare_queued_selection(
            tmp_path, monkeypatch, provider, "SelectionASRMixed",
        )
        with client:
            provider.asr_sentences = [
                {"begin_time": 100, "end_time": 400, "text": "  Valid   line  ", "sentence_end": True},
                {"begin_time": 0, "end_time": 100, "text": None, "sentence_end": True},
                {"begin_time": 0, "end_time": 100, "text": "", "sentence_end": True},
                {"begin_time": 0, "end_time": 100, "text": "  \n\t ", "sentence_end": True},
                {"begin_time": 0, "end_time": 100, "text": 123, "sentence_end": True},
                {"begin_time": 0, "end_time": 100, "text": "bad\x00line", "sentence_end": True},
                {"begin_time": 0, "end_time": 100, "text": "x" * 251, "sentence_end": True},
                {"begin_time": 1500, "end_time": 2000, "text": "Too late", "sentence_end": True},
                {"begin_time": 500, "end_time": 900, "text": "Second line", "sentence_end": True},
            ]
            assert worker.run_once() is True
            workspace = _workspace(client, project_id)
            selection = _job(workspace, queued["job_id"])
            assert selection["status"] == "waiting_approval", json.dumps(selection, ensure_ascii=False)
            assert provider.calls == (2, 1)
            timeline = workspace["timeline"]
            assert timeline["revision"] == 2
            subtitles = _clips(timeline, "subtitle")
            assert [clip["text"] for clip in subtitles] == ["Valid line", "Second line"]
            assert all(clip["text"] != "None" for clip in subtitles)
            first, second = subtitles
            assert (
                first["source_in"], first["source_out"], first["timeline_start"], first["duration_us"],
            ) == (100_000, 400_000, 100_000, 300_000)
            assert (
                second["source_in"], second["source_out"], second["timeline_start"], second["duration_us"],
            ) == (500_000, 900_000, 500_000, 400_000)
            warnings = timeline["metadata"]["warnings"]
            assert any("已跳过 7 条无效字幕" in warning for warning in warnings), warnings
            assert workspace["edit_plan_ref"] is not None
            assert workspace["workflow_stage"] == "cut_review"
            assert _doc_counts(app, project_id).get("edit_plan", 0) == 1


def test_f03_caption_validation_covers_source_type_and_time_ranges(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with Provider() as provider:
        app, client, worker, project_id, queued = _prepare_queued_selection(
            tmp_path, monkeypatch, provider, "SelectionASRSources",
        )
        with client:
            import core.transcription as transcription_module

            def fake_transcribe(*_args: Any, **_kwargs: Any) -> tuple[list[dict[str, Any]], tuple[str, ...]]:
                return [
                    {"source_id": "video_01", "start": 0.1, "end": 0.4, "text": "Kept cue"},
                    {"source_id": "video_99", "start": 0.1, "end": 0.4, "text": "Unknown source"},
                    {"source_id": "video_01", "start": -1, "end": 0.4, "text": "Negative start"},
                    {"source_id": "video_01", "start": 0.1, "end": 5.0, "text": "Too long range"},
                    {"source_id": "video_01", "start": 0.1, "end": 0.4, "text": None},
                    {"source_id": "video_01", "start": 0.1, "end": 0.4, "text": "bad\x00text"},
                ], ("ASR partial warning",)

            monkeypatch.setattr(transcription_module, "transcribe_selected", fake_transcribe)
            assert worker.run_once() is True
            workspace = _workspace(client, project_id)
            selection = _job(workspace, queued["job_id"])
            assert selection["status"] == "waiting_approval", json.dumps(selection, ensure_ascii=False)
            # Analysis ran once for selection; monkeypatched ASR made no HTTP call.
            assert provider.calls == (2, 0)
            timeline = workspace["timeline"]
            assert [clip["text"] for clip in _clips(timeline, "subtitle")] == ["Kept cue"]
            warnings = timeline["metadata"]["warnings"]
            assert "ASR partial warning" in warnings
            assert any("已跳过 5 条无效字幕" in warning for warning in warnings), warnings
            assert workspace["edit_plan_ref"] is not None
            assert _doc_counts(app, project_id).get("edit_plan", 0) == 1


# ---------------------------------------------------------------------------
# F-01 upgrade boundary: pre-fix queued/interrupted jobs without a base ref
# ---------------------------------------------------------------------------


def _downgrade_to_pre_fix_selection_job(
    app: Any, project_id: str, job_id: str, base_style: str,
) -> dict[str, Any]:
    """Rewrite a fixture job/state to the pre-upgrade frozen shape (no Timeline)."""
    with app.state.database.read() as connection:
        row = connection.execute(
            "SELECT input_json FROM jobs WHERE job_id = ?", (job_id,),
        ).fetchone()
    old_input = json.loads(row["input_json"])
    if base_style == "missing":
        old_input.pop("base_timeline_ref", None)
    else:
        old_input["base_timeline_ref"] = None
    digest = app.state.job_service.input_digest("selection", old_input)
    with app.state.database.write(immediate=True) as connection:
        project = connection.execute(
            "SELECT * FROM projects WHERE project_id = ?", (project_id,),
        ).fetchone()
        state = json.loads(project["state_json"])
        state.pop("active_timeline_ref", None)
        state.pop("active_timeline_id", None)
        state["selection_job_id"] = job_id
        state["selection_input_hash"] = digest
        connection.execute(
            "UPDATE projects SET state_json = ? WHERE project_id = ?",
            (json.dumps(state, ensure_ascii=False), project_id),
        )
        connection.execute(
            "UPDATE jobs SET input_json = ?, input_hash = ?, request_hash = ? "
            "WHERE job_id = ?",
            (json.dumps(old_input, ensure_ascii=False), digest, digest, job_id),
        )
        connection.execute(
            "DELETE FROM project_documents WHERE project_id = ? "
            "AND kind IN ('timeline', 'timeline_command')", (project_id,),
        )
    return old_input


def _mark_job_terminal(app: Any, job_id: str, status: str) -> None:
    now = _now_text()
    error_code = "timeline_conflict" if status == "failed" else status
    message = "选段期间Timeline已有手动修改，旧结果未覆盖" if status == "failed" else "任务已中断"
    with app.state.database.write(immediate=True) as connection:
        connection.execute(
            "UPDATE jobs SET status = ?, error_code = ?, error_message = ?, "
            "finished_at = ?, lease_owner = NULL, lease_expires_at = NULL, "
            "heartbeat_at = NULL, updated_at = ? WHERE job_id = ?",
            (status, error_code, message, now, now, job_id),
        )


@pytest.mark.parametrize("base_style", ["missing", "null"])
def test_f01_pre_fix_queued_selection_without_base_recovers_after_readonly_init(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, base_style: str,
) -> None:
    with Provider() as provider:
        app, client, worker, project_id, queued = _prepare_queued_selection(
            tmp_path, monkeypatch, provider, f"SelectionLegacyQueued{base_style}",
        )
        with client:
            _downgrade_to_pre_fix_selection_job(app, project_id, queued["job_id"], base_style)
            opened = _timeline_get(client, project_id)
            assert opened["migrated"] is False
            assert opened["timeline"]["revision"] == 1
            assert _clips(opened["timeline"], "video") == []
            workspace = _workspace(client, project_id)
            assert workspace["timeline_ref"]["revision"] == 1
            assert provider.calls == (1, 0)

            assert worker.run_once() is True
            workspace = _workspace(client, project_id)
            selection = _job(workspace, queued["job_id"])
            assert selection["status"] == "waiting_approval", json.dumps(selection, ensure_ascii=False)
            assert provider.calls == (2, 1)
            timeline = workspace["timeline"]
            assert timeline["revision"] == 2
            assert len(_clips(timeline, "video")) == 1
            subtitles = _clips(timeline, "subtitle")
            assert len(subtitles) == 1 and subtitles[0]["text"] == "Test dialogue"
            assert workspace["edit_plan_ref"] is not None

            # Replaying the original pre-fix approval stays idempotent too.
            replay = _approve_raw(client, project_id, "creation")
            assert replay.status_code == 200, replay.text
            after_replay = _workspace(client, project_id)
            assert after_replay["jobs"] == workspace["jobs"]
            assert after_replay["project"] == workspace["project"]
            assert after_replay["timeline"] == timeline
            assert provider.calls == (2, 1)


@pytest.mark.parametrize(
    ("job_status", "base_style"),
    [("failed", "missing"), ("interrupted", "null")],
)
def test_f01_retry_of_pre_fix_terminal_selection_recovers_after_readonly_init(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    job_status: str, base_style: str,
) -> None:
    with Provider() as provider:
        app, client, worker, project_id, queued = _prepare_queued_selection(
            tmp_path, monkeypatch, provider, f"SelectionLegacy{job_status}{base_style}",
        )
        with client:
            _downgrade_to_pre_fix_selection_job(app, project_id, queued["job_id"], base_style)
            _mark_job_terminal(app, queued["job_id"], job_status)
            opened = _timeline_get(client, project_id)
            assert opened["timeline"]["revision"] == 1
            assert _clips(opened["timeline"], "video") == []
            assert provider.calls == (1, 0)

            workspace = _workspace(client, project_id)
            retry = client.post(
                f"/api/projects/{project_id}/jobs/{queued['job_id']}/retry",
                json={
                    "expected_revision": workspace["project"]["project_revision"],
                    "idempotency_key": f"retry-legacy-{job_status}",
                },
                headers=_csrf(client),
            )
            assert retry.status_code == 201, retry.text
            retried = retry.json()
            assert retried["status"] == "queued"
            assert retried["retry_of_job_id"] == queued["job_id"]
            retried_input = _selection_job_input(app, retried["job_id"])
            if base_style == "missing":
                assert "base_timeline_ref" not in retried_input
            else:
                assert retried_input["base_timeline_ref"] is None
            assert _job(_workspace(client, project_id), queued["job_id"])["status"] == job_status
            assert provider.calls == (1, 0)

            assert worker.run_once() is True
            workspace = _workspace(client, project_id)
            completed = _job(workspace, retried["job_id"])
            assert completed["status"] == "waiting_approval", json.dumps(completed, ensure_ascii=False)
            assert provider.calls == (2, 1)
            timeline = workspace["timeline"]
            assert timeline["revision"] == 2
            assert len(_clips(timeline, "video")) == 1
            assert _clips(timeline, "subtitle")[0]["text"] == "Test dialogue"
            assert workspace["edit_plan_ref"] is not None
            assert _job(workspace, queued["job_id"])["status"] == job_status


def test_f01_manual_edit_then_delete_empty_rev_cannot_bypass_selection_conflict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with Provider() as provider:
        app, client, worker, project_id, queued = _prepare_queued_selection(
            tmp_path, monkeypatch, provider, "SelectionLegacyManualThenEmpty",
        )
        with client:
            _downgrade_to_pre_fix_selection_job(app, project_id, queued["job_id"], "missing")
            opened = _timeline_get(client, project_id)
            asset = _workspace(client, project_id)["assets"][0]
            added = client.post(
                f"/api/projects/{project_id}/commands",
                json={
                    "timeline_id": opened["timeline"]["id"],
                    "expected_revision": opened["timeline"]["revision"],
                    "idempotency_key": "legacy-manual-add",
                    "commands": [{
                        "type": "add_clip", "track_id": "video-v1",
                        "asset_id": asset["asset_id"],
                    }],
                },
                headers=_csrf(client),
            )
            assert added.status_code == 200, added.text
            added_timeline = added.json()["timeline"]
            video_id = _clips(added_timeline, "video")[0]["id"]
            deleted = client.post(
                f"/api/projects/{project_id}/commands",
                json={
                    "timeline_id": added_timeline["id"],
                    "expected_revision": added_timeline["revision"],
                    "idempotency_key": "legacy-manual-delete",
                    "commands": [{"type": "delete_clip", "clip_id": video_id}],
                },
                headers=_csrf(client),
            )
            assert deleted.status_code == 200, deleted.text
            emptied = deleted.json()["timeline"]
            assert emptied["revision"] == 3
            assert _clips(emptied, "video") == []
            assert provider.calls == (1, 0)

            assert worker.run_once() is True
            workspace = _workspace(client, project_id)
            failed = _job(workspace, queued["job_id"])
            assert failed["status"] == "failed" and failed["error_code"] == "timeline_conflict", failed
            assert provider.calls == (1, 0)
            assert workspace["timeline"] == emptied
            assert workspace["edit_plan_ref"] is None
            docs = _doc_counts(app, project_id)
            assert docs.get("edit_plan", 0) == 0
            assert docs.get("timeline_command", 0) == 2

            retry = client.post(
                f"/api/projects/{project_id}/jobs/{queued['job_id']}/retry",
                json={
                    "expected_revision": workspace["project"]["project_revision"],
                    "idempotency_key": "legacy-manual-delete-retry",
                },
                headers=_csrf(client),
            )
            assert retry.status_code == 201, retry.text
            assert worker.run_once() is True
            workspace = _workspace(client, project_id)
            retried = _job(workspace, retry.json()["job_id"])
            assert retried["status"] == "failed" and retried["error_code"] == "timeline_conflict", retried
            assert provider.calls == (1, 0)
            assert workspace["timeline"] == emptied
            assert workspace["edit_plan_ref"] is None
