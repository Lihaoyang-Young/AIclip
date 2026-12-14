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
    asset_id: str,
    *,
    key: str,
    mode: str,
    target_us: int = 1_000_000,
    goal: str = "完整展示测试事件",
    subtitles: bool = False,
    music_asset_id: str | None = None,
    fade: bool = False,
) -> dict[str, Any]:
    current = _workspace(client, project_id)["project"]
    response = client.post(
        f"/api/projects/{project_id}/assessment-jobs",
        json={
            "asset_ids": [asset_id],
            "goal": goal,
            "target_duration_us": target_us,
            "prompt": None,
            "skill_id": "campus",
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
