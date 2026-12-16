# DU07 internal DSP R004/R005/R006 — repair contract, frozen before implementation

Baseline 65f0d13 / product d7b6123. Original R2 is read-only and rejected the
module. New worktree/branch only; no subagents or concurrent long test shells.
The real original 22-case set was first rerun here: 8 failed / 14 passed,
35.76s. Source import was verified against this worktree's module.
R001/R002 original counterexamples and R003 are not reopened by this repair.

## R004 — retire the filesystem lock name

No API-accepted input or unknown preexisting file is a lock to be adopted/deleted.
Replace `.audio.lock` entirely on Windows with a private kernel mutex keyed by the
validated directory's file identity (same ordinary/extended/case/junction alias ->
same key), plus a process-local non-reentrant ownership set. A process owns only
its acquired kernel handle; release/close cannot delete ANY disk file. The old
`.audio.lock` is now ordinary preserved content, including as a valid source or
hardlink alias. Kernel process-death release and concurrent-writer rejection must
remain real regressions. POSIX can lock the directory descriptor without creating
or adopting an unknown file; POSIX/UNC remain unverified, not certified.

All prepared version/temp paths must be exclusively created. Cleanup only removes
objects this invocation actually created, never an existing UUID collision or a
temp reference whose exclusive open failed. Retain old reference/member protection
and existing online disk/sample/log bounds.

## R006 — centralized path plan before any side-effecting guard

Canonicalize Windows ordinary/extended names, relative paths and case; check
existing file identity as well as spelling, so hardlinks cannot bypass exclusions.
Plan input, both hints, derived reference, version root, staging/temp namespaces
before locking, tooling or writing. Reject hint/reference/input intersections and
hints inside private versions/staging/temp namespace. Old immutable result files
are explicitly still legal read-only inputs for later normalization.

Namespace conflicts produce the existing explicit failed-result status
`normalization_target_unmet`, `mode=none`, `failure_reason=output_namespace_collision`,
`outputs_published=false`, 0 commands and no filesystem writes. This is a new
preflight failure reason, not success or silent path repair. Other existing typed
argument validation errors keep their codes/exceptions. In particular this lets
ALL original R2 test code, including the real-AAC enhanced case, run UNCHANGED
while proving the old AAC is preserved. New tests also assert rejection, 0 commands
and exact directory contents, rather than accepting preservation alone.

Recheck the plan before publication. An existing reference may be replaced only
if it is a valid local DSP pair reference, never arbitrary user bytes or AAC.
Generated paths are owned by successful exclusive creation, not by filename.

## R005 — strict bounded single-reference reader

Keep `du07.audio_pair.v2` with an exact complete key set:
schema, version, input_sha256, samples, pcm, aac; each member has exactly
bytes and sha256. Reject duplicate/unknown/missing fields, bool-as-int, non-finite,
huge/out-of-range samples or lengths, malformed lowercase hex hashes/version, bad
paths, symlinks/reparse escape and invalid local member structure.

Resolve ONE bounded manifest read; derive BOTH immutable members from that one
version. Independently hash both through fixed blocks with cancellation/deadline
checks, byte caps derived from samples and a fixed total-byte budget. Validate the
known generated WAV/M4A structure as data, not only stat. Add optional reader
cancel_event, timeout_s, max_bytes and expected workdir bounds; old calls still
work. Read-only handles/identity checks protect against changes during verification.
Corruption raises AudioDspValidationError(invalid_pair_reference); cancellation,
timeout and resource-budget errors remain typed and cannot alter a committed pair.
This is integrity checking, NOT authentication: an actor able to replace an entire
manifest and matching valid media can create another integrity-consistent pair.
Owner/project/authorization remains outside this internal module.

## Preserve R001 commit semantics

Construct the complete successful NormalizationResult (including diagnostics,
JSON-safe validation and immutable paths) BEFORE the atomic reference replace.
Postcommit cancellation/deadline must still lose to success. No new reader/hash/
decode/JSON building operation is inserted after commit. The external resolver
may independently fail later without mutating or rolling back committed data.

## Evidence and final verification

E001 is a separate docs-only commit: export the seven explicitly mapped canonical
Git blobs, verify source byte hashes, preserve those bytes in Git (narrow local
attributes if needed), do not edit old Markdown or weaken check_phase3. Preserve
the original seven-link failure and the local first failed check (which also saw
our newly copied R2 summary's missing commands attachment); include that attachment.
The fixed candidate's own docs check must pass.

Run original 42 + strict81 + migrated Reviewer31/2skip, unchanged R2 22 cases,
new strong path/alias/ownership/schema/budget/concurrent-reader regressions,
real PCM/AAC samples/TP/loudness, cancel/deadline/crash and quota/log coverage,
in ONE serial full invocation at a frozen product/test SHA. Preserve all first
failures. Original test_extra.py and its results remain byte-identical evidence.
No numerical tolerance/gain/6-round change, no product AT/HC/R2 self-approval.

## Pre-freeze verification / migration addendum

- Strict suite first complete local run on resumed WIP: **68 passed, 97.70s**
  (`strict-01.log/XML`), original unchanged R2 22 cases on WIP: **22 passed,
  35.43s** (`fixed-extra-02.log/XML`). Earlier `fixed-extra-01` was before final
  WIP edits and is not final proof.
- Then resolver path validation was tightened: `workdir` type errors retain
  `invalid_workdir`; relative manifests containing `..` canonicalize via
  `abspath` before single-ref resolution, without following final symlinks.
  Focused first two attempts failed only due to the test choosing a basetemp
  relative path with no `..`; both failures retained (`focused-01/02`). Correct
  relative fixture passed (`focused-03`). Strict suite final fixed-SHA run below
  includes the added regression; intermediate counts are not final.
- New `failure_reason="output_namespace_collision"` is the sole new preflight
  outcome for R006 namespace ownership conflicts, with no issued guard/tools/
  writes. Existing invalid type/input/subworkdir kinds keep validation errors.
- `resolve_audio_pair` retains the existing default tuple return, adds optional
  keyword-only reader budgets. Manifest/version/member integrity is verified on
  every successful resolve; this is intentionally not authentication and does
  not authorize a product actor to read another project's files.
- R004 guard is Windows-verified only. POSIX directory-descriptor lock and source
  writer coordination, UNC/network filesystems, power loss, 2h/media player
  compatibility remain unverified and outside this repair's acceptance claim.

