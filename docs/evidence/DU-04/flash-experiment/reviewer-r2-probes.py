"""Independent R-04 R2 backend/contract probes for candidate ad24d2f.

Offline only: temp dirs, local FastAPI TestClient + SQLite + real Worker/FFmpeg,
local deterministic loopback ASR stub. No paid provider, private media, keys,
ports, or frontend/E2E processes. New reviewer-owned file; R1 evidence untouched.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from core.scene import load_skills  # noqa: E402
from server.app import CSRF_COOKIE, SESSION_COOKIE, create_app  # noqa: E402
from server.models import ErrorResponse, TimelineErrorResponse  # noqa: E402
from server.services import _json_dumps, _now_text  # noqa: E402
from server.timeline_models import MAX_TIMELINE_US  # noqa: E402
from server.worker import Worker  # noqa: E402

PASSWORD = "Correct-horse-12345"
ORIGIN = "http://testserver"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def make_video(path: Path, *, color: str = "red", duration: float = 1.0, freq: int = 1000, audio: bool = True) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    args = [
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=30:d={duration}",
    ]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=48000:duration={duration}"]
        args += ["-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)]
    else:
        args += ["-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(args, check=True, capture_output=True, timeout=60)
    return path


def make_music(path: Path, duration: float = 1.0, rate: int = 44100) -> Path:
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"sine=frequency=300:sample_rate={rate}:duration={duration}", str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


class AsrStub:
    def __init__(self, sentences: list[dict[str, Any]] | None = None) -> None:
        self.calls = 0
        self.sentences = sentences or [{"begin_time": 0, "end_time": 900, "text": "Restored line", "sentence_end": True}]
        self.entered: threading.Event | None = None
        self.release: threading.Event | None = None
        self.server: ThreadingHTTPServer
        self.thread: threading.Thread

    def __enter__(self) -> "AsrStub":
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                self.rfile.read(length)
                stub.calls += 1
                if stub.entered is not None:
                    stub.entered.set()
                if stub.release is not None:
                    stub.release.wait(timeout=20)
                body = json.dumps({"output": {"sentences": stub.sentences}, "usage": {"input_tokens": 1}}, ensure_ascii=False).encode("utf-8")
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


def set_asr_env(stub: AsrStub) -> dict[str, str | None]:
    keys = ("DASHSCOPE_API_KEY", "AICLIP_ASR_API_URL", "AICLIP_API_URL", "AICLIP_PROVIDER_ALLOW_LOOPBACK")
    old = {k: os.environ.get(k) for k in keys}
    os.environ["DASHSCOPE_API_KEY"] = "offline-test-key"
    os.environ["AICLIP_ASR_API_URL"] = stub.url
    os.environ["AICLIP_PROVIDER_ALLOW_LOOPBACK"] = "1"
    return old


def restore_env(old: dict[str, str | None]) -> None:
    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def client_for(app: Any) -> TestClient:
    return TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)


def csrf(client: TestClient) -> dict[str, str]:
    token = client.cookies.get(CSRF_COOKIE)
    assert token
    return {"Origin": ORIGIN, "X-CSRF-Token": token}


def register(client: TestClient, name: str) -> None:
    r = client.post("/api/auth/register", json={"username": name, "password": PASSWORD}, headers={"Origin": ORIGIN})
    assert r.status_code == 201, r.text


def create_project(client: TestClient, name: str) -> dict[str, Any]:
    r = client.post("/api/projects", json={"name": name, "start_mode": "assets", "idempotency_key": name}, headers=csrf(client))
    assert r.status_code == 201, r.text
    return r.json()


def upload(client: TestClient, pid: str, path: Path, *, media_type: str = "video", revision: int | None = None, key: str | None = None) -> dict[str, Any]:
    if revision is None:
        revision = int(client.get(f"/api/projects/{pid}").json()["project_revision"])
    r = client.post(
        f"/api/projects/{pid}/assets",
        data={"expected_revision": str(revision), "idempotency_key": key or f"up-{path.name}", "media_type": media_type},
        files={"file": (path.name, path.read_bytes(), "audio/wav" if media_type == "audio" else "video/mp4")},
        headers=csrf(client),
    )
    assert r.status_code == 201, r.text
    return r.json()


def worker_for(app: Any) -> Worker:
    return Worker(
        app.state.settings, app.state.database, app.state.project_service,
        {**app.state.analysis_service.handlers(), **app.state.timeline_service.handlers()},
    )


def workspace(client: TestClient, pid: str) -> dict[str, Any]:
    r = client.get(f"/api/projects/{pid}/workspace")
    assert r.status_code == 200, r.text
    return r.json()


def timeline_get(client: TestClient, pid: str) -> dict[str, Any]:
    r = client.get(f"/api/projects/{pid}/timeline")
    assert r.status_code == 200, r.text
    return r.json()


def clips(env: dict[str, Any] | dict[str, Any], role: str) -> list[dict[str, Any]]:
    tl = env["timeline"] if "timeline" in env else env
    return sorted(next(t for t in tl["tracks"] if t["role"] == role)["clips"], key=lambda c: (c["timeline_start"], c["id"]))


def command_raw(client: TestClient, pid: str, env: dict[str, Any], commands: list[dict[str, Any]], key: str) -> Any:
    tl = env["timeline"] if "timeline" in env else env
    return client.post(
        f"/api/projects/{pid}/commands",
        json={"timeline_id": tl["id"], "expected_revision": tl["revision"], "idempotency_key": key, "commands": commands},
        headers=csrf(client),
    )


def export_raw(client: TestClient, pid: str, env: dict[str, Any], key: str) -> Any:
    tl = env["timeline"] if "timeline" in env else env
    return client.post(
        f"/api/projects/{pid}/export-jobs",
        json={"timeline_id": tl["id"], "expected_revision": tl["revision"], "idempotency_key": key},
        headers=csrf(client),
    )


def recover_raw(client: TestClient, pid: str, tl: dict[str, Any] | None, key: str, *, timeline_id: str | None = None, expected_revision: int | None = None, headers: dict[str, str] | None = None) -> Any:
    body = {
        "timeline_id": timeline_id if timeline_id is not None else (tl["id"] if tl else "missing"),
        "expected_revision": expected_revision if expected_revision is not None else (tl["revision"] if tl else 1),
        "idempotency_key": key,
    }
    return client.post(f"/api/projects/{pid}/subtitle-recovery-jobs", json=body, headers=csrf(client) if headers is None else headers)


def install_legacy(app: Any, pid: str, asset: dict[str, Any], *, captions: list[Any] | None = None, export_settings: dict[str, Any] | None = None) -> dict[str, Any]:
    settings = export_settings if export_settings is not None else {"subtitles": True, "keep_original": True, "fade": False, "music_asset_id": None}
    clips_spec = [{"source_id": "video_01", "start_us": 0, "end_us": 1_000_000, "reason": "legacy"}]
    raw: dict[str, Any] = {
        "workflow_id": "campus_vlog_v1",
        "clips": [{"source_id": "video_01", "start": 0.0, "end": 1.0, "reason": "legacy"}],
    }
    if captions is not None:
        raw["captions"] = captions
    payload = {
        "schema_version": 1, "workflow_id": "campus_vlog_v1", "revision": 1, "clips": clips_spec,
        "repairs": [], "preferences": [],
        "asset_bindings": [{"source_id": "video_01", "asset_id": asset["asset_id"], "content_hash": asset["content_hash"]}],
        "raw_plan": json.dumps(raw),
    }
    ref = app.state.plan_service._ref("edit_plan", 1, payload)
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
                "edit_plan_ref": ref, "export_settings": settings,
                "workflow_mode": "collaborative", "workflow_stage": "cut_review",
                "analysis_settings": {
                    "asset_ids": [asset["asset_id"]],
                    "skill_snapshot": asdict(load_skills()["campus"].customize(target_s=1)),
                    "render_options": settings, "mode": "collaborative",
                    "goal": "R2 legacy restore", "target_duration_us": 1_000_000,
                },
            },
        )
    return payload


def approve_cut(client: TestClient, pid: str) -> Any:
    ws = workspace(client, pid)
    ref = ws["edit_plan_ref"]
    return client.post(
        f"/api/projects/{pid}/plan-approvals",
        json={"milestone": "cut", "plan_revision": ref["revision"], "plan_hash": ref["hash"], "expected_revision": ws["project"]["project_revision"]},
        headers=csrf(client),
    )


def decode(path: Path) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-"], check=True, capture_output=True, timeout=60)


def make_legacy_project(app: Any, client: TestClient, tmp: Path, name: str, *, captions: list[Any] | None = None, export_settings: dict[str, Any] | None = None) -> tuple[str, dict[str, Any], dict[str, Any]]:
    register(client, name)
    project = create_project(client, name)
    pid = project["project_id"]
    source = make_video(tmp / f"{name}.mp4")
    asset = upload(client, pid, source, revision=1)
    install_legacy(app, pid, asset, captions=captions, export_settings=export_settings)
    return pid, asset, timeline_get(client, pid)


def probe_f01_recovery_after_edit_and_old_retry(tmp: Path, stub: AsrStub) -> dict[str, Any]:
    app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / "data-f01-edit", secure_cookies=False)
    worker = worker_for(app)
    with client_for(app) as client:
        pid, asset, migrated = make_legacy_project(app, client, tmp, "R2RecoveryEdit")
        approval = approve_cut(client, pid)
        ws0 = workspace(client, pid)
        old_job = next(j for j in ws0["jobs"] if j["type"] == "timeline_subtitles")
        edited_resp = command_raw(client, pid, migrated, [{
            "type": "subtitle", "text": "Keep manual edit", "timeline_start": 100_000, "timeline_end": 500_000,
        }], "manual-edit")
        assert edited_resp.status_code == 200, edited_resp.text
        edited = edited_resp.json()["timeline"]
        assert worker.run_once() is True
        ws_failed = workspace(client, pid)
        failed = next(j for j in ws_failed["jobs"] if j["job_id"] == old_job["job_id"])
        export_blocked = export_raw(client, pid, edited, "export-pending-edited")
        replay_approval = approve_cut(client, pid)
        ws_after_replay = workspace(client, pid)
        jobs_after_replay = [(j["job_id"], j["type"], j["status"], j.get("error_code")) for j in ws_after_replay["jobs"]]
        # stale explicit recovery -> 409 current_revision
        stale_recovery = recover_raw(client, pid, edited, "recovery-stale", expected_revision=edited["revision"] - 1)
        recovered = recover_raw(client, pid, edited, "recovery-explicit-1")
        rbody = recovered.json()
        replay = recover_raw(client, pid, edited, "recovery-explicit-1")
        duplicate = recover_raw(client, pid, edited, "recovery-explicit-2")
        ws_queued = workspace(client, pid)
        queued_jobs = [(j["job_id"], j["type"], j["status"]) for j in ws_queued["jobs"]]
        new_job_id = rbody["job"]["job_id"]
        worker.run_once()  # subtitle recovery
        ws_restored = workspace(client, pid)
        restored_tl = ws_restored["timeline"]
        subtitle_texts = [c["text"] for c in clips(restored_tl, "subtitle")]
        new_job_state = next(j for j in ws_restored["jobs"] if j["job_id"] == new_job_id)
        old_job_state = next(j for j in ws_restored["jobs"] if j["job_id"] == old_job["job_id"])
        worker.run_once()  # continuation render
        ws_rendered = workspace(client, pid)
        render_job = next(j for j in ws_rendered["jobs"] if j["type"] == "render")
        artifact = next(a for a in ws_rendered["artifacts"] if a["job_id"] == render_job["job_id"])
        download = client.get(artifact["download_url"])
        out = tmp / "recovery-edit-output.mp4"
        out.write_bytes(download.content)
        decode(out)
        # Old failed input retried after explicit recovery must not overwrite new state.
        retry_old = client.post(
            f"/api/projects/{pid}/jobs/{old_job['job_id']}/retry",
            json={"expected_revision": ws_rendered["project"]["project_revision"], "idempotency_key": "retry-old-after-new"},
            headers=csrf(client),
        )
        old_retry_body = retry_old.json()
        worker.run_once()
        ws_after_old_retry = workspace(client, pid)
        old_retry_state = next((j for j in ws_after_old_retry["jobs"] if j["job_id"] == old_retry_body.get("job_id")), None)
        # Same key with different revision after prior job exists -> 409 idempotency_conflict
        same_key_wrong_rev = recover_raw(client, pid, edited, "recovery-explicit-1", expected_revision=edited["revision"] + 5)
        # Replaying after done returns original job and no extra ASR
        done_replay = recover_raw(client, pid, edited, "recovery-explicit-1")
        return {
            "probe": "f01_recovery_after_edit_and_old_retry",
            "pending_initial": migrated["timeline"]["metadata"].get("legacy_subtitles_pending"),
            "approval_status": approval.status_code,
            "edit_status": edited_resp.status_code,
            "old_job_after_conflict": {"status": failed["status"], "error_code": failed["error_code"]},
            "export_pending_status": export_blocked.status_code,
            "export_pending_code": export_blocked.json().get("code"),
            "approval_replay_status": replay_approval.status_code,
            "jobs_after_approval_replay": jobs_after_replay,
            "stale_recovery": {"status": stale_recovery.status_code, "code": stale_recovery.json().get("code"), "current_revision": stale_recovery.json().get("current_revision")},
            "recovery_status": recovered.status_code, "recovery_created": rbody.get("created"),
            "recovery_job_id": new_job_id,
            "replay_same_key": {"status": replay.status_code, "same_job": replay.json().get("job", {}).get("job_id") == new_job_id},
            "duplicate_active_key": {"status": duplicate.status_code, "same_job": duplicate.json().get("job", {}).get("job_id") == new_job_id},
            "jobs_after_queued": queued_jobs,
            "restored_revision": restored_tl["revision"],
            "restored_pending": restored_tl["metadata"].get("legacy_subtitles_pending"),
            "restored_subtitles": subtitle_texts,
            "new_subtitle_job_after_recovery": {"status": new_job_state["status"], "error_code": new_job_state.get("error_code")},
            "old_job_preserved": {"status": old_job_state["status"], "error_code": old_job_state.get("error_code")},
            "render": {"status": render_job["status"], "timeline_revision": (render_job.get("result") or {}).get("timeline_revision"), "vtt": (render_job.get("result") or {}).get("subtitles_vtt")},
            "download_status": download.status_code, "decode_ok": out.is_file(),
            "old_retry": {"status": retry_old.status_code, "job_status": None if old_retry_state is None else old_retry_state["status"], "error_code": None if old_retry_state is None else old_retry_state.get("error_code")},
            "timeline_unchanged_after_old_retry": ws_after_old_retry["timeline"] == restored_tl,
            "asr_calls_final": stub.calls,
            "same_key_wrong_rev": {"status": same_key_wrong_rev.status_code, "code": same_key_wrong_rev.json().get("code")},
            "done_replay": {"status": done_replay.status_code, "same_job": done_replay.json().get("job", {}).get("job_id") == new_job_id, "asr_calls_remaining": stub.calls},
        }


def probe_f01_recovery_after_running_cancel(tmp: Path, stub: AsrStub) -> dict[str, Any]:
    app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / "data-f01-cancel-running", secure_cookies=False)
    stub.entered = threading.Event()
    stub.release = threading.Event()
    calls_before = stub.calls
    with client_for(app) as client:
        pid, _, migrated = make_legacy_project(app, client, tmp, "R2RecoveryCancelDuring")
        approve_cut(client, pid)
        worker = worker_for(app)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(worker.run_once)
            assert stub.entered.wait(timeout=15), "ASR request did not start"
            ws_running = workspace(client, pid)
            job = next(j for j in ws_running["jobs"] if j["type"] == "timeline_subtitles")
            cancelled = client.post(f"/api/projects/{pid}/jobs/{job['job_id']}/cancel", headers=csrf(client))
            stub.release.set()
            assert future.result(timeout=40) is True
        stub.entered = None
        stub.release = None
        ws_after_cancel = workspace(client, pid)
        cancel_job = next(j for j in ws_after_cancel["jobs"] if j["job_id"] == job["job_id"])
        tl_after_cancel = timeline_get(client, pid)["timeline"]
        asr_calls_after_cancel = stub.calls - calls_before
        export_after_cancel = export_raw(client, pid, tl_after_cancel, "export-after-running-cancel")
        recover = recover_raw(client, pid, tl_after_cancel, "recovery-after-running-cancel")
        rec_body = recover.json()
        replay_approval = approve_cut(client, pid)
        ws_after_replay = workspace(client, pid)
        worker.run_once()  # explicit recovery ASR
        ws_restored = workspace(client, pid)
        restored_tl = ws_restored["timeline"]
        worker.run_once()  # continuation render
        ws_rendered = workspace(client, pid)
        render_job = next(j for j in ws_rendered["jobs"] if j["type"] == "render")
        artifact = next(a for a in ws_rendered["artifacts"] if a["job_id"] == render_job["job_id"])
        download = client.get(artifact["download_url"])
        out = tmp / "recovery-cancel-running-output.mp4"
        out.write_bytes(download.content)
        decode(out)
        return {
            "probe": "f01_recovery_after_running_cancel",
            "asr_started": True,
            "cancel_http_status": cancelled.status_code,
            "after_cancel": {
                "job_status": cancel_job["status"], "error_code": cancel_job.get("error_code"),
                "timeline_revision": tl_after_cancel["revision"],
                "timeline_equals_initial": tl_after_cancel == migrated["timeline"] if isinstance(migrated, dict) and "timeline" in migrated else None,
                "pending": tl_after_cancel["metadata"].get("legacy_subtitles_pending"),
                "subtitle_count": len(clips(tl_after_cancel, "subtitle")),
                "asr_calls": asr_calls_after_cancel,
            },
            "export_after_cancel": {"status": export_after_cancel.status_code, "code": export_after_cancel.json().get("code")},
            "approval_replay_status": replay_approval.status_code,
            "jobs_after_replay": [(j["job_id"], j["type"], j["status"], j.get("error_code")) for j in ws_after_replay["jobs"]],
            "recovery": {"status": recover.status_code, "created": rec_body.get("created"), "job_id": rec_body.get("job", {}).get("job_id")},
            "restored": {
                "revision": restored_tl["revision"], "pending": restored_tl["metadata"].get("legacy_subtitles_pending"),
                "subtitle_texts": [c["text"] for c in clips(restored_tl, "subtitle")],
                "cancelled_job_preserved": next(j for j in ws_rendered["jobs"] if j["job_id"] == job["job_id"])["status"] == "cancelled",
            },
            "render": {"status": render_job["status"], "timeline_revision": (render_job.get("result") or {}).get("timeline_revision")},
            "download_status": download.status_code, "decode_ok": out.is_file(),
            "asr_calls_total_in_probe": stub.calls - calls_before,
        }


def probe_f01_guards_and_concurrency(tmp: Path, stub: AsrStub) -> dict[str, Any]:
    app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / "data-f01-guards", secure_cookies=False)
    with client_for(app) as owner, client_for(app) as other, client_for(app) as anon:
        pid, _, migrated = make_legacy_project(app, owner, tmp, "R2RecoveryGuards")
        tl = migrated["timeline"]
        jobs_before = workspace(owner, pid)["jobs"]
        before_approval = recover_raw(owner, pid, tl, "before-approval")
        jobs_after_denied = workspace(owner, pid)["jobs"]
        approve_cut(owner, pid)
        register(other, "R2RecoveryOther")
        no_csrf = recover_raw(owner, pid, tl, "no-csrf", headers={"Origin": ORIGIN})
        other_user = recover_raw(other, pid, tl, "other-user")
        anon_resp = recover_raw(anon, pid, tl, "anon", headers={"Origin": ORIGIN, "X-CSRF-Token": "anonymous"})
        wrong_tl_id = recover_raw(owner, pid, tl, "wrong-timeline-id", timeline_id="timeline-not-real")
        # Cancel the original queued job so concurrent recovery has no active
        # identical input to deduplicate against; it must create one recovery job.
        queued_job = next(j for j in workspace(owner, pid)["jobs"] if j["type"] == "timeline_subtitles")
        cancel_original = owner.post(f"/api/projects/{pid}/jobs/{queued_job['job_id']}/cancel", headers=csrf(owner))
        # Concurrent explicit recovery across 3 requests must dedup to one job.
        session = owner.cookies.get(SESSION_COOKIE)
        csrf_token = owner.cookies.get(CSRF_COOKIE)
        barrier = threading.Barrier(3)
        def call(index: int) -> tuple[int, str, bool]:
            with client_for(app) as c:
                c.cookies.set(SESSION_COOKIE, session)
                c.cookies.set(CSRF_COOKIE, csrf_token)
                barrier.wait(timeout=15)
                r = recover_raw(c, pid, tl, f"concurrent-recovery-{index}")
                body = r.json()
                return r.status_code, body.get("job", {}).get("job_id", ""), bool(body.get("created"))
        with ThreadPoolExecutor(max_workers=3) as pool:
            concurrent = list(pool.map(call, range(3)))
        ws_after = workspace(owner, pid)
        subtitle_jobs = [(j["job_id"], j["type"], j["status"]) for j in ws_after["jobs"] if j["type"] == "timeline_subtitles"]
        job_ids = {row[1] for row in concurrent}
        # Replay key with different timeline id on existing job -> idempotency_conflict
        first_job_id = concurrent[0][1]
        existing_key = next((f"concurrent-recovery-{i}" for i, row in enumerate(concurrent) if row[1] == first_job_id and row[2]), None)
        same_key_other_tl = recover_raw(owner, pid, tl, existing_key or "missing", timeline_id="timeline-other") if existing_key else None
        return {
            "probe": "f01_guards_and_concurrency",
            "before_approval": {"status": before_approval.status_code, "code": before_approval.json().get("code"), "jobs_unchanged": jobs_after_denied == jobs_before, "jobs_after_denied": jobs_after_denied},
            "cancel_original": {"status": cancel_original.status_code, "job_status": cancel_original.json().get("status")},
            "same_key_other_timeline": None if same_key_other_tl is None else {"status": same_key_other_tl.status_code, "code": same_key_other_tl.json().get("code")},
            "no_csrf": {"status": no_csrf.status_code, "code": no_csrf.json().get("code")},
            "other_user": {"status": other_user.status_code, "code": other_user.json().get("code")},
            "anonymous": {"status": anon_resp.status_code, "code": anon_resp.json().get("code")},
            "wrong_timeline_id": {"status": wrong_tl_id.status_code, "code": wrong_tl_id.json().get("code"), "current_revision": wrong_tl_id.json().get("current_revision")},
            "concurrent": {"responses": concurrent, "unique_job_ids": len(job_ids), "subtitle_jobs": subtitle_jobs},
        }


def probe_f02_f03(tmp: Path) -> dict[str, Any]:
    app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / "data-f02-f03", secure_cookies=False)
    worker = worker_for(app)
    with client_for(app) as client:
        # mixed valid/invalid raw captions
        pid, _, _ = make_legacy_project(app, client, tmp, "R2CaptionsMixed", captions=[
            {"source_id": "video_01", "start": 0.1, "end": 0.4, "text": "  Valid   cue  "},
            {"source_id": "video_01", "start": 0.5, "end": 0.6, "text": None},
            {"source_id": "video_01", "start": 0.5, "end": 0.6, "text": ""},
            {"source_id": "video_01", "start": 0.5, "end": 0.6, "text": "x" * 300},
            {"source_id": "video_01", "start": 0.5, "end": 0.6, "text": "bad\x00text"},
            {"source_id": "unknown", "start": 0.1, "end": 0.4, "text": "unknown"},
            "not-a-dict",
        ])
        mixed = timeline_get(client, pid)["timeline"]
        mixed_info = {
            "status": 200,
            "subtitles_requested": mixed["metadata"].get("subtitles_requested"),
            "pending": mixed["metadata"].get("legacy_subtitles_pending"),
            "warnings": mixed["metadata"].get("warnings"),
            "cue_texts": [c["text"] for c in clips(mixed, "subtitle")],
            "cue_source_ranges": [(c["source_in"], c["source_out"]) for c in clips(mixed, "subtitle")],
            "contains_None_literal": "\"None\"" in json.dumps(mixed, ensure_ascii=False),
        }
        # all-invalid raw captions stay pending and do not 500
        pid2, _, _ = make_legacy_project(app, client, tmp, "R2CaptionsAllInvalid", captions=[
            {"source_id": "video_01", "start": 0.1, "end": 0.4, "text": None},
            {"source_id": "video_01", "start": 0.1, "end": 0.4, "text": ""},
        ])
        all_invalid = timeline_get(client, pid2)["timeline"]
        all_invalid_info = {
            "pending": all_invalid["metadata"].get("legacy_subtitles_pending"),
            "cue_count": len(clips(all_invalid, "subtitle")),
            "warnings": all_invalid["metadata"].get("warnings"),
        }
        # disabled raw captions not imported/burned
        pid3, _, _ = make_legacy_project(app, client, tmp, "R2CaptionsDisabled", captions=[
            {"source_id": "video_01", "start": 0.1, "end": 0.8, "text": "Disabled caption"},
        ], export_settings={"subtitles": False, "keep_original": True, "fade": False, "music_asset_id": None})
        disabled = timeline_get(client, pid3)["timeline"]
        export_disabled = export_raw(client, pid3, disabled, "export-disabled-new")
        assert export_disabled.status_code == 202, export_disabled.text
        worker.run_once()
        ws_disabled = workspace(client, pid3)
        disabled_job = next(j for j in ws_disabled["jobs"] if j["job_id"] == export_disabled.json()["job"]["job_id"])
        disabled_info = {
            "pending": disabled["metadata"].get("legacy_subtitles_pending"),
            "subtitles_requested": disabled["metadata"].get("subtitles_requested"),
            "cue_count": len(clips(disabled, "subtitle")),
            "export_job_status": disabled_job["status"],
            "vtt": (disabled_job.get("result") or {}).get("subtitles_vtt"),
        }
        # loop music source trim keeps duration; explicit end still works; non-loop still recomputes
        project = create_project(client, "R2LoopTrim")
        pid4 = project["project_id"]
        video = upload(client, pid4, make_video(tmp / "loop-trim-video.mp4", audio=False), revision=1)
        music = upload(client, pid4, make_music(tmp / "loop-trim-music.wav", duration=1.0), media_type="audio", key="music-up")
        env = timeline_get(client, pid4)
        resp = command_raw(client, pid4, env, [
            {"type": "add_clip", "track_id": "video-v1", "asset_id": video["asset_id"]},
            {"type": "add_clip", "track_id": "audio-music", "asset_id": music["asset_id"], "loop": True},
        ], "add")
        assert resp.status_code == 200, resp.text
        env = resp.json()
        music_clip = clips(env, "music")[0]
        env = command_raw(client, pid4, env, [{"type": "trim_clip", "clip_id": music_clip["id"], "timeline_end_us": 3_000_000}], "extend").json()
        before = clips(env, "music")[0]
        env = command_raw(client, pid4, env, [{"type": "trim_clip", "clip_id": music_clip["id"], "source_in": 250_000, "source_out": 500_000}], "trim-src").json()
        after = clips(env, "music")[0]
        env = command_raw(client, pid4, env, [{"type": "trim_clip", "clip_id": music_clip["id"], "timeline_end_us": 2_000_000}], "shorten").json()
        shortened = clips(env, "music")[0]
        env = command_raw(client, pid4, env, [{"type": "add_clip", "track_id": "audio-music", "asset_id": music["asset_id"], "loop": False, "timeline_start": 3_000_000}], "add-nonloop").json()
        nonloop = clips(env, "music")[1]
        env = command_raw(client, pid4, env, [{"type": "trim_clip", "clip_id": nonloop["id"], "source_in": 250_000, "source_out": 500_000}], "trim-nonloop").json()
        nonloop_after = clips(env, "music")[1]
        return {
            "probe": "f02_f03",
            "mixed": mixed_info,
            "all_invalid": all_invalid_info,
            "disabled": disabled_info,
            "loop": {
                "before": {"loop": before["loop"], "duration_us": before["duration_us"], "source": [before["source_in"], before["source_out"]]},
                "after_source_trim": {"loop": after["loop"], "duration_us": after["duration_us"], "source": [after["source_in"], after["source_out"]]},
                "after_explicit_shorten": {"duration_us": shortened["duration_us"], "source": [shortened["source_in"], shortened["source_out"]]},
                "nonloop_after_source_trim": {"loop": nonloop_after["loop"], "duration_us": nonloop_after["duration_us"], "source": [nonloop_after["source_in"], nonloop_after["source_out"]]},
            },
        }


def probe_f04_f05_proxy(tmp: Path) -> dict[str, Any]:
    app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / "data-f04-f05", secure_cookies=False)
    worker = worker_for(app)
    with client_for(app) as owner:
        register(owner, "R2ProxyOwner")
        project = create_project(owner, "R2Proxy")
        pid = project["project_id"]
        source = make_video(tmp / "r2-proxy-source.mp4", color="blue", duration=1.0)
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        asset = upload(owner, pid, source, revision=1)
        first = owner.get(asset["media_url"] + "?proxy=1")
        assert first.status_code == 200, first.text
        good_hash = hashlib.sha256(first.content).hexdigest()
        cache_dir = app.state.settings.proxy_root / pid
        cache_files = sorted(cache_dir.glob("*.mp4"))
        cache = cache_files[0]
        meta = cache.with_name(cache.name + ".json")
        meta_info = json.loads(meta.read_text(encoding="utf-8"))
        # same-size corruption, zero-byte, bad sidecar, missing sidecar
        cache.write_bytes(bytes((i * 17) % 256 for i in range(len(first.content))))
        r_same = owner.get(asset["media_url"] + "?proxy=1")
        cache.write_bytes(b"")
        r_zero = owner.get(asset["media_url"] + "?proxy=1")
        cache.write_bytes(first.content)
        meta.write_text("{not-json", encoding="utf-8")
        r_bad_meta = owner.get(asset["media_url"] + "?proxy=1")
        meta.unlink(missing_ok=True)
        r_no_meta = owner.get(asset["media_url"] + "?proxy=1")
        # Concurrent cold and corrupt cache on a fresh project
        project2 = create_project(owner, "R2ProxyConcurrent")
        pid2 = project2["project_id"]
        asset2 = upload(owner, pid2, source, revision=1)
        session, csrf_token = owner.cookies.get(SESSION_COOKIE), owner.cookies.get(CSRF_COOKIE)
        assert session and csrf_token
        def get_concurrent(url: str, count: int = 4) -> list[tuple[int, str]]:
            barrier = threading.Barrier(count)
            def call() -> tuple[int, str]:
                with client_for(app) as c:
                    c.cookies.set(SESSION_COOKIE, session)
                    c.cookies.set(CSRF_COOKIE, csrf_token)
                    barrier.wait(timeout=15)
                    rr = c.get(url + "?proxy=1")
                    return rr.status_code, hashlib.sha256(rr.content).hexdigest() if rr.status_code == 200 else rr.text[:120]
            with ThreadPoolExecutor(max_workers=count) as pool:
                return list(pool.map(lambda _: call(), range(count)))
        cold = get_concurrent(asset2["media_url"])
        cache2 = sorted((app.state.settings.proxy_root / pid2).glob("*.mp4"))[0]
        cache2.write_bytes(b"corrupted-concurrent-cache")
        corrupt_concurrent = get_concurrent(asset2["media_url"])
        staging_root = app.state.settings.work_root / "proxies"
        staging_after = [str(p.relative_to(staging_root)) for p in staging_root.rglob("*") if p.is_file()] if staging_root.exists() else []
        # staging crash leftovers + fresh lock protection + project delete isolation
        old = time.time() - 3600
        flat_old = staging_root / "deadbeef-crash-leftover.mp4"
        flat_old.parent.mkdir(parents=True, exist_ok=True)
        flat_old.write_bytes(b"old flat")
        os.utime(flat_old, (old, old))
        proj_old = staging_root / pid / "old-project-staging.mp4"
        proj_old.write_bytes(b"old project")
        os.utime(proj_old, (old, old))
        fresh_locked = staging_root / pid / ("a" * 32 + "-" + "b" * 32 + ".mp4")
        fresh_locked.write_bytes(b"live-looking")
        os.utime(fresh_locked, (old, old))
        lock = staging_root / pid / ("a" * 32 + ".lock")
        lock.write_text("fresh-lock-token", encoding="utf-8")
        fresh_plain = staging_root / pid / "fresh-unprotected.mp4"
        fresh_plain.write_bytes(b"fresh plain")
        unrelated = app.state.settings.work_root / "user-note.txt"
        unrelated.write_text("keep", encoding="utf-8")
        recover_result = worker.recover()
        staging_safety = {
            "recover_result": recover_result,
            "flat_old_removed": not flat_old.exists(),
            "proj_old_removed": not proj_old.exists(),
            "fresh_locked_kept": fresh_locked.is_file(),
            "fresh_plain_kept": fresh_plain.is_file(),
            "unrelated_kept": unrelated.is_file() and unrelated.read_text(encoding="utf-8") == "keep",
        }
        # project delete removes project cache/staging only
        ws_a = workspace(owner, pid)
        other_cache_before = sorted((app.state.settings.proxy_root / pid2).glob("*.mp4"))[0].read_bytes()
        delete_a = owner.delete(f"/api/projects/{pid}?expected_revision={ws_a['project']['project_revision']}", headers=csrf(owner))
        delete_info = {
            "delete_status": delete_a.status_code,
            "cache_dir_deleted": not (app.state.settings.proxy_root / pid).exists(),
            "staging_dir_deleted": not (staging_root / pid).exists(),
            "other_project_cache_kept": (app.state.settings.proxy_root / pid2 / cache2.name).is_file(),
            "other_cache_bytes_equal": sorted((app.state.settings.proxy_root / pid2).glob("*.mp4"))[0].read_bytes() == other_cache_before,
            "source_unchanged": hashlib.sha256(source.read_bytes()).hexdigest() == source_hash,
        }
        return {
            "probe": "f04_f05_proxy",
            "initial": {"status": first.status_code, "hash": good_hash, "meta": meta_info},
            "repairs": {
                "same_size_corruption": {"status": r_same.status_code, "matches_good": hashlib.sha256(r_same.content).hexdigest() == good_hash},
                "zero_byte": {"status": r_zero.status_code, "matches_good": hashlib.sha256(r_zero.content).hexdigest() == good_hash},
                "bad_sidecar": {"status": r_bad_meta.status_code, "matches_good": hashlib.sha256(r_bad_meta.content).hexdigest() == good_hash},
                "missing_sidecar": {"status": r_no_meta.status_code, "matches_good": hashlib.sha256(r_no_meta.content).hexdigest() == good_hash},
            },
            "concurrency": {"cold": cold, "corrupt": corrupt_concurrent, "staging_after_happy": staging_after},
            "staging_safety": staging_safety,
            "delete": delete_info,
        }


def probe_proxy_delete_during_generation(tmp: Path) -> dict[str, Any]:
    from server.storage import AtomicFileStore
    app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / "data-f04-delete-race", secure_cookies=False)
    with client_for(app) as owner:
        register(owner, "R2ProxyRaceOwner")
        project = create_project(owner, "R2ProxyRace")
        pid = project["project_id"]
        source = make_video(tmp / "r2-proxy-race-source.mp4", color="green", duration=1.0)
        asset = upload(owner, pid, source, revision=1)
        session, csrf_token = owner.cookies.get(SESSION_COOKIE), owner.cookies.get(CSRF_COOKIE)
        assert session and csrf_token
        original_publish = AtomicFileStore.publish
        entered = threading.Event()
        release = threading.Event()
        def gated_publish(self: Any, storage_key: str, stream: Any, **kwargs: Any) -> Any:
            if self is app.state.asset_service.proxy_store:
                entered.set()
                release.wait(timeout=20)
            return original_publish(self, storage_key, stream, **kwargs)
        AtomicFileStore.publish = gated_publish  # type: ignore[method-assign]
        try:
            def call() -> tuple[int, int, str]:
                with client_for(app) as c:
                    c.cookies.set(SESSION_COOKIE, session)
                    c.cookies.set(CSRF_COOKIE, csrf_token)
                    r = c.get(asset["media_url"] + "?proxy=1")
                    return r.status_code, len(r.content), hashlib.sha256(r.content).hexdigest()
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(call)
                assert entered.wait(timeout=20), "proxy publish gate not reached"
                ws = workspace(owner, pid)
                deleted = owner.delete(
                    f"/api/projects/{pid}?expected_revision={ws['project']['project_revision']}",
                    headers=csrf(owner),
                )
                cache_dir = app.state.settings.proxy_root / pid
                staging_dir = app.state.settings.work_root / "proxies" / pid
                during = {
                    "cache_dir_exists": cache_dir.exists(),
                    "staging_dir_exists": staging_dir.exists(),
                    "staging_files": [p.name for p in staging_dir.rglob("*") if p.is_file()] if staging_dir.exists() else [],
                }
                release.set()
                result = future.result(timeout=40)
        finally:
            release.set()
            AtomicFileStore.publish = original_publish  # type: ignore[method-assign]
        cache_dir = app.state.settings.proxy_root / pid
        staging_dir = app.state.settings.work_root / "proxies" / pid
        after = {
            "http_status": result[0], "content_length": result[1],
            "cache_dir_exists": cache_dir.exists(),
            "cache_files": [p.name for p in cache_dir.rglob("*") if p.is_file()] if cache_dir.exists() else [],
            "staging_dir_exists": staging_dir.exists(),
            "staging_files": [p.name for p in staging_dir.rglob("*") if p.is_file()] if staging_dir.exists() else [],
        }
        # Does any normal recovery path reclaim the resurrected cache?
        recovered = worker_for(app).recover()
        after_recover = {
            "cache_files": [p.name for p in cache_dir.rglob("*") if p.is_file()] if cache_dir.exists() else [],
            "staging_files": [p.name for p in staging_dir.rglob("*") if p.is_file()] if staging_dir.exists() else [],
            "recover": recovered,
            "project_media_exists": (app.state.settings.media_root / pid).exists(),
        }
        return {
            "probe": "proxy_delete_during_generation",
            "delete_status": deleted.status_code,
            "during_gate": during,
            "after_release": after,
            "after_worker_recover": after_recover,
        }


def probe_f06_openapi(tmp: Path) -> dict[str, Any]:
    app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / "data-f06", secure_cookies=False)
    schema = app.openapi()
    with client_for(app) as client:
        register(client, "R2OpenApi")
        project = create_project(client, "R2OpenApi")
        pid = project["project_id"]
        asset = upload(client, pid, make_video(tmp / "f06-source.mp4"), revision=1)
        env = timeline_get(client, pid)
        mk = command_raw(client, pid, env, [{"type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"]}], "same-key")
        assert mk.status_code == 200, mk.text
        updated = mk.json()["timeline"]
        idem = command_raw(client, pid, {"timeline": updated}, [{"type": "delete_clip", "clip_id": clips(updated, "video")[0]["id"]}], "same-key")
        stale_export = export_raw(client, pid, env, "stale-export-r2")
        limit = command_raw(client, pid, {"timeline": updated}, [{"type": "move_clip", "clip_id": clips(updated, "video")[0]["id"], "timeline_start": MAX_TIMELINE_US, "link_mode": "current"}], "over-limit")
        # runtime body validation against declared models
        TimelineErrorResponse.model_validate(idem.json())
        TimelineErrorResponse.model_validate(stale_export.json())
        ErrorResponse.model_validate(limit.json())
        paths = schema["paths"]
        route_refs = {}
        for path, method in (
            ("/api/projects/{project_id}/timeline", "get"),
            ("/api/projects/{project_id}/commands", "post"),
            ("/api/projects/{project_id}/export-jobs", "post"),
            ("/api/projects/{project_id}/subtitle-recovery-jobs", "post"),
        ):
            responses = paths[path][method]["responses"]
            route_refs[path] = {
                "409": responses.get("409", {}).get("content", {}).get("application/json", {}).get("schema"),
                "413": responses.get("413", {}).get("content", {}).get("application/json", {}).get("schema"),
            }
        return {
            "probe": "f06_openapi",
            "path_count": len(paths),
            "recovery_path_present": "/api/projects/{project_id}/subtitle-recovery-jobs" in paths,
            "recovery_methods": sorted(paths.get("/api/projects/{project_id}/subtitle-recovery-jobs", {}).keys()),
            "route_error_schemas": route_refs,
            "actual": {
                "commands_idempotency_conflict": {"status": idem.status_code, "code": idem.json().get("code"), "keys": sorted(idem.json().keys()), "validates": True},
                "export_stale_conflict": {"status": stale_export.status_code, "code": stale_export.json().get("code"), "current_revision": stale_export.json().get("current_revision"), "validates": True},
                "commands_limit": {"status": limit.status_code, "code": limit.json().get("code"), "validates": True},
            },
        }


def main() -> None:
    print(json.dumps({"started_utc": now(), "python": sys.version}, ensure_ascii=False), flush=True)
    with tempfile.TemporaryDirectory(prefix="aiclip-reviewer-r2-") as temp, AsrStub() as stub:
        tmp = Path(temp)
        old_env = set_asr_env(stub)
        try:
            probes = [
                ("f01_recovery_after_edit_and_old_retry", lambda: probe_f01_recovery_after_edit_and_old_retry(tmp, stub)),
                ("f01_recovery_after_running_cancel", lambda: probe_f01_recovery_after_running_cancel(tmp, stub)),
                ("f01_guards_and_concurrency", lambda: probe_f01_guards_and_concurrency(tmp, stub)),
                ("f02_f03", lambda: probe_f02_f03(tmp)),
                ("f04_f05_proxy", lambda: probe_f04_f05_proxy(tmp)),
                ("proxy_delete_during_generation", lambda: probe_proxy_delete_during_generation(tmp)),
                ("f06_openapi", lambda: probe_f06_openapi(tmp)),
            ]
            for name, fn in probes:
                try:
                    result = fn()
                except Exception as exc:  # keep probe failure in evidence
                    import traceback
                    result = {"probe": name, "probe_exception": repr(exc), "traceback": traceback.format_exc()}
                print(json.dumps({"finished_utc": now(), "result": result}, ensure_ascii=False, indent=2), flush=True)
        finally:
            restore_env(old_env)
    print(json.dumps({"ended_utc": now()}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
