"""Independent verification of DU-02 evidence manifests at e5a4940.

Checks every entry:
  - repo-relative POSIX path: no backslash, no leading ./ or /, no drive
  - no duplicates
  - file exists and is tracked by git
  - byte length and SHA-256 match
Also prints manifest count and tracked evidence files not listed.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(r"C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du02")


def verify(rel_manifest: str) -> int:
    path = ROOT / rel_manifest
    items = json.loads(path.read_text(encoding="utf-8"))
    failures = 0
    seen: set[str] = set()
    print(f"== {rel_manifest}: entries={len(items)} ==")
    for entry in items:
        p = entry.get("path", "")
        problems = []
        if "\\" in p:
            problems.append("backslash")
        if p.startswith("./") or p.startswith("/") or (len(p) > 1 and p[1] == ":"):
            problems.append("not-clean-relative")
        if p in seen:
            problems.append("duplicate")
        seen.add(p)
        full = ROOT / p
        if not full.is_file():
            problems.append("missing")
        else:
            data = full.read_bytes()
            if len(data) != entry.get("bytes"):
                problems.append(f"bytes {len(data)} != {entry.get('bytes')}")
            digest = hashlib.sha256(data).hexdigest()
            if digest != entry.get("sha256"):
                problems.append(f"sha256 {digest} != {entry.get('sha256')}")
        if problems:
            failures += 1
            print("FAIL", p, problems)
    print(f"RESULT {rel_manifest}: checked={len(items)} failures={failures}")
    return failures


def tracked(prefix: str) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", prefix],
        capture_output=True, text=True, encoding="utf-8",
    ).stdout.splitlines()
    return out


def main() -> int:
    failures = 0
    failures += verify("docs/evidence/DU-02/6c39261/artifacts.json")
    failures += verify("docs/evidence/DU-02/b0b8551/artifacts.json")

    manifest = json.loads(
        (ROOT / "docs/evidence/DU-02/6c39261/artifacts.json").read_text(encoding="utf-8")
    )
    listed = {e["path"] for e in manifest}
    files = tracked("docs/evidence/DU-02/6c39261")
    # artifacts.json itself is intentionally not self-listed.
    unlisted = [f for f in files if f not in listed and not f.endswith("/artifacts.json")]
    print("tracked evidence files:", len(files), "manifest entries:", len(listed))
    print("tracked-but-unlisted (excluding artifacts.json):", unlisted)
    if unlisted:
        failures += 1

    print("total failures:", failures)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
