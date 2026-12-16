"""Collect only registered synthetic runtime artifacts; never scan user media."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def native(path):
    value = str(path)
    if value.startswith("\\\\?\\"):
        return path
    return Path("\\\\?\\UNC\\" + value[2:] if value.startswith("\\\\")
                else "\\\\?\\" + value)


def main():
    assert Path.cwd() == ROOT
    runs = []
    artifacts = []
    for path in sorted(HERE.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if "command" not in record:
            continue
        assert sha(path.with_suffix(".log")) == record["log_sha256"]
        assert sha(path.with_suffix(".xml")) == record["junit_sha256"]
        if record["phase"] == "final":
            assert record["returncode"] == 0
            for name, value in record["files_sha256"].items():
                assert sha(ROOT / name) == value, name
        runs.append({"record": path.name, **record})
        # Only these storage tests write the tiny known synthetic payloads below.
        if "unicode" in path.name:
            base = native(Path(record["basetemp"]))
            pending = [str(p.relative_to(base)) for p in base.rglob("*")
                       if ".tmp-" in p.name or ".pending-" in p.name]
            assert not pending, pending
            for item in sorted(base.rglob("*.dat")):
                data = item.read_bytes()
                assert data in {b"old", b"new", b"NTFS preflight"}
                artifacts.append({
                    "run": path.name, "relative_file": str(item.relative_to(base)),
                    "bytes": len(data), "synthetic_payload": data.decode("ascii"),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "absolute_python_characters": len(str(item)) - 4,
                    "absolute_utf16_units": len(str(item).encode("utf-16-le")) // 2 - 4,
                    "pending_files_in_registered_basetemp": pending,
                })
    old_reviewer = [p["synthetic_payload"] for p in artifacts
                    if p["run"].startswith("red-reviewer-unicode")]
    new_reviewer = [p["synthetic_payload"] for p in artifacts
                    if p["run"].startswith("final-reviewer-unicode")]
    assert Counter(old_reviewer) == {"old": 2}
    assert Counter(new_reviewer) == {"old": 1, "new": 2}
    result = {
        "tested_product_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True).strip(),
        "baseline": "c7a01c49eb21ad1aa15df72a172f84c3ca83538e",
        "runs": runs, "synthetic_artifacts": artifacts,
        "review_status": "pending independent new Reviewer; no R2/DU05/HC approval",
    }
    with (HERE / "results.json").open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2)
    manifest = [{"file": p.name, "bytes": p.stat().st_size, "sha256": sha(p)}
                for p in sorted(HERE.iterdir()) if p.is_file()]
    with (HERE / "sha256.json").open("x", encoding="utf-8") as out:
        json.dump(manifest, out, indent=2)
    print(json.dumps({"runs": len(runs), "synthetic_artifacts": len(artifacts),
                      "old_reviewer": old_reviewer, "final_reviewer": new_reviewer}))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
