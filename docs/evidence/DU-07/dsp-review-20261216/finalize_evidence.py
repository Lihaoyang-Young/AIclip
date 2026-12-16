"""Inventory this review only; compile syntax in memory, never import product tests."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RUNTIME = ROOT / "runtime/dsp-review-20261216"


def git(*args):
    p = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True)
    return p.stdout.decode("utf-8").strip()


def item(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for part in iter(lambda: f.read(1024*1024), b""):
            h.update(part)
    return dict(path=path.relative_to(ROOT).as_posix(), bytes=path.stat().st_size, sha256=h.hexdigest())


assert git("rev-parse", "HEAD") == "f3492b6af78f26bc59a1a1865d587ee0c8009c3c"
assert git("branch", "--show-current") == "review/phase3-du07-dsp-20261216"
assert not git("diff", "--name-only")
untracked = git("ls-files", "--others", "--exclude-standard").splitlines()
assert untracked and all(p.startswith("docs/evidence/DU-07/dsp-review-20261216/") for p in untracked)
syntax = []
for path in [ROOT / "server/audio_dsp.py", *HERE.glob("*.py")]:
    compile(path.read_text(encoding="utf-8"), str(path), "exec")
    syntax.append(path.relative_to(ROOT).as_posix())
links = []
for path in (HERE / "summary.md", HERE / "report.md"):
    for target in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
        if not target.startswith(("https:", "http:", "#")):
            assert (path.parent / target).exists(), (path, target)
            links.append(target)
tests = {}
for name in ("formal-01", "formal-02", "independent-01", "followup-01"):
    suite = ET.parse(HERE / f"{name}.xml").getroot().find("testsuite")
    tests[name] = dict(suite.attrib)
media = [item(p) for p in RUNTIME.rglob("*") if p.is_file()]
evidence = [item(p) for p in HERE.rglob("*") if p.is_file()
            and "__pycache__" not in p.parts and p.name not in ("final-manifest.json", "final-scope.log")]
commands = [json.loads(line) for line in (HERE / "followup-raw-commands.jsonl").read_text(encoding="utf-8").splitlines()]
result = dict(generated_utc=datetime.now(timezone.utc).isoformat(), head=git("rev-parse", "HEAD"),
              branch=git("branch", "--show-current"), status=git("status", "--short"),
              tracked_changes=[], untracked_scope_valid=True, syntax_compiled_in_memory=syntax,
              local_links_checked=links, suites=tests, evidence=evidence, synthetic_runtime=media,
              runtime_total_bytes=sum(p["bytes"] for p in media), runtime_file_count=len(media),
              remaining_staging_directories=[p.relative_to(ROOT).as_posix()
                                             for p in RUNTIME.rglob(".audio-dsp-*") if p.is_dir()],
              recorded_child_commands=len(commands),
              recorded_child_commands_not_exited=[p for p in commands if p["returncode"] is None])
(HERE / "final-manifest.json").write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
print(json.dumps({k: v for k, v in result.items()
                  if k not in ("evidence", "synthetic_runtime", "syntax_compiled_in_memory", "local_links_checked")},
                 indent=2, ensure_ascii=False, allow_nan=False))
