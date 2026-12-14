"""DU-03 local-provider + real FastAPI/SQLite/FFmpeg engineering workflow tests.

These are deterministic offline substitutes, not current Qwen/ASR acceptance.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from core.workspace import Workspace
from server.app import CSRF_COOKIE, create_app

PASSWORD = "Correct-horse-12345"
ORIGIN = "http://testserver"


class Provider:
    def __init__(self) -> None:
        self.analysis_calls = 0
        self.asr_calls = 0
        self.analysis_failures = 0
        self.analysis_started: threading.Event | None = None
        self.analysis_release: threading.Event | None = None
        self.analysis_payloads: list[dict[str, Any]] = []
        self.assessment_steps: list[dict[str, Any]] | None = None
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
                        "output": {"sentences": [{
                            "begin_time": 0,
                            "end_time": 900,
                            "text": "Test dialogue",
                            "sentence_end": True,
                        }]},
                        "usage": {"input_tokens": 5},
                    }
                else:
                    provider.analysis_calls += 1
                    provider.analysis_payloads.append(payload)
                    if provider.analysis_failures > 0:
                        provider.analysis_failures -= 1
                        body = b'{"error":"injected provider failure"}'
                        self.send_response(500)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
                    if provider.analysis_release is not None:
                        assert provider.analysis_started is not None
                        provider.analysis_started.set()
                        if not provider.analysis_release.wait(timeout=10):
                            body = b'{"error":"injected provider timeout"}'
                            self.send_response(500)
                            self.send_header("Content-Type", "application/json")
                            self.send_header("Content-Length", str(len(body)))
                            self.end_headers()
                            self.wfile.write(body)
                            return
                    text = json.dumps(payload, ensure_ascii=False)
                    if "只根据已确认的创作计划" in text:
                        content = {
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
                            "steps": provider.assessment_steps or [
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


def _client(app: Any) -> TestClient:
    return TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)


def _csrf(client: TestClient) -> dict[str, str]:
    token = client.cookies.get(CSRF_COOKIE)
    assert token
    return {"Origin": ORIGIN, "X-CSRF-Token": token}


def _register(client: TestClient, username: str) -> None:
    response = client.post(
        "/api/auth/register",
        json={"username": username, "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 201, response.text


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
        data_dir=tmp_path / "workflow-data",
        secure_cookies=False,
    )


def _worker(app: Any) -> Any:
    from server.worker import Worker
    return Worker(
        app.state.settings,
        app.state.database,
        app.state.project_service,
        app.state.analysis_service.handlers(),
    )


def _create_project(client: TestClient, name: str = "Workflow") -> dict[str, Any]:
    response = client.post(
        "/api/projects",
        json={"name": name, "start_mode": "assets", "idempotency_key": name},
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _upload(
    client: TestClient,
    project_id: str,
    video: Path,
    *,
    expected_revision: int = 1,
    media_type: str = "video",
    key: str = "video-1",
) -> dict[str, Any]:
    response = client.post(
        f"/api/projects/{project_id}/assets",
        data={
            "expected_revision": str(expected_revision),
            "idempotency_key": key,
            "media_type": media_type,
        },
        files={"file": (
            video.name,
            video.read_bytes(),
            "audio/wav" if media_type == "audio" else "video/mp4",
        )},
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _workspace(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}/workspace")
    assert response.status_code == 200, response.text
    return response.json()


def _create_assessment(
    client: TestClient,
    project_id: str,
    asset_id: str | list[str],
    *,
    key: str,
    mode: str,
    target_us: int = 1_000_000,
    goal: str = "完整展示测试事件",
    prompt: str | None = None,
    skill_id: str = "campus",
    subtitles: bool = False,
    music_asset_id: str | None = None,
    fade: bool = False,
) -> dict[str, Any]:
    current = _workspace(client, project_id)["project"]
    response = client.post(
        f"/api/projects/{project_id}/assessment-jobs",
        json={
            "asset_ids": [asset_id] if isinstance(asset_id, str) else asset_id,
            "goal": goal,
            "target_duration_us": target_us,
            "prompt": prompt,
            "skill_id": skill_id,
            "mode": mode,
            "render_options": {
                "subtitles": subtitles,
                "keep_original": True,
                "fade": fade,
                "music_asset_id": music_asset_id,
            },
            "expected_revision": current["project_revision"],
            "idempotency_key": key,
        },
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _approve(
    client: TestClient,
    project_id: str,
    milestone: str,
    *,
    expected_status: int = 200,
) -> dict[str, Any]:
    workspace = _workspace(client, project_id)
    ref = workspace["creation_plan_ref"] if milestone == "creation" else workspace["edit_plan_ref"]
    assert ref, json.dumps(workspace["jobs"], ensure_ascii=False)
    response = client.post(
        f"/api/projects/{project_id}/plan-approvals",
        json={
            "milestone": milestone,
            "plan_revision": ref["revision"],
            "plan_hash": ref["hash"],
            "expected_revision": workspace["project"]["project_revision"],
        },
        headers=_csrf(client),
    )
    assert response.status_code == expected_status, response.text
    return response.json()


def _retry(
    client: TestClient, project_id: str, job_id: str, key: str,
) -> dict[str, Any]:
    workspace = _workspace(client, project_id)
    response = client.post(
        f"/api/projects/{project_id}/jobs/{job_id}/retry",
        json={
            "expected_revision": workspace["project"]["project_revision"],
            "idempotency_key": key,
        },
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _assert_valid_download(client: TestClient, artifact: dict[str, Any]) -> None:
    response = client.get(artifact["download_url"])
    assert response.status_code == 200, response.text
    assert hashlib.sha256(response.content).hexdigest() == artifact["content_hash"]
    assert len(response.content) == artifact["size_bytes"]
    partial = client.get(artifact["download_url"], headers={"Range": "bytes=0-99"})
    assert partial.status_code == 206
    assert partial.content == response.content[:100]


def test_collaborative_real_api_local_provider_ffmpeg_cache_and_failure_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "input.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client, _client(app) as other:
            _register(client, "WorkflowOwner")
            project = _create_project(client)
            asset = _upload(client, project["project_id"], video)
            first = _create_assessment(
                client,
                project["project_id"],
                asset["asset_id"],
                key="assessment-1",
                mode="collaborative",
                subtitles=True,
            )
            assert worker.run_once() is True
            assert first["job"]["status"] == "queued"
            workspace = _workspace(client, project["project_id"])
            assessment = workspace["jobs"][0]
            assert assessment["status"] == "waiting_approval"
            assert assessment["result"]["provider_calls"] == 1
            assert workspace["creation_plan"]["summary"]
            _approve(client, project["project_id"], "creation")
            assert worker.run_once() is True
            workspace = _workspace(client, project["project_id"])
            selection = next(job for job in workspace["jobs"] if job["type"] == "selection")
            assert selection["status"] == "waiting_approval", (
                selection["error_code"], selection["error_message"],
            )
            assert workspace["edit_plan"]["clips"][0]["reason"]
            _approve(client, project["project_id"], "cut")
            assert worker.run_once() is True
            workspace = _workspace(client, project["project_id"])
            artifact = workspace["artifacts"][0]
            assert artifact["status"] == "ready" and artifact["current"] is True
            assert workspace["last_success_artifact_id"] == artifact["artifact_id"]
            assert provider.analysis_calls == 2 and provider.asr_calls == 1
            _assert_valid_download(client, artifact)

            # Reopening identical analysis uses the persisted parsed plan, no HTTP call.
            cached = _create_assessment(
                client,
                project["project_id"],
                asset["asset_id"],
                key="assessment-cached",
                mode="collaborative",
                subtitles=True,
            )
            assert worker.run_once() is True
            assert cached["job"]["job_id"] != assessment["job_id"]
            cached_job = next(
                job for job in _workspace(client, project["project_id"])["jobs"]
                if job["job_id"] == cached["job"]["job_id"]
            )
            assert cached_job["result"]["cached"] is True
            assert cached_job["result"]["provider_calls"] == 0
            assert provider.analysis_calls == 2

            # A new goal creates a new plan.  Inject a render failure and ensure the
            # old ready Artifact remains the current downloadable success.
            _create_assessment(
                client,
                project["project_id"],
                asset["asset_id"],
                key="assessment-new-goal",
                mode="collaborative",
                goal="新版本渲染失败时保留旧成片",
            )
            assert worker.run_once() is True
            _approve(client, project["project_id"], "creation")
            assert worker.run_once() is True
            _approve(client, project["project_id"], "cut")
            original_render = Workspace.render

            def fail_render(*_args: Any, **_kwargs: Any) -> Any:
                raise RuntimeError("injected render failure")

            monkeypatch.setattr(Workspace, "render", fail_render)
            assert worker.run_once() is True
            monkeypatch.setattr(Workspace, "render", original_render)
            failed_workspace = _workspace(client, project["project_id"])
            failed = next(
                job for job in failed_workspace["jobs"]
                if job["type"] == "render" and job["status"] == "failed"
            )
            assert failed["error_code"] == "internal_error"
            assert failed_workspace["last_success_artifact_id"] == artifact["artifact_id"]
            _assert_valid_download(client, artifact)
            assert len(failed_workspace["artifacts"]) == 1

            retry = client.post(
                f"/api/projects/{project['project_id']}/jobs/{failed['job_id']}/retry",
                json={
                    "expected_revision": failed_workspace["project"]["project_revision"],
                    "idempotency_key": "retry-render-1",
                },
                headers=_csrf(client),
            )
            assert retry.status_code == 201, retry.text
            assert retry.json()["attempt"] == 2
            assert worker.run_once() is True
            final = _workspace(client, project["project_id"])
            assert len(final["artifacts"]) == 2
            assert final["artifacts"][0]["current"] is True
            _assert_valid_download(client, artifact)

            _register(other, "OtherWorkflowUser")
            assert other.get(f"/api/projects/{project['project_id']}/workspace").status_code == 404
            assert other.get(f"/api/projects/{project['project_id']}/jobs/{assessment['job_id']}").status_code == 404
            assert other.get(artifact["download_url"]).status_code == 404
        assert video.exists()


def test_auto_mode_uses_server_side_approvals_without_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "auto.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "AutoOwner")
            project = _create_project(client, "Auto")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="auto-assessment", mode="auto",
            )
            assert worker.run_once() and worker.run_once() and worker.run_once()
            workspace = _workspace(client, project["project_id"])
            assert workspace["workflow_stage"] == "complete"
            assert len(workspace["artifacts"]) == 1
            assert all(job["status"] == "succeeded" for job in workspace["jobs"])
            with app.state.database.read() as connection:
                approvals = connection.execute(
                    "SELECT milestone, automatic FROM plan_approvals ORDER BY milestone"
                ).fetchall()
            assert [row["milestone"] for row in approvals] == ["creation", "cut"]
            assert all(row["automatic"] == 1 for row in approvals)
            assert provider.analysis_calls == 2


def test_fine_mode_requires_preference_before_cut_and_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "fine.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "FineOwner")
            project = _create_project(client, "Fine")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="fine-assessment", mode="fine", target_us=10_000_000,
            )
            assert worker.run_once() is True
            _approve(client, project["project_id"], "creation")
            assert worker.run_once() is True
            workspace = _workspace(client, project["project_id"])
            assert workspace["workflow_stage"] == "preference_review", workspace["jobs"]
            assert workspace["edit_plan"]["preferences"][0]["code"] == "TARGET_DURATION"
            _approve(client, project["project_id"], "cut", expected_status=409)
            assert not any(
                job["type"] == "render" for job in _workspace(client, project["project_id"])["jobs"]
            )
            _approve(client, project["project_id"], "preference")
            _approve(client, project["project_id"], "cut")
            assert worker.run_once() is True
            assert _workspace(client, project["project_id"])["artifacts"][0]["current"] is True


def test_s2_gap_pickup_traceability_and_scoped_cache_invalidation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    interview = _make_video(tmp_path / "01-interview.mp4", duration=1)
    venue = _make_video(tmp_path / "02-venue.mp4", duration=2)
    pickup = _make_video(tmp_path / "03-pickup.mp4", duration=3)
    with Provider() as provider:
        provider.assessment_steps = [
            {
                "node": "开场交代", "source_ids": ["video_01"],
                "evidence": "采访介绍背景", "action": "", "purpose": "", "fallback": "",
            },
            {
                "node": "活动经过", "source_ids": [], "evidence": "",
                "action": "补拍机器人抓取与搬运动作近景及同期声",
                "purpose": "展示实际操作过程", "fallback": "使用场馆与采访作为降级说明",
            },
            {
                "node": "结果或收尾", "source_ids": ["video_02"],
                "evidence": "场馆画面交代环境", "action": "", "purpose": "", "fallback": "",
            },
        ]
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "S2-gap-pickup")
            project = _create_project(client, "S2GapPickup")
            first = _upload(client, project["project_id"], interview, key="s2-interview")
            second = _upload(
                client, project["project_id"], venue, expected_revision=2, key="s2-venue",
            )
            _create_assessment(
                client, project["project_id"], [first["asset_id"], second["asset_id"]],
                key="s2-assessment-gap", mode="collaborative", target_us=3_000_000,
                goal="三秒合成小样的缺口与补拍验证",
            )
            assert worker.run_once() is True
            gap_workspace = _workspace(client, project["project_id"])
            gap_plan = gap_workspace["creation_plan"]
            gap = gap_plan["steps"][1]
            assert gap["source_ids"] == [] and gap["evidence"] == ""
            assert "抓取与搬运" in gap["action"] and gap["purpose"] and gap["fallback"]
            assert gap_plan["asset_bindings"] == [
                {
                    "source_id": "video_01", "asset_id": first["asset_id"],
                    "content_hash": first["content_hash"],
                },
                {
                    "source_id": "video_02", "asset_id": second["asset_id"],
                    "content_hash": second["content_hash"],
                },
            ]
            with app.state.database.read() as connection:
                before = connection.execute(
                    "SELECT asset_id, content_hash, storage_key FROM assets "
                    "WHERE project_id = ? ORDER BY created_at, asset_id", (project["project_id"],),
                ).fetchall()
                before_rows = [tuple(row) for row in before]

            provider.assessment_steps = [
                {
                    "node": "开场交代", "source_ids": ["video_01"],
                    "evidence": "采访介绍背景", "action": "", "purpose": "", "fallback": "",
                },
                {
                    "node": "活动经过", "source_ids": ["video_03"],
                    "evidence": "补拍视频可见抓取与搬运动作",
                    "action": "", "purpose": "", "fallback": "",
                },
                {
                    "node": "结果或收尾", "source_ids": ["video_02"],
                    "evidence": "场馆画面交代环境", "action": "", "purpose": "", "fallback": "",
                },
            ]
            third = _upload(
                client, project["project_id"], pickup,
                expected_revision=_workspace(client, project["project_id"])["project"]["project_revision"],
                key="s2-pickup",
            )
            _create_assessment(
                client, project["project_id"],
                [first["asset_id"], second["asset_id"], third["asset_id"]],
                key="s2-assessment-pickup", mode="collaborative", target_us=3_000_000,
                goal="三秒合成小样的缺口与补拍验证",
            )
            assert worker.run_once() is True
            covered_workspace = _workspace(client, project["project_id"])
            covered_plan = covered_workspace["creation_plan"]
            assert covered_plan["revision"] > gap_plan["revision"]
            assert covered_plan["steps"][1]["source_ids"] == ["video_03"]
            binding = next(
                row for row in covered_plan["asset_bindings"] if row["source_id"] == "video_03"
            )
            assert binding["asset_id"] == third["asset_id"]
            assert binding["content_hash"] == third["content_hash"]
            with app.state.database.read() as connection:
                after = [tuple(row) for row in connection.execute(
                    "SELECT asset_id, content_hash, storage_key FROM assets "
                    "WHERE project_id = ? ORDER BY created_at, asset_id", (project["project_id"],),
                ).fetchall()]
                assert after[:2] == before_rows
                assert connection.execute(
                    "SELECT COUNT(*) FROM analysis_cache WHERE project_id = ? AND status = 'ready'",
                    (project["project_id"],),
                ).fetchone()[0] == 2
            assert provider.analysis_calls == 2

            old_approval = client.post(
                f"/api/projects/{project['project_id']}/plan-approvals",
                json={
                    "milestone": "creation",
                    "plan_revision": gap_workspace["creation_plan_ref"]["revision"],
                    "plan_hash": gap_workspace["creation_plan_ref"]["hash"],
                    "expected_revision": covered_workspace["project"]["project_revision"],
                },
                headers=_csrf(client),
            )
            assert old_approval.status_code == 409
            assert old_approval.json()["code"] == "stale_plan"

            _approve(client, project["project_id"], "creation")
            selection = next(
                job for job in _workspace(client, project["project_id"])["jobs"]
                if job["type"] == "selection" and job["status"] == "queued"
            )
            cancelled = client.post(
                f"/api/projects/{project['project_id']}/jobs/{selection['job_id']}/cancel",
                headers=_csrf(client),
            )
            assert cancelled.status_code == 200
            assert cancelled.json()["status"] == "cancelled"

            _create_assessment(
                client, project["project_id"],
                [first["asset_id"], second["asset_id"], third["asset_id"]],
                key="s2-assessment-pickup-cached", mode="collaborative", target_us=3_000_000,
                goal="三秒合成小样的缺口与补拍验证",
            )
            assert worker.run_once() is True
            cached = _workspace(client, project["project_id"])["jobs"][-1]
            assert cached["result"]["cached"] is True
            assert cached["result"]["provider_calls"] == 0
            assert provider.analysis_calls == 2
        assert interview.exists() and venue.exists() and pickup.exists()


def test_s2_assessment_rejects_fabricated_evidence_for_missing_footage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "fabricated-gap.mp4")
    with Provider() as provider:
        provider.assessment_steps = [
            {
                "node": "开场交代", "source_ids": ["video_01"],
                "evidence": "可见场地", "action": "", "purpose": "", "fallback": "",
            },
            {
                "node": "活动经过", "source_ids": [],
                "evidence": "已拍到机器人抓取近景",
                "action": "补拍抓取近景", "purpose": "展示动作", "fallback": "用场馆降级",
            },
            {
                "node": "结果或收尾", "source_ids": ["video_01"],
                "evidence": "可见结果", "action": "", "purpose": "", "fallback": "",
            },
        ]
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "S2-fabricated-gap")
            project = _create_project(client, "S2FabricatedGap")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="s2-fabricated-assessment", mode="collaborative",
            )
            assert worker.run_once() is True
            workspace = _workspace(client, project["project_id"])
            job = workspace["jobs"][0]
            assert job["status"] == "failed" and job["error_code"] == "invalid_assessment"
            assert workspace["creation_plan"] is None and workspace["artifacts"] == []
            with app.state.database.read() as connection:
                assert connection.execute(
                    "SELECT COUNT(*) FROM analysis_cache WHERE project_id = ? AND status = 'ready'",
                    (project["project_id"],),
                ).fetchone()[0] == 0
                assert connection.execute(
                    "SELECT COUNT(*) FROM project_documents WHERE project_id = ? "
                    "AND kind = 'creation_plan'", (project["project_id"],),
                ).fetchone()[0] == 0
        assert video.exists()


@pytest.mark.parametrize("failure_stage", ["assessment", "selection"])
def test_retry_of_waiting_analysis_job_is_completed_by_current_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure_stage: str,
) -> None:
    video = _make_video(tmp_path / f"retry-{failure_stage}.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, f"Retry-{failure_stage}")
            project = _create_project(client, f"Retry-{failure_stage}")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key=f"retry-{failure_stage}-assessment", mode="collaborative",
            )
            if failure_stage == "assessment":
                provider.analysis_failures = 1
            assert worker.run_once() is True
            if failure_stage == "selection":
                _approve(client, project["project_id"], "creation")
                provider.analysis_failures = 1
                assert worker.run_once() is True

            workspace = _workspace(client, project["project_id"])
            failed = next(
                job for job in workspace["jobs"]
                if job["type"] == failure_stage and job["status"] == "failed"
            )
            retried = _retry(
                client, project["project_id"], failed["job_id"], f"retry-{failure_stage}-1",
            )
            assert retried["attempt"] == 2 and retried["retry_of_job_id"] == failed["job_id"]
            assert worker.run_once() is True
            waiting = next(
                job for job in _workspace(client, project["project_id"])["jobs"]
                if job["job_id"] == retried["job_id"]
            )
            assert waiting["status"] == "waiting_approval", json.dumps(waiting)

            milestone = "creation" if failure_stage == "assessment" else "cut"
            _approve(client, project["project_id"], milestone)
            completed = next(
                job for job in _workspace(client, project["project_id"])["jobs"]
                if job["job_id"] == retried["job_id"]
            )
            assert completed["status"] == "succeeded", json.dumps(
                _workspace(client, project["project_id"])["jobs"], ensure_ascii=False,
            )
            assert not any(
                job["status"] == "waiting_approval"
                for job in _workspace(client, project["project_id"])["jobs"]
            )


@pytest.mark.parametrize("stale_type", ["selection", "render"])
def test_new_assessment_immediately_fences_old_selection_and_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stale_type: str,
) -> None:
    video = _make_video(tmp_path / f"stale-{stale_type}.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, f"Stale-{stale_type}")
            project = _create_project(client, f"Stale-{stale_type}")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key=f"stale-{stale_type}-assessment-1", mode="collaborative", goal="旧目标",
            )
            assert worker.run_once() is True
            _approve(client, project["project_id"], "creation")
            if stale_type == "render":
                assert worker.run_once() is True
                _approve(client, project["project_id"], "cut")
            old_job = next(
                job for job in _workspace(client, project["project_id"])["jobs"]
                if job["type"] == stale_type and job["status"] == "queued"
            )

            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key=f"stale-{stale_type}-assessment-2", mode="collaborative", goal="新目标",
            )
            assert worker.run_once() is True
            workspace = _workspace(client, project["project_id"])
            stale = next(job for job in workspace["jobs"] if job["job_id"] == old_job["job_id"])
            assert stale["status"] == "failed" and stale["error_code"] == "stale_job", json.dumps(
                workspace["jobs"], ensure_ascii=False,
            )
            assert workspace["workflow_stage"] == "assess"
            assert workspace["edit_plan"] is None
            assert workspace["artifacts"] == []
            assert worker.run_once() is True
            current = _workspace(client, project["project_id"])
            assert current["goal"] == "新目标"
            assert current["creation_plan"]["goal"] == "新目标"
            assert current["pending_milestone"] == "creation"


@pytest.mark.parametrize("execute_assessment", [False, True])
def test_delete_cancels_queued_or_waiting_job_and_reclaims_only_target_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, execute_assessment: bool,
) -> None:
    video = _make_video(tmp_path / "delete-target.mp4")
    sibling_video = _make_video(tmp_path / "delete-sibling.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, f"Delete-nonrunning-{execute_assessment}")
            project = _create_project(client, "DeleteTarget")
            asset = _upload(client, project["project_id"], video)
            sibling = _create_project(client, "DeleteSibling")
            sibling_asset = _upload(client, sibling["project_id"], sibling_video)
            assessment = _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key=f"delete-assessment-{execute_assessment}", mode="collaborative",
            )["job"]
            if execute_assessment:
                assert worker.run_once() is True
                waiting = next(
                    job for job in _workspace(client, project["project_id"])["jobs"]
                    if job["job_id"] == assessment["job_id"]
                )
                assert waiting["status"] == "waiting_approval"
            with app.state.database.read() as connection:
                storage_key = connection.execute(
                    "SELECT storage_key FROM assets WHERE asset_id = ?", (asset["asset_id"],),
                ).fetchone()[0]
            stored_media = app.state.asset_service.store.resolve(storage_key)
            assert stored_media.is_file()

            current = _workspace(client, project["project_id"])["project"]
            deleted = client.delete(
                f"/api/projects/{project['project_id']}?expected_revision={current['project_revision']}",
                headers=_csrf(client),
            )
            assert deleted.status_code == 204, deleted.text
            assert client.get(f"/api/projects/{project['project_id']}").status_code == 404
            assert client.get(asset["media_url"]).status_code == 404
            assert client.get(sibling_asset["media_url"]).status_code == 200
            assert not stored_media.exists()
            assert video.exists() and sibling_video.exists()
            assert not list(
                app.state.settings.work_root.glob(f"{assessment['job_id']}-*")
            )
            with app.state.database.read() as connection:
                assert connection.execute(
                    "SELECT status FROM projects WHERE project_id = ?", (project["project_id"],),
                ).fetchone()[0] == "deleted"
                for table in (
                    "assets", "jobs", "job_events", "artifacts", "analysis_cache",
                    "project_documents", "plan_approvals",
                ):
                    assert connection.execute(
                        f"SELECT COUNT(*) FROM {table} WHERE project_id = ?",
                        (project["project_id"],),
                    ).fetchone()[0] == 0
                assert connection.execute(
                    "SELECT COUNT(*) FROM assets WHERE project_id = ?", (sibling["project_id"],),
                ).fetchone()[0] == 1


def test_running_worker_delete_waits_for_cancellation_and_late_reply_cannot_resurrect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "delete-running.mp4")
    with Provider() as provider:
        provider.analysis_started = threading.Event()
        provider.analysis_release = threading.Event()
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "Delete-running")
            project = _create_project(client, "DeleteRunning")
            asset = _upload(client, project["project_id"], video)
            assessment = _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="delete-running-assessment", mode="collaborative",
            )["job"]
            with app.state.database.read() as connection:
                storage_key = connection.execute(
                    "SELECT storage_key FROM assets WHERE asset_id = ?", (asset["asset_id"],),
                ).fetchone()[0]
            stored_media = app.state.asset_service.store.resolve(storage_key)
            thread = threading.Thread(target=worker.run_once)
            thread.start()
            try:
                assert provider.analysis_started.wait(timeout=5)
                running = next(
                    job for job in _workspace(client, project["project_id"])["jobs"]
                    if job["job_id"] == assessment["job_id"]
                )
                assert running["status"] == "running"
                current = _workspace(client, project["project_id"])["project"]
                deleting = client.delete(
                    f"/api/projects/{project['project_id']}?expected_revision={current['project_revision']}",
                    headers=_csrf(client),
                )
                assert deleting.status_code == 202, deleting.text
                assert deleting.json()["status"] == "deleting"
                still_running = client.delete(
                    f"/api/projects/{project['project_id']}?expected_revision={deleting.json()['project_revision']}",
                    headers=_csrf(client),
                )
                assert still_running.status_code == 202, still_running.text
            finally:
                provider.analysis_release.set()
                thread.join(timeout=15)
            assert not thread.is_alive()
            assert client.get(f"/api/projects/{project['project_id']}").status_code == 404
            assert client.get(asset["media_url"]).status_code == 404
            assert not stored_media.exists() and video.exists()
            assert not list(app.state.settings.work_root.glob(f"{assessment['job_id']}-*"))
            with app.state.database.read() as connection:
                assert connection.execute(
                    "SELECT status FROM projects WHERE project_id = ?", (project["project_id"],),
                ).fetchone()[0] == "deleted"
                for table in ("assets", "jobs", "job_events", "analysis_cache", "project_documents"):
                    assert connection.execute(
                        f"SELECT COUNT(*) FROM {table} WHERE project_id = ?",
                        (project["project_id"],),
                    ).fetchone()[0] == 0


@pytest.mark.parametrize("failure_mode", ["missing", "corrupt"])
def test_music_mix_fade_and_missing_or_corrupt_music_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure_mode: str,
) -> None:
    video = _make_video(tmp_path / "music-input.mp4", duration=2)
    music_path = tmp_path / "music.wav"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=2",
        str(music_path),
    ], check=True, capture_output=True, timeout=60)
    with Provider() as provider:
        provider.clips = [
            {"source_id": "video_01", "start": 0, "end": 1, "reason": "前半段"},
            {"source_id": "video_01", "start": 1, "end": 2, "reason": "后半段"},
        ]
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, f"MusicOwner-{failure_mode}")
            project = _create_project(client, f"Music-{failure_mode}")
            asset = _upload(client, project["project_id"], video)
            music = _upload(
                client,
                project["project_id"],
                music_path,
                expected_revision=2,
                media_type="audio",
                key="music-asset",
            )
            _create_assessment(
                client,
                project["project_id"],
                asset["asset_id"],
                key="music-assessment",
                mode="collaborative",
                target_us=2_000_000,
                music_asset_id=music["asset_id"],
                fade=True,
            )
            assert worker.run_once() is True
            _approve(client, project["project_id"], "creation")
            assert worker.run_once() is True
            _approve(client, project["project_id"], "cut")
            assert worker.run_once() is True
            workspace = _workspace(client, project["project_id"])
            artifact = workspace["artifacts"][0]
            rendered = client.get(artifact["download_url"])
            assert rendered.status_code == 200
            rendered_path = tmp_path / f"valid-{failure_mode}.mp4"
            rendered_path.write_bytes(rendered.content)
            probe = json.loads(subprocess.run([
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "json", str(rendered_path),
            ], check=True, capture_output=True).stdout)
            assert float(probe["format"]["duration"]) == pytest.approx(2, abs=2 / 30)

            pcm = subprocess.run([
                "ffmpeg", "-v", "error", "-i", str(rendered_path),
                "-ac", "1", "-ar", "48000", "-f", "s16le", "-",
            ], check=True, capture_output=True, timeout=60).stdout
            samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float64)
            frequencies = np.fft.rfftfreq(len(samples), 1 / 48_000)
            spectrum = np.abs(np.fft.rfft(samples))
            amp330 = spectrum[np.argmin(np.abs(frequencies - 330))]
            amp1000 = spectrum[np.argmin(np.abs(frequencies - 1000))]
            assert amp330 > amp1000 * 0.05

            # A real fade at the shared boundary, without changing total duration.
            dark = subprocess.run([
                "ffmpeg", "-v", "error", "-ss", "1.0", "-i", str(rendered_path),
                "-frames:v", "1", "-vf", "crop=2:2:(iw-2)/2:(ih-2)/2",
                "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
            ], check=True, capture_output=True, timeout=60).stdout
            bright = subprocess.run([
                "ffmpeg", "-v", "error", "-ss", "0.2", "-i", str(rendered_path),
                "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
            ], check=True, capture_output=True, timeout=60).stdout
            assert max(dark) < 80 and max(bright) > 100

            with app.state.database.read() as connection:
                storage_key = connection.execute(
                    "SELECT storage_key FROM assets WHERE asset_id = ?", (music["asset_id"],),
                ).fetchone()[0]
            stored_music = app.state.asset_service.store.resolve(storage_key)
            if failure_mode == "missing":
                stored_music.unlink()
            else:
                stored_music.write_bytes(b"corrupt music")

            _create_assessment(
                client,
                project["project_id"],
                asset["asset_id"],
                key="music-fallback-assessment",
                mode="collaborative",
                target_us=2_000_000,
                goal=f"{failure_mode}配乐回退但保留成片",
                music_asset_id=music["asset_id"],
                fade=True,
            )
            assert worker.run_once() is True
            _approve(client, project["project_id"], "creation")
            assert worker.run_once() is True
            _approve(client, project["project_id"], "cut")
            assert worker.run_once() is True
            fallback_workspace = _workspace(client, project["project_id"])
            latest_job = fallback_workspace["jobs"][-1]
            assert latest_job["type"] == "render" and latest_job["status"] == "succeeded"
            assert any(
                "配乐不存在或无法读取" in warning
                for warning in latest_job["result"]["warnings"]
            )
            fallback_artifact = fallback_workspace["artifacts"][0]
            fallback = client.get(fallback_artifact["download_url"])
            assert fallback.status_code == 200 and len(fallback.content) > 1000
            _assert_valid_download(client, artifact)
            assert fallback_workspace["last_success_artifact_id"] == fallback_artifact["artifact_id"]
