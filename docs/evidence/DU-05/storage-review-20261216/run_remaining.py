"""Small representative residuals, no repeat of the known-red root suite."""
import concurrent.futures
import json
from pathlib import Path
import subprocess
import uuid

from run_review import EXPECTED, HERE, ROOT, SOURCE, run


def main():
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == EXPECTED
    stamp = uuid.uuid4().hex[:8]
    root = ROOT / "runtime" / ("sr2-" + stamp)
    deeper = json.loads((SOURCE / "official-20261216-101707-48bfe312.json").read_text(
        encoding="utf-8"))
    parent = root / "d"
    size = len(deeper["basetemp"]) - len(str(parent)) - 1
    assert size > 0
    old_root = json.loads((SOURCE / "root-20261216-101922-41eb9368.json").read_text(
        encoding="utf-8"))
    parent2 = root / "r"
    size2 = len(old_root["basetemp"]) - len(str(parent2)) - 1
    assert size2 > 0
    jobs = [
        ("unicode-01", [str(HERE / "test_unicode_storage.py")], root / "unicode"),
        ("residual-deeper-official-01", [
            "tests/p3/test_du03.py::test_audio_asset_upload_probe_and_media_download",
            "tests/p3/test_du03_workflow.py::test_custom_assessment_prompt_keeps_goal_and_exact_skill_nodes"],
         parent / ("x" * size)),
        ("residual-backup-01", [
            "tests/p3/test_du02.py::test_consistent_backup_atomic_write_and_immutable_publication"],
         parent2 / ("x" * size2)),
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        result = list(pool.map(lambda job: run(*job), jobs))
    with (HERE / "runs-02.json").open("x", encoding="utf-8") as out:
        json.dump({"sha": EXPECTED, "results": result}, out, indent=2)


if __name__ == "__main__":
    main()
