# Storage long-path recovery: frozen contract

Frozen before adding/running the red tests, 2026-12-16.
Baseline: `5fbdd26774ea6bf8f42df3e1059464762c1ad30e`.
Worktree: `AIclip-recovery-diagnostics-20261216`; no other worktree is writable.

## Scope and authority

Read AGENTS, PROJECT_PLAN, ROADMAP, DU-05, PRD R004/R006/R014,
ARCHITECTURE C-02/C-07, ACCEPTANCE G-01..08 and related RTM rows.
HC-03 is passed; HC-04/05 remain deferred/not passed under the recorded
DU05..08 recovery exception. This repair is not DU-05/R2 acceptance.

The two official upload cases pass with default tmp_path but fail in the
long review tree at `AtomicFileStore.publish`'s exclusive pending-file open.
The existing recovery-diagnostics logs are immutable input evidence. The old
root-pytest-2 has 43 failures; identical causes are NOT assumed for all 43.

## Unchanged public behavior

- Preserve configured roots, relative POSIX storage keys, target layout and
  logical returned Paths. No registry changes, dependencies or global patching.
- `atomic_write_bytes` replaces internal metadata only after fsync/readback;
  failure before replace preserves the previous bytes and removes own staging.
- `AtomicFileStore` publishes via `os.link`, NEVER replacement. Same content
  returns `(path, False)`; a conflicting immutable target raises `OSError`.
  Concurrent different publishers have exactly one winner. Failure cleans only
  its own pending file, never the prior target.
- Invalid/absolute/traversing/backslash/NUL/drive/ADS/non-clean keys raise
  `ValueError` before writing. Existing clean keys are unchanged. Static
  symlinks outside the root are rejected, in-root aliases remain permitted.
  This does not promise resistance to hostile concurrent filesystem reparenting.
- Hash, size, interrupted stream, bad stream type, readback and link failures
  remain errors, not successful publication.

## Filesystem policy

Windows: a local helper converts absolute filesystem operands to extended
drive or UNC syntax when needed, preserving already extended paths.
Use one policy for mkdir, exclusive open, readback/hash, stat, replace/link and
unlink/cleanup. Logical containment still uses `_comparison_path`.
Short unprefixed operands may remain unchanged (directory-safe boundary 248
characters), preserving current short-path behavior and exception injection.
Handle targets AND temporary names beyond 260; shortening names alone is not
a fix. Native per-component/filesystem limits still apply.

POSIX: no Windows prefix conversion or changed semantics; continue directory
fsync, atomic metadata replace and immutable hard-link publication.

## Frozen checks

New portable tests independently create/inspect extended paths on Windows
(no production helper used to manufacture passing assertions). Exercise target
paths over 300, temp-only crossings, already extended roots, idempotence,
conflict, concurrent publication, readback/replace/link/stream failures and
cleanup preserving previous content. Negative key and static symlink tests
must run; unavailable OS symlink permission must be explicitly reported.
Helper drive/UNC/prefix vectors must be checked without network shares.

Preserve red logs before production changes. Then rerun the two untouched
official tests with a unique long basetemp, storage tests, complete DU-03 asset
and workflow files, and (resources permitting) root pytest in another unique
long basetemp. Never reuse pytest basetemp or erase previous failures.
No E2E servers, private media, credentials or paid providers. Record every
failure/skip and unrun item. Independent Reviewer is not executed by Developer.
