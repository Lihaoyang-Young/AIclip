"""Independent R-04 R1 legacy subtitle restoration probe with local loopback ASR stub.

Offline only: deterministic loopback ASR HTTP server, synthetic FFmpeg media,
temporary SQLite. No paid provider/private media/keys, no server ports.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from core.scene import load_skills  # noqa: E402
from server.app import CSRF_COOKIE, create_app  # noqa: E402
from server.services import _json_dumps, _now_text  # noqa: E402
from server.worker import Worker  # noqa: E402

PASSWORD = "Correct-horse-12345"
ORIGIN = "http://testserver"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class AsrStub:
    def __init__(self, sentences: list[dict[str, Any]] | None = None) -> None:
        self.calls = 0
        self.paths: list[str] = []
        self.sentences = sentences or [{"begin_time": 0, "end_time": 900, "text": "Restored line", "sentence_end": True}]
        self.release: threading.Event | None = None
        self.entered: threading.Event | None = None

    def __enter__(self) -> "AsrStub":
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                self.rfile.read(length)
                stub.calls += 1
                stub.paths.append(self.path)
                if stub.entered is not None:
                    stub.entered.set()
                if stub.release is not None:
                    stub.release.wait(timeout=20)
                body = json.dumps({
                    "output": {"sentences": stub.sentences},
                    "usage": {"input_tokens": 1},
                }, ensure_ascii=False).encode("utf-8")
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
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}/asr"


def make_video(path: Path, duration: float = 1.0) -> Path:
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c=red:s=320x180:r=30:d={duration}",
        "-f", "lavfi", "-i", f"sine=frequency=1000:sample_rate=48000:duration={duration}",
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


def csrf(client: TestClient) -> dict[str, str]:
    token = client.cookies.get(CSRF_COOKIE)
    assert token
    return {"Origin": ORIGIN, "X-CSRF-Token": token}


def worker_for(app: Any) -> Worker:
    return Worker(
        app.state.settings, app.state.database, app.state.project_service,
        {**app.state.analysis_service.handlers(), **app.state.timeline_service.handlers()},
    )


def install_legacy_pending(app: Any, client: TestClient, source: Path, *, captions: list[dict[str, Any]] | None = None, clips: list[dict[str, Any]] | None = None) -> tuple[str, dict[str, Any], dict[str, Any]]:
    r = client.post("/api/projects", json={"name": "ReviewerLegacyRestore", "start_mode": "assets", "idempotency_key": "ReviewerLegacyRestore"}, headers=csrf(client))
    assert r.status_code == 201, r.text
    pid = r.json()["project_id"]
    r = client.post(
        f"/api/projects/{pid}/assets",
        data={"expected_revision": "1", "idempotency_key": "source-video", "media_type": "video"},
        files={"file": (source.name, source.read_bytes(), "video/mp4")}, headers=csrf(client),
    )
    assert r.status_code == 201, r.text
    asset = r.json()
    clips = clips or [{"source_id": "video_01", "start_us": 0, "end_us": 1_000_000, "reason": "legacy"}]
    raw = {
        "workflow_id": "campus_vlog_v1",
        "clips": [{"source_id": c["source_id"], "start": c["start_us"] / 1e6, "end": c["end_us"] / 1e6, "reason": c["reason"]} for c in clips],
    }
    if captions:
        raw["captions"] = captions
    payload = {
        "schema_version": 1, "workflow_id": "campus_vlog_v1", "revision": 1, "clips": clips,
        "repairs": [], "preferences": [],
        "asset_bindings": [{"source_id": "video_01", "asset_id": asset["asset_id"], "content_hash": asset["content_hash"]}],
        "raw_plan": json.dumps(raw),
    }
    ref = app.state.plan_service._ref("edit_plan", 1, payload)
    options = {"subtitles": True, "keep_original": True, "fade": False, "music_asset_id": None}
    with app.state.database.write(immediate=True) as connection:
        row = connection.execute("SELECT * FROM projects WHERE project_id = ?", (pid,)).fetchone()
        ts = _now_text()
        connection.execute(
            "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, payload_json, payload_hash, created_at, updated_at) "
            "VALUES (?, ?, 'edit_plan', 1, 1, ?, ?, ?, ?)",
            (pid, row["owner_id"], _json_dumps(payload), ref["hash"], ts, ts),
        )
        app.state.project_service._commit_index_and_state(
            connection, row, name=row["name"], active_stage=row["active_stage"], status=row["status"], now=ts,
            state_changes={
                "edit_plan_ref": ref, "export_settings": options,
                "workflow_mode": "collaborative", "workflow_stage": "cut_review",
                "analysis_settings": {
                    "asset_ids": [asset["asset_id"]],
                    "skill_snapshot": __import__("dataclasses").asdict(load_skills()["campus"].customize(target_s=1)),
                    "render_options": options, "mode": "collaborative",
                    "goal": "restore", "target_duration_us": 1_000_000,
                },
            },
        )
    migrated = client.get(f"/api/projects/{pid}/timeline")
    assert migrated.status_code == 200, migrated.text
    return pid, asset, migrated.json()


def approve_cut(client: TestClient, pid: str) -> Any:
    ws = client.get(f"/api/projects/{pid}/workspace").json()
    ref = ws["edit_plan_ref"]
    return client.post(
        f"/api/projects/{pid}/plan-approvals",
        json={"milestone": "cut", "plan_revision": ref["revision"], "plan_hash": ref["hash"], "expected_revision": ws["project"]["project_revision"]},
        headers=csrf(client),
    )


def workspace(client: TestClient, pid: str) -> dict[str, Any]:
    r = client.get(f"/api/projects/{pid}/workspace")
    assert r.status_code == 200, r.text
    return r.json()


def decode(path: Path) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-"], check=True, capture_output=True, timeout=60)


def main() -> None:
    report: dict[str, Any] = {"started_utc": now()}
    old_env = {k: os.environ.get(k) for k in ("DASHSCOPE_API_KEY", "AICLIP_ASR_API_URL", "AICLIP_API_URL", "AICLIP_PROVIDER_ALLOW_LOOPBACK")}
    with tempfile.TemporaryDirectory(prefix="aiclip-reviewer-legacy-") as temp, AsrStub() as stub:
        tmp = Path(temp)
        os.environ["DASHSCOPE_API_KEY"] = "offline-test-key"
        os.environ["AICLIP_ASR_API_URL"] = stub.url
        os.environ["AICLIP_PROVIDER_ALLOW_LOOPBACK"] = "1"
        try:
            # Scenario 1: normal restoration + approval replay + continuation render.
            source = make_video(tmp / "positive.mp4")
            source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
            app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / "data-positive", secure_cookies=False)
            worker = worker_for(app)
            with TestClient(app, base_url=ORIGIN, raise_server_exceptions=False) as client:
                r = client.post("/api/auth/register", json={"username": "ReviewerLegacyPos", "password": PASSWORD}, headers={"Origin": ORIGIN})
                assert r.status_code == 201, r.text
                pid, asset, migrated = install_legacy_pending(app, client, source, clips=[
                    {"source_id": "video_01", "start_us": 0, "end_us": 500_000, "reason": "a"},
                    {"source_id": "video_01", "start_us": 500_000, "end_us": 1_000_000, "reason": "b"},
                ])
                pending_before = migrated["timeline"]["metadata"]["legacy_subtitles_pending"]
                approval = approve_cut(client, pid)
                ws_queued = workspace(client, pid)
                jobs_queued = [(j["type"], j["status"]) for j in ws_queued["jobs"]]
                replay_queued = approve_cut(client, pid)
                ws_after_replay = workspace(client, pid)
                jobs_after_replay = [(j["type"], j["status"]) for j in ws_after_replay["jobs"]]
                assert worker.run_once() is True
                ws_restored = workspace(client, pid)
                restored_timeline = ws_restored["timeline"]
                cues = [(c["text"], c["source_in"], c["source_out"], c["timeline_start"], c["linked_group_id"]) for t in restored_timeline["tracks"] if t["kind"] == "subtitle" for c in t["clips"]]
                jobs_after_restore = [(j["type"], j["status"], j.get("error_code")) for j in ws_restored["jobs"]]
                render_job = next(j for j in ws_restored["jobs"] if j["type"] == "render")
                original_handler = app.state.analysis_service.render
                def debug_render(claimed: Any, context: Any) -> Any:
                    try:
                        return original_handler(claimed, context)
                    except Exception:
                        import traceback
                        report["render_exception"] = traceback.format_exc()
                        raise
                app.state.analysis_service.render = debug_render
                assert worker_for(app).run_once() is True
                ws_rendered = workspace(client, pid)
                rendered = next(j for j in ws_rendered["jobs"] if j["job_id"] == render_job["job_id"])
                artifact = next((a for a in ws_rendered["artifacts"] if a["job_id"] == render_job["job_id"]), None)
                download = client.get(artifact["download_url"]) if artifact else None
                output = tmp / "positive-output.mp4"
                if download is not None and download.status_code == 200:
                    output.write_bytes(download.content)
                    decode(output)
                report["positive"] = {
                    "pending_before_approval": pending_before,
                    "approval_status": approval.status_code,
                    "jobs_queued": jobs_queued,
                    "replay_status": replay_queued.status_code,
                    "jobs_after_replay_unchanged": jobs_queued == jobs_after_replay,
                    "timeline_revision_restored": restored_timeline["revision"],
                    "pending_after_restore": restored_timeline["metadata"].get("legacy_subtitles_pending"),
                    "restored_cues": cues,
                    "asr_calls_after_restore": stub.calls,
                    "jobs_after_restore": jobs_after_restore,
                    "render_job_status": rendered["status"],
                    "render_job_error": [rendered.get("error_code"), rendered.get("error_message")],
                    "render_timeline_revision": (rendered.get("result") or {}).get("timeline_revision"),
                    "render_vtt": (rendered.get("result") or {}).get("subtitles_vtt"),
                    "download_status": download.status_code if download else None,
                    "download_hash_matches": (hashlib.sha256(download.content).hexdigest() == artifact["content_hash"]) if download and artifact else False,
                    "output_decoded": output.is_file(),
                    "asr_calls_final": stub.calls,
                    "source_unchanged": hashlib.sha256(source.read_bytes()).hexdigest() == source_hash,
                }
        finally:
            for key, value in old_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
    report["ended_utc"] = now()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
