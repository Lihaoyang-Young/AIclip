"""Independent R-04 R1 backend probes (reviewer-owned, not Developer code).

Runs only offline local FastAPI/SQLite/FFmpeg with temp directories and
generated media. No paid Provider, no private media/keys, no server ports.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from core.scene import load_skills  # noqa: E402
from server.app import CSRF_COOKIE, SESSION_COOKIE, create_app  # noqa: E402
from server.services import _json_dumps, _now_text  # noqa: E402
from server.timeline import _legacy_timing_allocations  # noqa: E402
from server.timeline_models import Rational, frame_index  # noqa: E402
from server.worker import Worker  # noqa: E402

PASSWORD = "Correct-horse-12345"
ORIGIN = "http://testserver"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def git_info() -> dict[str, Any]:
    def run(args: list[str]) -> str:
        return subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout.strip()
    return {
        "head": run(["rev-parse", "HEAD"]),
        "branch": run(["rev-parse", "--abbrev-ref", "HEAD"]),
        "status": run(["status", "--short"]),
    }


def make_video(path: Path, *, color: str = "red", duration: float = 1.0, freq: int = 1000) -> Path:
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=30:d={duration}",
        "-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=48000:duration={duration}",
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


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


def upload(client: TestClient, pid: str, path: Path, revision: int) -> dict[str, Any]:
    r = client.post(
        f"/api/projects/{pid}/assets",
        data={"expected_revision": str(revision), "idempotency_key": f"up-{path.name}", "media_type": "video"},
        files={"file": (path.name, path.read_bytes(), "video/mp4")}, headers=csrf(client),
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


def export_raw(client: TestClient, pid: str, timeline: dict[str, Any], key: str) -> Any:
    return client.post(
        f"/api/projects/{pid}/export-jobs",
        json={"timeline_id": timeline["id"], "expected_revision": timeline["revision"], "idempotency_key": key},
        headers=csrf(client),
    )


def command_raw(client: TestClient, pid: str, env: dict[str, Any], commands: list[dict[str, Any]], key: str) -> Any:
    tl = env["timeline"]
    return client.post(
        f"/api/projects/{pid}/commands",
        json={"timeline_id": tl["id"], "expected_revision": tl["revision"], "idempotency_key": key, "commands": commands},
        headers=csrf(client),
    )


def install_legacy(
    app: Any, pid: str, payload: dict[str, Any], *, export_settings: dict[str, Any],
    analysis_mode: str = "collaborative",
) -> None:
    ref = app.state.plan_service._ref("edit_plan", 1, payload)
    with app.state.database.write(immediate=True) as connection:
        row = connection.execute("SELECT * FROM projects WHERE project_id = ?", (pid,)).fetchone()
        now_text = _now_text()
        connection.execute(
            "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, payload_json, payload_hash, created_at, updated_at) "
            "VALUES (?, ?, 'edit_plan', 1, 1, ?, ?, ?, ?)",
            (pid, row["owner_id"], _json_dumps(payload), ref["hash"], now_text, now_text),
        )
        app.state.project_service._commit_index_and_state(
            connection, row, name=row["name"], active_stage=row["active_stage"], status=row["status"], now=now_text,
            state_changes={
                "edit_plan_ref": ref, "export_settings": export_settings,
                "workflow_mode": analysis_mode, "workflow_stage": "cut_review",
                "analysis_settings": {
                    "asset_ids": [], "skill_snapshot": {},
                    "render_options": export_settings, "mode": analysis_mode,
                    "goal": "probe", "target_duration_us": 1_000_000,
                },
            },
        )


def legacy_payload(asset: dict[str, Any], *, captions: list[dict[str, Any]] | None = None, clips: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    clips = clips or [{"source_id": "video_01", "start_us": 0, "end_us": 1_000_000, "reason": "legacy"}]
    raw_plan = {
        "workflow_id": "campus_vlog_v1",
        "clips": [{"source_id": c["source_id"], "start": c["start_us"] / 1e6, "end": c["end_us"] / 1e6, "reason": c.get("reason", "legacy")} for c in clips],
        "captions": captions or [],
    }
    return {
        "schema_version": 1, "workflow_id": "campus_vlog_v1", "revision": 1, "clips": clips,
        "repairs": [], "preferences": [],
        "asset_bindings": [{"source_id": "video_01", "asset_id": asset["asset_id"], "content_hash": asset["content_hash"]}],
        "raw_plan": json.dumps(raw_plan),
    }


def make_legacy_pending_app(tmp: Path, name: str) -> tuple[Any, TestClient, str, dict[str, Any], dict[str, Any]]:
    source = make_video(tmp / f"{name}.mp4")
    app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / f"data-{name}", secure_cookies=False)
    client = client_for(app)
    client.__enter__()
    register(client, name)
    project = create_project(client, name)
    pid = project["project_id"]
    asset = upload(client, pid, source, 1)
    payload = legacy_payload(asset)
    install_legacy(app, pid, payload, export_settings={"subtitles": True, "keep_original": True, "fade": False, "music_asset_id": None})
    migrated_response = client.get(f"/api/projects/{pid}/timeline")
    assert migrated_response.status_code == 200, migrated_response.text
    return app, client, pid, asset, migrated_response.json()


def approve_cut(client: TestClient, pid: str) -> Any:
    ws = workspace(client, pid)
    ref = ws["edit_plan_ref"]
    return client.post(
        f"/api/projects/{pid}/plan-approvals",
        json={"milestone": "cut", "plan_revision": ref["revision"], "plan_hash": ref["hash"], "expected_revision": ws["project"]["project_revision"]},
        headers=csrf(client),
    )


def probe_pending_edit_dead_end(tmp: Path) -> dict[str, Any]:
    app, client, pid, asset, migrated = make_legacy_pending_app(tmp, "PendingEditDeadEnd")
    try:
        timeline = migrated["timeline"]
        pending_initial = timeline["metadata"].get("legacy_subtitles_pending")
        approval = approve_cut(client, pid)
        ws_after_approval = workspace(client, pid)
        jobs_after_approval = [(j["type"], j["status"]) for j in ws_after_approval["jobs"]]

        edited_response = command_raw(client, pid, migrated, [{
            "type": "subtitle", "text": "My manual cue", "timeline_start": 0, "timeline_end": 500_000,
        }], "manual-edit-while-pending")
        edited = edited_response.json() if edited_response.status_code == 200 else None
        pending_after_edit = edited["timeline"]["metadata"].get("legacy_subtitles_pending") if edited else None

        worker = worker_for(app)
        worker_ran = worker.run_once()
        ws_after_fail = workspace(client, pid)
        subtitle_jobs_failed = [
            {"job_id": j["job_id"], "status": j["status"], "error_code": j["error_code"]}
            for j in ws_after_fail["jobs"] if j["type"] == "timeline_subtitles"
        ]

        current_timeline = ws_after_fail["timeline"]
        manual_export = export_raw(client, pid, current_timeline, "manual-export-after-conflict")
        manual_export_body = manual_export.json()

        failed_job = next(j for j in ws_after_fail["jobs"] if j["type"] == "timeline_subtitles")
        retry = client.post(
            f"/api/projects/{pid}/jobs/{failed_job['job_id']}/retry",
            json={"expected_revision": ws_after_fail["project"]["project_revision"], "idempotency_key": "retry-conflicted-subtitle"},
            headers=csrf(client),
        )
        retry_body = retry.json()
        worker.run_once()
        ws_after_retry = workspace(client, pid)
        retried_job = next((j for j in ws_after_retry["jobs"] if j["job_id"] == retry_body.get("job_id")), None)

        # Replay cut approval after the failed restore and manual edit.
        replay = approve_cut(client, pid)
        replay_body = replay.json()
        ws_after_replay = workspace(client, pid)
        replay_jobs = [(j["job_id"], j["type"], j["status"], j["error_code"]) for j in ws_after_replay["jobs"]]
        export_after_replay = export_raw(client, pid, ws_after_replay["timeline"], "manual-export-after-replay")
        return {
            "probe": "pending_edit_dead_end",
            "pending_initial": pending_initial,
            "approval_status": approval.status_code,
            "jobs_after_approval": jobs_after_approval,
            "edit_status": edited_response.status_code,
            "edit_new_revision": edited["new_revision"] if edited else None,
            "pending_after_edit": pending_after_edit,
            "subtitle_jobs_failed": subtitle_jobs_failed,
            "manual_export_status": manual_export.status_code,
            "manual_export_code": manual_export_body.get("code"),
            "retry_status": retry.status_code,
            "retry_job": None if retried_job is None else {
                "job_id": retried_job["job_id"], "status": retried_job["status"], "error_code": retried_job["error_code"],
            },
            "replay_status": replay.status_code,
            "replay_approved": replay_body.get("approved"),
            "jobs_after_replay": replay_jobs,
            "export_after_replay_status": export_after_replay.status_code,
            "export_after_replay_code": export_after_replay.json().get("code"),
            "timeline_revision": ws_after_replay["timeline"]["revision"],
            "manual_cue_present": any(
                c.get("text") == "My manual cue"
                for t in ws_after_replay["timeline"]["tracks"] for c in t["clips"]
            ),
        }
    finally:
        client.__exit__(None, None, None)


def probe_pending_cancel_dead_end(tmp: Path) -> dict[str, Any]:
    app, client, pid, asset, migrated = make_legacy_pending_app(tmp, "PendingCancelDeadEnd")
    try:
        approve_cut(client, pid)
        ws = workspace(client, pid)
        job = next(j for j in ws["jobs"] if j["type"] == "timeline_subtitles")
        cancel = client.post(f"/api/projects/{pid}/jobs/{job['job_id']}/cancel", headers=csrf(client))
        cancel_body = cancel.json() if cancel.status_code == 200 else {}
        export = export_raw(client, pid, ws["timeline"], "manual-export-after-cancel")
        replay = approve_cut(client, pid)
        ws_after = workspace(client, pid)
        retry_cancelled = client.post(
            f"/api/projects/{pid}/jobs/{job['job_id']}/retry",
            json={"expected_revision": ws_after["project"]["project_revision"], "idempotency_key": "retry-cancelled-subtitle"},
            headers=csrf(client),
        )
        return {
            "probe": "pending_cancel_dead_end",
            "job_type": job["type"], "initial_status": job["status"],
            "cancel_status": cancel.status_code, "cancel_job_status": cancel_body.get("status"),
            "manual_export_status": export.status_code, "manual_export_code": export.json().get("code"),
            "approval_replay_status": replay.status_code,
            "jobs_after_replay": [(j["job_id"], j["type"], j["status"], j.get("error_code")) for j in ws_after["jobs"]],
            "retry_cancelled_status": retry_cancelled.status_code,
            "retry_cancelled_body": retry_cancelled.json(),
        }
    finally:
        client.__exit__(None, None, None)


def probe_legacy_captions_disabled(tmp: Path) -> dict[str, Any]:
    source = make_video(tmp / "LegacyCaptionsDisabled.mp4")
    app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / "data-LegacyCaptionsDisabled", secure_cookies=False)
    with client_for(app) as client:
        register(client, "LegacyCaptionsDisabled")
        project = create_project(client, "LegacyCaptionsDisabled")
        pid = project["project_id"]
        asset = upload(client, pid, source, 1)
        payload = legacy_payload(asset, captions=[{"source_id": "video_01", "start": 0.1, "end": 0.8, "text": "Captions were disabled"}])
        install_legacy(app, pid, payload, export_settings={"subtitles": False, "keep_original": True, "fade": False, "music_asset_id": None})
        migrated = client.get(f"/api/projects/{pid}/timeline").json()
        subtitles = [c for t in migrated["timeline"]["tracks"] if t["kind"] == "subtitle" for c in t["clips"]]
        export = export_raw(client, pid, migrated["timeline"], "export-captions-disabled")
        worker_for(app).run_once()
        ws = workspace(client, pid)
        job = next(j for j in ws["jobs"] if j["type"] == "timeline_export")
        artifact = next((a for a in ws["artifacts"] if a["job_id"] == job["job_id"]), None)
        return {
            "probe": "legacy_captions_disabled",
            "subtitles_requested": migrated["timeline"]["metadata"].get("subtitles_requested"),
            "imported_subtitle_count": len(subtitles),
            "imported_texts": [c.get("text") for c in subtitles],
            "export_status": export.status_code,
            "job_status": job["status"],
            "subtitles_vtt": job.get("result", {}).get("subtitles_vtt") if job.get("result") else None,
            "artifact_current": artifact.get("current") if artifact else None,
        }


def probe_legacy_caption_validation(tmp: Path) -> dict[str, Any]:
    results = []
    for index, (label, text) in enumerate([
        ("null_text", None),
        ("empty_text", ""),
        ("oversize_text_300", "x" * 300),
    ]):
        source = make_video(tmp / f"LegacyCaptionInvalid{index}.mp4")
        app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / f"data-LegacyCaptionInvalid{index}", secure_cookies=False)
        with client_for(app) as client:
            register(client, f"LegacyCaptionInvalid{index}")
            project = create_project(client, f"LegacyCaptionInvalid{index}")
            pid = project["project_id"]
            asset = upload(client, pid, source, 1)
            payload = legacy_payload(asset, captions=[{
                "source_id": "video_01", "start": 0.1, "end": 0.8, "text": text,
            }])
            install_legacy(app, pid, payload, export_settings={
                "subtitles": True, "keep_original": True, "fade": False, "music_asset_id": None,
            })
            migrated = client.get(f"/api/projects/{pid}/timeline")
            body = migrated.json()
            result: dict[str, Any] = {"case": label, "status": migrated.status_code}
            if migrated.status_code == 200:
                timeline = body["timeline"]
                cues = [c for t in timeline["tracks"] if t["kind"] == "subtitle" for c in t["clips"]]
                result.update({
                    "pending": timeline["metadata"].get("legacy_subtitles_pending"),
                    "subtitle_count": len(cues),
                    "cue_texts": [c.get("text") for c in cues],
                    "cue_text_lengths": [len(c.get("text") or "") for c in cues],
                })
            else:
                result["error_code"] = body.get("code")
                result["message"] = body.get("message")
            results.append(result)
    return {"probe": "legacy_caption_validation", "cases": results}


def probe_proxy_concurrency(tmp: Path, *, trigger_corrupt_cache: bool = True) -> dict[str, Any]:
    source = make_video(tmp / "proxy-source.mp4", color="blue", duration=1.0, freq=700)
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / "data-proxy-concurrency", secure_cookies=False)
    with client_for(app) as owner:
        register(owner, "ReviewerProxyOwner")
        project = create_project(owner, "ProxyConcurrency")
        pid = project["project_id"]
        asset = upload(owner, pid, source, 1)
        session = owner.cookies.get(SESSION_COOKIE)
        csrf_token = owner.cookies.get(CSRF_COOKIE)
        assert session and csrf_token

        rounds = []
        for round_index in range(3):
            # Fresh project/asset per round makes the cache cold every time.
            project = create_project(owner, f"ProxyRound{round_index}")
            pid = project["project_id"]
            asset = upload(owner, pid, source, 1)
            barrier = threading.Barrier(4)
            def call() -> tuple[int, int, str, str]:
                with client_for(app) as c:
                    c.cookies.set(SESSION_COOKIE, session)
                    c.cookies.set(CSRF_COOKIE, csrf_token)
                    barrier.wait(timeout=15)
                    r = c.get(asset["media_url"] + "?proxy=1")
                    return r.status_code, len(r.content), hashlib.sha256(r.content).hexdigest(), r.text[:200] if r.status_code != 200 else ""
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: call(), range(4)))
            content_hash = hashlib.sha256(owner.get(asset["media_url"] + "?proxy=1").content).hexdigest()
            rounds.append({"round": round_index, "responses": results, "cache_hash": content_hash})

        corrupt = None
        if trigger_corrupt_cache:
            proxy_dir = app.state.settings.proxy_root / pid
            cached = next(p for p in proxy_dir.glob("*.mp4"))
            original_cache_bytes = cached.read_bytes()
            good_hash = hashlib.sha256(original_cache_bytes).hexdigest()
            cached.write_bytes(b"not-a-valid-mp4-cache-corruption")
            r = owner.get(asset["media_url"] + "?proxy=1")
            corrupt = {
                "status": r.status_code,
                "content": r.text[:120] if r.status_code != 200 else f"<binary {len(r.content)} bytes sha256={hashlib.sha256(r.content).hexdigest()}>",
                "good_cache_hash": good_hash,
                "returned_bytes_match_good": r.status_code == 200 and hashlib.sha256(r.content).hexdigest() == good_hash,
            }
            # Zero-byte cache file fails the hit size check, triggers regeneration,
            # then immutable publish collides with the existing zero-byte target.
            cached.write_bytes(b"")
            r_zero = owner.get(asset["media_url"] + "?proxy=1")
            corrupt["zero_byte_cache_retry_status"] = r_zero.status_code
            corrupt["zero_byte_cache_retry_body"] = r_zero.text[:180] if r_zero.status_code != 200 else f"<binary {len(r_zero.content)} bytes>"
            corrupt["zero_byte_cache_target_still_exists"] = cached.exists() and cached.stat().st_size == 0
        return {
            "probe": "proxy_concurrency",
            "source_unchanged": hashlib.sha256(source.read_bytes()).hexdigest() == source_hash,
            "rounds": rounds,
            "corrupt_cache": corrupt,
        }


def probe_loop_source_trim_behavior(tmp: Path) -> dict[str, Any]:
    source = make_video(tmp / "LoopTrimSource.mp4")
    music_path = tmp / "LoopTrimMusic.wav"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", "sine=frequency=300:sample_rate=48000:duration=1",
        str(music_path),
    ], check=True, capture_output=True, timeout=60)
    app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / "data-LoopTrim", secure_cookies=False)
    with client_for(app) as client:
        register(client, "ReviewerLoopTrim")
        project = create_project(client, "LoopTrim")
        pid = project["project_id"]
        video = upload(client, pid, source, 1)
        rev = workspace(client, pid)["project"]["project_revision"]
        r = client.post(
            f"/api/projects/{pid}/assets",
            data={"expected_revision": str(rev), "idempotency_key": "music-up", "media_type": "audio"},
            files={"file": (music_path.name, music_path.read_bytes(), "audio/wav")},
            headers=csrf(client),
        )
        assert r.status_code == 201, r.text
        music = r.json()
        env = client.get(f"/api/projects/{pid}/timeline").json()
        r = command_raw(client, pid, env, [
            {"type": "add_clip", "track_id": "video-v1", "asset_id": video["asset_id"]},
            {"type": "add_clip", "track_id": "audio-music", "asset_id": music["asset_id"], "loop": True},
        ], "add")
        assert r.status_code == 200, r.text
        env = r.json()
        music_clip = next(c for t in env["timeline"]["tracks"] if t["role"] == "music" for c in t["clips"])
        r = command_raw(client, pid, env, [
            {"type": "trim_clip", "clip_id": music_clip["id"], "timeline_end_us": 3_000_000},
        ], "extend")
        assert r.status_code == 200, r.text
        env = r.json()
        before = next(c for t in env["timeline"]["tracks"] if t["role"] == "music" for c in t["clips"])
        r = command_raw(client, pid, env, [
            {"type": "trim_clip", "clip_id": music_clip["id"], "source_in": 250_000, "source_out": 500_000},
        ], "trim-source-after-loop-extend")
        response_body = r.json()
        after = None
        if r.status_code == 200:
            after = next(c for t in response_body["timeline"]["tracks"] if t["role"] == "music" for c in t["clips"])
        return {
            "probe": "loop_source_trim_behavior",
            "status": r.status_code,
            "before": {"loop": before["loop"], "source_in": before["source_in"], "source_out": before["source_out"], "timeline_start": before["timeline_start"], "duration_us": before["duration_us"]},
            "after": None if after is None else {"loop": after["loop"], "source_in": after["source_in"], "source_out": after["source_out"], "timeline_start": after["timeline_start"], "duration_us": after["duration_us"]},
            "timeline_duration_after": response_body.get("timeline", {}).get("duration_us") if r.status_code == 200 else None,
            "change_summary": response_body.get("changes", [{}])[0].get("summary") if r.status_code == 200 else response_body.get("code"),
        }


def probe_proxy_staging_lifecycle(tmp: Path) -> dict[str, Any]:
    source = make_video(tmp / "ProxyLifecycleSource.mp4")
    app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / "data-ProxyLifecycle", secure_cookies=False)
    with client_for(app) as client:
        register(client, "ReviewerProxyLifecycle")
        project = create_project(client, "ProxyLifecycle")
        pid = project["project_id"]
        asset = upload(client, pid, source, 1)
        proxies_dir = app.state.settings.work_root / "proxies"
        proxies_dir.mkdir(parents=True, exist_ok=True)
        orphan = proxies_dir / "deadbeef-crash-leftover.mp4"
        orphan.write_bytes(b"simulated crashed proxy staging")
        old = 0.0
        os.utime(orphan, (old, old))
        recover_result = worker_for(app).recover()
        exists_after_recover = orphan.exists()
        ws = workspace(client, pid)
        delete = client.delete(
            f"/api/projects/{pid}?expected_revision={ws['project']['project_revision']}",
            headers=csrf(client),
        )
        exists_after_delete = orphan.exists()
        proxy_cache_dir_exists = (app.state.settings.proxy_root / pid).exists()
        return {
            "probe": "proxy_staging_lifecycle",
            "recover_result": recover_result,
            "orphan_staging_exists_after_recover": exists_after_recover,
            "delete_status": delete.status_code,
            "orphan_staging_exists_after_delete": exists_after_delete,
            "project_proxy_cache_dir_exists_after_delete": proxy_cache_dir_exists,
        }


def probe_openapi_error_contract(tmp: Path) -> dict[str, Any]:
    source = make_video(tmp / "OpenApiErrorSource.mp4")
    app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / "data-OpenApiError", secure_cookies=False)
    schema = app.openapi()
    with client_for(app) as client:
        register(client, "ReviewerOpenApiErrors")
        project = create_project(client, "OpenApiErrors")
        pid = project["project_id"]
        asset = upload(client, pid, source, 1)
        env = client.get(f"/api/projects/{pid}/timeline").json()
        ok = command_raw(client, pid, env, [
            {"type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"]},
        ], "same-key")
        assert ok.status_code == 200, ok.text
        updated = ok.json()
        conflict = command_raw(client, pid, {"timeline": updated["timeline"]}, [
            {"type": "delete_clip", "clip_id": updated["timeline"]["tracks"][0]["clips"][0]["id"]},
        ], "same-key")
        export_stale = export_raw(client, pid, env["timeline"], "stale-export-revision")
        # Empty timeline export gives 422 empty_timeline; build a fresh project for that.
        p2 = create_project(client, "OpenApiEmptyExport")
        p2id = p2["project_id"]
        empty_env = client.get(f"/api/projects/{p2id}/timeline").json()
        empty_export = export_raw(client, p2id, empty_env["timeline"], "empty-export")
        limit_cmd = command_raw(client, pid, {"timeline": updated["timeline"]}, [
            {"type": "move_clip", "clip_id": updated["timeline"]["tracks"][0]["clips"][0]["id"],
             "timeline_start": 7_200_000_000, "link_mode": "current"},
        ], "over-limit")
        commands_409_schema = schema["paths"]["/api/projects/{project_id}/commands"]["post"]["responses"]["409"]["content"]["application/json"]["schema"]
        export_409_schema = schema["paths"]["/api/projects/{project_id}/export-jobs"]["post"]["responses"]["409"]["content"]["application/json"]["schema"]
        return {
            "probe": "openapi_error_contract",
            "commands_idempotency_conflict": {
                "status": conflict.status_code,
                "body_keys": sorted(conflict.json().keys()),
                "has_current_revision": "current_revision" in conflict.json(),
                "declared_schema": commands_409_schema,
                "declared_conflict_required": schema["components"]["schemas"]["ConflictResponse"].get("required"),
            },
            "export_stale_revision": {
                "status": export_stale.status_code,
                "body_keys": sorted(export_stale.json().keys()),
                "has_current_revision": "current_revision" in export_stale.json(),
                "declared_schema": export_409_schema,
                "declared_error_additional_properties": schema["components"]["schemas"]["ErrorResponse"].get("additionalProperties"),
            },
            "empty_export": {"status": empty_export.status_code, "code": empty_export.json().get("code")},
            "limit_command": {
                "status": limit_cmd.status_code,
                "code": limit_cmd.json().get("code"),
                "declared_statuses": sorted(int(k) for k in schema["paths"]["/api/projects/{project_id}/commands"]["post"]["responses"].keys() if k.isdigit()),
            },
        }


def probe_timing_fuzz() -> dict[str, Any]:
    rng = random.Random(20261215)
    fps = Rational(num=30, den=1)
    mismatches = []
    for case in range(300):
        count = rng.randint(1, 12)
        durations = []
        for _ in range(count):
            choice = rng.random()
            if choice < 0.25:
                durations.append(rng.randint(1, 33_333))
            elif choice < 0.5:
                durations.append(rng.randint(33_334, 1_000_000))
            else:
                durations.append(rng.randint(1, 3_000_000))
        legacy, allocations = _legacy_timing_allocations(durations, fps)
        migrated_total = allocations[-1]["end_frame"] if allocations else 0
        # Check contiguous frame bounds and frame counts vs legacy where feasible.
        contiguous = all(
            allocations[i]["end_frame"] == allocations[i + 1]["start_frame"]
            for i in range(len(allocations) - 1)
        )
        if migrated_total != legacy[-1] or not contiguous:
            mismatches.append({
                "case": case, "durations": durations, "legacy_total": legacy[-1],
                "migrated_total": migrated_total, "contiguous": contiguous,
                "allocations": allocations,
            })
            if len(mismatches) >= 5:
                break
    return {
        "probe": "timing_fuzz",
        "cases_run": 300 if len(mismatches) < 5 else "stopped_at_5_mismatches",
        "mismatch_count_sample": len(mismatches),
        "mismatches": mismatches,
    }


def main() -> None:
    print(json.dumps({"started_utc": now(), "git": git_info(), "python": sys.version}, ensure_ascii=False), flush=True)
    with tempfile.TemporaryDirectory(prefix="aiclip-reviewer-r1-") as temp:
        tmp = Path(temp)
        probes = [
            ("pending_edit_dead_end", lambda: probe_pending_edit_dead_end(tmp)),
            ("pending_cancel_dead_end", lambda: probe_pending_cancel_dead_end(tmp)),
            ("legacy_captions_disabled", lambda: probe_legacy_captions_disabled(tmp)),
            ("legacy_caption_validation", lambda: probe_legacy_caption_validation(tmp)),
            ("loop_source_trim_behavior", lambda: probe_loop_source_trim_behavior(tmp)),
            ("proxy_concurrency", lambda: probe_proxy_concurrency(tmp)),
            ("proxy_staging_lifecycle", lambda: probe_proxy_staging_lifecycle(tmp)),
            ("openapi_error_contract", lambda: probe_openapi_error_contract(tmp)),
            ("timing_fuzz", probe_timing_fuzz),
        ]
        for name, fn in probes:
            try:
                result = fn()
            except Exception as exc:  # keep independent evidence even if a probe itself fails
                import traceback
                result = {"probe": name, "probe_exception": repr(exc), "traceback": traceback.format_exc()}
            print(json.dumps({"finished_utc": now(), "result": result}, ensure_ascii=False, indent=2), flush=True)
    print(json.dumps({"ended_utc": now()}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
