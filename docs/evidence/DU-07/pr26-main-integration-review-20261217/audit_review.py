"""Reviewer PR #26 main/AAC/CI evidence inventory; no product edits."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RUNTIME = ROOT / "runtime/pr26-review-20261217"
PRODUCT = "1c0df21c80b3df4b16f8e601366e3b6bd4ca32df"
HEAD = "156374ef7ab95d4563199faa8e98234d10b1fa54"
CANDIDATE = "8e1c05981bd0bfa2fd01ea84c05d1ef503db0a0d"
MAIN = "9ec9e06550a63e1cf5b7ad19084db2c75706b890"
MERGE = "eb645059cfbdd1dfd621b17cecbfaa08c6027273"
ARCHIVE = Path(r"C:\Users\lpp\AppData\Local\Temp\opencode\ffmpeg-btbn-9.1-pinned\ffmpeg-n9.1-53-gc00b149001-linux64-gpl-9.1.tar.xz")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8").strip()


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def xml(path):
    e = ET.parse(path).getroot().find("testsuite")
    cases = e.findall("testcase")
    failed = [x.attrib["name"] for x in cases if x.find("failure") is not None or x.find("error") is not None]
    skipped = [(x.get("classname"), x.get("name"), (x.find("skipped").get("message") if x.find("skipped") is not None else None))
               for x in cases if x.find("skipped") is not None]
    return dict(attrs=dict(e.attrib), cases=len(cases),
                passed=sum(x.find("failure") is None and x.find("error") is None and x.find("skipped") is None for x in cases),
                failed=failed, skipped=skipped, time=e.attrib.get("time"))


assert git("rev-parse", "HEAD") == HEAD
assert git("branch", "--show-current") == "review/phase3-du07-pr26-20261217"
assert not git("diff", "--name-only")
untracked = git("ls-files", "--others", "--exclude-standard").splitlines()
assert untracked and all(x.startswith("docs/evidence/DU-07/pr26-main-integration-review-20261217/") for x in untracked), untracked[:5]
assert not git("diff", "--name-only", PRODUCT, "HEAD", "--", "core", "server", "tests", "web", "contracts", ".github")
assert git("rev-list", "--parents", "-n", "1", MERGE).split() == [MERGE, CANDIDATE, MAIN]
assert subprocess.run(["git", "merge-base", "--is-ancestor", MAIN, MERGE], cwd=ROOT).returncode == 0
assert subprocess.run(["git", "merge-base", "--is-ancestor", CANDIDATE, MERGE], cwd=ROOT).returncode == 0
main_only = ["server/shooting.py", "server/shooting_models.py", "tests/p3/test_du09.py",
             "web/src/components/PlanningPanel.tsx", "web/src/components/planningProgress.ts",
             "web/src/api/shooting.ts", "web/src/workspaceSnapshot.ts", "tests/p3/test_du04.py",
             "tests/p3/test_du05_recovery_mapping.py", "tests/p3/test_du06.py", "tests/p3/test_du06_media.py",
             "web/e2e/du03.spec.ts", "web/e2e/du04.spec.ts", "web/e2e/du09.spec.ts"]
assert not git("diff", "--name-only", MAIN, MERGE, "--", *main_only)
ws = (ROOT / "web/src/pages/WorkspacePage.tsx").read_text(encoding="utf-8")
assert "requestedStage === 'planning' ? '脚本、分镜与拍摄清单'" in ws
assert 'audio_master?.normalization === "normalize"' in ws and 'e.registry_id === "ducking"' in ws
for ref in (CANDIDATE, MERGE, PRODUCT, HEAD):
    assert git("rev-parse", f"{ref}:server/audio_dsp.py") == git("rev-parse", f"{CANDIDATE}:server/audio_dsp.py")
    assert git("rev-parse", f"{ref}:server/audio_dsp_mux.py") == git("rev-parse", f"{CANDIDATE}:server/audio_dsp_mux.py")

workflow = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")
sha_expected = "940f44aa4b756eabbb9c0787b835dfb038ce8241d84d8f411495d9bda5a2fa23"
assert sha_expected in workflow
assert "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-12-16-13-58/ffmpeg-n9.1-53-gc00b149001-linux64-gpl-9.1.tar.xz" in workflow
assert "sha256sum --check --strict" in workflow and "grep -q 'n9.1-53-gc00b149001'" in workflow
assert ARCHIVE.is_file() and digest(ARCHIVE) == sha_expected

main_open = json.loads(git("show", f"{MAIN}:contracts/openapi.json"))
fixed_open = json.loads((ROOT / "contracts/openapi.json").read_text(encoding="utf-8"))
assert len(main_open["paths"]) == 31 and len(fixed_open["paths"]) == 33
assert set(main_open["paths"]) <= set(fixed_open["paths"])
assert sorted(set(fixed_open["paths"]) - set(main_open["paths"])) == [
    "/api/projects/{project_id}/normalization-authorizations",
    "/api/projects/{project_id}/normalization-scope-previews"]
gen = RUNTIME / "generated-check.ts"
assert gen.is_file()
assert (ROOT / "web/src/api/generated.ts").read_bytes().replace(b"\r\n", b"\n") == gen.read_bytes().replace(b"\r\n", b"\n")

comment = json.loads((HERE / "pr26-comment-fetched.json").read_text(encoding="utf-8"))
remote = json.loads((HERE / "remote-pr26-status.json").read_text(encoding="utf-8"))
assert comment["html_url"].endswith("#issuecomment-7790203017") and comment["id"] == 7790203017
assert "main" in comment["body"] and "aac_sample_count_mismatch" in comment["body"]
assert remote["headRefOid"] == HEAD

aac8 = json.loads((HERE / "aac-probe-8.0.1-r2-final.json").read_text(encoding="utf-8"))
aac9 = json.loads((HERE / "aac-probe-9.1-r2-final.json").read_text(encoding="utf-8"))
assert aac8["files"]["custom.m4a"]["decoded_samples"] == aac8["files"]["native.m4a"]["decoded_samples"] == 96256
assert aac8["files"]["custom.m4a"]["last"].get("side_data_list") is None
assert aac9["files"]["custom.m4a"]["decoded_samples"] == aac9["files"]["native.m4a"]["decoded_samples"] == 96000
for name in ("custom.m4a", "native.m4a"):
    first = aac9["files"][name]["first"]
    last = aac9["files"][name]["last"]
    assert first["side_data_list"][0]["skip_samples"] == 1024
    assert last["side_data_list"][0]["discard_padding"] == 256
    audio9 = next(s for s in aac9["files"][name]["streams"]["streams"] if s.get("codec_type") == "audio")
    audio8 = next(s for s in aac8["files"][name]["streams"]["streams"] if s.get("codec_type") == "audio")
    assert audio9["initial_padding"] == 1024 and audio9["duration_ts"] == 96000
    assert audio8["initial_padding"] == 0 and audio8["duration_ts"] == 96000

win = xml(HERE / "windows-13.xml")
r030 = xml(HERE / "r030-strict-01.xml")
r031 = xml(HERE / "r031-22-01.xml")
lin = xml(HERE / "linux-target-01.xml")
dev_root = xml(ROOT / "docs/evidence/DU-07/pr26-main-integration-20261217/raw/linux-root-1c0df21.xml")
dev_first = xml(ROOT / "docs/evidence/DU-07/pr26-main-integration-20261217/raw/linux-dsp-first.xml")
dev_green = xml(ROOT / "docs/evidence/DU-07/pr26-main-integration-20261217/raw/linux-dsp-green-01.xml")
assert win["cases"] == 13 and win["passed"] == 13 and not win["skipped"]
assert r030["cases"] == 5 and r030["passed"] == 5
assert r031["cases"] == 22 and r031["passed"] == 22
assert lin["cases"] == 14 and lin["passed"] == 12 and len(lin["skipped"]) == 2
assert {name for _, name, _ in lin["skipped"]} == {
    "test_r002_real_source_commit_fence_blocks_last_syscall_window[replace]",
    "test_r002_real_source_commit_fence_blocks_last_syscall_window[inplace]"}
assert dev_root["cases"] == 652 and dev_root["passed"] == 620 and len(dev_root["skipped"]) == 32 and dev_root["attrs"]["errors"] == "0" and dev_root["attrs"]["failures"] == "0"
dev_skips = json.loads((ROOT / "docs/evidence/DU-07/pr26-main-integration-20261217/raw/linux-root-skips.json").read_text(encoding="utf-8"))
assert dev_skips["count"] == 32
assert sorted((x["classname"], x["name"]) for x in dev_skips["skips"]) == sorted((c, n) for c, n, _ in dev_root["skipped"])
du07_skips = [x for x in dev_skips["skips"] if "du07" in x["classname"]]
assert len(du07_skips) == 2 and all("NTFS mandatory sharing fence" in x["message"] for x in du07_skips)
assert dev_first["attrs"]["failures"] == "12" and dev_first["attrs"]["errors"] == "1"
assert dev_green["passed"] == 192 and len(dev_green["skipped"]) == 2

links = []
for path in (HERE / "report.md", HERE / "summary.md"):
    for target in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
        if not target.startswith(("http:", "https:", "#")):
            assert (path.parent / target).exists(), (path, target)
            links.append(target)

runtime_files = [dict(path=p.relative_to(ROOT).as_posix(), bytes=p.stat().st_size, sha256=digest(p))
                 for p in sorted(RUNTIME.rglob("*")) if p.is_file()]
(HERE / "media-manifest.json").write_text(json.dumps(runtime_files, indent=2), encoding="utf-8")
files = [dict(path=p.relative_to(ROOT).as_posix(), bytes=p.stat().st_size, sha256=digest(p))
         for p in sorted(HERE.rglob("*")) if p.is_file() and "__pycache__" not in p.parts
         and p.name not in ("audit-review.json", "audit-review.log")]
result = {
    "generated_utc": datetime.now(timezone.utc).isoformat(),
    "head": HEAD, "product_fixed": PRODUCT, "merge": MERGE, "main": MAIN, "candidate": CANDIDATE,
    "branch": "review/phase3-du07-pr26-20261217",
    "status_before_commit": "untracked only own evidence dir; product/formal tests unchanged",
    "verdict": "PASS fixed PR #26 integration engineering scope; no findings; remote CI IN_PROGRESS not signed",
    "findings": [],
    "merge": {"parents": [CANDIDATE, MAIN], "main_ancestor": True, "candidate_ancestor": True,
              "main_only_files_preserved": main_only, "workspace_planning_and_du07_preview_coexist": True},
    "openapi": {"main_paths": 31, "fixed_paths": 33,
                "added": sorted(set(fixed_open["paths"]) - set(main_open["paths"])),
                "generated_ts_exact": True, "generated_ts_sha256": digest(ROOT / "web/src/api/generated.ts")},
    "ffmpeg": {"archive": str(ARCHIVE), "archive_sha256": digest(ARCHIVE), "archive_bytes": ARCHIVE.stat().st_size,
               "workflow_sha_matches": True,
               "probe_8_0_1": {"custom": 96256, "native": 96256, "last_side_data": None},
               "probe_9_1": {"custom": 96000, "native": 96000, "first_skip": 1024,
                             "last_discard": 256, "initial_padding": 1024}},
    "comment": comment,
    "remote_ci": {"state": remote.get("state"), "headRefOid": remote.get("headRefOid"),
                  "statusCheckRollup": remote.get("statusCheckRollup")},
    "tests": {"windows_13": win, "r030_strict_5": r030, "r031_22": r031, "linux_targeted": lin,
              "developer_linux_root": {"cases": dev_root["cases"], "passed": dev_root["passed"],
                                       "skipped": len(dev_root["skipped"])},
              "developer_first_red": {"failures": dev_first["attrs"]["failures"], "errors": dev_first["attrs"]["errors"]},
              "developer_green": {"passed": dev_green["passed"], "skipped": len(dev_green["skipped"])},
              "web_targeted": {"files": 5, "tests": 40, "typecheck": True},
              "openapi_paths": 33},
    "scope_signed": "fixed PR #26 integration/AAC/CI engineering (product 1c0df21, evidence 156374e); not HC07/listening/real provider/server/remote CI/full phase3",
    "runtime_files": len(runtime_files), "runtime_bytes": sum(x["bytes"] for x in runtime_files),
    "own_links": sorted(set(links)), "tracked_changes": [], "files": files,
}
(HERE / "audit-review.json").write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
print(json.dumps({k: v for k, v in result.items() if k not in ("files", "comment", "remote_ci")}, indent=2, ensure_ascii=False, default=str))
