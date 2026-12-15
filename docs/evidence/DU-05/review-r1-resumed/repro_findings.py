"""Resumed independent review: compact preservation of predecessor E1/E2/E5-E8.

Adapted from runtime/du05-review-r1/repro_findings{,2}.py after reading both.
Only fixture/setup utilities are reused from the fixed product's tests; all
experiments below exercise actual API/SQLite/Worker with loopback HTTP.
No .env, real credentials, paid provider, private media, or product edits.
Run from repository root with .venv/Scripts/python.exe <this file> [E1 ...].
"""
from __future__ import annotations

import json
import os
import sys
import threading
import traceback
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "server/app.py").exists())
sys.path.insert(0, str(ROOT))
from fastapi.testclient import TestClient
from server.app import create_app
from server.worker import Worker
from tests.p3 import test_du05 as h

OUT = Path(__file__).resolve().parent
BASE = ROOT / "runtime/du05-review-resumed" / datetime.now().strftime("%H%M%S%f")
BASE.mkdir(parents=True, exist_ok=True)


def worker(app, handler=None):
    handlers = {**app.state.analysis_service.handlers(),
                **app.state.timeline_service.handlers(), **app.state.agent_service.handlers()}
    if handler:
        handlers["agent_edit"] = handler
    return Worker(app.state.settings, app.state.database, app.state.project_service, handlers)


@contextmanager
def setup(name, media="video", legacy=False):
    with h.AgentProvider() as provider:
        os.environ.update({
            "DASHSCOPE_API_KEY": "resumed-offline-dummy-key",
            "AICLIP_API_URL": provider.analysis_url,
            "AICLIP_ASR_API_URL": provider.asr_url,
            "AICLIP_PROVIDER_ALLOW_LOOPBACK": "1",
            "AICLIP_JOB_HEARTBEAT_SECONDS": "0.1",
            "AICLIP_JOB_LEASE_SECONDS": "10",
            "AICLIP_WORKER_POLL_SECONDS": "0.05",
        })
        root = BASE / name
        root.mkdir()
        app = create_app(web_dist=root / "none", data_dir=root / "data", secure_cookies=False)
        with TestClient(app, base_url=h.ORIGIN) as client:
            if legacy:
                from tests.p3.test_du04_legacy_subtitles import _legacy_project
                pid = _legacy_project(app, client, root)
                asset = None
            else:
                h._register(client, name)
                p = h._project(client, name)
                pid = p["project_id"]
                path = h._video(root / "red.mp4") if media == "video" else h._audio(root / "music.wav", duration=2)
                asset = h._upload(client, pid, path, p["project_revision"],
                                  media_type=media)
                h._set_stage(client, pid)
            yield app, client, worker(app), provider, pid, asset


def tl(c, p):
    return h._timeline(c, p)


def cmd(c, p, current, commands, key):
    return h._command(c, p, current, commands, key=key)


def context(p, revision):
    return {"project_id": p, "active_stage": "editing", "timeline_revision": revision,
            "playhead_us": 0, "selected_clip_ids": [], "selected_track_id": None,
            "explicit_references": []}


def task(c, p, current, key, expected=None):
    return c.post(f"/api/projects/{p}/agent-tasks", headers=h._csrf(c), json={
        "instruction": key, "context": context(p, current["timeline"]["revision"]),
        "expected_revision": h._project_get(c, p)["project_revision"] if expected is None else expected,
        "idempotency_key": key,
    })


def job(c, p, jid):
    r = c.get(f"/api/projects/{p}/jobs/{jid}")
    assert r.status_code == 200, r.text
    return r.json()


def approve(c, p, current, jid, grants, key):
    return c.post(f"/api/projects/{p}/authorizations", headers=h._csrf(c), json={
        "timeline_id": current["timeline"]["id"],
        "expected_revision": current["timeline"]["revision"],
        "job_id": jid, "grants": grants, "idempotency_key": key,
    })


def docs(app, p, kind):
    with app.state.database.read() as conn:
        return [json.loads(r[0]) for r in conn.execute(
            "SELECT payload_json FROM project_documents WHERE project_id=? AND kind=? ORDER BY revision",
            (p, kind)).fetchall()]


def add_video(c, p, asset):
    current = cmd(c, p, tl(c, p), [{"type": "add_clip", "track_id": "video-v1",
                                   "asset_id": asset["asset_id"]}], "add")
    return current


def E1():
    with setup("e1") as (app, c, w, provider, p, asset):
        current = tl(c, p)
        before = h._project_get(c, p)
        rename = c.patch(f"/api/projects/{p}", headers=h._csrf(c), json={
            "name": "renamed", "expected_revision": before["project_revision"]})
        assert rename.status_code == 200, rename.text
        stale = task(c, p, current, "stale", before["project_revision"])
        future = task(c, p, current, "future", 999999)
        return {"project_before": before["project_revision"],
                "project_after": rename.json()["project_revision"],
                "stale_status": stale.status_code, "future_status": future.status_code,
                "reproduces": stale.status_code == future.status_code == 202}


def E2():
    with setup("e2", "audio") as (app, c, w, provider, p, asset):
        current = cmd(c, p, tl(c, p), [{"type": "add_clip", "track_id": "audio-music",
                                      "asset_id": asset["asset_id"], "loop": True}], "add-loop")
        music = h._clips(current["timeline"], "music")[0]
        current = cmd(c, p, current, [{"type": "trim_clip", "clip_id": music["id"],
            "source_in": 100000, "source_out": 1500000, "timeline_end_us": 2500000,
            "link_mode": "current"}], "manual-both")
        manual = h._clips(current["timeline"], "music")[0]
        provider.agent_commands = [{"type": "trim_clip", "clip_id": music["id"],
                                   "timeline_end_us": 3500000, "link_mode": "current"}]
        r = task(c, p, current, "agent-duration")
        assert r.status_code == 202, r.text
        assert w.run_once()
        j = job(c, p, r.json()["job"]["job_id"])
        final = h._clips(tl(c, p)["timeline"], "music")[0]
        return {"manual_protection": manual["protected_properties"],
                "manual_duration": manual["duration_us"], "final_duration": final["duration_us"],
                "job_status": j["status"], "authorization_docs": len(docs(app, p, "authorization")),
                "consumption_docs": len(docs(app, p, "authorization_consumption")),
                "reproduces": "duration_us" not in manual["protected_properties"]
                              and j["status"] == "succeeded" and final["duration_us"] == 3500000}


def E3():
    with setup("e3") as (app, c, w, provider, p, asset):
        current = add_video(c, p, asset)
        current = cmd(c, p, current, [{"type": "add_clip", "track_id": "video-v1",
                                     "asset_id": asset["asset_id"]}], "add-second")
        first, second = h._clips(current["timeline"], "video")
        commands = [
            {"type": "trim_clip", "clip_id": first["id"], "source_out": 1000000, "link_mode": "current"},
            {"type": "move_clip", "clip_id": first["id"], "timeline_start": 100000, "link_mode": "current"},
            {"type": "trim_clip", "clip_id": second["id"], "source_out": 9000000, "link_mode": "current"},
        ]
        before = h._doc_counts(app, p)
        prev = h._project_get(c, p)["project_revision"]
        provider.agent_commands = commands
        r = task(c, p, current, "third-fails")
        assert r.status_code == 202, r.text
        assert w.run_once()
        j = job(c, p, r.json()["job"]["job_id"])
        gui = c.post(f"/api/projects/{p}/commands", headers=h._csrf(c), json={
            "timeline_id": current["timeline"]["id"], "expected_revision": current["new_revision"],
            "commands": commands, "idempotency_key": "gui-third-fails"})
        checks = [tl(c, p)["timeline"] == current["timeline"], h._doc_counts(app, p) == before,
                  h._project_get(c, p)["project_revision"] == prev]
        return {"agent": [j["status"], j["error_code"]], "gui": [gui.status_code, gui.json().get("code")],
                "timeline_docs_project_unchanged": checks,
                "passed": all(checks) and j["error_code"] == "source_out_of_range"
                          and gui.status_code == 422 and gui.json().get("code") == "source_out_of_range"}


def E4():
    with setup("e4") as (app, c, w, provider, p, asset):
        current = add_video(c, p, asset)
        audio = h._clips(current["timeline"], "original")[0]
        current = cmd(c, p, current, [{"type": "set_audio", "clip_id": audio["id"], "volume": 0.4}], "volume")
        provider.agent_commands = [{"type": "set_audio", "clip_id": audio["id"], "volume": 0.2}]
        r = task(c, p, current, "protected")
        assert r.status_code == 202, r.text
        assert w.run_once()
        jid = r.json()["job"]["job_id"]
        assert job(c, p, jid)["status"] == "waiting_approval"
        before = h._doc_counts(app, p)
        project_before = h._project_get(c, p)["project_revision"]
        original = app.state.project_service._commit_index_and_state
        injected = []

        def fail(*args, **kwargs):
            injected.append(True)
            raise RuntimeError("Reviewer injected commit fault")

        app.state.project_service._commit_index_and_state = fail
        grants = [{"clip_id": audio["id"], "property": "volume"}]
        try:
            try:
                approve(c, p, current, jid, grants, "fault")
            except RuntimeError as exc:
                assert str(exc) == "Reviewer injected commit fault"
        finally:
            app.state.project_service._commit_index_and_state = original
        rolled_back = (len(injected) == 1 and h._doc_counts(app, p) == before
                       and tl(c, p)["timeline"] == current["timeline"]
                       and h._project_get(c, p)["project_revision"] == project_before
                       and job(c, p, jid)["status"] == "waiting_approval")
        retry = approve(c, p, current, jid, grants, "retry")
        return {"rollback_all": rolled_back, "retry_status": retry.status_code,
                "consumption_count": len(docs(app, p, "authorization_consumption")),
                "passed": rolled_back and retry.status_code == 201
                          and len(docs(app, p, "authorization_consumption")) == 1}


def E5():
    with setup("e5") as (app, c, w, provider, p, asset):
        current = add_video(c, p, asset)
        audio = h._clips(current["timeline"], "original")[0]
        current = cmd(c, p, current, [{"type": "set_audio", "clip_id": audio["id"], "volume": 0.4}], "volume")
        base = current["timeline"]["revision"]
        provider.agent_commands = [{"type": "set_audio", "clip_id": audio["id"], "volume": 0.2}]
        handler = app.state.agent_service.handlers()["agent_edit"]
        entered, release = threading.Event(), threading.Event()
        errors = []

        def gated(claimed, ctx):
            outcome = handler(claimed, ctx)
            entered.set()
            assert release.wait(15)
            return outcome

        def run():
            try:
                worker(app, gated).run_once()
            except BaseException:
                errors.append(traceback.format_exc())

        r = task(c, p, current, "race-task")
        assert r.status_code == 202, r.text
        jid = r.json()["job"]["job_id"]
        t = threading.Thread(target=run)
        t.start()
        try:
            assert entered.wait(15)
            newer = cmd(c, p, current, [{"type": "set_audio", "clip_id": audio["id"], "volume": 0.5}], "race-manual")
        finally:
            release.set()
            t.join(15)
        assert not errors and not t.is_alive(), errors
        j = job(c, p, jid)
        a = approve(c, p, current, jid, [{"clip_id": audio["id"], "property": "volume"}], "stale-approval")
        return {"base": base, "new_revision": newer["new_revision"], "job_status": j["status"],
                "job_base": (j.get("result") or {}).get("base_revision"), "approve_status": a.status_code,
                "approve_code": a.json().get("code"),
                "reproduces": j["status"] == "waiting_approval"
                              and (j.get("result") or {}).get("base_revision") == base}


def E6():
    from tests.p3.test_du03_workflow import _approve
    with setup("e6", legacy=True) as (app, c, w, provider, p, asset):
        current = tl(c, p)
        assert current["timeline"]["metadata"]["legacy_subtitles_pending"]
        _approve(c, p, "cut")
        audio = h._clips(current["timeline"], "original")[0]
        edited = cmd(c, p, current, [{"type": "set_audio", "clip_id": audio["id"], "volume": 0.5}], "volume")
        assert w.run_once()
        r = c.post(f"/api/projects/{p}/subtitle-recovery-jobs", headers=h._csrf(c), json={
            "timeline_id": edited["timeline"]["id"], "expected_revision": edited["new_revision"],
            "idempotency_key": "recover"})
        assert r.status_code == 202, r.text
        assert w.run_once()
        restored = tl(c, p)
        hist = c.get(f"/api/projects/{p}/timeline/history").json()
        undone = cmd(c, p, restored, [{"type": "undo"}], "undo")
        render = c.post(f"/api/projects/{p}/export-jobs", headers=h._csrf(c), json={
            "timeline_id": undone["timeline"]["id"], "expected_revision": undone["new_revision"],
            "idempotency_key": "export-after-undo"})
        return {"restored_revision": restored["timeline"]["revision"],
                "restored_cues": len(h._clips(restored["timeline"], "subtitle")),
                "undo_kinds": [e["kind"] for e in hist["undo_stack"]],
                "undo_revision": undone["new_revision"],
                "undo_cues": len(h._clips(undone["timeline"], "subtitle")),
                "undo_pending": undone["timeline"]["metadata"].get("legacy_subtitles_pending"),
                "export_status": render.status_code, "export_code": render.json().get("code"),
                "reproduces": len(h._clips(restored["timeline"], "subtitle")) == 1
                              and not h._clips(undone["timeline"], "subtitle")
                              and undone["timeline"]["metadata"].get("legacy_subtitles_pending") is True}


def E7():
    with setup("e7") as (app, c, w, provider, p, asset):
        current = add_video(c, p, asset)
        video = h._clips(current["timeline"], "video")[0]
        provider.agent_commands = [{"type": "trim_clip", "clip_id": video["id"],
                                   "source_out": 500000, "link_mode": "current"}]
        r = task(c, p, current, "snapshot-race")
        assert r.status_code == 202, r.text
        jid = r.json()["job"]["job_id"]
        original = app.state.timeline_service.current
        entered, release = threading.Event(), threading.Event()
        holder = {}

        def paused(owner_id, project_id):
            value = original(owner_id, project_id)
            entered.set()
            assert release.wait(15)
            return value

        def fetch():
            try:
                holder["response"] = c.get(f"/api/projects/{p}/workspace")
            except BaseException:
                holder["error"] = traceback.format_exc()

        app.state.timeline_service.current = paused
        t = threading.Thread(target=fetch)
        t.start()
        try:
            assert entered.wait(15)
            assert w.run_once()
        finally:
            release.set()
            t.join(15)
            app.state.timeline_service.current = original
        assert "error" not in holder and not t.is_alive(), holder
        r = holder["response"]
        assert r.status_code == 200, r.text
        ws = r.json()
        j = next(j for j in ws["jobs"] if j["job_id"] == jid)
        db = tl(c, p)["timeline"]["revision"]
        return {"workspace_timeline": ws["timeline"]["revision"],
                "workspace_ref": ws["timeline_ref"]["revision"],
                "project_revision": ws["project"]["project_revision"],
                "job_status": j["status"], "job_new_revision": j["result"]["new_revision"],
                "database_timeline": db,
                "poll_stops": not any(j["status"] in {"queued", "running"} for j in ws["jobs"]),
                "reproduces": ws["timeline"]["revision"] < db and j["status"] == "succeeded"}


def E8():
    with setup("e8") as (app, c, w, provider, p, asset):
        current = tl(c, p)
        for i in range(21):
            current = cmd(c, p, current, [{"type": "add_clip", "track_id": "video-v1",
                                         "asset_id": asset["asset_id"]}], f"add-{i}")
        videos = h._clips(current["timeline"], "video")
        for i, video in enumerate(videos):
            current = cmd(c, p, current, [{"type": "trim_clip", "clip_id": video["id"],
                "source_out": 1500000, "link_mode": "current"}], f"trim-{i}")
        provider.agent_commands = [{"type": "trim_clip", "clip_id": v["id"],
            "source_out": 1200000, "link_mode": "current"} for v in videos]
        r = task(c, p, current, "many-conflicts")
        assert r.status_code == 202, r.text
        assert w.run_once()
        jid = r.json()["job"]["job_id"]
        j = job(c, p, jid)
        grants = [{"clip_id": x["clip_id"], "property": x["property"]} for x in j["result"]["conflicts"]]
        all21 = approve(c, p, current, jid, grants, "all21")
        only20 = approve(c, p, current, jid, grants[:20], "only20")
        return {"conflicts": len(grants), "job_status": j["status"],
                "approve21": [all21.status_code, all21.json().get("code")],
                "approve20": [only20.status_code, only20.json().get("code")],
                "authorization_docs": len(docs(app, p, "authorization")),
                "reproduces": len(grants) == 21 and all21.status_code == 422 and only20.status_code == 409}


def main():
    results = []
    print("Resumed Reviewer (default session model); UTC:", datetime.now(timezone.utc).isoformat())
    print("Runtime:", BASE)
    for name in sys.argv[1:] or ["E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8"]:
        try:
            result = {"id": name, **globals()[name]()}
        except Exception:
            result = {"id": name, "error": traceback.format_exc()}
        results.append(result)
        print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
    (OUT / "findings.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return int(any("error" in r for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
