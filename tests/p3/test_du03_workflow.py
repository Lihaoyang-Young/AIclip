"""DU-03 local-provider + real FastAPI/SQLite/FFmpeg engineering workflow tests.

These are deterministic offline substitutes, not current Qwen/ASR acceptance.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from core.filesystem import io_path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from core.workspace import Workspace
from server.app import CSRF_COOKIE, SESSION_COOKIE, create_app
from server.timeline_render import TimelineRenderer

PASSWORD = "Correct-horse-12345"
ORIGIN = "http://testserver"


class Provider:
    def __init__(self) -> None:
        self.analysis_calls = 0
        self.asr_calls = 0
        self.asr_failures = 0
        self.asr_sentences: list[dict[str, Any]] | None = None
        self.analysis_failures = 0
        self.analysis_started: threading.Event | None = None
        self.analysis_release: threading.Event | None = None
        self.analysis_payloads: list[dict[str, Any]] = []
        self.assessment_steps: list[dict[str, Any]] | None = None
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
                    if provider.asr_failures > 0:
                        provider.asr_failures -= 1
                        body = b'{"error":"injected ASR failure"}'
                        self.send_response(500)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
                    reply = {
                        "output": {"sentences": provider.asr_sentences or [{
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


def _login(client: TestClient, username: str) -> None:
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200, response.text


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


def _make_silent_video(path: Path) -> Path:
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", "color=c=blue:s=320x180:r=30:d=1",
        "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path),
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
    keep_original: bool = True,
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
                "keep_original": keep_original,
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


def _run_isolated_assessment(
    client: TestClient,
    worker: Any,
    project_id: str,
    asset_id: str | list[str],
    key: str,
    **overrides: Any,
) -> dict[str, Any]:
    created = _create_assessment(
        client, project_id, asset_id, key=key,
        mode=overrides.pop("mode", "collaborative"), **overrides,
    )
    assert created["created"] is True
    assert worker.run_once() is True
    workspace = _workspace(client, project_id)
    job = next(job for job in workspace["jobs"] if job["job_id"] == created["job"]["job_id"])
    assert job["status"] == "waiting_approval", json.dumps(job, ensure_ascii=False)
    _approve(client, project_id, "creation")
    selection = next(
        job for job in _workspace(client, project_id)["jobs"]
        if job["type"] == "selection" and job["status"] == "queued"
    )
    cancelled = client.post(
        f"/api/projects/{project_id}/jobs/{selection['job_id']}/cancel",
        headers=_csrf(client),
    )
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    return job


def _finish_collaborative_render(client: TestClient, worker: Any, project_id: str) -> dict[str, Any]:
    assert worker.run_once() is True
    _approve(client, project_id, "creation")
    assert worker.run_once() is True
    _approve(client, project_id, "cut")
    assert worker.run_once() is True
    workspace = _workspace(client, project_id)
    render = workspace["jobs"][-1]
    assert render["type"] == "render" and render["status"] == "succeeded", json.dumps(
        workspace["jobs"], ensure_ascii=False,
    )
    return workspace


def _assert_valid_download(client: TestClient, artifact: dict[str, Any]) -> None:
    response = client.get(artifact["download_url"])
    assert response.status_code == 200, response.text
    assert hashlib.sha256(response.content).hexdigest() == artifact["content_hash"]
    assert len(response.content) == artifact["size_bytes"]
    partial = client.get(artifact["download_url"], headers={"Range": "bytes=0-99"})
    assert partial.status_code == 206
    assert partial.content == response.content[:100]


def test_custom_assessment_prompt_keeps_goal_and_exact_skill_nodes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "custom-assessment-contract.mp4")
    prompt = (
        "Use video_01 from 19 seconds onward as venue setup, then video_02 for the match "
        "and video_03 for the result. Keep original audio and exclude the earlier award."
    )
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "CustomAssessmentContract")
            project = _create_project(client, "CustomAssessmentContract")
            asset = _upload(client, project["project_id"], video)
            created = _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="custom-assessment-contract", mode="collaborative",
                goal="38秒交代场地、比赛过程和最终结果", prompt=prompt,
            )
            assert worker.run_once() is True
            job = next(
                row for row in _workspace(client, project["project_id"])["jobs"]
                if row["job_id"] == created["job"]["job_id"]
            )
            assert job["status"] == "waiting_approval"
            content = provider.analysis_payloads[0]["messages"][1]["content"]
            sent_text = "\n".join(
                item["text"] for item in content if item.get("type") == "text"
            )
            assert prompt in sent_text
            assert "目标：38秒交代场地、比赛过程和最终结果" in sent_text
            assert "必须逐项评估：开场交代、活动经过、结果或收尾" in sent_text
            assert "不得翻译或改写" in sent_text
            metadata_path = next(io_path(tmp_path / "workflow-data" / "work", force_extended=True).glob(
                f"{created['job']['job_id']}-1/assessment/**/analysis_meta.json",
            ))
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            assert metadata["prompt_source"] == "custom"


def test_default_assessment_prompt_grounding_and_preset_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "default-assessment-grounding.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "DefaultAssessmentGrounding")
            project = _create_project(client, "DefaultAssessmentGrounding")
            asset = _upload(client, project["project_id"], video)
            created = _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="default-assessment-grounding", mode="collaborative",
                goal="30秒交代采访、场馆和真实操作，缺失内容不得虚构", prompt=None,
            )
            assert worker.run_once() is True
            content = provider.analysis_payloads[0]["messages"][1]["content"]
            sent_text = "\n".join(
                item["text"] for item in content if item.get("type") == "text"
            )
            for phrase in (
                "证据纪律", "颜色和形状", "无法确认具体操作", "时间区间", "时长算式",
                "混合节点", "补拍动作", "补拍用途", "镜头切换",
                "黄色六边形底座", "立柱/箭头柱", "不得称为黄色锥状标记或锥体", "硬切", "人群或人员",
                "每一轮", "时长算式：", "任何颜色", "橙色锥体", "圆锥形", "0–9", "不得写观看",
                "evidence必须为空", "缺口说明只能写入",
            ):
                assert phrase in sent_text
            metadata_path = next(io_path(tmp_path / "workflow-data" / "work", force_extended=True).glob(
                f"{created['job']['job_id']}-1/assessment/**/analysis_meta.json",
            ))
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            assert metadata["prompt_source"] == "preset"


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
            selection_meta_path = next(io_path(tmp_path / "workflow-data" / "work", force_extended=True).glob(
                f"{selection['job_id']}-1/selection/**/analysis_meta.json",
            ))
            selection_meta = json.loads(selection_meta_path.read_text(encoding="utf-8"))
            assert selection_meta["prompt_source"] == "preset"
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
            original_render = TimelineRenderer._render

            def fail_render(*_args: Any, **_kwargs: Any) -> Any:
                raise RuntimeError("injected render failure")

            monkeypatch.setattr(TimelineRenderer, "_render", fail_render)
            assert worker.run_once() is True
            monkeypatch.setattr(TimelineRenderer, "_render", original_render)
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
            other_project = _create_project(other, "OtherWorkflowProject")
            assert other.get(f"/api/projects/{project['project_id']}/workspace").status_code == 404
            assert other.get(f"/api/projects/{project['project_id']}/jobs/{assessment['job_id']}").status_code == 404
            assert other.get(artifact["download_url"]).status_code == 404
            for path in (
                f"/api/projects/{project['project_id']}/jobs",
                f"/api/projects/{project['project_id']}/artifacts",
                f"/api/projects/{other_project['project_id']}/jobs/{assessment['job_id']}",
                f"/api/projects/{other_project['project_id']}/assets/{asset['asset_id']}/media",
                f"/api/projects/{other_project['project_id']}/artifacts/{artifact['artifact_id']}/download",
            ):
                denied = other.get(path)
                assert denied.status_code == 404, (path, denied.text)

            # Unknown and foreign IDs have equivalent public errors; trace IDs may differ.
            for resource, existing_id in (
                ("assets", asset["asset_id"]),
                ("jobs", assessment["job_id"]),
                ("artifacts", artifact["artifact_id"]),
            ):
                suffix = "/media" if resource == "assets" else "/download" if resource == "artifacts" else ""
                missing = client.get(
                    f"/api/projects/{project['project_id']}/{resource}/{'0' * 32}{suffix}"
                )
                foreign = other.get(
                    f"/api/projects/{project['project_id']}/{resource}/{existing_id}{suffix}"
                )
                assert missing.status_code == foreign.status_code == 404
                assert {
                    key: missing.json()[key] for key in ("code", "message")
                } == {key: foreign.json()[key] for key in ("code", "message")}

            before_denied_writes = _workspace(client, project["project_id"])
            denied_cancel = other.post(
                f"/api/projects/{project['project_id']}/jobs/{assessment['job_id']}/cancel",
                headers=_csrf(other),
            )
            denied_retry = other.post(
                f"/api/projects/{project['project_id']}/jobs/{failed['job_id']}/retry",
                json={"expected_revision": 1, "idempotency_key": "foreign-retry"},
                headers=_csrf(other),
            )
            denied_approval = other.post(
                f"/api/projects/{project['project_id']}/plan-approvals",
                json={
                    "milestone": "creation",
                    "plan_revision": final["creation_plan_ref"]["revision"],
                    "plan_hash": final["creation_plan_ref"]["hash"],
                    "expected_revision": final["project"]["project_revision"],
                },
                headers=_csrf(other),
            )
            denied_assessment = other.post(
                f"/api/projects/{project['project_id']}/assessment-jobs",
                json={
                    "asset_ids": [asset["asset_id"]], "goal": "越权评估",
                    "target_duration_us": 1_000_000, "prompt": None, "skill_id": "campus",
                    "mode": "collaborative", "render_options": {
                        "subtitles": False, "keep_original": True, "fade": False,
                        "music_asset_id": None,
                    },
                    "expected_revision": final["project"]["project_revision"],
                    "idempotency_key": "foreign-assessment",
                },
                headers=_csrf(other),
            )
            assert denied_cancel.status_code == denied_retry.status_code == 404
            assert denied_approval.status_code == denied_assessment.status_code == 404
            after_denied_writes = _workspace(client, project["project_id"])
            assert after_denied_writes["project"] == before_denied_writes["project"]
            assert after_denied_writes["jobs"] == before_denied_writes["jobs"]

            for path, body in (
                (f"/api/projects/{project['project_id']}/jobs/{assessment['job_id']}/cancel", None),
                (f"/api/projects/{project['project_id']}/jobs/{failed['job_id']}/retry", {
                    "expected_revision": after_denied_writes["project"]["project_revision"],
                    "idempotency_key": "missing-csrf-retry",
                }),
                (f"/api/projects/{project['project_id']}/plan-approvals", {
                    "milestone": "creation",
                    "plan_revision": final["creation_plan_ref"]["revision"],
                    "plan_hash": final["creation_plan_ref"]["hash"],
                    "expected_revision": after_denied_writes["project"]["project_revision"],
                }),
            ):
                rejected = client.post(path, json=body, headers={"Origin": ORIGIN})
                assert rejected.status_code == 403, (path, rejected.text)
                assert rejected.json()["code"] == "csrf_failed"

            with _client(app) as anonymous:
                for path in (
                    f"/api/projects/{project['project_id']}/workspace",
                    f"/api/projects/{project['project_id']}/jobs",
                    f"/api/projects/{project['project_id']}/artifacts",
                    asset["media_url"], artifact["download_url"],
                ):
                    assert anonymous.get(path).status_code == 401, path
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


def test_server_subtitles_persist_mapped_vtt_and_are_burned_into_real_frames(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "subtitle-map.mp4", duration=2)
    with Provider() as provider:
        provider.clips = [
            {"source_id": "video_01", "start": 1, "end": 2, "reason": "使用源片第二秒"},
        ]
        provider.asr_sentences = [{
            "begin_time": 250, "end_time": 750, "text": "Mapped dialogue", "sentence_end": True,
        }]
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "SubtitleMapping")
            project = _create_project(client, "SubtitleMapping")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="subtitle-map-assessment", mode="collaborative", subtitles=True,
            )
            workspace = _finish_collaborative_render(client, worker, project["project_id"])
            render = workspace["jobs"][-1]
            assert render["result"]["subtitles_vtt"] is not None
            assert "00:00:00.250 --> 00:00:00.750\nMapped dialogue" in render["result"]["subtitles_vtt"]
            assert provider.asr_calls == 1
            artifact = workspace["artifacts"][0]
            response = client.get(artifact["download_url"])
            assert response.status_code == 200
            rendered = tmp_path / "subtitle-map-output.mp4"
            rendered.write_bytes(response.content)

            def frame_at(seconds: float) -> np.ndarray:
                raw = subprocess.run([
                    "ffmpeg", "-v", "error", "-ss", str(seconds), "-i", str(rendered),
                    "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
                ], check=True, capture_output=True, timeout=60).stdout
                return np.frombuffer(raw, dtype=np.uint8).reshape(720, 1280, 3)

            early = frame_at(0.1)
            middle = frame_at(0.5)
            early_white = np.count_nonzero((early[:, :, 1] > 180) & (early[:, :, 2] > 180))
            middle_white = np.count_nonzero((middle[:, :, 1] > 180) & (middle[:, :, 2] > 180))
            assert middle_white > early_white + 50, (early_white, middle_white)


def test_server_silent_input_skips_asr_and_exports_legal_silent_audio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_silent_video(tmp_path / "silent.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "SilentInput")
            project = _create_project(client, "SilentInput")
            asset = _upload(client, project["project_id"], video)
            assert asset["probe"]["has_audio"] is False
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="silent-assessment", mode="collaborative", subtitles=True,
            )
            workspace = _finish_collaborative_render(client, worker, project["project_id"])
            render = workspace["jobs"][-1]
            assert provider.asr_calls == 0
            assert render["result"]["subtitles_vtt"] is None
            assert any("未得到可用对白字幕" in warning for warning in render["result"]["warnings"])
            artifact = workspace["artifacts"][0]
            response = client.get(artifact["download_url"])
            assert response.status_code == 200
            rendered = tmp_path / "silent-output.mp4"
            rendered.write_bytes(response.content)
            metadata = json.loads(subprocess.run([
                "ffprobe", "-v", "error", "-show_entries",
                "stream=codec_type,codec_name,sample_rate,channels", "-of", "json", str(rendered),
            ], check=True, capture_output=True, timeout=60).stdout)
            audio = next(row for row in metadata["streams"] if row["codec_type"] == "audio")
            assert audio["codec_name"] == "aac"
            assert int(audio["sample_rate"]) == 48_000 and int(audio["channels"]) == 2
            pcm = subprocess.run([
                "ffmpeg", "-v", "error", "-i", str(rendered), "-ac", "1", "-ar", "48000",
                "-f", "s16le", "-",
            ], check=True, capture_output=True, timeout=60).stdout
            samples = np.frombuffer(pcm, dtype=np.int16)
            assert samples.size > 0 and int(np.max(np.abs(samples))) <= 2


def test_server_asr_failure_warns_and_preserves_decodable_original_audio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "asr-failure.mp4")
    with Provider() as provider:
        provider.asr_failures = 1
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "ASRFailure")
            project = _create_project(client, "ASRFailure")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="asr-failure-assessment", mode="collaborative", subtitles=True,
            )
            workspace = _finish_collaborative_render(client, worker, project["project_id"])
            render = workspace["jobs"][-1]
            assert provider.asr_calls == 1
            assert render["result"]["subtitles_vtt"] is None
            assert any("部分音频识别失败" in warning for warning in render["result"]["warnings"])
            artifact = workspace["artifacts"][0]
            response = client.get(artifact["download_url"])
            assert response.status_code == 200
            rendered = tmp_path / "asr-failure-output.mp4"
            rendered.write_bytes(response.content)
            subprocess.run([
                "ffmpeg", "-v", "error", "-xerror", "-i", str(rendered), "-f", "null", "-",
            ], check=True, capture_output=True, timeout=60)
            pcm = subprocess.run([
                "ffmpeg", "-v", "error", "-i", str(rendered), "-ac", "1", "-ar", "48000",
                "-f", "s16le", "-",
            ], check=True, capture_output=True, timeout=60).stdout
            samples = np.frombuffer(pcm, dtype=np.int16)
            assert samples.size > 0 and int(np.max(np.abs(samples))) > 1000


def test_short_music_loops_and_muting_original_removes_its_tone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "loop-music.mp4", duration=2)
    music_path = tmp_path / "short-music.wav"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        # 320 Hz completes exactly 80 cycles in 0.25 s, avoiding loop-edge
        # spectral leakage while still testing repetition in the second second.
        "-f", "lavfi", "-i", "sine=frequency=320:sample_rate=48000:duration=0.25",
        str(music_path),
    ], check=True, capture_output=True, timeout=60)
    with Provider() as provider:
        provider.clips = [
            {"source_id": "video_01", "start": 0, "end": 1, "reason": "第一秒"},
            {"source_id": "video_01", "start": 1, "end": 2, "reason": "第二秒"},
        ]
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "LoopingMusic")
            project = _create_project(client, "LoopingMusic")
            asset = _upload(client, project["project_id"], video)
            music = _upload(
                client, project["project_id"], music_path, expected_revision=2,
                media_type="audio", key="short-music",
            )
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="loop-music-assessment", mode="collaborative", target_us=2_000_000,
                keep_original=False, music_asset_id=music["asset_id"],
            )
            workspace = _finish_collaborative_render(client, worker, project["project_id"])
            response = client.get(workspace["artifacts"][0]["download_url"])
            assert response.status_code == 200
            rendered = tmp_path / "loop-music-output.mp4"
            rendered.write_bytes(response.content)
            pcm = subprocess.run([
                "ffmpeg", "-v", "error", "-i", str(rendered), "-ac", "1", "-ar", "48000",
                "-f", "s16le", "-",
            ], check=True, capture_output=True, timeout=60).stdout
            samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float64)
            assert samples.size >= 96_000

            def tone_amplitude(chunk: np.ndarray, frequency: float) -> float:
                spectrum = np.abs(np.fft.rfft(chunk))
                frequencies = np.fft.rfftfreq(chunk.size, 1 / 48_000)
                return float(spectrum[np.argmin(np.abs(frequencies - frequency))])

            first = samples[:48_000]
            second = samples[48_000:96_000]
            first_music = tone_amplitude(first, 320)
            second_music = tone_amplitude(second, 320)
            assert first_music > 1_000_000
            assert second_music > first_music * 0.5
            assert tone_amplitude(samples, 1000) < tone_amplitude(samples, 320) * 0.02


def test_concurrent_identical_assessment_submission_creates_one_job_and_conversation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "double-submit.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        with _client(app) as owner:
            _register(owner, "DoubleSubmit")
            project = _create_project(owner, "DoubleSubmit")
            asset = _upload(owner, project["project_id"], video)
            session = owner.cookies.get(SESSION_COOKIE)
            csrf = owner.cookies.get(CSRF_COOKIE)
            assert session and csrf
            with _client(app) as first, _client(app) as second:
                for client in (first, second):
                    client.cookies.set(SESSION_COOKIE, session)
                    client.cookies.set(CSRF_COOKIE, csrf)
                current = _workspace(first, project["project_id"])["project"]
                payload = {
                    "asset_ids": [asset["asset_id"]], "goal": "双击只提交一次",
                    "target_duration_us": 1_000_000, "prompt": None, "skill_id": "campus",
                    "mode": "collaborative", "render_options": {
                        "subtitles": False, "keep_original": True, "fade": False,
                        "music_asset_id": None,
                    },
                    "expected_revision": current["project_revision"],
                    "idempotency_key": "double-submit-key",
                }
                with ThreadPoolExecutor(max_workers=2) as executor:
                    responses = list(executor.map(
                        lambda client: client.post(
                            f"/api/projects/{project['project_id']}/assessment-jobs",
                            json=payload, headers=_csrf(client),
                        ),
                        (first, second),
                    ))
                assert sorted(response.status_code for response in responses) == [200, 201]
                assert len({response.json()["job"]["job_id"] for response in responses}) == 1
                assert sorted(response.json()["created"] for response in responses) == [False, True]
                workspace = _workspace(first, project["project_id"])
                assert len(workspace["jobs"]) == 1
                assert len(workspace["conversation"]) == 2
                with app.state.database.read() as connection:
                    assert connection.execute(
                        "SELECT COUNT(*) FROM project_documents WHERE project_id = ? "
                        "AND kind = 'conversation'", (project["project_id"],),
                    ).fetchone()[0] == 1

                # The browser generates a fresh key when an active request is
                # reopened. Job dedup must happen before conversation/revision writes.
                active_replay = second.post(
                    f"/api/projects/{project['project_id']}/assessment-jobs",
                    json={
                        **payload,
                        "expected_revision": workspace["project"]["project_revision"],
                        "idempotency_key": "double-submit-fresh-key",
                    },
                    headers=_csrf(second),
                )
                assert active_replay.status_code == 200, active_replay.text
                assert active_replay.json()["created"] is False
                assert active_replay.json()["job"]["job_id"] == responses[0].json()["job"]["job_id"]
                after_active_replay = _workspace(first, project["project_id"])
                assert after_active_replay["project"] == workspace["project"]
                assert after_active_replay["conversation"] == workspace["conversation"]
                assert after_active_replay["jobs"] == workspace["jobs"]

                # A later request must not make an older idempotency key stale.
                later = _workspace(first, project["project_id"])["project"]
                later_response = first.post(
                    f"/api/projects/{project['project_id']}/assessment-jobs",
                    json={
                        **payload, "goal": "后续不同目标", "idempotency_key": "later-assessment",
                        "expected_revision": later["project_revision"],
                    },
                    headers=_csrf(first),
                )
                assert later_response.status_code == 201, later_response.text
                before_replay = _workspace(first, project["project_id"])
                replay = second.post(
                    f"/api/projects/{project['project_id']}/assessment-jobs",
                    json=payload, headers=_csrf(second),
                )
                assert replay.status_code == 200, replay.text
                assert replay.json()["created"] is False
                assert replay.json()["job"]["job_id"] == responses[0].json()["job"]["job_id"]
                after_replay = _workspace(first, project["project_id"])
                assert after_replay["project"] == before_replay["project"]
                assert after_replay["conversation"] == before_replay["conversation"]
                assert len(after_replay["jobs"]) == 2
            assert provider.analysis_calls == 0


def test_simultaneous_fresh_key_assessments_share_one_atomic_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "fresh-key-race.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        with _client(app) as owner:
            _register(owner, "FreshKeyRace")
            project = _create_project(owner, "FreshKeyRace")
            asset = _upload(owner, project["project_id"], video)
            session = owner.cookies.get(SESSION_COOKIE)
            csrf = owner.cookies.get(CSRF_COOKIE)
            assert session and csrf
            with _client(app) as first, _client(app) as second:
                for client in (first, second):
                    client.cookies.set(SESSION_COOKIE, session)
                    client.cookies.set(CSRF_COOKIE, csrf)
                current = _workspace(first, project["project_id"])["project"]
                payload = {
                    "asset_ids": [asset["asset_id"]], "goal": "不同新键同时提交",
                    "target_duration_us": 1_000_000, "prompt": None, "skill_id": "campus",
                    "mode": "collaborative", "render_options": {
                        "subtitles": False, "keep_original": True, "fade": False,
                        "music_asset_id": None,
                    },
                    "expected_revision": current["project_revision"],
                }
                # Force both legacy callers to pass the active lookup before
                # either writes. The transactional implementation supplies its
                # connection and is serialized by SQLite instead of this barrier.
                barrier = threading.Barrier(2)
                plans = app.state.analysis_service.plans
                original_record = plans.record_conversation

                def synchronized_record(**kwargs: Any) -> Any:
                    if kwargs.get("connection") is None:
                        barrier.wait(timeout=5)
                    return original_record(**kwargs)

                monkeypatch.setattr(plans, "record_conversation", synchronized_record)
                jobs = app.state.analysis_service.jobs
                original_create = jobs.create
                create_barrier = threading.Barrier(2)

                def synchronized_create(**kwargs: Any) -> Any:
                    if kwargs.get("before_create") is not None:
                        create_barrier.wait(timeout=5)
                    return original_create(**kwargs)

                monkeypatch.setattr(jobs, "create", synchronized_create)

                def submit(client: TestClient, key: str) -> Any:
                    return client.post(
                        f"/api/projects/{project['project_id']}/assessment-jobs",
                        json={**payload, "idempotency_key": key}, headers=_csrf(client),
                    )

                with ThreadPoolExecutor(max_workers=2) as executor:
                    responses = list(executor.map(
                        lambda item: submit(*item), ((first, "fresh-a"), (second, "fresh-b")),
                    ))
                assert sorted(response.status_code for response in responses) == [200, 201]
                assert len({response.json()["job"]["job_id"] for response in responses}) == 1
                assert sorted(response.json()["created"] for response in responses) == [False, True]
                workspace = _workspace(first, project["project_id"])
                assert len(workspace["jobs"]) == 1
                assert len(workspace["conversation"]) == 2
                with app.state.database.read() as connection:
                    assert connection.execute(
                        "SELECT COUNT(*) FROM project_documents WHERE project_id = ? "
                        "AND kind = 'conversation'", (project["project_id"],),
                    ).fetchone()[0] == 1
            assert provider.analysis_calls == 0


def test_analysis_timeout_is_visible_and_retry_succeeds_without_stale_pointer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "provider-timeout.mp4")
    with Provider() as provider:
        provider.analysis_started = threading.Event()
        provider.analysis_release = threading.Event()
        monkeypatch.setenv("AICLIP_TIMEOUT_S", "0.1")
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "ProviderTimeout")
            project = _create_project(client, "ProviderTimeout")
            asset = _upload(client, project["project_id"], video)
            assessment = _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="provider-timeout-assessment", mode="collaborative",
            )["job"]
            thread = threading.Thread(target=worker.run_once)
            thread.start()
            try:
                assert provider.analysis_started.wait(timeout=5)
                thread.join(timeout=5)
            finally:
                provider.analysis_release.set()
                thread.join(timeout=5)
            assert not thread.is_alive()
            workspace = _workspace(client, project["project_id"])
            failed = workspace["jobs"][0]
            assert failed["status"] == "failed" and failed["error_code"] == "provider_timeout"
            assert "超时" in failed["error_message"]
            assert workspace["creation_plan"] is None and workspace["artifacts"] == []
            with app.state.database.read() as connection:
                assert connection.execute(
                    "SELECT COUNT(*) FROM analysis_cache WHERE project_id = ? AND status = 'ready'",
                    (project["project_id"],),
                ).fetchone()[0] == 0
            retried = _retry(
                client, project["project_id"], assessment["job_id"], "provider-timeout-retry",
            )
            assert worker.run_once() is True
            recovered = next(
                job for job in _workspace(client, project["project_id"])["jobs"]
                if job["job_id"] == retried["job_id"]
            )
            assert recovered["status"] == "waiting_approval"
            assert recovered["result"]["provider_calls"] == 1


def test_complete_workspace_restart_preserves_current_artifact_and_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "restart-complete.mp4")
    username = "RestartComplete"
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, username)
            project = _create_project(client, "RestartComplete")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="restart-complete-assessment", mode="collaborative",
                goal="重启前已完成的创作目标", prompt="保留完整测试动作。",
            )
            before = _finish_collaborative_render(client, worker, project["project_id"])
            assert before["artifacts"][0]["current"] is True

        app = _stack(tmp_path, monkeypatch, provider)
        with _client(app) as client:
            _login(client, username)
            restored = _workspace(client, project["project_id"])
            for key in (
                "creation_plan", "creation_plan_ref", "edit_plan", "edit_plan_ref",
                "conversation", "assets", "jobs", "artifacts", "prompt", "render_options",
                "last_success_artifact_id", "workflow_stage",
            ):
                assert restored[key] == before[key], key
            assert restored["project"]["project_revision"] == before["project"]["project_revision"]
            _assert_valid_download(client, restored["artifacts"][0])
            assert provider.analysis_calls == 2
        assert video.exists()


@pytest.mark.parametrize(
    ("variant", "second_options"),
    [
        ("same", {}),
        ("fade", {"fade": True}),
        ("mode", {"mode": "fine"}),
    ],
)
def test_selection_cache_uses_semantic_plan_and_supersedes_old_waiting_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    variant: str, second_options: dict[str, Any],
) -> None:
    video = _make_video(tmp_path / f"semantic-selection-{variant}.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, f"SemanticSelection-{variant}")
            project = _create_project(client, f"SemanticSelection-{variant}")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key=f"semantic-{variant}-first-assessment", mode="collaborative",
            )
            assert worker.run_once() is True
            _approve(client, project["project_id"], "creation")
            assert worker.run_once() is True
            first = _workspace(client, project["project_id"])
            old_selection = next(job for job in first["jobs"] if job["type"] == "selection")
            assert old_selection["status"] == "waiting_approval"
            assert provider.analysis_calls == 2

            second_created = _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key=f"semantic-{variant}-second-assessment",
                **{"mode": "collaborative", **second_options},
            )
            assert worker.run_once() is True
            second_assessment = _workspace(client, project["project_id"])
            latest_assessment = next(
                job for job in second_assessment["jobs"]
                if job["job_id"] == second_created["job"]["job_id"]
            )
            assert latest_assessment["result"]["cached"] is True
            assert second_assessment["creation_plan_ref"]["revision"] > first["creation_plan_ref"]["revision"]
            assert provider.analysis_calls == 2
            _approve(client, project["project_id"], "creation")
            assert worker.run_once() is True

            final = _workspace(client, project["project_id"])
            jobs = [job for job in final["jobs"] if job["type"] == "selection"]
            new_selection = next(job for job in jobs if job["job_id"] != old_selection["job_id"])
            superseded = next(job for job in jobs if job["job_id"] == old_selection["job_id"])
            assert new_selection["status"] == "waiting_approval"
            assert new_selection["result"]["cached"] is True
            assert new_selection["result"]["provider_calls"] == 0
            assert superseded["status"] == "cancelled"
            assert superseded["error_code"] == "superseded"
            assert sum(job["status"] == "waiting_approval" for job in jobs) == 1
            assert final["edit_plan_ref"]["revision"] > first["edit_plan_ref"]["revision"]
            assert provider.analysis_calls == 2


def test_new_assessment_supersedes_old_waiting_and_goal_aba_stays_consistent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "assessment-aba.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "AssessmentABA")
            project = _create_project(client, "AssessmentABA")
            asset = _upload(client, project["project_id"], video)
            first_a = _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="assessment-aba-a1", mode="collaborative", goal="目标A",
            )["job"]
            assert worker.run_once() is True
            first_b = _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="assessment-aba-b", mode="collaborative", goal="目标B",
            )["job"]
            assert worker.run_once() is True

            second_a = _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="assessment-aba-a2", mode="collaborative", goal="目标A",
            )["job"]
            assert second_a["job_id"] not in {first_a["job_id"], first_b["job_id"]}
            assert worker.run_once() is True
            workspace = _workspace(client, project["project_id"])
            jobs = {job["job_id"]: job for job in workspace["jobs"]}
            assert jobs[first_a["job_id"]]["status"] == "cancelled"
            assert jobs[first_b["job_id"]]["status"] == "cancelled"
            assert jobs[first_a["job_id"]]["error_code"] == "superseded"
            assert jobs[first_b["job_id"]]["error_code"] == "superseded"
            assert jobs[second_a["job_id"]]["status"] == "waiting_approval"
            assert jobs[second_a["job_id"]]["result"]["cached"] is True
            assert jobs[second_a["job_id"]]["result"]["provider_calls"] == 0
            assert sum(
                job["type"] == "assessment" and job["status"] == "waiting_approval"
                for job in jobs.values()
            ) == 1
            assert workspace["goal"] == "目标A" and workspace["creation_plan"]["goal"] == "目标A"
            assert workspace["creation_plan_ref"]["revision"] == 3
            assert [
                message["text"] for message in workspace["conversation"] if message["role"] == "user"
            ] == ["目标A", "目标B", "目标A"]
            assert provider.analysis_calls == 2


def test_analysis_cache_restart_and_semantic_invalidation_matrix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "cache-base.mp4")
    replacement_video = _make_video(tmp_path / "cache-replacement.mp4", duration=2)
    username = "CacheMatrix"
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, username)
            project = _create_project(client, "CacheMatrix")
            asset = _upload(client, project["project_id"], video)
            first = _run_isolated_assessment(
                client, worker, project["project_id"], asset["asset_id"], "cache-base",
            )
            assert first["result"]["cached"] is False
            assert provider.analysis_calls == 1
            assert "必须逐项评估" in json.dumps(
                provider.analysis_payloads[-1], ensure_ascii=False,
            )
            before = _workspace(client, project["project_id"])

        # Rebuild the real application against the same SQLite/media directory.
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _login(client, username)
            restored = _workspace(client, project["project_id"])
            for key in (
                "creation_plan", "creation_plan_ref", "conversation", "assets", "jobs", "artifacts", "prompt",
            ):
                assert restored[key] == before[key], key
            cached = _run_isolated_assessment(
                client, worker, project["project_id"], asset["asset_id"], "cache-after-restart",
            )
            assert cached["result"]["cached"] is True
            assert cached["result"]["provider_calls"] == 0
            assert provider.analysis_calls == 1

            replacement = _upload(
                client, project["project_id"], replacement_video,
                expected_revision=_workspace(client, project["project_id"])["project"]["project_revision"],
                key="cache-replacement-asset",
            )
            changed = _run_isolated_assessment(
                client, worker, project["project_id"], replacement["asset_id"], "cache-media-change",
            )
            assert changed["result"]["cached"] is False
            assert provider.analysis_calls == 2

            prompted = _run_isolated_assessment(
                client, worker, project["project_id"], asset["asset_id"], "cache-prompt-change",
                prompt="只使用明确可见的动作，并说明每个裁切理由。",
            )
            assert prompted["result"]["cached"] is False
            assert provider.analysis_calls == 3
            assert "只使用明确可见的动作，并说明每个裁切理由。" in json.dumps(
                provider.analysis_payloads[-1], ensure_ascii=False,
            )

            blank_default = _run_isolated_assessment(
                client, worker, project["project_id"], asset["asset_id"], "cache-blank-default",
                prompt="  \n  ",
            )
            assert blank_default["result"]["cached"] is True
            assert provider.analysis_calls == 3

            target = _run_isolated_assessment(
                client, worker, project["project_id"], asset["asset_id"], "cache-target-change",
                target_us=2_000_000,
            )
            assert target["result"]["cached"] is False
            assert provider.analysis_calls == 4

            import server.analysis as analysis_module

            original_loader = analysis_module.load_skills
            skills = original_loader()
            customized = replace(skills["campus"], version="offline-skill-v2")
            monkeypatch.setattr(
                analysis_module, "load_skills", lambda: {**skills, "campus": customized},
            )
            try:
                skilled = _run_isolated_assessment(
                    client, worker, project["project_id"], asset["asset_id"], "cache-skill-change",
                )
            finally:
                monkeypatch.setattr(analysis_module, "load_skills", original_loader)
            assert skilled["result"]["cached"] is False
            assert provider.analysis_calls == 5

            analysis = app.state.analysis_service
            base_settings = analysis.settings
            analysis.settings = replace(base_settings, analysis_model="offline-model-v2")
            modeled = _run_isolated_assessment(
                client, worker, project["project_id"], asset["asset_id"], "cache-model-change",
            )
            assert modeled["result"]["cached"] is False
            assert provider.analysis_calls == 6
            analysis.settings = replace(
                base_settings, analysis_model="offline-model-v2", analysis_model_revision="rev-b",
            )
            revised = _run_isolated_assessment(
                client, worker, project["project_id"], asset["asset_id"], "cache-revision-change",
            )
            assert revised["result"]["cached"] is False
            assert provider.analysis_calls == 7
            analysis.settings = base_settings


def test_analysis_cache_does_not_reanalyze_render_only_or_project_metadata_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "cache-options.mp4")
    music_path = tmp_path / "cache-music.wav"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=1",
        str(music_path),
    ], check=True, capture_output=True, timeout=60)
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "CacheRenderOptions")
            project = _create_project(client, "CacheRenderOptions")
            asset = _upload(client, project["project_id"], video)
            music = _upload(
                client, project["project_id"], music_path, expected_revision=2,
                media_type="audio", key="cache-music-asset",
            )
            variants = [
                ("cache-options-base", {}),
                ("cache-options-subtitles", {"subtitles": True}),
                ("cache-options-original", {"keep_original": False}),
                ("cache-options-fade", {"fade": True}),
                ("cache-options-music", {"music_asset_id": music["asset_id"]}),
                ("cache-options-mode", {"mode": "fine"}),
            ]
            for index, (key, options) in enumerate(variants):
                job = _run_isolated_assessment(
                    client, worker, project["project_id"], asset["asset_id"], key, **options,
                )
                assert job["result"]["cached"] is (index > 0), (key, job["result"])
                assert job["result"]["provider_calls"] == (0 if index > 0 else 1)
                assert provider.analysis_calls == 1

            current = _workspace(client, project["project_id"])["project"]
            patched = client.patch(
                f"/api/projects/{project['project_id']}",
                json={
                    "name": "只改项目元信息", "active_stage": "editing",
                    "expected_revision": current["project_revision"],
                },
                headers=_csrf(client),
            )
            assert patched.status_code == 200, patched.text
            metadata = _run_isolated_assessment(
                client, worker, project["project_id"], asset["asset_id"], "cache-project-metadata",
            )
            assert metadata["result"]["cached"] is True
            assert metadata["result"]["provider_calls"] == 0
            assert provider.analysis_calls == 1


def test_server_validator_boundary_rounding_is_repaired_reviewed_and_rendered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "validator-rounding.mp4", duration=2)
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "ValidatorRounding")
            project = _create_project(client, "ValidatorRounding")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="validator-rounding-assessment", mode="collaborative", target_us=2_000_000,
            )
            assert worker.run_once() is True
            _approve(client, project["project_id"], "creation")
            provider.selection_responses = [{
                "tool": "assemble", "workflow_id": "campus_vlog_v1",
                "clips": [{
                    "source_id": "video_01", "start": 0, "end": 2.03,
                    "reason": "0.05秒内边界取整修复",
                }],
            }]
            assert worker.run_once() is True
            workspace = _workspace(client, project["project_id"])
            selection = next(job for job in workspace["jobs"] if job["type"] == "selection")
            assert selection["status"] == "waiting_approval"
            assert workspace["edit_plan"]["clips"][0]["end_us"] == 2_000_000
            assert [row["code"] for row in workspace["edit_plan"]["repairs"]] == [
                "BOUNDARY_ROUNDING"
            ]
            assert provider.analysis_calls == 2
            with app.state.database.read() as connection:
                events = connection.execute(
                    "SELECT action, payload_json FROM job_events WHERE job_id = ?",
                    (selection["job_id"],),
                ).fetchall()
            assert any(
                row["action"] == "validation_repaired"
                and "BOUNDARY_ROUNDING" in row["payload_json"] for row in events
            )
            _approve(client, project["project_id"], "cut")
            assert worker.run_once() is True
            final = _workspace(client, project["project_id"])
            assert final["artifacts"][0]["current"] is True
            _assert_valid_download(client, final["artifacts"][0])


def test_server_validator_submicrosecond_boundary_round_trip_renders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "validator-float-round-trip.mp4", duration=2)
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        import server.analysis as analysis_module

        original_probe = analysis_module.probe_uploads

        def probe_with_float_tail(uploads: list[Any]) -> list[Any]:
            return [
                replace(source, duration_s=1.9999999999999998)
                for source in original_probe(uploads)
            ]

        monkeypatch.setattr(analysis_module, "probe_uploads", probe_with_float_tail)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "ValidatorFloatRoundTrip")
            project = _create_project(client, "ValidatorFloatRoundTrip")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="validator-float-assessment", mode="collaborative", target_us=2_000_000,
            )
            assert worker.run_once() is True
            _approve(client, project["project_id"], "creation")
            provider.selection_responses = [{
                "tool": "assemble", "workflow_id": "campus_vlog_v1",
                "clips": [{
                    "source_id": "video_01", "start": 0, "end": 2.0,
                    "reason": "模拟FFprobe浮点末位与整数微秒持久化的往返",
                }],
            }]
            assert worker.run_once() is True
            workspace = _workspace(client, project["project_id"])
            assert workspace["edit_plan"]["clips"][0]["end_us"] == 2_000_000
            assert [row["code"] for row in workspace["edit_plan"]["repairs"]] == [
                "BOUNDARY_ROUNDING"
            ]
            _approve(client, project["project_id"], "cut")
            assert worker.run_once() is True
            final = _workspace(client, project["project_id"])
            render = next(job for job in final["jobs"] if job["type"] == "render")
            assert render["status"] == "succeeded", render
            assert final["artifacts"][0]["current"] is True
            _assert_valid_download(client, final["artifacts"][0])


@pytest.mark.parametrize(
    ("variant", "invalid_clip", "expected_issue"),
    [
        ("unknown", {"source_id": "video_99", "start": 0, "end": 1, "reason": "未知素材"}, "SOURCE_UNKNOWN"),
        ("nan", {"source_id": "video_01", "start": 0, "end": float("nan"), "reason": "非有限时间"}, "TIME_FINITE"),
        ("range", {"source_id": "video_01", "start": 0, "end": 3, "reason": "越界"}, "TIME_RANGE"),
    ],
)
def test_server_validator_exhaustion_preserves_previous_artifact_and_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    variant: str, invalid_clip: dict[str, Any], expected_issue: str,
) -> None:
    video = _make_video(tmp_path / f"validator-{variant}.mp4", duration=2)
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, f"Validator-{variant}")
            project = _create_project(client, f"Validator-{variant}")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key=f"validator-{variant}-initial", mode="collaborative",
            )
            initial = _finish_collaborative_render(client, worker, project["project_id"])
            old_artifact = initial["artifacts"][0]

            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key=f"validator-{variant}-new", mode="collaborative",
                target_us=2_000_000, goal=f"{variant}触发有界校验重试",
            )
            assert worker.run_once() is True
            _approve(client, project["project_id"], "creation")
            invalid = {
                "tool": "assemble", "workflow_id": "campus_vlog_v1", "clips": [invalid_clip],
            }
            provider.selection_responses = [invalid, invalid]
            before_calls = provider.analysis_calls
            assert worker.run_once() is True
            workspace = _workspace(client, project["project_id"])
            failed = next(
                job for job in workspace["jobs"]
                if job["type"] == "selection" and job["status"] == "failed"
            )
            assert failed["error_code"] == "invalid_edit_plan"
            assert provider.analysis_calls == before_calls + 2
            assert expected_issue in json.dumps(provider.analysis_payloads[-1], ensure_ascii=False)
            assert workspace["last_success_artifact_id"] == old_artifact["artifact_id"]
            assert workspace["artifacts"] == [{**old_artifact, "current": False}]
            _assert_valid_download(client, old_artifact)
            with app.state.database.read() as connection:
                assert connection.execute(
                    "SELECT COUNT(*) FROM analysis_cache WHERE project_id = ? "
                    "AND analysis_type = 'selection'", (project["project_id"],),
                ).fetchone()[0] == 1
                assert connection.execute(
                    "SELECT COUNT(*) FROM project_documents WHERE project_id = ? "
                    "AND kind = 'edit_plan'", (project["project_id"],),
                ).fetchone()[0] == 1
                rejected = connection.execute(
                    "SELECT payload_json FROM job_events WHERE job_id = ? "
                    "AND action = 'validation_rejected'", (failed["job_id"],),
                ).fetchone()
            assert rejected is not None and expected_issue in rejected["payload_json"]


def test_server_selection_cannot_invoke_render_tool_outside_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "stage-tool.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "StageTool")
            project = _create_project(client, "StageTool")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="stage-tool-assessment", mode="collaborative",
            )
            assert worker.run_once() is True
            _approve(client, project["project_id"], "creation")
            provider.selection_responses = [{"tool": "render"}]
            assert worker.run_once() is True
            workspace = _workspace(client, project["project_id"])
            selection = next(job for job in workspace["jobs"] if job["type"] == "selection")
            assert selection["status"] == "failed" and selection["error_code"] == "invalid_edit_plan"
            assert not any(job["type"] == "render" for job in workspace["jobs"])
            assert workspace["artifacts"] == []


@pytest.mark.parametrize("publish_replacement", [False, True])
def test_existing_but_stale_approval_is_rejected_before_job_queue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, publish_replacement: bool,
) -> None:
    video = _make_video(tmp_path / "stale-existing-approval.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "StaleExistingApproval")
            project = _create_project(client, "StaleExistingApproval")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="stale-existing-first", mode="collaborative", goal="已批准的旧目标",
            )
            assert worker.run_once() is True
            _approve(client, project["project_id"], "creation")
            old_workspace = _workspace(client, project["project_id"])
            old_ref = old_workspace["creation_plan_ref"]
            selection = next(
                job for job in old_workspace["jobs"] if job["type"] == "selection"
            )
            cancelled = client.post(
                f"/api/projects/{project['project_id']}/jobs/{selection['job_id']}/cancel",
                headers=_csrf(client),
            )
            assert cancelled.status_code == 200

            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="stale-existing-second", mode="collaborative", goal="当前新目标",
            )
            if publish_replacement:
                assert worker.run_once() is True
            before = _workspace(client, project["project_id"])
            replay = client.post(
                f"/api/projects/{project['project_id']}/plan-approvals",
                json={
                    "milestone": "creation", "plan_revision": old_ref["revision"],
                    "plan_hash": old_ref["hash"],
                    "expected_revision": before["project"]["project_revision"],
                },
                headers=_csrf(client),
            )
            assert replay.status_code == 409 and replay.json()["code"] == "stale_plan"
            after = _workspace(client, project["project_id"])
            assert after == before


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


def test_running_old_render_can_only_be_historical_after_goal_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "running-stale.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        original_render = TimelineRenderer._render
        rendered = threading.Event()
        release_publish = threading.Event()

        def pause_before_publish(self: TimelineRenderer, *args: Any, **kwargs: Any) -> Any:
            result = original_render(self, *args, **kwargs)
            rendered.set()
            if not release_publish.wait(timeout=10):
                raise RuntimeError("injected publication gate timeout")
            return result

        monkeypatch.setattr(TimelineRenderer, "_render", pause_before_publish)
        with _client(app) as client:
            _register(client, "RunningStale")
            project = _create_project(client, "RunningStale")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="running-stale-old", mode="collaborative", goal="旧目标",
            )
            assert worker.run_once() is True
            _approve(client, project["project_id"], "creation")
            assert worker.run_once() is True
            _approve(client, project["project_id"], "cut")
            old_render = next(
                job for job in _workspace(client, project["project_id"])["jobs"]
                if job["type"] == "render"
            )
            thread = threading.Thread(target=worker.run_once)
            thread.start()
            try:
                assert rendered.wait(timeout=10)
                _create_assessment(
                    client, project["project_id"], asset["asset_id"],
                    key="running-stale-new", mode="collaborative", goal="新目标",
                )
            finally:
                release_publish.set()
                thread.join(timeout=15)
            assert not thread.is_alive()
            workspace = _workspace(client, project["project_id"])
            old_job = next(job for job in workspace["jobs"] if job["job_id"] == old_render["job_id"])
            assert old_job["status"] == "succeeded"
            assert len(workspace["artifacts"]) == 1
            assert workspace["artifacts"][0]["current"] is False
            assert workspace["last_success_artifact_id"] is None
            assert workspace["workflow_stage"] == "assess" and workspace["goal"] == "新目标"
            monkeypatch.setattr(TimelineRenderer, "_render", original_render)
            assert worker.run_once() is True
            current = _workspace(client, project["project_id"])
            assert current["creation_plan"]["goal"] == "新目标"
            assert current["pending_milestone"] == "creation"
            assert current["artifacts"][0]["current"] is False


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
            stored_media = io_path(app.state.asset_service.store.resolve(storage_key))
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
            stored_media = io_path(app.state.asset_service.store.resolve(storage_key))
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


def test_delete_completed_project_removes_approvals_artifact_and_media(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "delete-complete.mp4")
    with Provider() as provider:
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, "DeleteComplete")
            project = _create_project(client, "DeleteComplete")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key="delete-complete-assessment", mode="collaborative",
            )
            workspace = _finish_collaborative_render(client, worker, project["project_id"])
            with app.state.database.read() as connection:
                assert connection.execute(
                    "SELECT COUNT(*) FROM plan_approvals WHERE project_id = ?",
                    (project["project_id"],),
                ).fetchone()[0] == 2
                media_key = connection.execute(
                    "SELECT storage_key FROM assets WHERE project_id = ?", (project["project_id"],),
                ).fetchone()[0]
                artifact_key = connection.execute(
                    "SELECT storage_key FROM artifacts WHERE project_id = ?", (project["project_id"],),
                ).fetchone()[0]
            media_path = io_path(app.state.asset_service.store.resolve(media_key))
            artifact_path = io_path(app.state.artifact_service.store.resolve(artifact_key))
            assert media_path.is_file() and artifact_path.is_file()
            deleted = client.delete(
                f"/api/projects/{project['project_id']}?expected_revision={workspace['project']['project_revision']}",
                headers=_csrf(client),
            )
            assert deleted.status_code == 204, deleted.text
            with app.state.database.read() as connection:
                for table in (
                    "assets", "jobs", "job_events", "artifacts", "analysis_cache",
                    "project_documents", "plan_approvals",
                ):
                    assert connection.execute(
                        f"SELECT COUNT(*) FROM {table} WHERE project_id = ?",
                        (project["project_id"],),
                    ).fetchone()[0] == 0, table
            assert not media_path.exists() and not artifact_path.exists()
            assert video.exists()


@pytest.mark.parametrize(
    ("variant", "clips", "expected_warning"),
    [
        ("single", [{"source_id": "video_01", "start": 0, "end": 1, "reason": "单片段"}], "只有一个片段"),
        ("short", [
            {"source_id": "video_01", "start": 0, "end": 0.04, "reason": "短前段"},
            {"source_id": "video_01", "start": 0.04, "end": 0.08, "reason": "短后段"},
        ], "太短"),
    ],
)
def test_fade_single_or_too_short_clips_have_visible_safe_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    variant: str, clips: list[dict[str, Any]], expected_warning: str,
) -> None:
    video = _make_video(tmp_path / f"fade-{variant}.mp4")
    with Provider() as provider:
        provider.clips = clips
        app = _stack(tmp_path, monkeypatch, provider)
        worker = _worker(app)
        with _client(app) as client:
            _register(client, f"Fade-{variant}")
            project = _create_project(client, f"Fade-{variant}")
            asset = _upload(client, project["project_id"], video)
            _create_assessment(
                client, project["project_id"], asset["asset_id"],
                key=f"fade-{variant}-assessment", mode="collaborative", fade=True,
            )
            workspace = _finish_collaborative_render(client, worker, project["project_id"])
            render = workspace["jobs"][-1]
            assert any(expected_warning in warning for warning in render["result"]["warnings"])
            assert not any("淡黑转场" in effect for effect in render["result"]["effects"])
            _assert_valid_download(client, workspace["artifacts"][0])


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
            stored_music = io_path(app.state.asset_service.store.resolve(storage_key))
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
