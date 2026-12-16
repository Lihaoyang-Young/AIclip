"""Independent read-only fixed-evidence audit and new synthetic-media inventory."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
OLD = ROOT / "docs/evidence/DU-07/dsp-review-fixes-20261216"
MAIN = ROOT.parent / "AIclip-recovery-main-20261216"
R1 = ROOT.parent / "AIclip-recovery-du07-review-20261216/docs/evidence/DU-07/dsp-review-20261216"


def strict(path):
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=lambda s: (_ for _ in ()).throw(ValueError(s)))


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024*1024), b""):
            h.update(b)
    return h.hexdigest()


def git(*args, binary=False):
    value = subprocess.check_output(["git", *args], cwd=ROOT)
    return value if binary else value.decode("utf-8", "replace").strip()


def suite(path):
    element = ET.parse(path).getroot().find("testsuite")
    counts = Counter()
    failures = []
    skips = []
    for case in element.findall("testcase"):
        category = "failed" if case.find("failure") is not None else "skipped" if case.find("skipped") is not None else "passed"
        counts[case.attrib.get("classname", "") + ":" + category] += 1
        if category == "failed":
            failures.append(case.attrib["name"])
        if category == "skipped":
            skips.append(dict(name=case.attrib["name"], reason=case.find("skipped").attrib))
    return dict(attributes=element.attrib, breakdown=dict(counts), failed=failures, skips=skips)


assert git("rev-parse", "HEAD") == "65f0d13964da3d8d6f7d8a6daac2ebfff400705b"
assert not git("diff", "--name-only")
assert not git("diff", "d7b6123", "65f0d13", "--", "server", "tests", "contracts", "web")
assert all(p.startswith("docs/evidence/DU-07/dsp-review-r2-20261216/")
           for p in git("ls-files", "--others", "--exclude-standard").splitlines())
for path in [ROOT / "server/audio_dsp.py", ROOT / "server/audio_dsp_mux.py", *HERE.glob("*.py")]:
    compile(path.read_text(encoding="utf-8"), str(path), "exec")

normalization = strict(OLD / "git-blob-hashes.json")
matches = []
for item in normalization["files"]:
    path = OLD / item["path"]
    raw = path.read_bytes()
    computed = hashlib.sha256(raw).hexdigest()
    assert computed == item["git_blob_sha256"], item["path"]
    matches.append(dict(path=item["path"], sha256=computed, original_lf_normalized_only=item["lf_normalized_only"]))
scripts = []
for name in ("test_independent.py", "test_followup.py"):
    assert (OLD / name).read_bytes() == (R1 / name).read_bytes()
    scripts.append(dict(name=name, unchanged=True, sha256=digest(OLD / name)))

# Read complete old red, final and audit logs; parse all old and new raw JSON.
logs = {}
for name in ("baseline-red-02.log", "final-02.log", "final-audit.log", "commands.log", "contract-v2.md"):
    text = (OLD / name).read_text(encoding="utf-8")
    logs[name] = dict(bytes=(OLD / name).stat().st_size, lines=len(text.splitlines()), sha256=digest(OLD / name))
old_json_count = 0
for path in OLD.rglob("*.json"):
    strict(path)
    old_json_count += 1
old_media = strict(OLD / "media-manifest.json")
commands = []
for path in (HERE / "suite-01-records").rglob("commands-*.json"):
    commands.extend(strict(path).get("children", []))
json_child_record_count = len(commands)
for path in (HERE / "suite-01-records").rglob("followup-raw-commands.jsonl"):
    commands.extend(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines())
assert commands and all(c.get("rc", c.get("returncode")) is not None for c in commands)

resources = []
for n in (1, 30, 180):
    value = strict(HERE / f"suite-01-records/resources-{n}.json")
    resources.append({k: value[k] for k in ("seconds", "wall_seconds", "sample_count", "parent_rss_peak",
                                           "children_rss_peak", "combined_rss_peak", "workdir_bytes_peak", "independent")})
    resources[-1]["additional_budget_bytes"] = value["result"]["diagnostics"]["resource"]["estimated_peak_bytes"]
    assert value["workdir_bytes_peak"] <= resources[-1]["additional_budget_bytes"]
    assert value["result"]["output_pcm_samples"] == value["result"]["output_aac_decoded_samples"] == n*48000

context = strict(MAIN / "docs/evidence/recovery-20261216/dsp-review-context-attachments-01.json")
attachments = []
for item in context["files"]:
    raw = (MAIN / item["path"]).read_bytes()
    source = git("show", item["source_commit"] + ":" + item["source_path"], binary=True)
    assert raw == source and hashlib.sha256(raw).hexdigest() == item["sha256"]
    attachments.append(dict(path=item["path"], source_commit=item["source_commit"],
                            bytes=len(raw), exact_source_and_attachment_sha256=item["sha256"],
                            exists_in_fixed_review_worktree=(ROOT / item["path"]).exists()))
assert len(attachments) == 7 and not any(a["exists_in_fixed_review_worktree"] for a in attachments)

runtime = ROOT / "runtime/dsp-review-r2-20261216"
media = [dict(path=p.relative_to(ROOT).as_posix(), bytes=p.stat().st_size, sha256=digest(p))
         for p in runtime.rglob("*") if p.is_file()]
suffix = os.environ.get("AICLIP_DSP_R2_AUDIT_SUFFIX", "")
(HERE / ("media-manifest" + suffix + ".json")).write_text(json.dumps(media, indent=2), encoding="utf-8")
output = dict(generated_utc=datetime.now(timezone.utc).isoformat(), head=git("rev-parse", "HEAD"),
              product="d7b6123b649088c85ee61be553bb4396b7ce45b4", tracked_changes=[],
              own_tests={n:suite(HERE / (n+".xml")) for n in ("suite-01", "extra-01", "extra-02")},
              developer_baseline=suite(OLD / "baseline-red-02.xml"), developer_final=suite(OLD / "final-02.xml"),
              old_log_reads=logs, normalized_archive_files_verified=len(matches),
              archive_hashes=matches, original_scripts=scripts, old_json_files_strictly_parsed=old_json_count,
              old_media_manifest_type=type(old_media).__name__, old_runtime_media_rehashed=False,
              own_recorded_suite_child_commands=len(commands), own_child_commands_all_reaped=True,
              command_count_policy="records, NOT unique processes; raw followup duplicates fixture capture",
              json_fixture_child_records=json_child_record_count,
              raw_followup_child_records=len(commands)-json_child_record_count,
              resources=resources, archive_context_attachments=attachments,
              own_runtime_file_count=len(media), own_runtime_bytes=sum(m["bytes"] for m in media),
              leftover_staging=[p.relative_to(ROOT).as_posix() for p in runtime.rglob(".audio-dsp-*") if p.is_dir()])
(HERE / ("audit-r2" + suffix + ".json")).write_text(json.dumps(output, indent=2, allow_nan=False), encoding="utf-8")
print(json.dumps({k:v for k,v in output.items()
                  if k not in ("archive_hashes", "old_log_reads", "developer_baseline", "developer_final")},
                 indent=2, allow_nan=False))
