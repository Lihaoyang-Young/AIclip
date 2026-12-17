# DU07 DSP review fixes — Developer evidence

**Internal module repair only. Independent R2 pending; not DU07 / R030 / R031 /
AT030 / AT031 / HC07 approval. HC04–08 remain deferred, not passed.**

## Fixed object / isolation

- Repair branch: `fix/phase3-du07-dsp-review-20261216`.
- Repair worktree:
  `C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-recovery-du07-fixes-20261216`.
- Baseline: `f3492b6af78f26bc59a1a1865d587ee0c8009c3c`, original product `be719296`.
- Fixed product/tests: `d7b6123`; full SHA in `target-commit.txt`.
- Original Reviewer: `ses_d83645471ffeCuYhCV7dnhiPLQ`, original worktree read-only.
- Only `server/audio_dsp.py`, necessary local `server/audio_dsp_mux.py`, formal DSP
  tests, new strict DSP tests and this new evidence directory changed. No shared
  storage/Timeline/Renderer/IR/API/web changes. Original DU worktrees unchanged.
- Python: existing DU05 venv absolute executable; no dependency install or change.
  Windows, real FFmpeg/FFprobe `2026-10-22-git-bf0e831606-full_build-www.gyan.dev`.
- No `.env`/Key/private media, Provider, new paid ASR, DU09/10, ports, push, PR,
  merge or deployment. No subagents spawned.

## Original red evidence retained

Copied original scripts byte-for-byte into this directory, changing only their
physical output location by copying; verified against read-only originals.
`original-review-copy-audit.json` records exact hashes. Original full logs and
critical raw JSON are copied to `original-review-readonly-copy/`.

Actual pre-repair run on the new worktree: **10 failed / 17 passed / 2 skipped,
87.42s** (`baseline-red-02.log/XML`): original five failures repeated in independent
and followup suites. `baseline-red-records/` contains raw failing records.
The first invocation's missing basetemp parent error is also retained, not counted
as DSP red proof.

Intermediate failures remain in smoke/fixes/fence/final-01 logs. They are not
deleted, silently replaced, or retrospectively called fixed-SHA evidence.

## Per-finding implementation and protection invariants

### DSP-R001 — atomic consumable pair, previous success survives

Internal publication schema v2 uses immutable version directories and exactly ONE
atomic reference replacement. Old logical-name media and every previous immutable
member remain untouched. `resolve_audio_pair()` reads ONE bounded reference;
callers keep that pair together. At publication, both final media hashes are
rechecked against the hashes actually measured. Prepare/fsync/validate first;
`os.replace(temporary_reference, reference)` is the only commit linearization
point. Last cancellation/deadline check is before it; after-commit cancellation
loses to committed success. There is no subsequent cancellable media work.

Tests force real first/second new-target deny-delete failures, actual locked and
readonly current-reference failures, held old immutable and legacy targets,
preparation/precommit/postcommit cancellation, and real worker exits after either
member/before reference/after reference. Restart resolves the previous or new
COMPLETE pair, never an orphan. Orphans/history are retained and counted in quota.
An exclusive kernel file guard serializes same-workdir writers; process death
releases it. Test termination targets the actual handshake-identified interpreter,
not merely the Windows venv launcher.

### DSP-R002 — source/digest/sample binding and pre-write hard caps

A private byte snapshot is copied in fixed blocks before any source probe. Initial
source size, fixed 8 GiB source cap, remaining quota and free disk bound each copy
write. Identity/size/mtime and full SHA checks bind frozen bytes to original input.
ALL later FFmpeg stages read only the snapshot. Source identity + SHA and snapshot
SHA are rechecked before commit. On tested Windows, a real read-only/share-read
source handle fences last-window writes/deletes across final verify and commit.

Decoded scan stops at the first chunk beyond expected/global samples. PCM writes
pass through a fixed-queue sink with a frame-derived hard maximum; AAC packets are
bounded by validated sample count and a hard byte sink. No source-growth truncation
is reclassified as success. Native FFmpeg AAC-LC/192k encoding is unchanged; bounded
ADTS packets are packaged into M4A with priming edit and exact final sample duration,
then independently decoded/probed/R128-measured using unchanged tolerances.
PCM nonseekable WAV sizes are finalized before strict decode.

Every extending write checks full workdir quota, free disk reserve, cancellation
and timeout BEFORE writing. Total additional disk estimate:

`source_bytes + 128 + 8*N + max(4096, ceil(0.75*N)) + 65536 + 16384`.

Retained old output pairs, current reference, other work files, and crash orphans
are counted separately in existing bytes. Moves into immutable versions do not
duplicate media. Maximum staging members: frozen source + current PCM + current
AAC (3). Manifest has a fixed 16 KiB cap; diagnostic stdout/stderr 64 KiB each.
AAC packet-size index is bounded metadata, not an audio array.

Strict regressions cover real atomic replacement including same-content new inode,
same-length different hash (also restored mtime), in-place writes, growth, truncation,
silence replacement, changes during snapshot, during a LIVE render child, and at
the final source guard. They assert no publication, old reference AND both old
members unchanged, and no quota overshoot. An intentionally growing output filter
proves the PCM hard cap; wrong-length actual AAC encoder input proves packet cap.
Quota exact boundary, retained history, low disk before and DURING render are tested.

### DSP-R003 — typed numeric rejection

Float conversion OverflowError is caught at the common finite validator and
converted to existing safe `AudioDspValidationError` codes. `_parse_finite` also
rejects overflow. Six numeric entrypoints × huge positive/negative integers,
bool, NaN and ±Infinity retain strict type/finite/range behavior; valid endpoints
and invalid adjacent/out-of-range values remain checked. Original three-entry
Reviewer regression is executed unchanged in the v2 adapter.

### Diagnostic bound observation (not a fourth reproduced original vulnerability)

Ordinary `run_tool.communicate` accumulation replaced by bounded concurrent
stdout/stderr drains. Stderr retains the tail needed for loudnorm JSON/errors;
oversize diagnostic stdout fails closed rather than parsing truncated JSON.
A real child emits >3 MiB stderr and another emits >3 MiB stdout to demonstrate
the cap and child cleanup. The original large-media-tag cases were not rewritten
as historically failing tests.

## Migration and regression plan

The original module had no production caller outside tests/evidence; grep confirmed
no Renderer/service import. Internal v2 `output_pcm_path`/`output_aac_path` are
validated logical hints, NOT mutable destinations. Existing successful logical
files remain intact. Future integration MUST consume result `pcm_output`,
`aac_output`, `pair_manifest`, or ONE `resolve_audio_pair(manifest)` read; never
reconstruct `normalized.wav` or resolve independently per member.

The original D1 document/history is not rewritten. `contract-v2.md` explicitly
supersedes only publication, source freezing and resource accounting; algorithm
targets/TP thresholds/attempt/gain/ceiling/sample requirements are unchanged.
Formal resource assertions are migrated to the exact added snapshot+manifest
budget, with stronger manifest-pair assertions. No failed test is deleted.

`test_reviewer_v2.py` runs ALL original independent and followup cases. I01/I02
force the equivalent NEW destination locks and additionally check the previous
consumable reference; I03 splits the defined commit boundary into three cases;
I06 keeps the EXACT original after-measurement swap; I07 keeps the EXACT original
before-render 1s→30s swap and asserts no overshoot of the revised full budget.
No deselection/xfail for red counterexamples in the final fixed-SHA run.

## Actual verification

- Earlier formal 42: **42 passed, 195.85s** (`formal-01.log/XML`).
- Numeric/log bound local followup: **37 passed, 1.86s** (`fixes-02.log/XML`).
- Migrated critical lock/cancel/source vectors: **18 passed, 70.94s**
  (`migration-01.log/XML`).
- Final fixed-SHA full result: **154 passed / 2 skipped, 576.77s**, no deselection
  (`final-02.log/XML`), at `d7b6123b649088c85ee61be553bb4396b7ce45b4`.
  Breakdown: formal **6 helpers + 36 normalization = 42 passed**, strict new
  repair **81 passed**, all original Reviewer cases via v2 adapter **31 passed /
  2 skipped** (I03 expanded and repeated at three commit boundaries).
- Post-run audit: **177 strict finite JSON records**, **1694 recorded child
  commands/PIDs with non-null exit codes**, original scripts exact byte hashes,
  no product/test delta after the fixed run. `final-audit.json/log`.
  Final synthetic media inventory: **452 files / 571,605,992 B** under isolated
  gitignored runtime, hashes in `media-manifest.json`; no media committed.

Final single-call linear synthetic resource evidence (sampling is not a universal
OS peak or 2h proof):

| Input | Wall s | Additional budget B | Observed full workdir peak B | Sampled parent+child RSS peak B |
| --- | ---: | ---: | ---: | ---: |
| 1s | 1.515 | 886140 | 784886 | 143679488 |
| 30s | 16.136 | 24202140 | 23758074 | 162750464 |
| 180s | 82.692 | 144802140 | 142586029 | 159903744 |

All three have exact 48kHz stereo PCM/AAC decoded samples, native independent
measurement **PCM -15.95 LUFS / -15.26 dBTP**, **AAC -15.95 LUFS / -15.18 dBTP**,
maximum 2 live processing children, maximum 3 staging files including snapshot.
The unchanged original 120s resource vector also passed via the adapter; its
full diagnostic/RSS samples are under `final-02-records/reviewer-v2/`.

`commands.log` contains actual runnable commands and all intermediate failures.
Final raw commands/child PID/rc, per-ID facts, complete result measurements and
resource samples are under `final-02-records/`. Synthetic media stays only in
gitignored `runtime/dsp-review-fixes-20261216/`; `media-manifest.json` inventories
current final-run bytes/hashes, not private media.

## Remaining validation boundaries / handoff

- Independent module R2 NOT run; original Reviewer must recheck the fixed SHA.
- DU07 product integration, ducking/J/L-cut/IR/GUI/API/owner/protected attributes/
  single-use authorization/CAS/Job/Artifact, accumulated DU05/06 product regressions,
  real speech/music listening/creative quality, AT030/031 and HC07 NOT validated.
- Only Windows/current FFmpeg toolchain exercised. POSIX final source-writer
  coordination, Linux/macOS, alternate FFmpeg are not certified by this run.
- Process-crash consistency on local atomic-replace filesystem is tested; this
  is NOT arbitrary power-loss/network-filesystem durability or a full deployment.
- Symlink creation tests preserve the original Windows privilege-1314 skips.
  No escalation, junction substitution or privilege bypass.
- Actual disk fill not attempted; real lock/readonly failures and low-disk
  injections/online caps exercised safely. No arbitrary process-tree guarantee.
- 1s/30s/180s synthetic resource runs and 120s original Reviewer vector are
  measured; **2h was NOT run**. Theoretical canonical 2h additional disk estimate
  is 5,788,882,176 B; this is arithmetic, not 2h performance/quality proof.
- Sample-peak limiter remains intentionally fail-safe for high-frequency true-
  peak counterexamples; no universal true-peak/fidelity claim.
- No automatic version GC: old readers/history stay valid. Future GC must be
  coordinated by the product artifact lifecycle, not deleting files mid-read.

Local change/decision record for main-session synchronization: only the internal
schema migration, snapshot disk budget, bounded mux and explicit commit semantics
are new. Shared RTM/ROADMAP/DECISIONS were deliberately not edited to avoid
concurrent DU06/other main-session work; this is the exact handoff delta.
