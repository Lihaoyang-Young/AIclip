"""R2-owned extra concurrency/contract experiments against this fixes tree."""
from __future__ import annotations
import importlib
import json
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from repro_rebase import rf, ROOT
from server.timeline_models import Timeline, MAX_AUTHORIZATION_GRANTS, TimelineClip
from server.services import ServiceError

OUT = Path(__file__).resolve().parent


def e1():
    with rf.setup("r2e1") as (app, c, w, provider, p, asset):
        cur = rf.tl(c, p)
        before = rf.h._project_get(c, p)
        original = app.state.job_service.create
        gate = threading.Barrier(2)
        def race_create(**kwargs):
            gate.wait(10)
            return original(**kwargs)
        app.state.job_service.create = race_create
        try:
            with ThreadPoolExecutor(2) as pool:
                futures = [pool.submit(rf.task, c, p, cur, "same-concurrent", before["project_revision"]) for _ in range(2)]
                responses = [f.result(20) for f in futures]
        finally:
            app.state.job_service.create = original
        assert sorted(r.status_code for r in responses) == [200, 202], [r.text for r in responses]
        assert len({r.json()["job"]["job_id"] for r in responses}) == 1
        # Force a project update after Agent pre-validation and before Job write-CAS.
        def rename_then_create(**kwargs):
            proj = rf.h._project_get(c, p)
            r = c.patch(f"/api/projects/{p}", headers=rf.h._csrf(c), json={
                "name": "changed-in-race", "expected_revision": proj["project_revision"]})
            assert r.status_code == 200, r.text
            return original(**kwargs)
        app.state.job_service.create = rename_then_create
        try:
            lost = rf.task(c, p, cur, "lost-cas", before["project_revision"])
        finally:
            app.state.job_service.create = original
        assert lost.status_code == 409 and lost.json()["code"] == "revision_conflict", lost.text
        replay = rf.task(c, p, cur, "same-concurrent", before["project_revision"])
        assert replay.status_code == 200
        assert len(c.get(f"/api/projects/{p}/jobs").json()["jobs"]) == 1
        return {"same_key_statuses": [r.status_code for r in responses], "same_job": True,
                "second_write_cas": lost.json(), "replay_after_rename": replay.status_code,
                "provider_calls": provider.agent_calls}


def e5(mode):
    with rf.setup("r2e5" + mode) as (app, c, w, provider, p, asset):
        cur = rf.add_video(c, p, asset)
        audio = rf.h._clips(cur["timeline"], "original")[0]
        cur = rf.cmd(c, p, cur, [{"type": "set_audio", "clip_id": audio["id"], "volume": 0.4}], "manual")
        if mode == "redo":
            cur = rf.cmd(c, p, cur, [{"type": "undo"}], "prepare-redo")
            # undo reverted volume protection; video add remains unprotected.
            # manually protect a second field via a direct fixture? Instead target
            # a manual subtitle from add: use undo-redo race on protected source
            # by returning to the original protected state and then undoing a no-op.
            cur = rf.cmd(c, p, cur, [{"type": "redo"}], "restore-volume")
            cur = rf.cmd(c, p, cur, [{"type": "move_clip", "clip_id": audio["id"], "timeline_start": 100000, "link_mode": "current"}], "move")
            cur = rf.cmd(c, p, cur, [{"type": "undo"}], "undo-move")
        provider.agent_commands = [{"type": "set_audio", "clip_id": audio["id"], "volume": 0.2}]
        entered, release = threading.Event(), threading.Event()
        original = app.state.timeline_service.prepare_agent_batch
        def paused(*args, **kwargs):
            r = original(*args, **kwargs)
            entered.set()
            assert release.wait(15)
            return r
        app.state.timeline_service.prepare_agent_batch = paused
        r = rf.task(c, p, cur, "task")
        assert r.status_code == 202, r.text
        jid = r.json()["job"]["job_id"]
        t = threading.Thread(target=w.run_once)
        t.start()
        try:
            assert entered.wait(15)
            if mode in ("undo", "redo"):
                cur = rf.cmd(c, p, cur, [{"type": mode}], "during")
            elif mode == "manual":
                cur = rf.cmd(c, p, cur, [{"type": "set_audio", "clip_id": audio["id"], "volume": 0.5}], "during")
            elif mode == "cancel":
                assert c.post(f"/api/projects/{p}/jobs/{jid}/cancel", headers=rf.h._csrf(c)).status_code == 200
            else:
                with app.state.database.write() as conn:
                    conn.execute("UPDATE jobs SET lease_owner='new-owner',lease_generation=lease_generation+1 WHERE job_id=?", (jid,))
        finally:
            release.set()
            t.join(15)
            app.state.timeline_service.prepare_agent_batch = original
        j = rf.job(c, p, jid)
        expected = "running" if mode == "lease" else "cancelled"
        assert j["status"] == expected and j["result"] is None, j
        assert rf.tl(c, p)["timeline"]["revision"] == cur["timeline"]["revision"]
        return {"mode": mode, "status": j["status"], "code": j["error_code"], "result": j["result"],
                "authorization_docs": len(rf.docs(app, p, "authorization"))}


def e7():
    module = importlib.import_module("server.workspace")
    with rf.setup("r2e7") as (app, c, w, provider, p, asset):
        cur = rf.add_video(c, p, asset)
        v = rf.h._clips(cur["timeline"], "video")[0]
        provider.agent_commands = [{"type": "trim_clip", "clip_id": v["id"], "source_out": 500000, "link_mode": "current"}]
        r = rf.task(c, p, cur, "task")
        jid = r.json()["job"]["job_id"]
        old_project = rf.h._project_get(c, p)["project_revision"]
        entered, release = threading.Event(), threading.Event()
        holder = {}
        original = module._after_timeline_read
        def gate(conn, *args):
            holder["explicit_transaction"] = conn.in_transaction
            holder["sqlite_trace"] = []
            conn.set_trace_callback(holder["sqlite_trace"].append)
            entered.set()
            assert release.wait(15)
        def fetch():
            try: holder["response"] = c.get(f"/api/projects/{p}/workspace")
            except Exception: holder["error"] = traceback.format_exc()
        module._after_timeline_read = gate
        t = threading.Thread(target=fetch)
        t.start()
        try:
            assert entered.wait(15)
            assert w.run_once()
        finally:
            release.set()
            t.join(15)
            module._after_timeline_read = original
        assert "error" not in holder, holder
        ws = holder["response"].json()
        old_job = next(j for j in ws["jobs"] if j["job_id"] == jid)
        assert holder["explicit_transaction"] and ws["timeline"]["revision"] == 2
        assert old_job["status"] == "queued" and ws["project"]["project_revision"] == old_project
        fresh = c.get(f"/api/projects/{p}/workspace").json()
        assert fresh["timeline"]["revision"] == 3 and rf.job(c, p, jid)["status"] == "succeeded"
        # Compare aggregate fields to preexisting constituent services in a stable state.
        owner = rf.docs(app, p, "timeline_command")[0]["owner_id"]
        assert fresh["project"] == app.state.project_service.get(owner, p).model_dump(mode="json")
        assert fresh["assets"] == app.state.asset_service.list(owner, p).model_dump(mode="json")["assets"]
        assert fresh["jobs"] == app.state.job_service.list(owner, p).model_dump(mode="json")["jobs"]
        assert fresh["artifacts"] == app.state.artifact_service.list(owner, p).model_dump(mode="json")["artifacts"]
        plan_fields = app.state.plan_service.current_workspace(owner, p)
        normalized = json.loads(json.dumps(plan_fields, default=str))
        for key in plan_fields:
            assert fresh[key] == normalized[key], key
        return {"old_timeline": ws["timeline"]["revision"], "old_job": old_job["status"],
                "new_timeline": fresh["timeline"]["revision"], "in_transaction": True,
                "constituent_parity": True, "read_trace": holder["sqlite_trace"]}


def e8_bound():
    with rf.setup("r2e8bound") as (app, c, w, provider, p, asset):
        cur = rf.add_video(c, p, asset)
        timeline = Timeline.model_validate(cur["timeline"])
        subtrack = next(t for t in timeline.tracks if t.role == "subtitle")
        # Global, not merely per-track bound: 2 existing media clips + 999 subtitles.
        subtrack.clips = [TimelineClip(id=f"s-{i}", track_id=subtrack.id, source_in=0, source_out=100000,
                                      timeline_start=0, duration_us=100000, text="x") for i in range(999)]
        assert len(subtrack.clips) <= 1000
        with app.state.database.read() as conn:
            assets = app.state.timeline_service._assets(conn, rf.docs(app, p, "timeline_command")[0]["owner_id"], p)
        try:
            app.state.timeline_service.validate(timeline, assets)
            raise AssertionError("1001 total clips unexpectedly accepted")
        except ServiceError as exc:
            assert exc.status_code == 413 and exc.code == "timeline_limit"
        # Artificial overbound conflicts exercise the defensive reject branch,
        # explicitly not presented as a reachable legal IR.
        original = app.state.timeline_service.prepare_agent_batch
        def over(*args, **kwargs):
            candidate, changes, conflicts, fp = original(*args, **kwargs)
            conflicts = [{"clip_id": f"x-{i}", "property": "text", "old_value": "a", "new_value": "b"}
                         for i in range(MAX_AUTHORIZATION_GRANTS + 1)]
            return candidate, changes, conflicts, fp
        provider.agent_commands = [{"type": "move_clip", "clip_id": rf.h._clips(cur["timeline"], "video")[0]["id"],
                                   "timeline_start": 100000, "link_mode": "linked"}]
        app.state.timeline_service.prepare_agent_batch = over
        try:
            r = rf.task(c, p, cur, "over")
            assert r.status_code == 202
            assert w.run_once()
        finally:
            app.state.timeline_service.prepare_agent_batch = original
        j = rf.job(c, p, r.json()["job"]["job_id"])
        assert j["status"] == "failed" and j["error_code"] == "authorization_limit" and j["result"] is None, j
        return {"global_limit_1001": "413 timeline_limit", "max_grants": MAX_AUTHORIZATION_GRANTS,
                "artificial_overbound": [j["status"], j["error_code"]],
                "timeline_unchanged": rf.tl(c, p)["timeline"] == cur["timeline"]}


def main():
    cases = {"E1": e1, **{f"E5-{mode}": lambda m=mode: e5(m) for mode in ("manual", "undo", "redo", "cancel", "lease")},
             "E7": e7, "E8-bound": e8_bound,
             "E2-original": rf.E2, "E6-original": rf.E6, "E8-original": rf.E8,
             "E3": rf.E3, "E4": rf.E4}
    result = []
    for name in sys.argv[1:] or cases:
        try: r = {"case": name, **cases[name]()}
        except Exception: r = {"case": name, "error": traceback.format_exc()}
        print(json.dumps(r, indent=2, ensure_ascii=False), flush=True)
        result.append(r)
    (OUT / "boundary-results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return int(any("error" in r for r in result))


if __name__ == "__main__":
    raise SystemExit(main())
