"""Move report inline binary bodies to shareable files; retain byte-exact raw locally."""
from __future__ import annotations

import base64
import hashlib
import json
import re
import shutil
from pathlib import Path

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[3]
RAW = ROOT / "runtime/f02-byte-exact-reports"
RAW.mkdir()
(OUT / "attachments").mkdir()
manifest = []
for report in sorted(OUT.glob("e2e-*.json")):
    if report.name.endswith("-exit.json"):
        continue
    original = report.read_bytes()
    shutil.copy2(report, RAW / report.name)
    value = json.loads(original)
    entries = []
    def walk(item):
        if isinstance(item, dict):
            for attachment in item.get("attachments", []):
                if "body" not in attachment:
                    continue
                body = attachment.pop("body")
                if isinstance(body, str):
                    data = base64.b64decode(body, validate=True)
                else:
                    assert body["type"] == "Buffer"
                    data = bytes(body["data"])
                kind = attachment["contentType"]
                ext = ".png" if kind == "image/png" else ".json" if kind == "application/json" else ".txt"
                name = re.sub(r"[^A-Za-z0-9_-]", "_", attachment["name"])
                path = OUT / "attachments" / f"{report.stem}-{len(entries)}-{name}{ext}"
                path.write_bytes(data)
                attachment["path"] = str(path)
                entries.append({"path": str(path), "sha256": hashlib.sha256(data).hexdigest()})
                if report.name == "e2e-full-final.json" and name in {"f02-browser", "f02-states"}:
                    target = OUT / ("f02-browser.png" if name == "f02-browser" else "f02-browser-states.json")
                    target.write_bytes(data)
            for child in list(item.values()):
                walk(child)
        elif isinstance(item, list):
            for child in item:
                walk(child)
    walk(value)
    report.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest.append({"report": report.name, "raw": str(RAW / report.name),
                     "raw_sha256": hashlib.sha256(original).hexdigest(),
                     "stats": value.get("stats"), "materialized": entries})
(OUT / "report-materialization.json").write_text(
    json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8",
)
print(json.dumps(manifest, ensure_ascii=False, indent=2))
