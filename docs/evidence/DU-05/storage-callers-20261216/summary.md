# Caller-chain long-path recovery candidate

**Local cumulative matrix: no failures in default, original-length or deeper
root. Independent caller review, R2 and HC/DU05 approval are NOT claimed.**

Baseline c7a01c49eb21ad1aa15df72a172f84c3ca83538e remains unchanged.
Saved caller checkpoint: 2e05350ba8cd5ec8b81c5e0aaa9267042e9b1ee5.
Authorized Unicode input67ee8f3 integrated by semantic conflict resolution in
002a4df9a02d8799cf01faf3b29192c6b5e632d8. Final delivered source/evidence
commits are bound by `delivery.json` after committing these tested bytes.

## Actual final full-root results

All commands used the installed repository Python, Windows11 / Python3.13.14,
FFmpeg 2026-10-22-git-bf0e831606 full Gyan build. No dependency/system changes.
Same pytest root collection: **317 case nodes, plus 9 successful subtests**.
JUnit declares326 including subtests; three environment skips are not passes.

| Mode / report basename | Actual pytest result | pytest seconds |
| --- | --- | --- |
| default-20261216-114844-c5467d | 314 passed / 3 skipped / 9 subtests passed | 539.83 |
| long-20261216-114844-91bda4 | 314 passed / 3 skipped / 9 subtests passed | 534.05 |
| deeper-20261216-114844-4ea492 | 314 passed / 3 skipped / 9 subtests passed | 534.50 |

Equal root: `runtime/du05-review-r2/length-147006fe` (15-char leaf, exact
original diagnostic length). Deeper root:
`runtime/du05-review-r2/length-1da344d1-deeper-than-first-a6cebaedca11`
(46-char leaf, +31). Default used a new pytest numbered temp directory.
No old basetemp was reused/deleted, no root/path assertion/timeout shortened
to manufacture a product pass. Results are offline/local regression, not real
paid Provider or deployed-server acceptance and not performance targets.

`matrix-audit-20261216-120252-283ef9.json` proves identical full collection,
same final product+ALL test bytes in all three runs, zero failure/error and
per-node results. **Every original43 and every c7a01-34 failed node passes in
all three roots.** The historical18-green/25-red/new9-red report is untouched.
`final-byte-verification.json` rechecks run hashes and original diagnostic bytes.

## Root causes and repair scope

Actual baseline34 were reproduced with original exceptions before normal
worker/API translation: 3 SQLite backup temporary opens, 25 selection analysis
proxy output checks, 6 browser proxy staging checks. Native inspection found
actual20951-byte analysis output while ordinary is_file falsely said missing.
Further first failed matrices exposed CreateProcess WinError267, FFmpeg
extended-manifest URL joining, raw test-consumer I/O and a legacy publish
event's prefix-mismatched relative_to. All first failures/traces are preserved.

Shared pure `core/filesystem.py` separates I/O from logical comparisons,
measures Windows UTF16 units with surrogatepass and retains long-relative
logical returns. `storage._io_path/_comparison_path` are compatible aliases.
No immutable replacement fallback: publication still uses hard links.

Caller changes are limited to:
- SQLite mkdir/connect, WAL-aware verified backup replace/cleanup;
- analysis proxy/data URI/JSON and staged source/music I/O;
- browser source/cache/lock/staging/hash/download I/O;
- actual artifact validation/publication/recovery/download;
- render/ASR metadata and temporary-directory I/O;
- FFmpeg typed absolute concat/subtitle operands without a long process cwd;
- containment-normalized logical event paths and tombstone file reclamation.

Changed product paths are listed in integration-scope.json and product-diff.patch:
core/{analyzer,editor,filesystem,pipeline,transcription,workspace}.py and
server/{analysis,app,artifacts,assets,cache,database,services,storage,timeline_render}.py.
No API/SQLite/IR/storage-key/target-format migration; no model, effect, audio
DSP or subtitle/history behavior change. Other Developer's worktrees untouched.
Shared editor/timeline-render diffs require normal contextual integration into
DU06, never whole-file ours/theirs replacement.

## Strong tests and fixture transparency

20 new caller cases exercise real deep SQLite recovery, prior backup/source
retention after interrupted real snapshot, exact shared I/O exception,
>300-char analysis/browser/timeline output, owner refusal, cache/failure
retention, full FFmpeg decode, quoted subtitle filenames, native orphan
reclamation and live producer preservation. Integrated17 Unicode/relative
tests preserve the Reviewer's exact238/288 vector on default roots.

Seven existing test modules need local native I/O observation for their
restore/corruption/glob/cache fixtures; production roots are NOT prefixed or
shortened by those test helpers. In deeper roots the same Unicode tmp_path
constructs a LONGER valid target (>=238 chars, >=288 UTF16 units, same50-unit
astral gap and component limit), not a shorter substitute.
`fixture-assertions-final-02.json` enumerates every assertion change:
five modules keep identical assertion AST; proxy has one exact same-parent
namespace-equivalence normalization; Unicode adjusts fixture preconditions
for longer roots and adds a minimum-strength assertion. No tests removed,
renamed, weakened on expected product values, or skipped to hide failures.

## Preserved limitations / gates

- Two actual directory-symlink cases skip: account lacks privilege (WinError1314).
  Actual Windows junction inward/outward checks pass; not called symlink passes.
- POSIX-only identity case skips on Windows. Real POSIX host / UNC share unrun;
  pure path/UNC vectors run. No hostile concurrent filesystem-reparenting
  guarantee or whole-machine arbitrary native-cwd support is claimed.
- Independent review of THIS merged caller candidate not executed. Older
  storage reviews/input artifacts are not approval of this larger diff.
- No frontend/browser E2E, UI/creative quality, real paid Qwen/ASR, deployed
  server, or Human checkpoint executed by this task. Existing Python
  test_e2e is Core/real-FFmpeg regression, not browser/dev-server E2E.
- HC-04/05 deferred/not passed; no DU05/R2 or phase-complete declaration.

All evidence remains local; no push/PR/main merge/public deployment, credentials,
private media, new paid provider call, registry/privilege change or subagent.
