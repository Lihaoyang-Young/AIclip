"""Scoped local repair checks; exclusive logs and fresh basetemp per invocation."""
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
APPROVED = Path(r"C:\Users\lpp\AppData\Local\Temp\opencode")
REVIEW = APPROVED / "AIclip-recovery-storage-review-20261216/docs/evidence/DU-05/storage-review-20261216"
TRACKED = ["server/storage.py", "tests/p3/test_storage_long_paths.py",
           "tests/p3/test_storage_unicode_paths.py"]
TARGETS = {
    "reviewer-unicode": [str(REVIEW / "test_unicode_storage.py")],
    "unicode-relative": ["tests/p3/test_storage_unicode_paths.py"],
    "storage": ["tests/p3/test_storage_long_paths.py",
                "tests/p3/test_du02.py::test_consistent_backup_atomic_write_and_immutable_publication"],
    "du02": ["tests/p3/test_du02.py"],
    "official": ["tests/p3/test_du03.py::test_audio_asset_upload_probe_and_media_download",
                 "tests/p3/test_du03_workflow.py::test_custom_assessment_prompt_keeps_goal_and_exact_skill_nodes"],
    "du03": ["tests/p3/test_du03.py", "tests/p3/test_du03_workflow.py"],
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(stage, phase):
    assert Path.cwd() == ROOT
    stamp = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    label = phase + "-" + stage + "-" + stamp
    if stage in {"official", "reviewer-unicode"}:
        length = 116 if stage == "official" else 109
        parent = ROOT / "runtime" / uuid.uuid4().hex[:8]
        leaf_length = length - len(str(parent)) - 1
        assert leaf_length > 0, (length, str(parent))
        base = parent / ("x" * leaf_length)
        assert len(str(base)) == length
    else:
        base = APPROVED / ("sf-" + uuid.uuid4().hex[:8]) / stage
    assert not base.exists()
    base.parent.mkdir(parents=True, exist_ok=True)
    log, report, record = [HERE / (label + ext) for ext in (".log", ".xml", ".json")]
    assert not any(p.exists() for p in (log, report, record))
    command = [sys.executable, "-m", "pytest", *TARGETS[stage], "-q", "-s",
               "--tb=short", "-rA", "-p", "no:cacheprovider", "--rootdir=" + str(ROOT),
               "--basetemp=" + str(base), "--junitxml=" + str(report)]
    environment = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
                   "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(ROOT)}
    metadata = {
        "command": command, "cwd": str(ROOT), "basetemp": str(base),
        "basetemp_python_characters": len(str(base)),
        "basetemp_utf16_units": len(str(base).encode("utf-16-le")) // 2,
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "working_tree": subprocess.check_output(["git", "status", "--short"], text=True),
        "files_sha256": {p: digest(ROOT / p) for p in TRACKED if (ROOT / p).exists()},
        "python": sys.version, "platform": platform.platform(), "phase": phase,
    }
    if stage == "reviewer-unicode":
        metadata["reviewer_test_sha256"] = digest(REVIEW / "test_unicode_storage.py")
    started = time.monotonic()
    with log.open("xb") as output:
        result = subprocess.run(command, cwd=ROOT, env=environment, stdout=output,
                                stderr=subprocess.STDOUT, check=False)
    suites = ET.parse(report).getroot()
    metadata.update(
        returncode=result.returncode, elapsed_seconds=round(time.monotonic() - started, 3),
        suites=[suite.attrib for suite in suites.iter("testsuite")],
        log_sha256=digest(log), junit_sha256=digest(report),
    )
    if stage == "reviewer-unicode":
        assert metadata["reviewer_test_sha256"] == digest(REVIEW / "test_unicode_storage.py")
    with record.open("x", encoding="utf-8") as output:
        json.dump(metadata, output, indent=2)
    print(json.dumps({"label": label, **metadata}, indent=2))
    print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-10:]))
    return result.returncode


if __name__ == "__main__":
    # Windows launchers may expose a GBK stdout even though child logs are UTF-8.
    # Do not lose the already collected result when rendering an astral traceback.
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    phase, *stages = sys.argv[1:]
    assert phase in {"red", "final"}
    assert stages and all(stage in TARGETS for stage in stages)
    # Independent test processes and directories; do not share tmp fixtures.
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(stages)) as pool:
        results = list(pool.map(lambda stage: run(stage, phase), stages))
    raise SystemExit(max(results))
