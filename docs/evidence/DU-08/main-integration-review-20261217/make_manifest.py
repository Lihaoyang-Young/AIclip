"""Materialize deterministic hashes for this independent review evidence directory."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXCLUDED = {"manifest.sha256", "media-manifest.json"}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    media = []
    for path in sorted((ROOT / "media").rglob("*")):
        if path.is_file():
            media.append({
                "path": path.relative_to(ROOT).as_posix(),
                "bytes": path.stat().st_size,
                "sha256": digest(path),
            })
    (ROOT / "media-manifest.json").write_bytes((json.dumps({
        "review_target": "2af8a0a63c6e355aaaac59ffdb9442ab40ff432c",
        "files": media,
    }, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    files = sorted(
        path for path in ROOT.rglob("*")
        if path.is_file() and path.name not in EXCLUDED
    )
    lines = [f"{digest(path)}  {path.relative_to(ROOT).as_posix()}" for path in files]
    (ROOT / "manifest.sha256").write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    print(json.dumps({"media_files": len(media), "manifest_entries": len(lines)}, indent=2))


if __name__ == "__main__":
    main()
