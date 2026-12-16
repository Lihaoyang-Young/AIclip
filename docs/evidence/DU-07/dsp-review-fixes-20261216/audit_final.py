"""Post-run local audit: finite JSON, command rc, module counts, synthetic media.

Run with the existing DU05 Python from the repair worktree. Reads only this
repair's evidence/runtime, never original private media or environment files.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RUNTIME = ROOT / "runtime" / "dsp-review-fixes-20261216" / "final-02"


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def invalid(value):
    raise AssertionError("non-finite JSON literal: " + value)


def main():
    suite = ET.parse(HERE / "final-02.xml").getroot()
    counts = Counter()
    failures = []
    skips = []
    for case in suite.iter("testcase"):
        module = case.attrib["classname"].split(".")[-1]
        outcome = "passed"
        if case.find("failure") is not None or case.find("error") is not None:
            outcome = "failed"
            failures.append(case.attrib)
        if case.find("skipped") is not None:
            outcome = "skipped"
            skips.append(dict(case=case.attrib, reason=case.find("skipped").attrib))
        counts[module + ":" + outcome] += 1
    records = HERE / "final-02-records"
    json_files = []
    commands = 0
    for path in records.rglob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"), parse_constant=invalid)
        json_files.append(str(path.relative_to(HERE)).replace("\\", "/"))
        if path.name.startswith("commands-"):
            for child in data["children"]:
                assert child["rc"] is not None, (path, child)
                commands += 1
    results = []
    for path in records.glob("resources-*.json"):
        data = json.loads(path.read_text(encoding="utf-8"), parse_constant=invalid)
        results.append({key: value for key, value in data.items() if key not in ("samples", "result")})
        results[-1]["resource"] = data["result"]["diagnostics"]["resource"]
    media = []
    for path in RUNTIME.rglob("*"):
        if path.is_file() and path.suffix.lower() in (".wav", ".m4a"):
            media.append(dict(path=str(path.relative_to(ROOT)).replace("\\", "/"),
                              bytes=path.stat().st_size, sha256=sha(path),
                              provenance="locally generated synthetic-only, not committed"))
    old_scripts = []
    for name in ("test_independent.py", "test_followup.py"):
        # Hashes frozen from the read-only original review workspace.
        expected = {
            "test_independent.py": "bd02ce498c283ec9fe94ba08d8fdefd999432abd135a442e911a74761908ad6a",
            "test_followup.py": "906c124db987dc5060c7998d7ee09580bd3e49f280fd00d7c7c57c490369d13c",
        }[name]
        assert sha(HERE / name) == expected
        old_scripts.append(dict(name=name, sha256=expected, unchanged_original_bytes=True))
    target = (HERE / "target-commit.txt").read_text(encoding="utf-8-sig").strip()
    current = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    protected_paths = ["server/audio_dsp.py", "server/audio_dsp_mux.py",
                       "tests/p3/test_du07_dsp_helpers.py", "tests/p3/test_du07_dsp_normalize.py",
                       "tests/p3/test_du07_dsp_review_fixes.py", str((HERE / "test_reviewer_v2.py").relative_to(ROOT))]
    changed = subprocess.check_output(["git", "diff", target, "--", *protected_paths], cwd=ROOT, text=True)
    assert not changed, "product/tests changed after fixed-SHA run"
    audit = dict(fixed_product_tests_sha=target, audit_head=current, tests=dict(counts),
                 failures=failures, skips=skips, strictly_parsed_json_count=len(json_files),
                 command_records_children=commands, original_scripts=old_scripts,
                 media_count=len(media), synthetic_media_total_bytes=sum(m["bytes"] for m in media),
                 resource_runs=results, independent_R2="not_run", human_HC="deferred_not_passed",
                 two_hour_run="not_run", product_AT="not_run")
    (HERE / "final-audit.json").write_text(json.dumps(audit, indent=2, allow_nan=False), encoding="utf-8")
    (HERE / "media-manifest.json").write_text(json.dumps(media, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(audit, indent=2, allow_nan=False))
    assert not failures
    assert sum(value for key, value in counts.items() if key.endswith(":skipped")) == 2


if __name__ == "__main__":
    main()
