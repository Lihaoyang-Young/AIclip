# Caller recovery contract increment (before diagnosis/fix)

Fixed review boundary: c7a01c49eb21ad1aa15df72a172f84c3ca83538e.
Continue on fix/phase3-recovery-diagnostics-20261216, same recovery worktree.
Do not rewrite c7a01 or old evidence. Independent c7a01 Reviewer is external.

## Scope / pending classification

The c7a01 root run has 34 failures: 3 SQLite backup/migration, 6 proxy,
25 old workflow cases. The original 43 comparison remains 18 green/25 red.
Generic internal_error/proxy_failed is not sufficient root-cause evidence.
First rerun all 34 with diagnostic-only exception wrappers around the actual
worker handlers, backup service and proxy service, printing original chains
before normal error handling. Formal tests/assertions are unchanged.

Only after real traces identify boundaries, add red regression tests before
production edits. Allowed scope is necessary DU02/03/04 accumulated I/O
callers/helpers, not unrelated timeline/subtitle/DSP/effect behavior.

## Preserved invariants

- Keep roots, storage keys, file layout, logical returned paths and data schema.
- No Windows registry, privilege/system changes, dependencies or global
  filesystem monkeypatch. A shared pure I/O helper may avoid circular imports.
- Windows extended drive/UNC operands and already-prefixed operands; POSIX
  unchanged. Do not weaken logical containment, owner checks or immutable link.
- SQLite consistent WAL backup verifies integrity before atomic replacement;
  backup failure aborts migration, preserves source/older backups, cleans own
  pending. Restoring an actual backup must work.
- Proxy lock/cache hash/size/full FFmpeg decode and stale/live producer fencing
  remain enforced; failed new work must not damage old successful media.
- Any FFmpeg path adaptation is limited to path operands, NOT filter syntax,
  URLs, flags, containment or arbitrary user/model input.
- Red tests include real deep targets (>300), same/even longer basetemp,
  failures/cleanup/old bytes, path vectors/invalid input, cross-user boundaries,
  shared exception behavior, actual FFmpeg generation plus full decode.

## Completion conditions

Run the same complete root collection on default temp and independent fresh
original-length AND longer basetemp. Do not reuse/delete old roots. No timeout,
path assertion or other test weakening to manufacture green.
Record every first failure, raw causes, per-node 34 classification, original
43 comparison, exact commands/actual values and new fixed SHA/clean state.
Any remaining failure needs finding ID, actual original exception and minimal
reproduction, not a generic API error or unverified same-cause assertion.
No private inputs, dotenv/key, paid Provider, E2E dev server, other worktrees,
DU09/10, subagents, remote push/PR/merge/deploy. Human/Reviewer unexecuted.
