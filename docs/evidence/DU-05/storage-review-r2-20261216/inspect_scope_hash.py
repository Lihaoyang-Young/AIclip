"""Resolve any scope metadata/source hash discrepancy without reading WIP."""
import difflib
import hashlib
import itertools
import json
from pathlib import Path
import subprocess

from run_r2 import HERE, ROOT, SOURCE, PRODUCT

sha = lambda b: hashlib.sha256(b).hexdigest()
source = (ROOT / "server/storage.py").read_bytes()
scope = json.loads((SOURCE / "scope.json").read_text(encoding="utf-8"))
claimed = scope["source_and_test_sha256"]["server/storage.py"]
base = subprocess.check_output(["git", "show", "c7a01c49eb21ad1aa15df72a172f84c3ca83538e:server/storage.py"])
old_lines = base.decode("utf-8").splitlines()
new_lines = source.decode("utf-8").splitlines()
changed = []
for op, i, j, k, l in difflib.SequenceMatcher(a=old_lines, b=new_lines).get_opcodes():
    if op != "equal":
        changed.extend(range(k, l))
matches = []
# Check raw input encodings and plausible mixed-EOL pre-commit snapshots.
for constant in ["\n", "\r\n"]:
    for endings in itertools.product(["\n", "\r\n"], repeat=len(changed)):
        selected = dict(zip(changed, endings))
        body = "".join(line + selected.get(i, constant)
                       for i, line in enumerate(new_lines)).encode("utf-8")
        if sha(body) == claimed:
            matches.append({"unchanged_line_eol": repr(constant),
                            "changed_line_eols": [repr(e) for e in endings]})
result = {
    "scope_claim": claimed, "actual_source_sha256": sha(source),
    "actual_lf_sha256": sha(source.replace(b"\r\n", b"\n")),
    "git_product_blob_sha256": sha(subprocess.check_output(
        ["git", "show", PRODUCT + ":server/storage.py"])),
    "changed_line_count": len(changed), "plausible_mixed_eol_matches": matches,
    "scope_matches_actual": claimed == sha(source),
}
with (HERE / "scope-hash-check.json").open("x", encoding="utf-8") as out:
    json.dump(result, out, indent=2)
print(json.dumps(result, indent=2))
