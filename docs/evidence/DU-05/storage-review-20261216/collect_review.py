"""Read only fresh reviewer runtimes and fixed committed source evidence."""
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import xml.etree.ElementTree as ET

from run_review import EXPECTED, HERE, ROOT, SOURCE


def native(path):
    value = str(path.absolute())
    return Path(value if value.startswith("\\\\?\\") else "\\\\?\\" + value)


def main():
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == EXPECTED
    records = {}
    for path in HERE.glob("*.xml"):
        suite = ET.parse(path).getroot()
        records[path.name] = {
            "suites": [x.attrib for x in suite.iter("testsuite")],
            "failed": [c.get("name") for c in suite.iter("testcase")
                       if c.find("failure") is not None],
            "skips": [c.find("skipped").attrib for c in suite.iter("testcase")
                      if c.find("skipped") is not None]}
    media_records = []
    for label in ["official-equal-length-01", "residual-deeper-official-01"]:
        record = json.loads((HERE / (label + ".json")).read_text(encoding="utf-8"))
        base = Path(next(v.split("=", 1)[1] for v in record["command"]
                         if v.startswith("--basetemp=")))
        for db in native(base).rglob("*.sqlite3"):
            try:
                connection = sqlite3.connect(db)
                connection.row_factory = sqlite3.Row
                rows = connection.execute(
                    "SELECT asset_id, storage_key, size_bytes, content_hash, probe_json "
                    "FROM assets").fetchall()
                for row in rows:
                    # Settings.media_root is data_dir/media.
                    logical = Path(str(db.parent).removeprefix("\\\\?\\")) / "media" / row["storage_key"]
                    physical = native(logical)
                    info = dict(row)
                    info.update(label=label, logical_path=str(logical),
                                logical_characters=len(str(logical)),
                                native_exists=physical.is_file(),
                                raw_exists=logical.is_file())
                    if physical.is_file():
                        info["native_size"] = physical.stat().st_size
                        info["native_sha256"] = hashlib.sha256(physical.read_bytes()).hexdigest()
                        info["native_matches_db"] = (
                            info["native_size"] == row["size_bytes"]
                            and info["native_sha256"] == row["content_hash"])
                    media_records.append(info)
                connection.close()
            except sqlite3.Error as exc:
                media_records.append({"db": str(db), "error": str(exc)})
    comparison = json.loads((SOURCE / "previous-43-comparison-02.json").read_text(encoding="utf-8"))
    # Original interrupted logs were not committed into the frozen worktree.
    # Read exactly the explicitly supplied original evidence; never developer WIP.
    old_log = Path(r"C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du05\docs\evidence\DU-05\review-r2-interrupted\root-pytest-2.txt")
    assert str(old_log) == comparison["old_path"]
    old_nodes = set(re.findall(r"^FAILED (tests/\S+?)(?:\s+-|\s*$)",
                               old_log.read_text(encoding="utf-8-sig"), re.MULTILINE))
    current_xml = SOURCE / "root-20261216-101922-41eb9368.xml"
    current = ET.parse(current_xml).getroot()
    statuses = {}
    for case in current.iter("testcase"):
        node = case.get("classname", "").replace(".", "/") + ".py::" + case.get("name", "")
        statuses[node] = ("failed" if case.find("failure") is not None
                          else "skipped" if case.find("skipped") is not None else "passed")
    observed = {
        "old_nodes": len(old_nodes),
        "old_sha256": hashlib.sha256(old_log.read_bytes()).hexdigest(),
        "current_sha256": hashlib.sha256(current_xml.read_bytes()).hexdigest(),
        "previous_passed": sum(statuses.get(n) == "passed" for n in old_nodes),
        "previous_failed": sum(statuses.get(n) == "failed" for n in old_nodes),
        "additional_failed": sorted(n for n, status in statuses.items()
                                    if status == "failed" and n not in old_nodes)}
    observed["old_hash_matches_developer_record"] = observed["old_sha256"] == comparison["old_sha256"]
    observed["current_hash_matches_developer_record"] = observed["current_sha256"] == comparison["current_sha256"]
    unicode_record = json.loads((HERE / "unicode-01.json").read_text(encoding="utf-8"))
    unicode_base = Path(next(v.split("=", 1)[1] for v in unicode_record["command"]
                             if v.startswith("--basetemp=")))
    unicode_old = [{"path": str(p), "bytes": p.read_bytes().decode("ascii"),
                    "siblings": [c.name for c in p.parent.iterdir()]}
                   for p in native(unicode_base).rglob("asset.dat")]
    output = {"sha": EXPECTED, "reports": records, "real_media": media_records,
              "developer_comparison_recount": observed,
              "unicode_post_failure_old_files": unicode_old}
    with (HERE / "verification-01.json").open("x", encoding="utf-8") as out:
        json.dump(output, out, indent=2, ensure_ascii=False)
    print(json.dumps(output, indent=2, ensure_ascii=False))
    # The generated manifest excludes itself (no circular hash).
    manifest = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(HERE.iterdir()) if p.is_file() and p.name != "sha256-01.json"}
    with (HERE / "sha256-01.json").open("x", encoding="utf-8") as out:
        json.dump(manifest, out, indent=2)


if __name__ == "__main__":
    main()
