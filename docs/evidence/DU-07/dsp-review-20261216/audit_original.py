"""Read-only exhaustive original-vector/command/hash audit; no old runtime access."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import math
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
OLD = ROOT / "docs/evidence/DU-07/dsp-implementation"


def strict(text):
    def reject(x):
        raise ValueError(x)
    return json.loads(text, parse_constant=reject)


def finite_walk(v):
    if isinstance(v, float):
        assert math.isfinite(v)
    elif isinstance(v, dict):
        for x in v.values():
            finite_walk(x)
    elif isinstance(v, list):
        for x in v:
            finite_walk(x)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def git(*args):
    p = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True)
    return p.stdout.decode("utf-8", "replace")


manifest = strict((OLD / "hashes.json").read_text(encoding="utf-8"))
hashes = []
for name, declared in manifest["files"].items():
    raw = (ROOT / name).read_bytes()
    crlf = raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    actual = sha(raw)
    hashes.append(dict(path=name, declared=declared, checkout_bytes=len(raw), checkout_sha256=actual,
                       exact=actual == declared["sha256"],
                       crlf_equivalent=sha(crlf) == declared["sha256"]))
    assert hashes[-1]["exact"] or hashes[-1]["crlf_equivalent"], hashes[-1]

audits = []
for label, directory in (("vector-02", OLD), ("vector-01-script-error", OLD / "vector-01-script-arg-error")):
    data = strict((directory / "vector-results.json").read_text(encoding="utf-8"))
    commands = [strict(s) for s in (directory / "vector-commands.jsonl").read_text(encoding="utf-8").splitlines()]
    finite_walk(data)
    finite_walk(commands)
    rows = []
    for vector_id, v in data["vectors"].items():
        assert v["status"] == "completed", v
        r = v["public_result"]
        n = r["expected_samples"]
        assert r["attempts_used"] == len(r["attempts"]) <= 6
        previous = None
        for a in r["attempts"]:
            gain = a["cumulative_gain_db"]
            assert -24 <= gain <= 36
            if previous is not None:
                assert -12-1e-8 <= gain-previous <= 18+1e-8
            previous = gain
            ceiling = a["ceiling_dbfs"]
            if a["mode"] == "bounded_dynamic_crest":
                assert -3 <= ceiling <= -1.5 and a["limiter"]["asc"] == 0
            else:
                assert ceiling is None and a["limiter"] is None
            assert a["pcm_samples"] == n
        if r["target_met"]:
            out = r["final_output"]
            assert r["status"] == "target_met" and r["outputs_published"]
            assert abs(out["pcm_measurement"]["input_i"] + 16) <= .3
            assert out["pcm_measurement"]["input_tp"] <= -1.4
            assert abs(out["aac_measurement"]["input_i"] + 16) <= .5
            assert out["aac_measurement"]["input_tp"] <= -1
            assert out["pcm_samples"] == out["aac_samples"] == n
            assert out["pcm_checks"]["all_pcm_checks_ok"] and out["aac_checks"]["all_target_checks_ok"]
        elif r["status"] == "silence_or_below_gate":
            assert r["final_output"]["pcm_stream_sha256"] == r["canonical_input_pcm_sha256"]
        else:
            assert not r["outputs_published"] and r["final_output"] is None
        cmds = [c for c in commands if c["vector"] == vector_id]
        assert cmds and all(c["ok"] and c["returncode"] == 0 for c in cmds)
        for c in cmds:
            argv = c["argv"]
            # All generated PCM reads force WAV; all generated AAC reads force MOV.
            if c["stage"].startswith(("scan_pcm", "measure_pcm", "scan_aac", "measure_aac", "probe_aac")):
                assert "-f" in argv
        last = r["attempts"][-1] if r["attempts"] else {}
        rows.append(dict(id=vector_id, spec=v.get("spec"), status=r["status"], mode=r["mode"],
                         attempts=r["attempts_used"], failure_reason=r["failure_reason"],
                         command_count=len(cmds), input_sha256=r["input_sha256"],
                         final_pcm=last.get("pcm_measurement"), final_aac=last.get("aac_measurement"),
                         resource=r["diagnostics"]["resource"]))
    audits.append(dict(label=label, command_count=len(commands), vectors=rows,
                       statuses=dict(Counter(x["status"] for x in rows))))

output = dict(head=git("rev-parse", "HEAD").strip(),
              branch=git("branch", "--show-current").strip(), source_hashes=hashes,
              source_diff_names=git("diff", "--name-status", "659497f", "f3492b6").splitlines(),
              product_to_head_code_diff=git("diff", "be719296", "f3492b6", "--", "server", "tests"),
              audits=audits, old_runtime_media_read=False, original_media_hash_revalidation=False)
(HERE / "original-audit.json").write_text(json.dumps(output, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
print(json.dumps(dict(head=output["head"], branch=output["branch"], files=len(hashes),
                      exact_hash_matches=sum(x["exact"] for x in hashes),
                      crlf_equivalent_matches=sum(not x["exact"] and x["crlf_equivalent"] for x in hashes),
                      audit_summaries=[dict(label=x["label"], vectors=len(x["vectors"]),
                                            commands=x["command_count"], statuses=x["statuses"]) for x in audits]),
                 indent=2))
