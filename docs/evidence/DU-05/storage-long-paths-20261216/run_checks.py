"""Reproduce without credentials/providers; never reuse an existing basetemp.

Run with the repository's installed Python: python <this file> STAGE
Stages: storage, official, du03, root. Root runs configured root pytest (no E2E).
Each invocation uses fresh UUID paths and exclusive log/report files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
import uuid


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
TARGETS = {
    "storage": [
        "tests/p3/test_storage_long_paths.py",
        "tests/p3/test_du02.py::test_consistent_backup_atomic_write_and_immutable_publication",
    ],
    "official": [
        "tests/p3/test_du03.py::test_audio_asset_upload_probe_and_media_download",
        "tests/p3/test_du03_workflow.py::test_custom_assessment_prompt_keeps_goal_and_exact_skill_nodes",
    ],
    "du03": ["tests/p3/test_du03.py", "tests/p3/test_du03_workflow.py"],
    "root": [],
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=TARGETS)
    options = parser.parse_args()
    # Guard the requested working directory; do not silently run another checkout.
    if Path.cwd().resolve() != ROOT:
        parser.error(f"run from {ROOT}")
    stamp = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    label = options.stage + "-" + stamp
    # Exactly the length of the original "length-check-02" diagnostic leaf.
    # The first timestamped-longer runs remain evidence of OTHER I/O limits;
    # do not quietly shorten those paths and report them as repaired.
    base = ROOT / "runtime/du05-review-r2" / ("length-" + uuid.uuid4().hex[:8])
    base.parent.mkdir(parents=True, exist_ok=True)
    if base.exists():
        raise FileExistsError(base)
    log = HERE / (label + ".log")
    report = HERE / (label + ".xml")
    record = HERE / (label + ".json")
    command = [
        sys.executable, "-m", "pytest", *TARGETS[options.stage], "-q", "--tb=short",
        "-rA", "--basetemp=" + str(base), "--junitxml=" + str(report),
    ]
    environment = os.environ.copy()
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"
    metadata = {
        "command": command, "cwd": str(ROOT), "basetemp": str(base),
        "python": sys.version, "platform": platform.platform(),
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "files_sha256": {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in ["server/storage.py", "tests/p3/test_storage_long_paths.py"]
        },
    }
    started = time.monotonic()
    with log.open("xb") as output:
        result = subprocess.run(
            command, cwd=ROOT, env=environment, stdout=output, stderr=subprocess.STDOUT,
            check=False,
        )
    metadata.update(
        returncode=result.returncode, elapsed_seconds=round(time.monotonic() - started, 3),
        log=str(log), report=str(report),
    )
    with record.open("x", encoding="utf-8") as output:
        json.dump(metadata, output, indent=2, ensure_ascii=False)
    print(json.dumps(metadata, indent=2, ensure_ascii=False))
    print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-12:]))
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
