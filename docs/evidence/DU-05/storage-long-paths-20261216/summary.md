# DU-05 storage long-path repair

Status: storage repair implemented and locally verified; DU-05/R2, HC-04 and
HC-05 remain unapproved. Independent Reviewer has not executed this review.

Baseline: `5fbdd26774ea6bf8f42df3e1059464762c1ad30e`
Branch: `fix/phase3-recovery-diagnostics-20261216`
Platform: Windows 11, Python 3.13.14, repository `.venv`.

## Change

`server/storage.py` now adapts only long Windows filesystem operands to the
extended drive/UNC namespace. The helper is applied consistently to directory
creation, temporary exclusive open, readback, hashing, immutable hard-link
publication, replacement and cleanup. Logical returned paths and root
containment comparison remain unchanged. POSIX keeps its previous operands and
semantics. Clean storage-key validation now rejects raw empty/dot path
components before `PurePosixPath` normalization.

`tests/p3/test_storage_long_paths.py` covers target paths over 300 characters,
temporary-only crossings, already-prefixed vectors, atomic write readback and
failure preservation, immutable idempotence/conflict, concurrent publication,
stream/hash/size/readback/link failures, key validation and junction
containment. Two ordinary Windows directory-symlink cases are recorded as
skipped because this account lacks symlink privilege (WinError 1314); actual
Windows junction inside/outside cases pass. POSIX-only behavior is unrun on
this Windows host.

## Results

- Red test before product edit: `17 failed, 11 passed, 2 skipped`.
- Storage plus DU-02 storage regression, default temp root:
  `37 passed, 3 skipped`.
- Same storage selection with a fresh long basetemp:
  `36 passed, 3 skipped`; the one DU-02 backup test fails in unchanged
  `server/database.py` before storage I/O because its backup SQLite path is
  beyond the Windows limit.
- Official long-basetemp uploads, fresh exact-length `length-<8hex>` roots:
  `2 passed` (`test_du03.py` upload/media and custom assessment workflow).
- Default-root `tests/p3/test_du03.py tests/p3/test_du03_workflow.py`:
  `49 passed`.
- Fresh long-root DU-03/workflow run: `23 passed, 26 failed`; this is retained
  evidence of unresolved workflow/consumer failures at that root. The generic
  `internal_error` failures have NOT been individually root-caused.
- Fresh long-root full pytest: `243 passed, 34 failed, 3 skipped`; comparison
  against the old root log finds 18 of the old 43 failed nodes now passing,
  25 still failing and 9 additional current failures. The per-node report is
  in `previous-43-comparison-02.md`; no blanket same-cause claim is made.

Raw commands, SHA-256 manifests, JUnit reports, preserved failures and
reproduction scripts are in this directory. No original tests, old logs or
old basetemp directories were overwritten. No dependencies, system settings,
registry, credentials, private media, paid provider, E2E server or remote
operation was used.

## Scope limits and handoff

See `limitations.md` for the 3 SQLite failures, 25 old workflow failures and
6 proxy failures in the current root run. These are not removed, weakened or
called successful. The original 43 results and current results use different
checkout-root lengths; per-node comparison is observational, not proof that
each changed status has the same cause.

The shared diagnostic directory contained THREE files at inspection, not the
four mentioned in the assignment. All three bytes/hash values are preserved
in `inputs-manifest.json`; no missing fourth file was invented or overwritten.
Local main was read-only at `79b3396dd38b0ad91497bdeee76db0a9f2ccfb04`;
the explicitly supplied recovery baseline remained fixed. No fetch/merge/push.

Directory-local `.gitattributes` preserves raw evidence bytes in Git rather
than letting Windows autocrlf normalize the logs/XML and invalidate hashes.
The three original diagnostic files themselves are unchanged. A full staged
whitespace check reports raw traceback whitespace/CRLF; artifacts are not
scrubbed to make it green. Product/test/script whitespace is checked separately.
