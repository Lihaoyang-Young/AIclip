"""Frozen-SHA reviewer runner: new logs/temp paths only; no environment files."""
from __future__ import annotations
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
EXPECTED = "c7a01c49eb21ad1aa15df72a172f84c3ca83538e"
PYTHON = Path(r"C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du05\.venv\Scripts\python.exe")
SOURCE = ROOT / "docs/evidence/DU-05/storage-long-paths-20261216"


def run(label, targets, base):
    assert not base.exists(), base
    base.parent.mkdir(parents=True, exist_ok=True)
    command = [str(PYTHON), "-m", "pytest", *targets, "-q", "-s", "--tb=short",
               "-rA", "--basetemp=" + str(base),
               "--junitxml=" + str(HERE / (label + ".xml"))]
    started = time.monotonic()
    with (HERE / (label + ".log")).open("xb") as output:
        result = subprocess.run(command, cwd=ROOT, stdout=output,
                                stderr=subprocess.STDOUT, env={
                                    **os.environ, "PYTHONUTF8": "1",
                                    "PYTHONIOENCODING": "utf-8",
                                    "PYTHONDONTWRITEBYTECODE": "1"})
    record = {"command": command, "cwd": str(ROOT), "sha": EXPECTED,
              "returncode": result.returncode,
              "elapsed_seconds": round(time.monotonic() - started, 3),
              "basetemp_length": len(str(base))}
    with (HERE / (label + ".json")).open("x", encoding="utf-8") as output:
        json.dump(record, output, indent=2)
    print(json.dumps(record))
    print("\n".join((HERE / (label + ".log")).read_text(
        encoding="utf-8", errors="replace").splitlines()[-8:]))
    return record


def audit():
    """Read fixed committed original evidence; record hash/count, never rewrite."""
    records = []
    for path in sorted(SOURCE.iterdir()):
        if path.suffix not in {".md", ".log", ".json", ".xml", ".py"}:
            continue
        data = path.read_bytes()
        record = {"file": str(path.relative_to(ROOT)), "bytes": len(data),
                  "sha256": hashlib.sha256(data).hexdigest()}
        if path.suffix == ".xml":
            suites = ET.fromstring(data)
            record["suites"] = [x.attrib for x in suites.iter("testsuite")]
            record["failures"] = [
                {"node": case.get("classname", "") + "::" + case.get("name", ""),
                 "detail": (case.find("failure").text or "")[:650]}
                for case in suites.iter("testcase") if case.find("failure") is not None]
        if path.suffix == ".log":
            lines = data.decode("utf-8", errors="replace").splitlines()
            record["tail"] = lines[-8:]
        records.append(record)
    compare = json.loads((SOURCE / "previous-43-comparison-02.json").read_text(encoding="utf-8"))
    print("COMPARISON COUNTS", {k: v for k, v in compare.items() if not isinstance(v, list)})
    result = {"source": "fixed c7a01 committed evidence, not reviewer test results",
              "records": records}
    with (HERE / "source-audit.json").open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2, ensure_ascii=False)
    print("SOURCE RAW REPORTS")
    for item in records:
        if "suites" in item:
            print(Path(item["file"]).name, item["suites"])
            for failure in item["failures"][:2]:
                print(failure)


def main():
    assert Path.cwd() == ROOT
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == EXPECTED
    audit()
    stamp = uuid.uuid4().hex[:8]
    runtime = ROOT / "runtime" / ("sr-" + stamp)
    # Match total base length, not leaf spelling or checkout name.
    old = json.loads((SOURCE / "official-20261216-102004-fce9230d.json").read_text(encoding="utf-8"))
    original_length = len(old["basetemp"])
    parent = runtime / "l"
    leaf_size = original_length - len(str(parent)) - 1
    assert leaf_size >= 1, (original_length, parent)
    long_base = parent / ("x" * leaf_size)
    # Short fresh temp runtime in the approved OpenCode directory, no old tmp reuse.
    short_runtime = Path(r"C:\Users\lpp\AppData\Local\Temp\opencode") / ("sr-" + stamp)
    jobs = [
        ("independent-01", [str(HERE / "test_independent_storage.py")], runtime / "independent"),
        ("storage-short-01", ["tests/p3/test_storage_long_paths.py",
          "tests/p3/test_du02.py::test_consistent_backup_atomic_write_and_immutable_publication"],
         short_runtime / "s"),
        ("official-equal-length-01", [
          "tests/p3/test_du03.py::test_audio_asset_upload_probe_and_media_download",
          "tests/p3/test_du03_workflow.py::test_custom_assessment_prompt_keeps_goal_and_exact_skill_nodes"],
         long_base),
        ("du03-short-01", ["tests/p3/test_du03.py", "tests/p3/test_du03_workflow.py"],
         short_runtime / "d"),
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda job: run(*job), jobs))
    with (HERE / "runs-01.json").open("x", encoding="utf-8") as out:
        json.dump({"python": sys.version, "platform": platform.platform(),
                   "sha": EXPECTED, "results": results,
                   "runtime": [str(runtime), str(short_runtime)]}, out, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
