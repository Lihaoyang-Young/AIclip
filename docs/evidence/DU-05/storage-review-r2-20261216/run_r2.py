"""Independent R2 execution; old reports/tests are read-only and never rewritten."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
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
SHA = "67ee8f35e29da436a67094d31e7ecf992527cf24"
PRODUCT = "710d8b0da12f1f4a7d04d9489d38a568830fec39"
PYTHON = r"C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du05\.venv\Scripts\python.exe"
OLD = Path(r"C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-recovery-storage-review-20261216\docs\evidence\DU-05\storage-review-20261216")
SOURCE = ROOT / "docs/evidence/DU-05/storage-long-paths-fixes-20261216"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot_old():
    return {p.name: digest(p) for p in sorted(OLD.iterdir()) if p.is_file()}


def suite_info(path):
    root = ET.parse(path).getroot()
    cases = []
    for c in root.iter("testcase"):
        failure = c.find("failure")
        skipped = c.find("skipped")
        cases.append({"class": c.get("classname"), "name": c.get("name"),
                      "status": "failed" if failure is not None else
                      "skipped" if skipped is not None else "passed",
                      "detail": (failure.text or "") if failure is not None else
                      skipped.attrib if skipped is not None else None})
    return {"suites": [s.attrib for s in root.iter("testsuite")], "cases": cases}


def audit():
    snapshot = snapshot_old()
    manifest = json.loads((OLD / "sha256-final.json").read_text(encoding="utf-8"))
    assert all(snapshot[name] == sha for name, sha in manifest.items())
    developer_manifest = json.loads((SOURCE / "sha256-final.json").read_text(encoding="utf-8"))
    verification = []
    for entry in developer_manifest:
        path = SOURCE / entry["file"]
        verification.append({"file": entry["file"], "matches": digest(path) == entry["sha256"]})
    assert all(entry["matches"] for entry in verification)
    all_json, all_xml, all_logs = {}, {}, {}
    for p in sorted(SOURCE.iterdir()):
        if p.suffix == ".json":
            all_json[p.name] = json.loads(p.read_text(encoding="utf-8"))
        elif p.suffix == ".xml":
            all_xml[p.name] = suite_info(p)
        elif p.suffix == ".log":
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
            all_logs[p.name] = {"sha256": digest(p), "lines": len(lines), "tail": lines[-16:]}
    source_variants = {}
    for name in ["server/storage.py", "tests/p3/test_storage_long_paths.py",
                 "tests/p3/test_storage_unicode_paths.py"]:
        body = (ROOT / name).read_bytes()
        lf = body.replace(b"\r\n", b"\n")
        source_variants[name] = {
            "raw": hashlib.sha256(body).hexdigest(),
            "lf": hashlib.sha256(lf).hexdigest(),
            "crlf": hashlib.sha256(lf.replace(b"\n", b"\r\n")).hexdigest(),
            "git_object": subprocess.check_output(["git", "hash-object", name], text=True).strip(),
            "product_git_object": subprocess.check_output(
                ["git", "rev-parse", PRODUCT + ":" + name], text=True).strip()}
        assert source_variants[name]["git_object"] == source_variants[name]["product_git_object"]
    for name, obj in all_json.items():
        if name.startswith("final-"):
            for file, claimed in obj.get("files_sha256", {}).items():
                assert claimed in source_variants[file].values(), (name, file, claimed)
            if "reviewer_test_sha256" in obj:
                assert obj["reviewer_test_sha256"] == digest(OLD / "test_unicode_storage.py")
            log = SOURCE / (Path(name).stem + ".log")
            xml = SOURCE / (Path(name).stem + ".xml")
            assert digest(log) == obj["log_sha256"]
            assert digest(xml) == obj["junit_sha256"]
    result = {"target_sha": SHA, "product_sha": PRODUCT,
              "r1_snapshot": snapshot, "developer_manifest_check": verification,
              "source_variants": source_variants,
              "developer_json": all_json, "developer_xml": all_xml,
              "developer_logs": all_logs}
    with (HERE / "input-audit.json").open("x", encoding="utf-8") as out:
        json.dump(result, out, ensure_ascii=True, indent=2)
    print("SOURCE VARIANTS", json.dumps(source_variants), flush=True)
    for name, obj in all_xml.items():
        print("DEVELOPER XML", name, obj["suites"], flush=True)
    return snapshot


def run(label, targets, base):
    assert not base.exists(), base
    base.parent.mkdir(parents=True, exist_ok=True)
    log = HERE / (label + ".log")
    xml = HERE / (label + ".xml")
    command = [PYTHON, "-m", "pytest", *targets, "-q", "-s", "--tb=short", "-rA",
               "-p", "no:cacheprovider", "-p", "r2_plugin", "-c", str(ROOT / "pytest.ini"),
               "--rootdir=" + str(ROOT), "--basetemp=" + str(base),
               "--junitxml=" + str(xml)]
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8:backslashreplace",
           "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(ROOT) + os.pathsep + str(HERE)}
    started = time.monotonic()
    with log.open("xb") as output:
        result = subprocess.run(command, cwd=ROOT, env=env, stdout=output,
                                stderr=subprocess.STDOUT, check=False)
    record = {"target_sha": SHA, "product_sha": PRODUCT, "argv": command, "cwd": str(ROOT),
              "basetemp_characters": len(str(base)), "basetemp": str(base),
              "python": sys.version, "platform": platform.platform(),
              "returncode": result.returncode, "elapsed_seconds": round(time.monotonic() - started, 3),
              "source_sha256": {name: digest(ROOT / name) for name in [
                  "server/storage.py", "tests/p3/test_storage_long_paths.py",
                  "tests/p3/test_storage_unicode_paths.py"]},
              "test_external_hashes": {t: digest(Path(t)) for t in targets if Path(t).is_absolute()},
              "log_sha256": digest(log), "xml_sha256": digest(xml),
              "results": suite_info(xml)}
    with (HERE / (label + ".json")).open("x", encoding="utf-8") as out:
        json.dump(record, out, ensure_ascii=True, indent=2)
    print(label, record["returncode"], record["results"]["suites"], flush=True)
    for case in record["results"]["cases"]:
        if case["status"] == "failed":
            print("FAILED", label, case["name"], case["detail"], flush=True)
    return record


def padded(parent, size):
    remainder = size - len(str(parent)) - 1
    assert remainder > 0, (parent, size)
    return parent / ("x" * remainder)


def main():
    assert Path.cwd() == ROOT
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == SHA
    assert not subprocess.check_output(
        ["git", "diff", PRODUCT, SHA, "--", "server", "tests", "web", "contracts"], text=True).strip()
    old_snapshot = audit()
    stamp = uuid.uuid4().hex[:8]
    runtime = ROOT / "runtime" / ("r2-" + stamp)
    short = Path(r"C:\Users\lpp\AppData\Local\Temp\opencode") / ("s2r-" + stamp)
    jobs = [
        ("old-unicode-01", [str(OLD / "test_unicode_storage.py")],
         padded(runtime / "u", 109)),
        # Deliberately run the OLD equality assertion unchanged and retain its red.
        ("r1-unchanged-01", [str(OLD / "test_independent_storage.py")], runtime / "r1"),
        ("independent-r2-01", [str(HERE / "test_r2_independent.py")], runtime / "new"),
        ("storage-01", ["tests/p3/test_storage_long_paths.py",
                       "tests/p3/test_du02.py::test_consistent_backup_atomic_write_and_immutable_publication"],
         short / "s"),
        ("unicode-formal-01", ["tests/p3/test_storage_unicode_paths.py"], short / "u"),
        ("du02-01", ["tests/p3/test_du02.py"], short / "b"),
        ("official-01", [
            "tests/p3/test_du03.py::test_audio_asset_upload_probe_and_media_download",
            "tests/p3/test_du03_workflow.py::test_custom_assessment_prompt_keeps_goal_and_exact_skill_nodes"],
         padded(runtime / "o", 116)),
        ("du03-01", ["tests/p3/test_du03.py", "tests/p3/test_du03_workflow.py"], short / "d"),
    ]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda job: run(*job), jobs))
    assert snapshot_old() == old_snapshot, "R1 evidence was modified"
    with (HERE / "runs.json").open("x", encoding="utf-8") as out:
        json.dump({"target_sha": SHA, "python": PYTHON, "r1_unchanged": True,
                   "runtime": [str(runtime), str(short)], "runs": results}, out, indent=2)
    # Orchestration completion is NOT an assertion of all-green pytest or DU approval.
    print("R2 RUN COLLECTION COMPLETE; use per-run status, never add overlapping selections", flush=True)


if __name__ == "__main__":
    main()
