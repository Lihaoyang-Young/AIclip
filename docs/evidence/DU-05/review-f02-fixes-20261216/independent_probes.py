"""Independent R2: archive scripts read-only; outputs exclusively in this review.

Run with the approved absolute interpreter, cwd this worktree.
Archive experiments are explicitly adapted, not claimed as newly authored.
"""
from __future__ import annotations

import hashlib
import json
import sys
import traceback
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
ARCHIVE = Path(r"C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-recovery-main-20261216\docs\evidence\DU-05\review-r2-interrupted")
BASE = ROOT / "runtime" / "f02-original-2"
BASE.mkdir(parents=True, exist_ok=True)


def load(name, source, filename):
    module = types.ModuleType(name)
    module.__file__ = str(OUT / filename)
    sys.modules[name] = module
    exec(compile(source, module.__file__, "exec"), module.__dict__)
    return module


source = (ARCHIVE / "repro_rebase.py").read_text(encoding="utf-8")
source = source.replace('ROOT / "runtime/du05-review-r2"', 'ROOT / "runtime/r"')
rebase = load("repro_rebase", source, "adapted_rebase.py")
rebase.rf.BASE = BASE
boundary_source = (ARCHIVE / "repro_boundaries.py").read_text(encoding="utf-8")
# First run kept the predecessor's default=str normalization, which compares a
# Pydantic RenderOptions repr with a JSON object. Preserve that first failure.
boundary_source = boundary_source.replace(
    'normalized = json.loads(json.dumps(plan_fields, default=str))',
    'normalized = __import__("fastapi.encoders", fromlist=["jsonable_encoder"]).jsonable_encoder(plan_fields)',
)
boundary_source = boundary_source.replace(
    'for key in plan_fields:\n            assert fresh[key] == normalized[key], key',
    'canonical = __import__("server.models", fromlist=["WorkspaceResponse"]).WorkspaceResponse.model_validate({**fresh, **normalized}).model_dump(mode="json")\n'
    '        for key in plan_fields:\n            assert fresh[key] == canonical[key], (key, fresh[key], canonical[key])',
)
boundaries = load("adapted_boundaries", boundary_source,
                  "adapted_boundaries.py")
rf = rebase.rf


def save(name, data):
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def projection_matrix():
    from server.timeline import default_tracks
    from server.timeline_models import Timeline, TimelineClip, Rational, source_duration_to_timeline_us
    from server.timeline_recovery import project_recovery
    from fractions import Fraction
    tracks = default_tracks()
    video = next(t for t in tracks if t.kind == "video")
    video.clips = [
        TimelineClip(id=f"v{i}", track_id=video.id, asset_id=asset, source_in=lo, source_out=hi,
                     timeline_start=start, duration_us=source_duration_to_timeline_us(lo, hi, Rational(num=num, den=den)),
                     playback_rate=Rational(num=num, den=den), linked_group_id=group)
        for i, (asset, lo, hi, start, num, den, group) in enumerate([
            ("a", 0, 1_000_000, 0, 1, 1, "group-a"),
            ("a", 0, 1_000_000, 2_000_000, 1, 1, "group-b"),
            ("b", 0, 1_000_000, 4_000_000, 1, 1, "group-c"),
            ("a", 500_000, 1_500_000, 6_000_000, 2, 1, "group-d"),
        ])
    ]
    snapshot = Timeline(id="matrix", project_id="matrix", revision=1, tracks=tracks)
    # Every synthetic caption must lie in successful source coverage, just as
    # real transcription output does. The first synthetic input violated this.
    incoming = {"coverage": {"a": [[0, 1_600_000]], "b": [[0, 1_000_000]]},
                "captions": [
                    {"asset_id": "a", "start": 500_000, "end": 1_000_000, "text": "A"},
                    {"asset_id": "b", "start": 0, "end": 500_000, "text": "B"},
                    {"asset_id": "a", "start": 1_500_000, "end": 1_600_000, "text": "OUTSIDE"},
                ]}
    original = snapshot.model_dump(mode="json")
    projected = project_recovery(snapshot, incoming, {})
    cues = next(t for t in projected.tracks if t.kind == "subtitle").clips
    assert [(c.asset_id, c.timeline_start, c.duration_us, c.linked_group_id, c.text) for c in cues] == [
        ("a", 500_000, 500_000, "group-a", "A"),
        ("a", 2_500_000, 500_000, "group-b", "A"),
        ("b", 4_000_000, 500_000, "group-c", "B"),
        ("a", 6_000_000, 250_000, "group-d", "A"),
    ]
    assert snapshot.model_dump(mode="json") == original
    again = project_recovery(projected, incoming, {})
    assert again.model_dump(mode="json") == projected.model_dump(mode="json")
    # Independent positive half-up rational oracle, including odd microseconds.
    cases = 0
    for num, den in [(1, 1), (2, 1), (3, 2), (1, 2)]:
        rate = Rational(num=num, den=den)
        for lo in range(1, 6):
            for hi in range(lo + 1, 16):
                video.clips = [TimelineClip(
                    id="odd", track_id=video.id, asset_id="a", source_in=0, source_out=20,
                    timeline_start=100, duration_us=source_duration_to_timeline_us(0, 20, rate),
                    playback_rate=rate, linked_group_id="odd-group",
                )]
                tl = Timeline(id="odd", project_id="p", revision=1, tracks=tracks)
                result = project_recovery(tl, {"coverage": {"a": [[0, 20]]}, "captions": [
                    {"asset_id": "a", "start": lo, "end": hi, "text": "odd"}
                ]}, {})
                cue = next(t for t in result.tracks if t.kind == "subtitle").clips[0]
                halfup = lambda n: (Fraction(n * den, num) + Fraction(1, 2)).__floor__()
                assert cue.timeline_start == 100 + halfup(lo)
                assert cue.duration_us == max(1, halfup(hi - lo))
                cases += 1
    return {"matrix": projected.model_dump(mode="json"), "rational_cases": cases,
            "idempotent": True, "input_immutable": True}


def verify_rebase(mode):
    result = rebase.variant(mode)
    after = result["after_redo" if mode == "redo" else "after_undo"]
    assert result["recovery_status"] == "succeeded", result
    assert after["pending"] == (mode in {"trim", "replace", "delete"}), result
    if mode == "move":
        assert [(s["start"], s["duration"]) for s in after["subs"]] == [(0, 900000)]
        assert result["export"]["job_status"] == "succeeded"
        assert "00:00:00.000 --> 00:00:00.900" in result["export"]["result"]["subtitles_vtt"]
    elif mode == "trim":
        assert [(s["in"], s["start"]) for s in after["subs"]] == [(500000, 500000)]
        assert result["export"]["http"] == 409
    elif mode == "replace":
        assert not after["subs"] and result["export"]["http"] == 409
    elif mode == "delete":
        assert len(after["video"]) == 2 and len(after["subs"]) == 1
    elif mode == "redo":
        assert len(after["video"]) == len(after["subs"]) == 1
        assert after["subs"][0]["asset_id"] == after["video"][0]["asset_id"]
        assert after["subs"][0]["start"] == 1000000
        assert result["export"]["job_status"] == "succeeded"
    else:
        assert all(s["text"] != "MANUAL" for s in after["subs"])
    return result


def media_audit():
    """Read actual predecessor media (comparison), and own fresh media separately."""
    import subprocess
    import numpy as np
    entries = []
    old = json.loads((ROOT / "docs/evidence/DU-05/review-r2-fixes/media-index-root.json").read_text(encoding="utf-8"))
    paths = [("developer-comparison-not-my-run", Path(row["path"]), row) for row in old]
    paths += [("independent-r2-run", path, {}) for path in BASE.rglob("*.mp4")
              if path.name in {"after-history-export.mp4", "mapped.mp4", "e6-restored-export.mp4", "detached-move-export.mp4"}]
    for origin, path, expected in paths:
        if not path.exists():
            entries.append({"origin": origin, "path": str(path), "missing": True})
            continue
        rf.h._decode(path)
        probe = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)
        ]))
        raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path), "-vn",
                                       "-f", "f32le", "-ac", "1", "-ar", "48000", "-"])
        pcm = np.frombuffer(raw, dtype=np.float32)
        from tests.p3.test_du04 import _frame
        sample_time = expected.get("sample_time", 1.2 if path.parent.name == "r2redo" else .2)
        image = _frame(path, sample_time)
        rgb = image[:image.shape[0] // 2].mean(axis=(0, 1)).tolist()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if expected:
            assert digest == expected["sha256"]
            assert abs(float(probe["format"]["duration"]) - expected["duration_expected"]) <= 2 / 30
            assert np.max(np.abs(np.array(rgb) - expected["upper_half_rgb"])) < 1
        frame_path = ROOT / "runtime/r2review" / f"audit2-frame-{len(entries)}.png"
        subprocess.run(["ffmpeg", "-v", "error", "-ss", str(sample_time), "-i", str(path),
                        "-frames:v", "1", str(frame_path)], check=True, capture_output=True)
        entries.append({"origin": origin, "path": str(path), "sha256": digest,
                        "duration": probe["format"]["duration"], "upper_half_rgb": rgb,
                        "pcm_samples": len(pcm), "pcm_rms": float(np.sqrt(np.mean(pcm**2))),
                        "pcm_peak": float(np.abs(pcm).max()), "frame": str(frame_path),
                        "streams": probe["streams"]})
    return entries


def detached_parent():
    """Current-only replacement legally leaves video.group=None before recovery."""
    from tests.p3.test_du03_workflow import _approve
    with rf.setup("det", legacy=True) as (app, c, w, provider, p, asset):
        root = BASE / "det"
        cur = rf.tl(c, p)
        video = rf.h._clips(cur["timeline"], "video")[0]
        _approve(c, p, "cut")
        blue = rf.h._upload(c, p, rf.h._video(root / "blue.mp4", color="blue", duration=1),
                            rf.h._project_get(c, p)["project_revision"])
        cur = rf.cmd(c, p, cur, [{"type": "replace_clip", "clip_id": video["id"],
                                 "asset_id": blue["asset_id"], "link_mode": "current"}], "replace-current")
        assert rf.h._clips(cur["timeline"], "video")[0]["linked_group_id"] is None
        assert w.run_once()  # old frozen input rejected, no ASR
        r = c.post(f"/api/projects/{p}/subtitle-recovery-jobs", headers=rf.h._csrf(c), json={
            "timeline_id": cur["timeline"]["id"], "expected_revision": cur["new_revision"],
            "idempotency_key": "recover-detached",
        })
        assert r.status_code == 202, r.text
        while w.run_once():
            pass
        restored = rf.tl(c, p)
        cue = next(s for s in rf.h._clips(restored["timeline"], "subtitle") if s["asset_id"] == blue["asset_id"])
        moved = rf.cmd(c, p, restored, [{"type": "move_clip", "clip_id": video["id"],
                                       "timeline_start": 1000000, "link_mode": "linked"}], "move-recovered")
        output = rebase.export(c, p, w, moved, root, "detached-move-export")
        deleted = rf.cmd(c, p, moved, [{"type": "delete_clip", "clip_id": video["id"],
                                      "link_mode": "linked"}], "delete-recovered")
        value = {"restored": restored, "moved": moved, "deleted": deleted,
                 "cue_id": cue["id"], "export": output, "asr_calls": provider.asr_calls}
        save("detached-raw.json", value)
        # Freeze raw evidence before checking the required mapping.
        after_cue = next(s for s in rf.h._clips(moved["timeline"], "subtitle") if s["id"] == cue["id"])
        assert after_cue["timeline_start"] == 1000000, "Recovered source subtitle failed to follow its moved parent"
        assert not any(s["id"] == cue["id"] for s in rf.h._clips(deleted["timeline"], "subtitle"))
        return value


def e8_real_cap():
    """1000 legal Clips through the public API, not a per-track fake ceiling."""
    from server.models import AuthorizationCreateRequest
    with rf.setup("cap") as (app, c, w, provider, p, asset):
        current = rf.tl(c, p)
        for batch in range(20):
            current = rf.cmd(c, p, current, [
                {"type": "subtitle", "text": f"cue {batch * 50 + i}",
                 "timeline_start": 0, "timeline_end": 100000}
                for i in range(50)
            ], f"batch-{batch}")
        clips = rf.h._clips(current["timeline"], "subtitle")
        assert len(clips) == 1000
        over = c.post(f"/api/projects/{p}/commands", headers=rf.h._csrf(c), json={
            "timeline_id": current["timeline"]["id"], "expected_revision": current["new_revision"],
            "idempotency_key": "clip1001",
            "commands": [{"type": "subtitle", "text": "over", "timeline_start": 0, "timeline_end": 100000}],
        })
        assert over.status_code == 413 and over.json()["code"] == "timeline_limit", over.text
        assert rf.tl(c, p)["timeline"] == current["timeline"]
        # A legal 50-command deletion task creates 200 exact field grants.
        provider.agent_commands = [{"type": "delete_clip", "clip_id": clip["id"], "link_mode": "current"}
                                   for clip in clips[:50]]
        task = rf.task(c, p, current, "cap50")
        assert task.status_code == 202, task.text
        jid = task.json()["job"]["job_id"]
        assert w.run_once()
        proposal = rf.job(c, p, jid)
        assert proposal["status"] == "waiting_approval", proposal
        grants = [{"clip_id": item["clip_id"], "property": item["property"]}
                  for item in proposal["result"]["conflicts"]]
        assert len(grants) == 200, len(grants)
        partial = rf.approve(c, p, current, jid, grants[:-1], "partial")
        assert partial.status_code == 409 and partial.json()["code"] == "authorization_scope_mismatch"
        duplicate = rf.approve(c, p, current, jid, grants + grants[:1], "duplicate")
        assert duplicate.status_code == 422
        allowed = rf.approve(c, p, current, jid, grants, "exact")
        assert allowed.status_code == 201, allowed.text
        assert len(rf.h._clips(allowed.json()["timeline"], "subtitle")) == 950
        replay = rf.approve(c, p, current, jid, grants, "exact")
        assert replay.status_code == 200 and replay.json()["created"] is False
        assert len(rf.docs(app, p, "authorization_consumption")) == 200
        undone = rf.cmd(c, p, {"timeline": allowed.json()["timeline"]}, [{"type": "undo"}], "undo50")
        assert len(rf.h._clips(undone["timeline"], "subtitle")) == 1000
        assert len(rf.docs(app, p, "authorization_consumption")) == 200
        maximum = AuthorizationCreateRequest.model_validate({
            "timeline_id": current["timeline"]["id"], "expected_revision": undone["new_revision"],
            "job_id": jid, "idempotency_key": "schema8000",
            "grants": [{"clip_id": f"schema-{i}", "property": "text"} for i in range(8000)],
        })
        assert len(maximum.grants) == 8000
        rejected = rf.approve(c, p, undone, jid,
                              [{"clip_id": f"schema-{i}", "property": "text"} for i in range(8001)], "over8001")
        assert rejected.status_code == 413 and rejected.json()["code"] == "authorization_limit"
        return {"public_clips": 1000, "clip1001": over.json(), "actual_grants": 200,
                "partial": partial.status_code, "duplicate": duplicate.status_code,
                "exact": allowed.status_code, "replay": replay.status_code,
                "consumption": 200, "undo_restored_clips": 1000,
                "schema_grants": 8000, "over8001": rejected.json()}


def prepare_ui():
    source = (ROOT / "docs/evidence/DU-05/review-r1-resumed/repro_workspace_ui.mjs").read_text(encoding="utf-8")
    source = source.replace(
        'join(ROOT, ".venv/Scripts/python.exe")',
        '"C:/Users/lpp/AppData/Local/Temp/opencode/AIclip-phase3-du05/.venv/Scripts/python.exe"',
    ).replace(
        'join(ROOT, "runtime/du05-review-resumed", `ui-${Date.now()}`)',
        'join(ROOT, "runtime/u")',
    )
    source = source.replace('"e7-ui.png"', '"e7-ui-resumed.png"').replace('"e7-ui.json"', '"e7-ui-resumed.json"')
    source = source.replace(
        '  let injected = false, enabled = false, workspaceReads = 0, mixed, fresh;',
        '  await page.getByRole("button", { name: /视频 V1 red\\.mp4/ }).click();\n'
        '  await page.getByLabel("到（秒）").fill("1.25");\n'
        '  let releaseFresh;\n'
        '  const freshGate = new Promise((resolve) => { releaseFresh = resolve; });\n'
        '  let injected = false, enabled = false, workspaceReads = 0, mixed, fresh;',
    )
    source = source.replace(
        '    if (!enabled || injected) return route.continue();',
        '    if (!enabled) return route.continue();\n'
        '    if (injected) { await freshGate; return route.continue(); }',
    )
    source = source.replace(
        '  await expect.poll(() => injected).toBe(true);',
        '  await expect.poll(() => injected).toBe(true);\n'
        '  await expect(page.getByRole("alert").filter({ hasText: /快照未同步|拒绝陈旧快照/ })).toBeVisible();\n'
        '  await expect(page.getByLabel("到（秒）")).toHaveValue("1.25");\n'
        '  releaseFresh();',
    )
    source = source.replace(
        '  await page.screenshot(',
        '  await expect(page.getByLabel("到（秒）")).toHaveValue("1.25");\n  await page.screenshot(',
    ).replace(
        'UI self-recovers by project revision effect; permanent stale UI not reproduced',
        'Visible mismatch guard, immediate resync, latest revision3 and unsaved 1.25 draft verified',
    )
    target = OUT / "ui-resumed.mjs"
    assert not target.exists()
    target.write_text(source, encoding="utf-8")
    return {"script": str(target), "fixture_origin": "archived R1 UI probe; own process/runtime/draft assertions"}


def recovery_atomic_waiting():
    from tests.p3.test_du03_workflow import _approve
    with rf.setup("at", legacy=True) as (app, c, w, provider, p, asset):
        current = rf.tl(c, p)
        _approve(c, p, "cut")
        rf.h._set_stage(c, p)
        audio = rf.h._clips(current["timeline"], "original")[0]
        current = rf.cmd(c, p, current, [{"type": "set_audio", "clip_id": audio["id"], "volume": .4}], "vol")
        assert w.run_once()
        provider.agent_commands = [{"type": "set_audio", "clip_id": audio["id"], "volume": .2}]
        request = rf.task(c, p, current, "waiting")
        assert request.status_code == 202, request.text
        jid = request.json()["job"]["job_id"]
        assert w.run_once()
        waiting = rf.job(c, p, jid)
        assert waiting["status"] == "waiting_approval", waiting

        def documents():
            with app.state.database.read() as conn:
                return [tuple(row) for row in conn.execute(
                    "SELECT kind,revision,payload_hash,payload_json FROM project_documents WHERE project_id=? ORDER BY kind,revision",
                    (p,))]

        def queue(key):
            response = c.post(f"/api/projects/{p}/subtitle-recovery-jobs", headers=rf.h._csrf(c), json={
                "timeline_id": current["timeline"]["id"], "expected_revision": current["new_revision"],
                "idempotency_key": key,
            })
            assert response.status_code == 202, response.text
            return response.json()["job"]["job_id"]

        failed_id = queue("faulted-recovery")
        before = documents()
        project_before = rf.h._project_get(c, p)
        history_before = rf.h._history(c, p)
        store = app.state.timeline_service._store_history_snapshot
        counter = 0

        def fail_second(*args, **kwargs):
            nonlocal counter
            counter += 1
            if counter == 2:
                raise RuntimeError("independent fault after waiting invalidation/one history write")
            return store(*args, **kwargs)

        app.state.timeline_service._store_history_snapshot = fail_second
        try:
            assert w.run_once()
        finally:
            app.state.timeline_service._store_history_snapshot = store
        assert counter == 2
        failed = rf.job(c, p, failed_id)
        assert failed["status"] == "failed", failed
        assert documents() == before
        assert rf.tl(c, p)["timeline"] == current["timeline"]
        assert rf.h._history(c, p) == history_before
        assert rf.h._project_get(c, p) == project_before
        assert rf.job(c, p, jid) == waiting
        retry_id = queue("explicit-after-atomic-fault")
        assert w.run_once()
        recovered = rf.tl(c, p)
        assert rf.job(c, p, retry_id)["status"] == "succeeded"
        invalid = rf.job(c, p, jid)
        assert invalid["status"] == "cancelled" and invalid["error_code"] == "proposal_stale"
        assert invalid["result"] is None
        grants = [{"clip_id": audio["id"], "property": "volume"}]
        old = rf.approve(c, p, current, jid, grants, "old-after-recovery")
        newer = rf.approve(c, p, recovered, jid, grants, "new-after-recovery")
        assert old.status_code == newer.status_code == 409
        assert not rf.docs(app, p, "authorization") and not rf.docs(app, p, "authorization_consumption")
        undone = rf.cmd(c, p, recovered, [{"type": "undo"}], "undo-after-recovery")
        assert not undone["timeline"]["metadata"]["legacy_subtitles_pending"]
        assert provider.asr_calls == 2
        return {"failure": failed, "waiting_rollback_exact": True,
                "documents_history_project_rollback_exact": True, "successful_recovery": recovered,
                "invalidated_waiting": invalid, "old_approval": old.json(),
                "new_approval": newer.json(), "asr_calls": provider.asr_calls}


def main():
    group = sys.argv[1] if len(sys.argv) > 1 else "boundaries"
    cases = {}
    if group == "boundaries":
        cases = {"E1-concurrent": boundaries.e1,
                 **{f"E5-{m}": lambda m=m: boundaries.e5(m) for m in ("manual", "undo", "redo", "cancel", "lease")},
                 "E7-live-hook": boundaries.e7, "E8-global-limit": boundaries.e8_bound,
                 "E2-original": rf.E2, "E6-volume": rf.E6, "E8-21": rf.E8,
                 "E3-rollback": rf.E3, "E4-auth-rollback": rf.E4}
    elif group == "rebase":
        cases = {m: lambda m=m: verify_rebase(m) for m in ("move", "trim", "replace", "delete", "redo", "manual")}
    elif group == "projection":
        cases = {"projection": projection_matrix}
    elif group == "media":
        cases = {"media": media_audit}
    elif group == "detached":
        cases = {"detached-parent": detached_parent}
    elif group == "projection-valid":
        cases = {"projection-valid": projection_matrix}
    elif group == "e7-normalized":
        rf.BASE = BASE / "e7v2"
        rf.BASE.mkdir()
        cases = {"E7-normalized": boundaries.e7}
    elif group == "cap":
        cases = {"E8-real-cap": e8_real_cap}
    elif group == "e7-canonical":
        rf.BASE = BASE / "e7v3"
        rf.BASE.mkdir()
        cases = {"E7-canonical": boundaries.e7}
    elif group == "media2":
        cases = {"media2": media_audit}
    elif group == "prepare-ui":
        cases = {"prepare-ui": prepare_ui}
    elif group == "atomic-wait":
        cases = {"recovery-atomic-wait": recovery_atomic_waiting}
    results = []
    for name, fn in cases.items():
        try:
            value = fn()
            if isinstance(value, dict):
                assert not value.get("reproduces", False), value
                assert value.get("passed", True), value
            row = {"case": name, "passed": True, "value": value}
        except Exception:
            row = {"case": name, "passed": False, "error": traceback.format_exc()}
        results.append(row)
        print(json.dumps(row, ensure_ascii=False, indent=2), flush=True)
    save(f"independent-{group}.json", results)
    return int(any(not row["passed"] for row in results))


if __name__ == "__main__":
    raise SystemExit(main())

