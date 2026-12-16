"""Run the SAME root collection with default, original-length or deeper roots."""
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["default", "long", "deeper"])
    parser.add_argument("--target", action="append", default=[])
    args = parser.parse_args()
    if Path.cwd().resolve() != ROOT:
        parser.error(f"run from {ROOT}")
    leaf = "length-" + uuid.uuid4().hex[:8]
    if args.mode == "deeper":
        leaf += "-deeper-than-first-" + uuid.uuid4().hex[:12]
    base = ROOT / "runtime/du05-review-r2" / leaf
    base.parent.mkdir(parents=True, exist_ok=True)
    if base.exists():
        raise FileExistsError(base)
    label = args.mode + "-" + time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    log = HERE / (label + ".log")
    xml = HERE / (label + ".xml")
    command = [sys.executable, "-m", "pytest", *args.target, "-q", "--tb=short", "-rA", "--junitxml=" + str(xml)]
    if args.mode != "default":
        command += ["--basetemp=" + str(base)]
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    metadata = {
        "command": command, "cwd": str(ROOT), "mode": args.mode,
        "basetemp": str(base) if args.mode != "default" else "pytest default",
        "python": sys.version, "platform": platform.platform(),
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "files_sha256": {
            str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for pattern in ["server/*.py", "core/*.py", "tests/p3/test_storage*paths.py"]
            for path in ROOT.glob(pattern)
        },
    }
    start = time.monotonic()
    with log.open("xb") as output:
        result = subprocess.run(command, stdout=output, stderr=subprocess.STDOUT, cwd=ROOT, env=env)
    metadata.update(returncode=result.returncode, elapsed_s=round(time.monotonic()-start, 3))
    with (HERE / (label + ".json")).open("x", encoding="utf-8") as output:
        json.dump(metadata, output, indent=2)
    print(json.dumps(metadata, indent=2))
    print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-12:]))
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
