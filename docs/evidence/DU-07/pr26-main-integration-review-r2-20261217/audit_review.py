"""Reviewer PR #26 R2 single E2E label-fix evidence audit; no product edits."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RUNTIME = ROOT / "runtime/pr26-r2-review-20261217"
PRODUCT = "0aad467f397cfa354056f5de8e1d8b761f4d94bb"
HEAD = "586cb04e9371f3bb5e21986bfd82e4608b0d645b"
R1_PRODUCT = "1c0df21c80b3df4b16f8e601366e3b6bd4ca32df"
R1_HEAD = "156374ef7ab95d4563199faa8e98234d10b1fa54"
R1_REVIEW = "9b1b9a815cfff0104b81bdb658cf07dc7699d81a"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8").strip()


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


assert git("rev-parse", "HEAD") == HEAD
assert git("branch", "--show-current") == "review/phase3-du07-pr26-r2-20261217"
assert git("rev-list", "--parents", "-n", "1", HEAD).split() == [HEAD, PRODUCT]
assert git("rev-parse", f"{PRODUCT}^") == R1_HEAD
assert R1_REVIEW == "9b1b9a815cfff0104b81bdb658cf07dc7699d81a"
assert not git("diff", "--name-only")
untracked = git("ls-files", "--others", "--exclude-standard").splitlines()
assert untracked and all(x.startswith("docs/evidence/DU-07/pr26-main-integration-review-r2-20261217/") for x in untracked)
assert not git("diff", "--name-only", R1_HEAD, HEAD, "--", "web/e2e", "tests", "server", "core", "contracts", ".github")
assert git("diff", "--name-only", R1_HEAD, HEAD, "--", "web", "server", "tests", "core", "contracts", ".github") == "web/src/components/TimelinePreview.tsx"
assert git("diff", "--numstat", R1_HEAD, HEAD, "--", "web/src/components/TimelinePreview.tsx") == "3\t3\tweb/src/components/TimelinePreview.tsx"
src = (ROOT / "web/src/components/TimelinePreview.tsx").read_text(encoding="utf-8")
assert "const visualApproximate =" in src and "const audioApproximate =" in src
assert 'audioApproximate ? "近似预览（关键帧/音频淡化）" : visualApproximate ? "近似预览（关键帧）"' in src
assert 'hasAudioProcessing ? "渲染预览（避让/归一化以FFmpeg为准）"' in src
assert "du08" not in src.lower()
assert 'REGISTRY_VERSION = "du07.1"' in (ROOT / "server/effects.py").read_text(encoding="utf-8")
assert (ROOT / "web/e2e/du06.spec.ts").read_text(encoding="utf-8").count('toContainText("近似预览（关键帧）")') == 1
assert git("rev-parse", f"{R1_HEAD}:web/e2e/du06.spec.ts") == git("rev-parse", f"{HEAD}:web/e2e/du06.spec.ts")

dev = ROOT / "docs/evidence/DU-07/pr26-main-integration-20261217"
remote_log = (dev / "raw/remote-ci-49950953652-e2e-failure.log").read_text(encoding="utf-8", errors="replace")
remote_ctx = (dev / "raw/remote-du06-label-error-context.md").read_text(encoding="utf-8", errors="replace")
assert "1 failed" in remote_log and "29 passed" in remote_log
assert 'Expected substring: "近似预览（关键帧）"' in remote_log
assert '近似预览（关键帧/音频淡化）' in remote_log
assert 'Expected substring: "近似预览（关键帧）"' in remote_ctx
assert (dev / "raw/remote-du06-label-failure.png").is_file()
assert (dev / "e2e-followup.md").is_file()
assert digest(dev / "raw/remote-du06-label-failure.png") == "07cb81664dec28b5896d3f849b440fa2125bda20ba1ef2e082b82533d83542bf"

type_log = (HERE / "web-typecheck-01.log").read_text(encoding="utf-8", errors="replace")
web_log = (HERE / "web-targeted-01.log").read_text(encoding="utf-8", errors="replace")
e2e_log = (HERE / "e2e-du06-r2-01.log").read_text(encoding="utf-8", errors="replace")
assert "tsc --noEmit" in type_log
assert "Test Files  6 passed (6)" in web_log and "Tests  31 passed (31)" in web_log
assert "2 passed" in e2e_log and "du06.spec.ts:35:1" in e2e_log and "16.5s" in e2e_log
assert "Running 2 tests" in e2e_log and "failed" not in e2e_log
assert "du06.spec.ts:163:1" in e2e_log
own_png = RUNTIME / "du06-effects.png"
assert own_png.is_file() and digest(own_png) == "28ba7b806838f1a8b8476f6bdad9e74a0157a8245b8a01e70e6624b42b635405"
remote = json.loads((HERE / "remote-pr26-status-final.json").read_text(encoding="utf-8"))
assert remote["headRefOid"] == HEAD and remote["state"] == "OPEN"
tests_check = [x for x in remote["statusCheckRollup"] if x.get("name") == "tests"]
assert tests_check and tests_check[0].get("status") == "IN_PROGRESS"

for path in HERE.glob("*.py"):
    compile(path.read_text(encoding="utf-8"), str(path), "exec")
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
    "head": HEAD, "product_fix": PRODUCT, "r1_head": R1_HEAD, "r1_product": R1_PRODUCT,
    "r1_review_commit": R1_REVIEW, "branch": "review/phase3-du07-pr26-r2-20261217",
    "status_before_commit": "untracked only own evidence dir; product/formal tests unchanged",
    "verdict": "PASS fixed single DU06 preview-label E2E fix; no findings; remote CI IN_PROGRESS not signed",
    "findings": [],
    "diff": {"product_files": ["web/src/components/TimelinePreview.tsx"], "numstat": "3 add / 3 del",
             "e2e_diff_empty": True, "formal_tests_diff_empty": True, "server_contracts_diff_empty": True,
             "registry_unchanged": "du07.1", "no_du08_features": True,
             "visual_label": "近似预览（关键帧）", "audio_label_unchanged": "近似预览（关键帧/音频淡化）",
             "normalization_ducking_unchanged": "渲染预览（避让/归一化以FFmpeg为准）"},
    "remote_failure": {"run": 49950953652, "head": "156374e",
                       "passed": 29, "failed": 1,
                       "failed_test": "web/e2e/du06.spec.ts:35 (line 96)",
                       "expected": "近似预览（关键帧）",
                       "received": "近似预览（关键帧/音频淡化）",
                       "remote_screenshot_sha256": digest(dev / "raw/remote-du06-label-failure.png"),
                       "remote_log_sha256": digest(dev / "raw/remote-ci-49950953652-e2e-failure.log"),
                       "error_context_sha256": digest(dev / "raw/remote-du06-label-error-context.md")},
    "tests": {"web_typecheck": True, "web_targeted": {"files": 6, "tests": 31, "time": "6.26s"},
              "du06_e2e": {"passed": 2, "time": "46.8s", "first_case": "16.5s", "second_case": "7.0s",
                           "ports": [15911, 18911, 19911]},
              "own_screenshot_sha256": digest(own_png),
              "not_rerun": ["full Web 124", "DU07 official E2E 2 (Developer ran)", "DSP245", "full repo", "other E2E"]},
    "remote_ci": {"head": remote["headRefOid"], "state": remote["state"],
                  "tests_status": tests_check[0].get("status"), "signed": False},
    "scope_signed": "fixed PR #26 R2 single E2E preview-label engineering fix (product 0aad467, evidence 586cb04); not remote CI/HC07/listening/real provider/server/full phase3",
    "runtime_files": len(runtime_files), "runtime_bytes": sum(x["bytes"] for x in runtime_files),
    "own_links": sorted(set(links)), "tracked_changes": [], "files": files,
}
(HERE / "audit-review.json").write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
print(json.dumps({k: v for k, v in result.items() if k != "files"}, indent=2, ensure_ascii=False))
