"""Independent E6 semantic variants; no product mutation, only real API editing.

Uses this worktree's archived R1 fixture utilities, redirects their runtime root.
Run from fixes repository root with the approved existing Python interpreter.
"""
from __future__ import annotations
import importlib.util
import json
import sys
import traceback
import types
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
source = (ROOT / "docs/evidence/DU-05/review-r1-resumed/repro_findings.py").read_text(encoding="utf-8")
source = source.replace('ROOT / "runtime/du05-review-resumed"', 'ROOT / "runtime/du05-recovery-r2"')
rf = types.ModuleType("review_fixture")
rf.__file__ = str(Path(__file__).resolve())
exec(compile(source, rf.__file__, "exec"), rf.__dict__)
OUT = Path(__file__).resolve().parent
from tests.p3.test_du03_workflow import _approve


def view(t):
    return {"revision": t["revision"], "pending": t["metadata"].get("legacy_subtitles_pending"),
            "video": [{"id": v["id"], "asset_id": v["asset_id"], "start": v["timeline_start"],
                       "in": v["source_in"], "out": v["source_out"], "group": v["linked_group_id"]}
                      for v in rf.h._clips(t, "video")],
            "subs": [{"id": s["id"], "asset_id": s["asset_id"], "start": s["timeline_start"],
                      "in": s["source_in"], "out": s["source_out"], "duration": s["duration_us"],
                      "group": s["linked_group_id"], "text": s["text"]}
                     for s in rf.h._clips(t, "subtitle")]}


def export(c, p, w, cur, root, key):
    r = c.post(f"/api/projects/{p}/export-jobs", headers=rf.h._csrf(c), json={
        "timeline_id": cur["timeline"]["id"], "expected_revision": cur["timeline"]["revision"],
        "idempotency_key": key})
    if r.status_code != 202:
        return {"http": r.status_code, "body": r.json()}
    jid = r.json()["job"]["job_id"]
    while w.run_once():
        pass
    j = rf.job(c, p, jid)
    result = {"job_status": j["status"], "error": j["error_code"], "result": j["result"]}
    if j["status"] == "succeeded":
        ws = c.get(f"/api/projects/{p}/workspace").json()
        artifact = next(a for a in ws["artifacts"] if a["job_id"] == jid)
        path = root / (key + ".mp4")
        path.write_bytes(c.get(artifact["download_url"]).content)
        rf.h._decode(path)
        result.update(path=str(path.relative_to(ROOT)), sha256=artifact["content_hash"])
    return result


def variant(mode):
    with rf.setup("r2" + mode, legacy=True) as (app, c, w, provider, p, asset):
        root = rf.BASE / ("r2" + mode)
        cur = rf.tl(c, p)
        video = rf.h._clips(cur["timeline"], "video")[0]
        _approve(c, p, "cut")
        extra = None
        if mode in ("replace", "delete", "redo", "manual"):
            extra = rf.h._upload(c, p, rf.h._video(root / "blue.mp4", color="blue", duration=1),
                                 rf.h._project_get(c, p)["project_revision"])
        if mode == "move":
            commands = [{"type": "move_clip", "clip_id": video["id"], "timeline_start": 1000000, "link_mode": "linked"}]
        elif mode == "trim":
            commands = [{"type": "trim_clip", "clip_id": video["id"], "source_in": 500000,
                         "source_out": 1000000, "link_mode": "linked"}]
        elif mode == "replace":
            commands = [{"type": "replace_clip", "clip_id": video["id"], "asset_id": extra["asset_id"], "link_mode": "linked"}]
        elif mode in ("delete", "redo"):
            cur = rf.cmd(c, p, cur, [{"type": "add_clip", "track_id": "video-v1", "asset_id": extra["asset_id"]}], "add")
            commands = [{"type": "delete_clip", "clip_id": video["id"], "link_mode": "linked"}]
        else:
            commands = [{"type": "subtitle", "text": "MANUAL", "timeline_start": 100000, "timeline_end": 600000}]
        edited = rf.cmd(c, p, cur, commands, "edit")
        assert w.run_once()  # old subtitle job conflicts
        if mode == "redo":
            edited = rf.cmd(c, p, edited, [{"type": "undo"}], "undo-before-recovery")
        recovery = c.post(f"/api/projects/{p}/subtitle-recovery-jobs", headers=rf.h._csrf(c), json={
            "timeline_id": edited["timeline"]["id"], "expected_revision": edited["timeline"]["revision"],
            "idempotency_key": "recover"})
        assert recovery.status_code == 202, recovery.text
        assert w.run_once()
        restored = rf.tl(c, p)
        j = rf.job(c, p, recovery.json()["job"]["job_id"])
        result = {"mode": mode, "recovery_status": j["status"],
                  "before_edit": view(cur["timeline"]), "edited": view(edited["timeline"]),
                  "restored": view(restored["timeline"])}
        root.joinpath("restored.json").write_text(json.dumps(restored, indent=2), encoding="utf-8")
        action = "redo" if mode == "redo" else "undo"
        after = rf.cmd(c, p, restored, [{"type": action}], "history-after-recovery")
        result["after_" + action] = view(after["timeline"])
        root.joinpath("after.json").write_text(json.dumps(after, indent=2), encoding="utf-8")
        if mode in ("move", "replace", "trim", "redo"):
            result["export"] = export(c, p, w, after, root, "after-history-export")
        result["asr_calls"] = provider.asr_calls
        return result


def main():
    results = []
    print("CWD", Path.cwd(), "product root", ROOT, flush=True)
    for mode in sys.argv[1:] or ["move", "trim", "replace", "delete", "redo", "manual"]:
        try:
            r = variant(mode)
        except Exception:
            r = {"mode": mode, "error": traceback.format_exc()}
        print(json.dumps(r, indent=2, ensure_ascii=False), flush=True)
        results.append(r)
    (OUT / "rebase-variants.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return int(any("error" in r for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
