"""Audit fixed-SHA R2 repair raw artifacts (local, synthetic-only)."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RUNTIME = ROOT / "runtime/dsp-r2-fixes-20261216/final-02"
REVIEW = Path(r"C:/Users/lpp/AppData/Local/Temp/opencode/AIclip-recovery-du07-r2review-20261216/docs/evidence/DU-07/dsp-review-r2-20261216")


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def bad(value):
    raise AssertionError("nonfinite JSON: " + value)


def main():
    xml = ET.parse(HERE / "final-02.xml").getroot()
    counts, failures, skips = Counter(), [], []
    for case in xml.iter("testcase"):
        module = case.attrib["classname"].split(".")[-1]
        outcome = "passed"
        if case.find("failure") is not None or case.find("error") is not None:
            outcome = "failed"
            failures.append(case.attrib)
        if case.find("skipped") is not None:
            outcome = "skipped"
            skips.append(dict(case=case.attrib, reason=case.find("skipped").attrib))
        counts[module + ":" + outcome] += 1
    json_count, command_children = 0, 0
    for folder in ("final-02-records", "final-02-r2-records"):
        for path in (HERE / folder).rglob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"), parse_constant=bad)
            json_count += 1
            if path.name.startswith("commands-"):
                for child in data["children"]:
                    assert child["rc"] is not None, (path, child)
                    command_children += 1
    resources = []
    for path in (HERE / "final-02-records").glob("resources-*.json"):
        data = json.loads(path.read_text(encoding="utf-8"), parse_constant=bad)
        row = {k: v for k, v in data.items() if k not in ("samples", "result")}
        row["resource"] = data["result"]["diagnostics"]["resource"]
        resources.append(row)
    names = ["report.md", "summary.md", "extra-01.log", "extra-01.xml", "extra-02.log", "extra-02.xml",
             "suite-01.log", "suite-01.xml", "docs-check-fixed-01.log"]
    originals = [dict(name=n, bytes=(REVIEW / n).stat().st_size, sha256=sha(REVIEW / n),
                      copy_exact=sha(HERE / "original-r2" / n) == sha(REVIEW / n)) for n in names]
    assert all(x["copy_exact"] for x in originals)
    assert sha(HERE / "test_extra.py") == sha(REVIEW / "test_extra.py")
    mapping = json.loads((HERE / "E001-canonical-map.json").read_text(encoding="utf-8"))
    canonical = []
    for row in mapping["files"]:
        blob = subprocess.check_output(["git", "show", "HEAD:" + row["path"]])
        assert len(blob) == row["bytes"] and hashlib.sha256(blob).hexdigest() == row["sha256"]
        canonical.append(dict(path=row["path"], source_commit=row["source_commit"],
                              bytes=len(blob), sha256=row["sha256"], git_blob_exact=True))
    fixed = (HERE / "product-commit.txt").read_text(encoding="utf-8-sig").strip()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    assert not subprocess.check_output(["git", "diff", fixed, "--", "server", "tests"], cwd=ROOT)
    media = []
    for path in RUNTIME.rglob("*"):
        if path.is_file() and path.suffix.lower() in (".wav", ".m4a"):
            media.append(dict(path=str(path.relative_to(ROOT)).replace("\\", "/"),
                              bytes=path.stat().st_size, sha256=sha(path),
                              provenance="synthetic-only generated locally; gitignored, not committed"))
    audit = dict(fixed_product_tests_sha=fixed, audit_head=head, tests=dict(counts), failures=failures,
                 skips=skips, strict_json_files=json_count, recorded_child_commands_reaped=command_children,
                 original_r2_files=originals, original_r2_script_exact=True,
                 canonical_e001_blobs=canonical, docs_check_final="passed exit 0",
                 resources=resources, media_count=len(media),
                 synthetic_media_total_bytes=sum(m["bytes"] for m in media),
                 independent_R2="not_run", AT="not_run", HC="deferred_not_passed",
                 two_hour="not_run", POSIX_UNC="not_run", notes="Child command records can include fixture and repeat collection of same process; not independent process count.")
    (HERE / "final-audit.json").write_text(json.dumps(audit, indent=2, allow_nan=False), encoding="utf-8")
    (HERE / "media-manifest-final-02.json").write_text(json.dumps(media, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(audit, indent=2, ensure_ascii=False))
    assert not failures
    assert sum(v for k, v in counts.items() if k.endswith(":skipped")) == 2


if __name__ == "__main__":
    main()
