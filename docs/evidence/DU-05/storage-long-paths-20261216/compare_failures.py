"""Compare every old FAILED node with current JUnit results, without guessing causes.

Usage: python compare_failures.py OLD_LOG CURRENT_XML OUTPUT_STEM
Writes OUTPUT_STEM.json and OUTPUT_STEM.md exclusively (never overwrites).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET


def main() -> None:
    old, current, stem = map(Path, sys.argv[1:])
    old_bytes = old.read_bytes()
    encoding = "utf-16" if old_bytes.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    text = old_bytes.decode(encoding, errors="replace")
    # splitlines handles CRLF as well as LF. An end-anchored expression misses
    # CRLF summaries whose node is immediately followed by a carriage return.
    nodes = list(dict.fromkeys(
        match.group(1) for line in text.splitlines()
        if (match := re.match(r"^FAILED (tests/\S+)", line))
    ))
    if not nodes:
        raise ValueError("no FAILED nodes parsed; comparison is invalid")
    results = {}
    for test in ET.parse(current).iter("testcase"):
        node = test.attrib["classname"].replace(".", "/") + ".py::" + test.attrib["name"]
        state = next(
            (tag for tag in ("failure", "error", "skipped") if test.find(tag) is not None),
            "passed",
        )
        detail = test.find(state) if state != "passed" else None
        results[node] = {
            "status": state, "seconds": test.attrib.get("time"),
            "detail": detail.attrib.get("message") if detail is not None else None,
        }
    rows = [
        {"node": node, **results.get(node, {"status": "not_collected"})}
        for node in nodes
    ]
    data = {
        "old_path": str(old), "old_sha256": hashlib.sha256(old_bytes).hexdigest(),
        "current_xml": str(current),
        "current_sha256": hashlib.sha256(current.read_bytes()).hexdigest(),
        "old_failure_count": len(nodes), "comparison": rows,
        "new_failures": [
            {"node": node, **result} for node, result in results.items()
            if result["status"] in {"failure", "error"} and node not in nodes
        ],
    }
    with stem.with_suffix(".json").open("x", encoding="utf-8") as output:
        json.dump(data, output, indent=2, ensure_ascii=False)
    lines = [
        "# Previous 43 failures vs current root run", "",
        "Statuses are observed per-node results, not claims of identical root cause.", "",
        f"Old log SHA256: `{data['old_sha256']}`", "",
        "| Previous failed node | Current |", "| --- | --- |",
        *[f"| `{row['node']}` | {row['status']} |" for row in rows], "",
        "## Other current failures", "",
        *[f"- `{row['node']}`: {row['detail']}" for row in data["new_failures"]],
    ]
    with stem.with_suffix(".md").open("x", encoding="utf-8") as output:
        output.write("\n".join(lines) + "\n")
    print(json.dumps({
        "old_failure_count": len(nodes),
        "old_nodes_now_passed": sum(row["status"] == "passed" for row in rows),
        "old_nodes_still_failing": sum(row["status"] in {"failure", "error"} for row in rows),
        "old_nodes_unverified": sum(row["status"] in {"skipped", "not_collected"} for row in rows),
        "other_current_failures": len(data["new_failures"]),
    }, indent=2))


if __name__ == "__main__":
    main()
