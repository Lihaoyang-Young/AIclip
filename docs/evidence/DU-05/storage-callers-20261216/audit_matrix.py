"""Audit fresh full-root runs: exact collection, source hashes and old failures.

Usage: python audit_matrix.py DEFAULT_XML LONG_XML DEEPER_XML
Input metadata JSON must have the same basename as each XML.
Creates an exclusive, timestamped audit; does not turn skips into passes.
"""
from __future__ import annotations
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import time
import uuid
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]


def rows(path):
    result = {}
    collection = Counter()
    for test in ET.parse(path).iter("testcase"):
        key = test.attrib["classname"].replace(".", "/") + ".py::" + test.attrib["name"]
        state = next((tag for tag in ["failure", "error", "skipped"] if test.find(tag) is not None), "passed")
        result[key] = state
        collection[key] += 1
    return result, collection


def main():
    paths = [Path(value) for value in sys.argv[1:]]
    assert len(paths) == 3
    runs = []
    collections = []
    hashes = []
    for path in paths:
        metadata = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        # No selective -k/-m or targets: command is literally -m pytest -q...
        command = metadata["command"]
        assert command[1:5] == ["-m", "pytest", "-q", "--tb=short"], command
        values, collection = rows(path)
        collections.append(collection)
        for relative, digest in metadata["files_sha256"].items():
            actual = hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()
            assert actual == digest, (relative, digest, actual)
        hashes.append(metadata["files_sha256"])
        runs.append({
            "xml": str(path), "mode": metadata["mode"],
            "basetemp": metadata["basetemp"], "elapsed_s": metadata["elapsed_s"],
            "returncode": metadata["returncode"],
            "case_status_counts": dict(Counter(values.values())),
            "junit_declared_tests_including_subtests": int(ET.parse(path).find("testsuite").attrib["tests"]),
            "not_passed": [{"node": node, "status": status} for node, status in values.items() if status != "passed"],
        })
    assert collections[0] == collections[1] == collections[2], "collection drift"
    assert hashes[0] == hashes[1] == hashes[2], "different tested source bytes"
    baseline = ROOT / "docs/evidence/DU-05/storage-long-paths-20261216"
    original = json.loads((baseline / "previous-43-comparison-02.json").read_text(encoding="utf-8"))
    c7, _ = rows(baseline / "root-20261216-101922-41eb9368.xml")
    old34 = [node for node, status in c7.items() if status in {"failure", "error"}]
    old43 = [row["node"] for row in original["comparison"]]
    result = {
        "same_complete_collection": True, "same_final_source_bytes": True,
        "collection_case_nodes": sum(collections[0].values()),
        "runs": runs,
        "original_43": [{"node": node, "statuses": [rows(path)[0].get(node, "not_collected") for path in paths]} for node in old43],
        "c7a01_34": [{"node": node, "statuses": [rows(path)[0].get(node, "not_collected") for path in paths]} for node in old34],
    }
    name = "matrix-audit-" + time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6] + ".json"
    with (HERE / name).open("x", encoding="utf-8") as output:
        json.dump(result, output, indent=2)
    print(json.dumps({key: value for key, value in result.items() if key not in {"original_43", "c7a01_34"}}, indent=2))
    print("old43 all passed:", all(status == "passed" for row in result["original_43"] for status in row["statuses"]))
    print("c7 34 all passed:", all(status == "passed" for row in result["c7a01_34"] for status in row["statuses"]))


if __name__ == "__main__":
    main()
