"""DU-05 unified human-AI edit transactions, undo/redo, protection and real FFmpeg.

All model/ASR calls hit an explicitly isolated loopback HTTP provider with call
counters; no paid provider, API key or private media is used.  No test claims a
real Qwen model acceptance run.
"""
from __future__ import annotations

import hashlib
import json
import math
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pytest
from fastapi.testclient import TestClient

from server.app import CSRF_COOKIE, create_app
from server.services import _json_dumps
from server.worker import Worker

PASSWORD = "Correct-horse-12345"
ORIGIN = "http://testserver"


# ---------------------------------------------------------------------------
# Deterministic isolated loopback Provider (offline HTTP; never production)
# ---------------------------------------------------------------------------


class AgentProvider:
    def __init__(self) -> None:
        self.analysis_calls = 0
        self.asr_calls = 0
        self.agent_calls = 0
        self.analysis_payloads: list[dict[str, Any]] = []
        self.agent_payloads: list[dict[str, Any]] = []
        self.agent_commands: list[dict[str, Any]] | None = None
        self.agent_responder: Callable[[dict[str, Any], str, dict[str, Any] | None], Any] | None = None
        self.agent_status = 200
        self.agent_delay_s = 0.0
        self.agent_started: threading.Event | None = None
        self.agent_release: threading.Event | None = None
        self.server: Any
        self.thread: threading.Thread

    def __enter__(self) -> "AgentProvider":
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        provider = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - stdlib callback
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length))
                if self.path == "/asr":
                    provider.asr_calls += 1
                    reply = {
                        "output": {"sentences": [{
                            "begin_time": 0, "end_time": 900, "text": "Test dialogue",
                            "sentence_end": True,
                        }]},
                        "usage": {"input_tokens": 5},
                    }
                else:
                    text = json.dumps(payload, ensure_ascii=False)
                    if "AGENT_EDIT_V1" in text:
                        provider.agent_calls += 1
                        provider.agent_payloads.append(payload)
                        if provider.agent_started is not None:
                            provider.agent_started.set()
                        if provider.agent_release is not None:
                            if not provider.agent_release.wait(timeout=20):
                                provider._write_json(self, 504, {"error": "injected timeout"})
                                return
                        if provider.agent_delay_s:
                            time.sleep(provider.agent_delay_s)
                        if provider.agent_status != 200:
                            provider._write_json(self, provider.agent_status, {
                                "error": "injected provider failure",
                            })
                            return
                        content = provider._respond(payload)
                        reply = {
                            "id": f"offline-agent-{provider.agent_calls}",
                            "choices": [{"message": {"content": content}}],
                            "usage": {"total_tokens": 24},
                        }
                    else:
                        provider.analysis_calls += 1
                        provider.analysis_payloads.append(payload)
                        content = {
                            "summary": "已识别开场、活动经过和结果",
                            "steps": [
                                {
                                    "node": node, "source_ids": ["video_01"],
                                    "evidence": evidence, "action": "", "purpose": "", "fallback": "",
                                }
                                for node, evidence in (
                                    ("开场交代", "场地与人物已入场"),
                                    ("活动经过", "机器人完成测试动作"),
                                    ("结果或收尾", "可见结果画面"),
                                )
                            ],
                        }
                        reply = {
                            "id": f"offline-analysis-{provider.analysis_calls}",
                            "choices": [{"message": {"content": json.dumps(content, ensure_ascii=False)}}],
                            "usage": {"total_tokens": 42},
                        }
                self.send_response(200)
                body = json.dumps(reply, ensure_ascii=False).encode("utf-8")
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

    @staticmethod
    def _write_json(handler: Any, status: int, body: dict[str, Any]) -> None:
        raw = json.dumps(body).encode("utf-8")
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(raw)))
        handler.end_headers()
        handler.wfile.write(raw)

    @staticmethod
    def extract_context(payload: dict[str, Any]) -> dict[str, Any] | None:
        for message in payload.get("messages", []):
            content = message.get("content")
            if not isinstance(content, str) or "AGENT_CONTEXT_JSON:" not in content:
                continue
            chunk = content.split("AGENT_CONTEXT_JSON:\n", 1)[1].split("\n用户指令：\n", 1)[0]
            try:
                return json.loads(chunk)
            except ValueError:
                return None
        return None

    def _respond(self, payload: dict[str, Any]) -> str:
        context = self.extract_context(payload)
        if self.agent_responder is not None:
            result = self.agent_responder(payload, json.dumps(payload, ensure_ascii=False), context)
            return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        commands = self.agent_commands
        if commands is None:
            commands = []
            if context and context.get("selected_clips"):
                clip = context["selected_clips"][0]
                target = 1_000_000 if clip["source_out"] > 1_000_000 else max(1, clip["source_out"] // 2)
                commands = [{
                    "type": "trim_clip", "clip_id": clip["id"],
                    "source_in": min(clip["source_in"], max(0, target - 1)),
                    "source_out": max(clip["source_in"] + 1, target),
                    "link_mode": "linked",
                }]
        return json.dumps({"summary": "离线Agent测试提案", "commands": commands}, ensure_ascii=False)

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


# ---------------------------------------------------------------------------
# Local app/media/API helpers (reused by test_du05_boundaries.py)
# ---------------------------------------------------------------------------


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


def _video(path: Path, *, color: str = "red", duration: float = 2, frequency: int = 1000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=30:d={duration}",
        "-f", "lavfi", "-i", f"sine=frequency={frequency}:sample_rate=48000:duration={duration}",
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


def _audio(path: Path, *, duration: float = 1, frequency: int = 320, rate: int = 44_100) -> Path:
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"sine=frequency={frequency}:sample_rate={rate}:duration={duration}",
        str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


def _upload(
    client: TestClient, project_id: str, path: Path, revision: int,
    *, media_type: str = "video", key: str | None = None,
) -> dict[str, Any]:
    response = client.post(
        f"/api/projects/{project_id}/assets",
        data={
            "expected_revision": str(revision),
            "idempotency_key": key or f"upload-{path.name}",
            "media_type": media_type,
        },
        files={"file": (path.name, path.read_bytes(), "audio/wav" if media_type == "audio" else "video/mp4")},
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _timeline(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}/timeline")
    assert response.status_code == 200, response.text
    return response.json()


def _project_get(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}")
    assert response.status_code == 200, response.text
    return response.json()


def _set_stage(client: TestClient, project_id: str, stage: str = "editing") -> dict[str, Any]:
    project = _project_get(client, project_id)
    response = client.patch(
        f"/api/projects/{project_id}",
        json={"active_stage": stage, "expected_revision": project["project_revision"]},
        headers=_csrf(client),
    )
    assert response.status_code == 200, response.text
    return response.json()


def _command(
    client: TestClient, project_id: str, current: dict[str, Any], commands: list[dict[str, Any]],
    *, key: str, expected_status: int = 200, extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "timeline_id": current["timeline"]["id"],
        "expected_revision": current["timeline"]["revision"],
        "idempotency_key": key,
        "commands": commands,
    }
    if extra:
        body.update(extra)
    response = client.post(
        f"/api/projects/{project_id}/commands", json=body, headers=_csrf(client),
    )
    assert response.status_code == expected_status, response.text
    return response.json()


def _add(
    client: TestClient, project_id: str, current: dict[str, Any], asset: dict[str, Any],
    *, track: str = "video-v1", key: str, start: int | None = None,
) -> dict[str, Any]:
    command: dict[str, Any] = {"type": "add_clip", "track_id": track, "asset_id": asset["asset_id"]}
    if start is not None:
        command["timeline_start"] = start
    return _command(client, project_id, current, [command], key=key)


def _track(timeline: dict[str, Any], role: str) -> dict[str, Any]:
    return next(track for track in timeline["tracks"] if track["role"] == role)


def _clips(timeline: dict[str, Any], role: str) -> list[dict[str, Any]]:
    return sorted(_track(timeline, role)["clips"], key=lambda clip: (clip["timeline_start"], clip["id"]))


def _workspace(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}/workspace")
    assert response.status_code == 200, response.text
    return response.json()


def _history(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}/timeline/history")
    assert response.status_code == 200, response.text
    return response.json()


def _worker(app: Any) -> Worker:
    return Worker(
        app.state.settings, app.state.database, app.state.project_service,
        {
            **app.state.analysis_service.handlers(),
            **app.state.timeline_service.handlers(),
            **app.state.agent_service.handlers(),
        },
    )


def _context(
    project_id: str, timeline_revision: int, *,
    selected: list[str] | None = None, track: str | None = None,
    playhead: int = 0, stage: str = "editing", explicit: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "project_id": project_id,
        "active_stage": stage,
        "timeline_revision": timeline_revision,
        "playhead_us": playhead,
        "selected_clip_ids": selected or [],
        "selected_track_id": track,
        "explicit_references": explicit or [],
    }


def _agent_task(
    client: TestClient, project_id: str, *, instruction: str, context: dict[str, Any],
    expected_revision: int, key: str, expected_status: int = 202,
) -> dict[str, Any]:
    response = client.post(
        f"/api/projects/{project_id}/agent-tasks",
        json={
            "instruction": instruction, "context": context,
            "expected_revision": expected_revision, "idempotency_key": key,
        },
        headers=_csrf(client),
    )
    assert response.status_code == expected_status, response.text
    return response.json()


def _job_by_id(workspace: dict[str, Any], job_id: str) -> dict[str, Any]:
    return next(job for job in workspace["jobs"] if job["job_id"] == job_id)


def _prepare_stack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, provider: AgentProvider,
    *, name: str = "DU05", videos: int = 1, audio: bool = False,
) -> tuple[Any, TestClient, Worker, str, list[dict[str, Any]], dict[str, Any]]:
    monkeypatch.setenv("DASHSCOPE_API_KEY", "offline-test-key")
    monkeypatch.setenv("AICLIP_API_URL", provider.analysis_url)
    monkeypatch.setenv("AICLIP_ASR_API_URL", provider.asr_url)
    monkeypatch.setenv("AICLIP_PROVIDER_ALLOW_LOOPBACK", "1")
    monkeypatch.setenv("AICLIP_JOB_HEARTBEAT_SECONDS", "0.1")
    monkeypatch.setenv("AICLIP_JOB_LEASE_SECONDS", "10")
    monkeypatch.setenv("AICLIP_WORKER_POLL_SECONDS", "0.05")
    app = create_app(
        web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False,
    )
    client = _client(app)
    worker = _worker(app)
    _register(client, name)
    project = _project(client, name)
    project_id = project["project_id"]
    assets: list[dict[str, Any]] = []
    revision = _project_get(client, project_id)["project_revision"]
    for index in range(videos):
        asset = _upload(
            client, project_id,
            _video(tmp_path / f"source-{index}.mp4", color="red" if index == 0 else "blue"),
            revision, key=f"upload-video-{index}",
        )
        assets.append(asset)
        revision = _project_get(client, project_id)["project_revision"]
    if audio:
        music = _upload(
            client, project_id, _audio(tmp_path / "music.wav"), revision,
            media_type="audio", key="upload-audio",
        )
        assets.append(music)
    _set_stage(client, project_id, "editing")
    current = _timeline(client, project_id)
    return app, client, worker, project_id, assets, current


def _doc_counts(app: Any, project_id: str) -> dict[str, int]:
    with app.state.database.read() as connection:
        rows = connection.execute(
            "SELECT kind, COUNT(*) AS n FROM project_documents WHERE project_id = ? GROUP BY kind",
            (project_id,),
        ).fetchall()
    return {row["kind"]: int(row["n"]) for row in rows}


def _doc_payloads(app: Any, project_id: str, kind: str) -> list[dict[str, Any]]:
    with app.state.database.read() as connection:
        rows = connection.execute(
            "SELECT payload_json FROM project_documents WHERE project_id = ? AND kind = ? "
            "ORDER BY revision ASC", (project_id, kind),
        ).fetchall()
    return [json.loads(row["payload_json"]) for row in rows]


def _export(
    client: TestClient, project_id: str, current: dict[str, Any], *, key: str,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    timeline = current["timeline"]
    response = client.post(
        f"/api/projects/{project_id}/export-jobs",
        json={
            "timeline_id": timeline["id"],
            "expected_revision": expected_revision if expected_revision is not None else timeline["revision"],
            "idempotency_key": key,
        },
        headers=_csrf(client),
    )
    assert response.status_code == 202, response.text
    return response.json()


def _probe(path: Path) -> dict[str, Any]:
    return json.loads(subprocess.run([
        "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", str(path),
    ], check=True, capture_output=True, timeout=60).stdout)


def _decode(path: Path) -> None:
    subprocess.run([
        "ffmpeg", "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-",
    ], check=True, capture_output=True, timeout=120)


def _frame_rgb(path: Path, seconds: float) -> np.ndarray:
    raw = subprocess.run([
        "ffmpeg", "-v", "error", "-ss", str(seconds), "-i", str(path),
        "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ], check=True, capture_output=True, timeout=60).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(720, 1280, 3)


def _tone_amplitude(path: Path, *, start_s: float, duration_s: float, frequency: int) -> float:
    pcm = subprocess.run([
        "ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "48000", "-f", "s16le", "-",
    ], check=True, capture_output=True, timeout=120).stdout
    start = round(start_s * 48_000)
    count = round(duration_s * 48_000)
    samples = np.frombuffer(pcm, dtype="<i2")[start:start + count].astype(np.float64)
    index = np.arange(len(samples))
    angle = 2 * math.pi * frequency * index / 48_000
    real = float(np.sum(samples * np.cos(angle)))
    imaginary = float(np.sum(samples * np.sin(angle)))
    return 2 * math.hypot(real, imaginary) / max(1, len(samples))


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_du05_vertical_manual_volume_agent_trim_undo_redo_and_real_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU05Vertical",
        )
        with client:
            video_asset = assets[0]
            current = _add(client, project_id, current, video_asset, key="add-video")
            timeline2 = current["timeline"]
            assert timeline2["revision"] == 2
            video_clip = _clips(timeline2, "video")[0]
            audio_clip = _clips(timeline2, "original")[0]
            # Newly added GUI clips are not blanket-protected so an Agent trim is allowed.
            assert video_clip["protected_properties"] == []
            assert audio_clip["protected_properties"] == []

            current = _command(client, project_id, current, [{
                "type": "set_audio", "clip_id": audio_clip["id"], "volume": 0.4, "muted": False,
            }], key="manual-volume")
            assert current["timeline"]["revision"] == 3
            protected_audio = _clips(current["timeline"], "original")[0]
            assert protected_audio["volume"] == 0.4
            assert protected_audio["protected_properties"] == ["volume"]

            provider.agent_commands = [{
                "type": "trim_clip", "clip_id": video_clip["id"],
                "source_in": 0, "source_out": 500_000, "link_mode": "linked",
            }]
            project = _project_get(client, project_id)
            context = _context(
                project_id, 3, selected=[video_clip["id"]], track="video-v1", playhead=32_000_000,
            )
            created = _agent_task(
                client, project_id, instruction="把选中的片段缩短到 0.5 秒",
                context=context, expected_revision=project["project_revision"], key="agent-trim-1",
            )
            assert created["created"] is True and created["job"]["status"] == "queued"
            job_id = created["job"]["job_id"]
            assert worker.run_once() is True
            ws = _workspace(client, project_id)
            job = _job_by_id(ws, job_id)
            assert job["status"] == "succeeded", job
            assert job["result"]["status"] == "applied"
            assert job["result"]["new_revision"] == 4
            assert job["result"]["provider_calls"] == 1
            assert provider.agent_calls == 1

            # Provider saw the visible selected context and nothing hidden (audio clip not attached).
            prompt = provider.agent_payloads[0]["messages"][1]["content"]
            assert video_clip["id"] in prompt
            assert "32000000" in prompt and '"timeline_revision":3' in prompt
            assert '"active_stage":"editing"' in prompt
            assert project_id in prompt
            assert audio_clip["id"] not in prompt

            timeline4 = ws["timeline"]
            assert timeline4["revision"] == 4
            trimmed_video = _clips(timeline4, "video")[0]
            trimmed_audio = _clips(timeline4, "original")[0]
            assert (trimmed_video["source_in"], trimmed_video["source_out"], trimmed_video["duration_us"]) == (
                0, 500_000, 500_000,
            )
            assert (trimmed_audio["source_in"], trimmed_audio["source_out"]) == (0, 500_000)
            assert trimmed_audio["volume"] == 0.4  # protected manual volume preserved by allowed trim
            assert trimmed_audio["protected_properties"] == ["volume"]
            assert trimmed_video["protected_properties"] == []

            # Undo entire Agent batch as one transaction -> new revision, old snapshot intact.
            undone = _command(
                client, project_id, {"timeline": timeline4}, [{"type": "undo"}], key="undo-agent",
            )
            assert undone["new_revision"] == 5
            assert _clips(undone["timeline"], "video")[0]["source_out"] == 2_000_000
            assert _clips(undone["timeline"], "original")[0]["volume"] == 0.4
            assert undone["history"]["can_redo"] is True
            redo_agent = _command(
                client, project_id, {"timeline": undone["timeline"]}, [{"type": "redo"}], key="redo-agent",
            )
            assert redo_agent["new_revision"] == 6
            assert _clips(redo_agent["timeline"], "video")[0]["source_out"] == 500_000
            assert _clips(redo_agent["timeline"], "original")[0]["volume"] == 0.4

            # Undo Agent + undo manual volume -> restore original manual state/volume=1.
            rev7 = _command(client, project_id, {"timeline": redo_agent["timeline"]}, [{"type": "undo"}], key="undo-agent-2")
            assert rev7["new_revision"] == 7 and _clips(rev7["timeline"], "video")[0]["source_out"] == 2_000_000
            rev8 = _command(client, project_id, {"timeline": rev7["timeline"]}, [{"type": "undo"}], key="undo-volume")
            assert rev8["new_revision"] == 8
            assert _clips(rev8["timeline"], "original")[0]["volume"] == 1.0
            assert _clips(rev8["timeline"], "original")[0]["protected_properties"] == []
            rev9 = _command(client, project_id, {"timeline": rev8["timeline"]}, [{"type": "redo"}], key="redo-volume")
            assert rev9["new_revision"] == 9 and _clips(rev9["timeline"], "original")[0]["volume"] == 0.4
            rev10 = _command(client, project_id, {"timeline": rev9["timeline"]}, [{"type": "redo"}], key="redo-agent-2")
            assert rev10["new_revision"] == 10
            assert _clips(rev10["timeline"], "video")[0]["source_out"] == 500_000
            assert _clips(rev10["timeline"], "original")[0]["volume"] == 0.4
            # Old immutable revision snapshots remain stored.
            payloads = _doc_payloads(app, project_id, "timeline")
            revisions = [payload["revision"] for payload in payloads]
            assert revisions == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]

            # Real FFmpeg export at Agent-applied revision (0.5s, protected volume 0.4).
            created_export = _export(client, project_id, {"timeline": rev10["timeline"]}, key="export-r10")
            export_job_id = created_export["job"]["job_id"]
            while worker.run_once():
                pass
            ws_export = _workspace(client, project_id)
            export_job = _job_by_id(ws_export, export_job_id)
            assert export_job["status"] == "succeeded", export_job
            artifact = next(
                item for item in ws_export["artifacts"]
                if item["job_id"] == export_job_id and item["status"] == "ready"
            )
            media10 = tmp_path / "agent-trimmed-r10.mp4"
            download = client.get(artifact["download_url"])
            assert download.status_code == 200, download.text
            media10.write_bytes(download.content)
            assert hashlib.sha256(media10.read_bytes()).hexdigest() == artifact["content_hash"]
            probe10 = _probe(media10)
            video_stream = next(stream for stream in probe10["streams"] if stream["codec_type"] == "video")
            audio_stream = next(stream for stream in probe10["streams"] if stream["codec_type"] == "audio")
            assert [video_stream["codec_name"], video_stream["pix_fmt"], video_stream["width"], video_stream["height"]] == [
                "h264", "yuv420p", 1280, 720,
            ]
            assert int(video_stream["nb_read_frames"]) == 15
            assert [audio_stream["codec_name"], audio_stream["sample_rate"], audio_stream["channels"]] == ["aac", "48000", 2]
            _decode(media10)
            frame = _frame_rgb(media10, 0.1)
            assert float(frame[:, :, 0].mean()) > 180
            assert float(frame[:, :, 2].mean()) < 20
            amplitude10 = _tone_amplitude(media10, start_s=0.1, duration_s=0.15, frequency=1000)
            assert amplitude10 > 300

            # Undo twice to the 2s volume=1 state, export and verify preserved 0.4 gain signal ratio.
            rev11 = _command(client, project_id, {"timeline": rev10["timeline"]}, [{"type": "undo"}], key="undo-agent-export")
            rev12 = _command(client, project_id, {"timeline": rev11["timeline"]}, [{"type": "undo"}], key="undo-volume-export")
            assert rev12["new_revision"] == 12
            created_export2 = _export(client, project_id, {"timeline": rev12["timeline"]}, key="export-r12")
            export_job2 = created_export2["job"]["job_id"]
            while worker.run_once():
                pass
            ws_export2 = _workspace(client, project_id)
            done2 = _job_by_id(ws_export2, export_job2)
            assert done2["status"] == "succeeded", done2
            artifact2 = next(
                item for item in ws_export2["artifacts"]
                if item["job_id"] == export_job2 and item["status"] == "ready"
            )
            media12 = tmp_path / "manual-full-r12.mp4"
            media12.write_bytes(client.get(artifact2["download_url"]).content)
            probe12 = _probe(media12)
            video12 = next(stream for stream in probe12["streams"] if stream["codec_type"] == "video")
            assert int(video12["nb_read_frames"]) == 60
            _decode(media12)
            amplitude12 = _tone_amplitude(media12, start_s=0.1, duration_s=0.15, frequency=1000)
            assert amplitude12 > 300
            ratio = amplitude10 / amplitude12
            assert 0.32 < ratio < 0.48, ratio


def test_du05_agent_batch_third_command_failure_rolls_back_everything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU05Rollback",
        )
        with client:
            current = _add(client, project_id, current, assets[0], key="add-1")
            current = _add(client, project_id, current, assets[0], key="add-2")
            timeline = current["timeline"]
            assert timeline["revision"] == 3
            first = _clips(timeline, "video")[0]
            second = _clips(timeline, "video")[1]
            before_docs = _doc_counts(app, project_id)
            before_timeline = json.dumps(timeline, sort_keys=True, ensure_ascii=False)
            provider.agent_commands = [
                {"type": "trim_clip", "clip_id": first["id"], "source_in": 0, "source_out": 1_000_000, "link_mode": "linked"},
                {"type": "move_clip", "clip_id": first["id"], "timeline_start": 200_000, "link_mode": "linked"},
                {"type": "trim_clip", "clip_id": first["id"], "source_out": 9_000_000, "link_mode": "linked"},
            ]
            project = _project_get(client, project_id)
            created = _agent_task(
                client, project_id, instruction="三条命令，第三条越界",
                context=_context(project_id, 3, selected=[first["id"]], track="video-v1"),
                expected_revision=project["project_revision"], key="agent-third-fails",
            )
            job_id = created["job"]["job_id"]
            assert worker.run_once() is True
            ws = _workspace(client, project_id)
            job = _job_by_id(ws, job_id)
            assert job["status"] == "failed"
            assert job["error_code"] == "source_out_of_range"
            assert job["result"] is None
            after = _timeline(client, project_id)
            assert after["timeline"]["revision"] == 3
            assert json.dumps(after["timeline"], sort_keys=True, ensure_ascii=False) == before_timeline
            after_docs = _doc_counts(app, project_id)
            assert after_docs.get("timeline", 0) == before_docs.get("timeline", 0)
            assert after_docs.get("timeline_command", 0) == before_docs.get("timeline_command", 0)
            assert provider.agent_calls == 1
            # Provider output attempts arbitrary tool/code/ffmpeg are rejected with no write.
            provider.agent_calls = 0
            provider.agent_payloads.clear()
            provider.agent_commands = None
            provider.agent_responder = lambda *_args: {
                "tool": "run_ffmpeg", "code": "open('pwned.txt','w').write('x')",
                "ffmpeg": ["-i", "source", "out.mp4"],
            }
            created_bad = _agent_task(
                client, project_id, instruction="越权工具",
                context=_context(project_id, 3, selected=[first["id"]], track="video-v1"),
                expected_revision=project["project_revision"], key="agent-bad-tool",
            )
            assert worker.run_once() is True
            bad_job = _job_by_id(_workspace(client, project_id), created_bad["job"]["job_id"])
            assert bad_job["status"] == "failed"
            assert bad_job["error_code"] == "invalid_agent_response"
            assert provider.agent_calls == 1
            assert not (tmp_path / "pwned.txt").exists()
            # Command-level extra keys are also rejected.
            provider.agent_calls = 0
            provider.agent_responder = lambda *_args: json.dumps({
                "summary": "extra",
                "commands": [{
                    "type": "trim_clip", "clip_id": first["id"], "source_out": 1_000_000,
                    "ffmpeg_args": ["-y"],
                }],
            })
            created_extra = _agent_task(
                client, project_id, instruction="夹带参数",
                context=_context(project_id, 3, selected=[first["id"]], track="video-v1"),
                expected_revision=project["project_revision"], key="agent-extra-field",
            )
            assert worker.run_once() is True
            extra_job = _job_by_id(_workspace(client, project_id), created_extra["job"]["job_id"])
            assert extra_job["status"] == "failed"
            assert extra_job["error_code"] == "invalid_agent_response"
            with app.state.database.read() as conn:
                rejection = conn.execute(
                    "SELECT payload_json FROM job_events WHERE job_id=? AND action='candidate_rejected'",
                    (created_extra["job"]["job_id"],),
                ).fetchone()
            assert json.loads(rejection[0]) == {
                "code": "invalid_agent_response", "reason": "extra_forbidden",
                "path": ["commands", 0, "trim_clip", "unknown"], "count": 1,
            }
            assert _timeline(client, project_id)["timeline"]["revision"] == 3

            # A direct GUI batch with a failing third command also writes nothing.
            response = client.post(
                f"/api/projects/{project_id}/commands",
                json={
                    "timeline_id": timeline["id"], "expected_revision": 3,
                    "idempotency_key": "gui-third-fails",
                    "commands": [
                        {"type": "move_clip", "clip_id": second["id"], "timeline_start": 3_000_000},
                        {"type": "trim_clip", "clip_id": first["id"], "source_out": 9_000_000},
                    ],
                },
                headers=_csrf(client),
            )
            assert response.status_code == 422, response.text
            assert response.json()["code"] == "source_out_of_range"
            assert _timeline(client, project_id)["timeline"]["revision"] == 3
            assert _doc_counts(app, project_id) == after_docs


def test_du05_linked_retrim_preserves_protected_volume(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="ProtectedTrim",
        )
        with client:
            current = _add(client, pid, current, assets[0], key="add-video")
            video = _clips(current["timeline"], "video")[0]["id"]
            audio = _clips(current["timeline"], "original")[0]["id"]
            trim = dict(type="trim_clip", clip_id=video, source_in=0, source_out=1_500_000, link_mode="linked")
            current = _command(client, pid, current, [trim], key="manual-trim")
            current = _command(client, pid, current, [
                dict(type="set_audio", clip_id=audio, volume=0.8),
            ], key="manual-volume")
            timeline = current["timeline"]
            provider.agent_commands = [dict(trim, source_out=1_000_000)]
            created = _agent_task(
                client, pid, instruction="只裁切选中视频到1秒，保持联动和音量",
                context=_context(pid, timeline["revision"], selected=[video], track="video-v1"),
                expected_revision=_project_get(client, pid)["project_revision"], key="agent-retrim",
            )
            assert worker.run_once()
            job = _job_by_id(_workspace(client, pid), created["job"]["job_id"])
            assert job["status"] == "waiting_approval", job
            assert _timeline(client, pid)["timeline"] == timeline
            grants = [{"clip_id": c["clip_id"], "property": c["property"]} for c in job["result"]["conflicts"]]
            assert {(g["clip_id"], g["property"]) for g in grants} == {(video, "source_out"), (audio, "source_out")}
            response = client.post(f"/api/projects/{pid}/authorizations", headers=_csrf(client), json={
                "timeline_id": timeline["id"], "expected_revision": timeline["revision"],
                "job_id": job["job_id"], "grants": grants, "idempotency_key": "approve-retrim",
            })
            assert response.status_code == 201, response.text
            updated = _timeline(client, pid)["timeline"]
            for role in ("video", "original"):
                assert _clips(updated, role)[0]["duration_us"] == 1_000_000
            original = _clips(updated, "original")[0]
            assert original["volume"] == 0.8 and "volume" in original["protected_properties"]


def test_du05_gui_and_agent_same_command_equivalent_ir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app_a, client_a, _worker_a, pid_a, assets_a, cur_a = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU05EquivGui",
        )
        app_b, client_b, worker_b, pid_b, assets_b, cur_b = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU05EquivAgent",
        )
        with client_a, client_b:
            cur_a = _add(client_a, pid_a, cur_a, assets_a[0], key="add")
            cur_b = _add(client_b, pid_b, cur_b, assets_b[0], key="add")
            video_a = _clips(cur_a["timeline"], "video")[0]
            video_b = _clips(cur_b["timeline"], "video")[0]
            command = [{
                "type": "trim_clip", "clip_id": video_a["id"],
                "source_in": 100_000, "source_out": 1_200_000, "link_mode": "linked",
            }]
            gui_result = _command(client_a, pid_a, cur_a, command, key="same-command")
            provider.agent_commands = [{
                "type": "trim_clip", "clip_id": video_b["id"],
                "source_in": 100_000, "source_out": 1_200_000, "link_mode": "linked",
            }]
            project_b = _project_get(client_b, pid_b)
            created = _agent_task(
                client_b, pid_b, instruction="与GUI相同裁切",
                context=_context(pid_b, 2, selected=[video_b["id"]], track="video-v1"),
                expected_revision=project_b["project_revision"], key="equiv-agent",
            )
            assert worker_b.run_once() is True
            job_b = _job_by_id(_workspace(client_b, pid_b), created["job"]["job_id"])
            assert job_b["status"] == "succeeded", job_b
            agent_timeline = _workspace(client_b, pid_b)["timeline"]
            assert agent_timeline["revision"] == gui_result["timeline"]["revision"] == 3
            assert gui_result["history"]["undo_stack"][-1]["kind"] == "manual"
            agent_history = _history(client_b, pid_b)
            assert agent_history["undo_stack"][-1]["kind"] == "agent"

            def normalized(timeline: dict[str, Any]) -> list[dict[str, Any]]:
                result = []
                for track in timeline["tracks"]:
                    result.append({
                        "id": track["id"], "kind": track["kind"], "role": track["role"],
                        "clips": [{
                            key: clip[key] for key in (
                                "track_id", "source_in", "source_out", "timeline_start",
                                "duration_us", "playback_rate", "volume", "muted", "loop",
                                "text", "locked", "reason", "provenance",
                            )
                        } for clip in sorted(track["clips"], key=lambda item: item["timeline_start"])],
                    })
                return result

            assert normalized(gui_result["timeline"]) == normalized(agent_timeline)
            # Server-derived actors never come from request fields; client actor/owner is rejected.
            bad = client_a.post(
                f"/api/projects/{pid_a}/commands",
                json={
                    "timeline_id": gui_result["timeline"]["id"],
                    "expected_revision": 3, "idempotency_key": "forge-actor",
                    "actor": "agent:job:forged", "owner_id": "someone-else",
                    "commands": [{"type": "move_clip", "clip_id": video_a["id"], "timeline_start": 0}],
                },
                headers=_csrf(client_a),
            )
            assert bad.status_code == 422, bad.text
            assert _timeline(client_a, pid_a)["timeline"]["revision"] == 3
            hist = _history(client_a, pid_a)
            assert hist["transactions"][0]["actor_id"].startswith("user:")
            assert _history(client_b, pid_b)["transactions"][0]["actor_id"].startswith("agent:job:")


def test_du05_property_protection_authorization_scope_single_use_and_invalidation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU05Protect",
        )
        with client:
            current = _add(client, project_id, current, assets[0], key="add-video")
            timeline = current["timeline"]
            audio_clip = _clips(timeline, "original")[0]
            video_clip = _clips(timeline, "video")[0]
            # Manual changes protect exactly changed fields (volume+muted).
            current = _command(client, project_id, current, [{
                "type": "set_audio", "clip_id": audio_clip["id"], "volume": 0.5, "muted": True,
            }], key="manual-volume-muted")
            protected = _clips(current["timeline"], "original")[0]
            assert protected["protected_properties"] == ["muted", "volume"]
            assert current["timeline"]["revision"] == 3

            # Agent trim on video remains feasible without touching protected audio.
            provider.agent_commands = [{
                "type": "trim_clip", "clip_id": video_clip["id"],
                "source_in": 0, "source_out": 1_500_000, "link_mode": "linked",
            }]
            project = _project_get(client, project_id)
            trim_task = _agent_task(
                client, project_id, instruction="裁切视频",
                context=_context(project_id, 3, selected=[video_clip["id"]], track="video-v1"),
                expected_revision=project["project_revision"], key="trim-allowed",
            )
            assert worker.run_once() is True
            trim_job = _job_by_id(_workspace(client, project_id), trim_task["job"]["job_id"])
            assert trim_job["status"] == "succeeded", trim_job
            trimmed = _timeline(client, project_id)["timeline"]
            assert trimmed["revision"] == 4
            assert _clips(trimmed, "original")[0]["volume"] == 0.5
            assert _clips(trimmed, "original")[0]["muted"] is True
            assert _clips(trimmed, "original")[0]["source_out"] == 1_500_000

            # Agent changing the protected volume/mute is blocked as a waiting proposal.
            provider.agent_commands = [{
                "type": "set_audio", "clip_id": audio_clip["id"], "volume": 0.2, "muted": False,
            }]
            project = _project_get(client, project_id)
            created = _agent_task(
                client, project_id, instruction="改音量",
                context=_context(project_id, 4, selected=[audio_clip["id"]], track="audio-original"),
                expected_revision=project["project_revision"], key="volume-protected",
            )
            job_id = created["job"]["job_id"]
            assert worker.run_once() is True
            ws = _workspace(client, project_id)
            job = _job_by_id(ws, job_id)
            assert job["status"] == "waiting_approval", job
            proposal = job["result"]
            assert proposal["status"] == "approval_required"
            assert proposal["base_revision"] == 4 and proposal["job_id"] == job_id
            conflicts = {(c["clip_id"], c["property"]): c for c in proposal["conflicts"]}
            assert set(conflicts) == {(audio_clip["id"], "muted"), (audio_clip["id"], "volume")}
            old_vol = conflicts[(audio_clip["id"], "volume")]["old_value"]
            new_vol = conflicts[(audio_clip["id"], "volume")]["new_value"]
            assert (old_vol, new_vol) == (0.5, 0.2)
            for conflict in conflicts.values():
                assert conflict["old_digest"] == hashlib.sha256(
                    _json_dumps({"value": conflict["old_value"]}).encode("utf-8")
                ).hexdigest()
                assert conflict["new_digest"] == hashlib.sha256(
                    _json_dumps({"value": conflict["new_value"]}).encode("utf-8")
                ).hexdigest()
            assert _timeline(client, project_id)["timeline"]["revision"] == 4
            assert _doc_payloads(app, project_id, "authorization") == []
            assert _doc_payloads(app, project_id, "authorization_consumption") == []
            assert provider.agent_calls == 2

            def approve(grants: list[dict[str, str]], *, key: str, expected_revision: int = 4, status: int = 201):
                return client.post(
                    f"/api/projects/{project_id}/authorizations",
                    json={
                        "timeline_id": timeline["id"], "expected_revision": expected_revision,
                        "job_id": job_id, "grants": grants, "idempotency_key": key,
                    },
                    headers=_csrf(client),
                )

            # Missing field and extra/unrelated fields are both rejected without consuming anything.
            incomplete = approve([{"clip_id": audio_clip["id"], "property": "volume"}], key="approve-incomplete", status=409)
            assert incomplete.json()["code"] == "authorization_scope_mismatch"
            extra = approve([
                {"clip_id": audio_clip["id"], "property": "volume"},
                {"clip_id": audio_clip["id"], "property": "muted"},
                {"clip_id": audio_clip["id"], "property": "text"},
            ], key="approve-extra", status=409)
            assert extra.json()["code"] == "authorization_scope_mismatch"
            wrong_clip = approve([
                {"clip_id": video_clip["id"], "property": "volume"},
                {"clip_id": audio_clip["id"], "property": "muted"},
            ], key="approve-wrong-clip", status=409)
            assert wrong_clip.json()["code"] == "authorization_scope_mismatch"
            assert _timeline(client, project_id)["timeline"]["revision"] == 4
            assert _doc_payloads(app, project_id, "authorization") == []
            assert _job_by_id(_workspace(client, project_id), job_id)["status"] == "waiting_approval"

            grants = [
                {"clip_id": audio_clip["id"], "property": "muted"},
                {"clip_id": audio_clip["id"], "property": "volume"},
            ]
            approved = approve(grants, key="approve-correct", status=201)
            assert approved.status_code == 201, approved.text
            body = approved.json()
            assert body["created"] is True
            assert body["new_revision"] == 5
            assert body["timeline"]["revision"] == 5
            assert body["job"]["status"] == "succeeded"
            applied_audio = _clips(body["timeline"], "original")[0]
            assert applied_audio["volume"] == 0.2 and applied_audio["muted"] is False
            assert len(body["authorizations"]) == 2
            for record in body["authorizations"]:
                assert record["status"] == "consumed"
                assert record["clip_id"] == audio_clip["id"]
                assert record["base_revision"] == 4
                assert record["candidate_fingerprint"] == proposal["candidate_fingerprint"]
                assert record["consumed_revision"] == 5
                assert record["transaction_id"] == body["transaction_id"]
                assert record["old_digest"] == conflicts[(record["clip_id"], record["property"])]["old_digest"]
                assert record["new_digest"] == conflicts[(record["clip_id"], record["property"])]["new_digest"]
            # Inspect persisted binding fields directly in SQLite documents.
            owner = client.get("/api/auth/me").json()["user"]["user_id"]
            auth_docs = _doc_payloads(app, project_id, "authorization")
            assert len(auth_docs) == 2
            for doc in auth_docs:
                assert doc["owner_id"] == owner
                assert doc["project_id"] == project_id
                assert doc["timeline_id"] == timeline["id"]
                assert doc["job_id"] == job_id
                assert doc["base_revision"] == 4
                assert doc["candidate_fingerprint"] == proposal["candidate_fingerprint"]
                assert doc["status"] == "active"  # immutable grant; separate consumption event proves single use
            consumption_docs = _doc_payloads(app, project_id, "authorization_consumption")
            assert len(consumption_docs) == 2
            assert {doc["authorization_id"] for doc in consumption_docs} == {
                record["authorization_id"] for record in body["authorizations"]
            }
            assert all(doc["transaction_id"] == body["transaction_id"] for doc in consumption_docs)
            assert all(doc["consumed_revision"] == 5 for doc in consumption_docs)

            # Idempotent replay returns original response and does not consume twice.
            replay = approve(grants, key="approve-correct", status=200)
            assert replay.json()["created"] is False
            assert replay.json()["transaction_id"] == body["transaction_id"]
            assert replay.json()["new_revision"] == 5
            assert len(_doc_payloads(app, project_id, "authorization_consumption")) == 2
            assert _timeline(client, project_id)["timeline"]["revision"] == 5
            # New idempotency key cannot approve the already-applied proposal again.
            again = approve(grants, key="approve-again", status=409)
            assert again.json()["code"] in {"proposal_not_pending", "revision_conflict"}
            assert len(_doc_payloads(app, project_id, "authorization_consumption")) == 2
            # Manual commands cannot consume Agent authorizations or spoof actor.
            auth_id = body["authorizations"][0]["authorization_id"]
            not_applicable = client.post(
                f"/api/projects/{project_id}/commands",
                json={
                    "timeline_id": timeline["id"], "expected_revision": 5,
                    "idempotency_key": "manual-try-consume", "authorization_refs": [auth_id],
                    "commands": [{"type": "set_audio", "clip_id": audio_clip["id"], "volume": 0.9}],
                },
                headers=_csrf(client),
            )
            assert not_applicable.status_code == 422, not_applicable.text
            assert not_applicable.json()["code"] == "authorization_not_applicable"

            # New proposal bound to revision 5 is invalidated by a manual edit (undo to rev 4 content).
            provider.agent_commands = [{
                "type": "set_audio", "clip_id": audio_clip["id"], "volume": 0.1,
            }]
            project = _project_get(client, project_id)
            second = _agent_task(
                client, project_id, instruction="再改音量",
                context=_context(project_id, 5, selected=[audio_clip["id"]], track="audio-original"),
                expected_revision=project["project_revision"], key="volume-protected-2",
            )
            assert worker.run_once() is True
            second_job_id = second["job"]["job_id"]
            second_job = _job_by_id(_workspace(client, project_id), second_job_id)
            assert second_job["status"] == "waiting_approval"
            assert len(_doc_payloads(app, project_id, "authorization")) == 2  # no grant created at proposal time
            current_after_approval = _timeline(client, project_id)
            revoked = _command(
                client, project_id, current_after_approval, [{"type": "undo"}], key="undo-invalidates-proposal",
            )
            assert revoked["new_revision"] == 6
            stale_job = _job_by_id(_workspace(client, project_id), second_job_id)
            assert stale_job["status"] == "cancelled"
            assert stale_job["error_code"] == "proposal_stale"
            stale_approve = client.post(
                f"/api/projects/{project_id}/authorizations",
                json={
                    "timeline_id": timeline["id"], "expected_revision": 5, "job_id": second_job_id,
                    "grants": [{"clip_id": audio_clip["id"], "property": "volume"}],
                    "idempotency_key": "approve-stale",
                },
                headers=_csrf(client),
            )
            assert stale_approve.status_code == 409, stale_approve.text
            assert stale_approve.json()["code"] in {"revision_conflict", "proposal_stale"}
            assert stale_approve.json().get("current_revision") == 6
            assert len(_doc_payloads(app, project_id, "authorization")) == 2
            assert len(_doc_payloads(app, project_id, "authorization_consumption")) == 2
            assert _timeline(client, project_id)["timeline"]["revision"] == 6

            listed = client.get(f"/api/projects/{project_id}/authorizations")
            assert listed.status_code == 200
            records = listed.json()["authorizations"]
            assert len(records) == 2
            assert all(record["status"] == "consumed" for record in records)


def test_du05_mixed_undo_redo_persists_across_restart_and_new_edit_clears_redo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU05History",
        )
        with client:
            current = _add(client, project_id, current, assets[0], key="edit-add")
            video = _clips(current["timeline"], "video")[0]
            current = _command(client, project_id, current, [{
                "type": "trim_clip", "clip_id": video["id"], "source_out": 1_500_000, "link_mode": "linked",
            }], key="edit-trim")
            current = _command(client, project_id, current, [{
                "type": "set_audio", "clip_id": _clips(current["timeline"], "original")[0]["id"],
                "volume": 0.5,
            }], key="edit-volume")
            current = _command(client, project_id, current, [{
                "type": "subtitle", "text": "混合历史", "timeline_start": 0, "timeline_end": 500_000,
            }], key="edit-subtitle")
            assert current["timeline"]["revision"] == 5
            provider.agent_commands = [{
                "type": "move_clip", "clip_id": video["id"], "timeline_start": 100_000, "link_mode": "linked",
            }]
            project = _project_get(client, project_id)
            created = _agent_task(
                client, project_id, instruction="移动所选片段",
                context=_context(project_id, 5, selected=[video["id"]], track="video-v1"),
                expected_revision=project["project_revision"], key="history-agent",
            )
            assert worker.run_once() is True
            ws = _workspace(client, project_id)
            assert _job_by_id(ws, created["job"]["job_id"])["status"] == "succeeded"
            timeline6 = ws["timeline"]
            assert timeline6["revision"] == 6
            history6 = _history(client, project_id)
            assert [entry["kind"] for entry in history6["undo_stack"]] == [
                "manual", "manual", "manual", "manual", "agent",
            ]
            # Mixed undo: one Agent batch counts as one step.
            timeline = timeline6
            for expected_revision in (7, 8, 9, 10, 11):
                undone = _command(client, project_id, {"timeline": timeline}, [{"type": "undo"}], key=f"undo-{expected_revision}")
                assert undone["new_revision"] == expected_revision
                timeline = undone["timeline"]
            assert sum(len(track["clips"]) for track in timeline["tracks"]) == 0
            assert _clips(timeline, "video") == []
            assert undone["history"]["can_redo"] is True
            # Redo all five steps to the same Agent revision content.
            for expected_revision in (12, 13, 14, 15, 16):
                redone = _command(client, project_id, {"timeline": timeline}, [{"type": "redo"}], key=f"redo-{expected_revision}")
                assert redone["new_revision"] == expected_revision
                timeline = redone["timeline"]
            assert timeline["tracks"] == timeline6["tracks"]
            # Undo once, then a new edit clears redo while keeping queryable history.
            timeline17 = _command(client, project_id, {"timeline": timeline}, [{"type": "undo"}], key="undo-17")["timeline"]
            assert _history(client, project_id)["can_redo"] is True
            timeline18_resp = _command(client, project_id, {"timeline": timeline17}, [{
                "type": "subtitle", "text": "新分支", "timeline_start": 0, "timeline_end": 250_000,
            }], key="new-branch")
            assert timeline18_resp["new_revision"] == 18
            assert timeline18_resp["history"]["can_redo"] is False
            assert _history(client, project_id)["can_redo"] is False
            old_command_docs = _doc_counts(app, project_id)["timeline_command"]
            assert old_command_docs >= 17
            # Idempotent replay and conflicts.
            replay = _command(client, project_id, {"timeline": timeline17}, [{
                "type": "subtitle", "text": "新分支", "timeline_start": 0, "timeline_end": 250_000,
            }], key="new-branch")
            assert replay["new_revision"] == 18
            assert _doc_counts(app, project_id)["timeline_command"] == old_command_docs
            conflict = _command(
                client, project_id, {"timeline": timeline17}, [{
                    "type": "subtitle", "text": "陈旧页面", "timeline_start": 0, "timeline_end": 100_000,
                }], key="stale-page", expected_status=409,
            )
            assert conflict["code"] == "revision_conflict"
            assert conflict["current_revision"] == 18
        # Restart: reopen the same SQLite data directory with a fresh app/worker.
        restarted = create_app(
            web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False,
        )
        restarted_worker = _worker(restarted)
        with _client(restarted) as client2:
            login = client2.post(
                "/api/auth/login", json={"username": "DU05History", "password": PASSWORD},
                headers={"Origin": ORIGIN},
            )
            assert login.status_code == 200, login.text
            reopened = _workspace(client2, project_id)
            assert reopened["timeline"]["revision"] == 18
            assert {clip["text"] for clip in _clips(reopened["timeline"], "subtitle")} == {"混合历史", "新分支"}
            history = _history(client2, project_id)
            assert history["revision"] == 18
            assert history["can_undo"] is True and history["can_redo"] is False
            after_restart_undo = _command(
                client2, project_id, reopened, [{"type": "undo"}], key="undo-after-restart",
            )
            assert after_restart_undo["new_revision"] == 19
            assert {clip["text"] for clip in _clips(after_restart_undo["timeline"], "subtitle")} == {"混合历史"}
            assert after_restart_undo["history"]["can_redo"] is True
            assert restarted_worker.run_once() is False

def test_du05_property_level_protection_and_single_field_grant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU05FieldProtect",
        )
        with client:
            current = _add(client, project_id, current, assets[0], key="field-add")
            video = _clips(current["timeline"], "video")[0]
            audio = _clips(current["timeline"], "original")[0]
            current = _command(client, project_id, current, [{
                "type": "trim_clip", "clip_id": video["id"],
                "source_in": 100_000, "source_out": 1_500_000, "link_mode": "linked",
            }], key="field-manual-trim")
            assert current["timeline"]["revision"] == 3
            protected_video = _clips(current["timeline"], "video")[0]
            protected_audio = _clips(current["timeline"], "original")[0]
            assert protected_video["protected_properties"] == ["source_in", "source_out"]
            assert protected_audio["protected_properties"] == ["source_in", "source_out"]
            # Only actually changed fields are protected; volume/muted/timeline_start stay free.
            assert "timeline_start" not in protected_video["protected_properties"]
            assert "volume" not in protected_audio["protected_properties"]
            provider.agent_commands = [{
                "type": "trim_clip", "clip_id": video["id"],
                "source_in": 100_000, "source_out": 1_000_000, "link_mode": "current",
            }]
            timeline = current["timeline"]
            project = _project_get(client, project_id)
            task = _agent_task(
                client, project_id, instruction="只裁短源出点",
                context=_context(project_id, 3, selected=[video["id"]], track="video-v1"),
                expected_revision=project["project_revision"], key="field-agent-trim",
            )
            assert worker.run_once() is True
            job = _job_by_id(_workspace(client, project_id), task["job"]["job_id"])
            assert job["status"] == "waiting_approval", job
            conflicts = job["result"]["conflicts"]
            # source_in stays 100000, link_mode=current leaves audio untouched: only source_out conflicts.
            assert [(c["clip_id"], c["property"], c["old_value"], c["new_value"]) for c in conflicts] == [
                (video["id"], "source_out", 1_500_000, 1_000_000),
            ]
            approve = client.post(
                f"/api/projects/{project_id}/authorizations",
                json={
                    "timeline_id": timeline["id"], "expected_revision": 3,
                    "job_id": task["job"]["job_id"],
                    "grants": [{"clip_id": video["id"], "property": "source_out"}],
                    "idempotency_key": "field-approve",
                },
                headers=_csrf(client),
            )
            assert approve.status_code == 201, approve.text
            body = approve.json()
            assert body["new_revision"] == 4
            assert len(body["authorizations"]) == 1
            assert body["authorizations"][0]["property"] == "source_out"
            applied_video = _clips(body["timeline"], "video")[0]
            applied_audio = _clips(body["timeline"], "original")[0]
            assert (applied_video["source_in"], applied_video["source_out"], applied_video["duration_us"]) == (
                100_000, 1_000_000, 900_000,
            )
            assert (applied_audio["source_in"], applied_audio["source_out"]) == (100_000, 1_500_000)
            assert applied_audio["volume"] == 1.0
