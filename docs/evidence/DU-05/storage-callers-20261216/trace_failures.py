"""Diagnostic-only original exception chains for the c7a01 34 failed nodes.

Run from repository root using installed Python. No filesystem/test/assertion
behavior is patched. Service wrappers print exceptions then re-raise unchanged;
the worker's normal public error translation still executes.
"""

from __future__ import annotations

import functools
import argparse
import json
import os
from pathlib import Path
import sys
import time
import traceback
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from server.assets import AssetService
from server.database import Database
from server.worker import Worker

import pytest


def trace(label, function):
    @functools.wraps(function)
    def wrapped(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except Exception:
            print(f"\nORIGINAL_EXCEPTION_BEGIN {label}", file=sys.stderr, flush=True)
            traceback.print_exc()
            print(f"ORIGINAL_EXCEPTION_END {label}\n", file=sys.stderr, flush=True)
            raise
    return wrapped


def main() -> int:
    if Path.cwd().resolve() != ROOT:
        raise RuntimeError(f"run from {ROOT}")
    previous = ROOT / (
        "docs/evidence/DU-05/storage-long-paths-20261216/"
        "root-20261216-101922-41eb9368.xml"
    )
    nodes = [
        item.attrib["classname"].replace(".", "/") + ".py::" + item.attrib["name"]
        for item in ET.parse(previous).iter("testcase")
        if item.find("failure") is not None or item.find("error") is not None
    ]
    parser = argparse.ArgumentParser()
    parser.add_argument("--deeper", action="store_true")
    parser.add_argument("nodes", nargs="*")
    options = parser.parse_args()
    if options.nodes:
        nodes = options.nodes
    else:
        assert len(nodes) == 34, len(nodes)
    original_execute = Worker._execute

    @functools.wraps(original_execute)
    def execute(self, claimed):
        original_handler = self.handlers.get(claimed.type)
        if original_handler is None:
            return original_execute(self, claimed)
        self.handlers[claimed.type] = trace(f"worker:{claimed.type}", original_handler)
        try:
            return original_execute(self, claimed)
        finally:
            self.handlers[claimed.type] = original_handler

    Worker._execute = execute
    Database._backup_locked = trace("sqlite-backup", Database._backup_locked)
    AssetService.proxy_path = trace("proxy", AssetService.proxy_path)
    base = ROOT / "runtime/du05-review-r2" / ("length-" + uuid.uuid4().hex[:8])
    if options.deeper:
        base = base.with_name(base.name + "-deeper-than-first-" + uuid.uuid4().hex[:12])
    base.parent.mkdir(parents=True, exist_ok=True)
    if base.exists():
        raise FileExistsError(base)
    label = "trace34-" + time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    report = HERE / (label + ".xml")
    argv = [
        *nodes, "-q", "-s", "--tb=short", "-rA", "--basetemp=" + str(base),
        "--junitxml=" + str(report),
    ]
    with (HERE / (label + ".json")).open("x", encoding="utf-8") as output:
        json.dump({"argv": argv, "cwd": str(ROOT), "diagnostic_only": True}, output, indent=2)
    print("DIAGNOSTIC_ARGV", json.dumps(argv), flush=True)
    class NodeTrace:
        def pytest_runtest_setup(self, item):
            print("CURRENT_NODE_BEGIN", item.nodeid, flush=True)
        def pytest_runtest_teardown(self, item):
            print("CURRENT_NODE_END", item.nodeid, flush=True)
    return pytest.main(argv, plugins=[NodeTrace()])


if __name__ == "__main__":
    os.environ["PYTHONUTF8"] = "1"
    raise SystemExit(main())
