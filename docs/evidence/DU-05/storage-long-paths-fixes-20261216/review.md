# Review handoff — PENDING

Role: Storage Developer repair collaborator, not independent Reviewer.
Scope: SR-STOR-01 (Medium) and SR-STOR-02 (Low), against fixed c7a01.

The original independent review remains NOT APPROVED. Its original report,
tests, raw failures and directory are read-only. The Developer reran its
unmodified Unicode test file against this checkout, not its production code.

## Change locations / verification intent

- `server/storage.py::_io_path`: UTF-16 code-unit count at the existing 248
  boundary, with surrogatepass preserving Windows filename representability.
  No catch-and-ignore, I/O mocking success, temporary-name shortening or
  reduced fixture length.
- `_io_path` docstring: distinguish a short absolute form from a long relative
  operand. Necessary internal absolutization is explicit. No claim of public
  prefix leakage; original return contracts remain unchanged.
- `tests/p3/test_storage_unicode_paths.py`: real astral metadata/immutable
  publication, creation of absent parents, idempotence/conflict, preservation
  on failure, pending cleanup, native NTFS preflight, exact drive/UNC UTF-16
  vectors, actual long-relative writes and original return semantics.
- Original 36 storage cases and other formal test files are unchanged.

See summary.md, results.json and stage-specific raw logs/XML/JSON for executed
Developer results and first red. Check committed input hashes before reruns.
The code/test commit is identified by `results.json.tested_product_commit`;
the final evidence commit changes only evidence and retains those input bytes.

## Independent new Reviewer checklist (NOT executed here)

Read original report/raw Unicode failures and this increment contract; inspect
the full baseline-to-target diff, not only the Developer summary. Repeat the
original two Unicode cases and new regressions from a fresh NTFS basetemp,
verify old-file and cleanup assertions, inspect ASCII/prefix/UNC syntax
compatibility, original key/containment/race/error regressions and original
DU02/official/DU03 results. Actual UNC share and POSIX are still unexecuted.

The main session will arrange a new independent Reviewer. No subagent was
spawned by this collaborator. This document is NOT R2 and signs off neither
the storage candidate nor DU05. HC-04 through HC-08 remain deferred/unpassed.
STORAGE-LP-01/02/03/04 are separate unresolved followups; narrow green results
cannot supersede the historical 34 full-root failures.
