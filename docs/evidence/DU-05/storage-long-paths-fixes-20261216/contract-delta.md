# Storage review repair increment (registered before product edit)

Date: 2026-12-16. Baseline: `c7a01c49eb21ad1aa15df72a172f84c3ca83538e`.
Branch: `fix/phase3-storage-longpaths-review-20261216`.
Developer repair only; candidate c7a01 was NOT approved. HC remains deferred.
Latest recorded human approval is HC-03; this increment grants no DU approval.
Local main was read-only at `79b3396dd38b0ad91497bdeee76db0a9f2ccfb04`;
the expressly supplied candidate remains the baseline, without merge/fetch.

## SR-STOR-01 (Medium)

Count Windows operands in UTF-16 code units at the existing 248-unit
directory-safe boundary, not Python Unicode code points. Valid astral
components below NTFS's 255-unit component limit must get extended I/O
operands when necessary. No shortening of target or temporary names,
catch-and-ignore, filesystem success mock, or weakened original assertion.
Preserve failure atomicity, immutable conflict handling, cleanup, containment,
short paths, ASCII paths, existing extended prefixes and UNC conversion.

## SR-STOR-02 (Low)

Choose/document the already implemented behavior, without reducing real I/O:
short *absolute operands* and relative operands whose lexical absolute form
is short stay unchanged. A relative operand whose absolute UTF-16 length is
at least 248 is internally absolutized and prefixed. The public metadata
return is still the caller's Path; immutable publication keeps its existing
resolved-root return contract. This is not a public prefix-leak finding.
Containment and symlink resolution still belong to resolve(), not abspath().

## Verification / scope

Traceability: P3-R004/AT004 (root isolation and key/containment constraints),
P3-R006/AT006 (metadata and persistent storage failure safety),
P3-R007/AT007 (stable immutable media), P3-R014/AT014 (last success retained);
DU05 P3-R020--025 are not being reaccepted by this infrastructure increment.
Existing schema-v2/atomic-publication contracts remain unchanged. This scoped
evidence is a handoff supplement, not an update claiming RTM/ROADMAP completion.

First reproduce the original Reviewer's two real astral failures from its
read-only test file with unique logs and fresh temp paths. Then add real
astral metadata/immutable creation, replacement/idempotence, failed publish,
old-file preservation and cleanup tests; native mkdir/read/write preflight;
exact UTF-16 boundary vectors; real long-relative writes and return checks.
Rerun unchanged 36 storage cases + DU02 backup/storage regression, DU02,
the two official uploads at exactly the earlier 116-character basetemp
length, and the original two DU03 files. Record first failures and final
counts, hashes, argv, actual path lengths and unexecuted checks.

Only `server/storage.py`, storage test files and this evidence directory
may change. No API/DB schema, dependency, key format or model migration.
No old logs/fixtures deleted; no credentials, private media, paid provider,
user server/port 18004, push, remote operation, delegation or DU09/10 work.

STORAGE-LP-01 database backup, LP-02/03 workflow/proxy and LP-04 raw consumers
remain separate unfixed work. Historical c7a01 full-root 243 passed /
34 failed / 3 skipped is not a green result and will not be replaced by
these narrower checks. No R2, DU05 or Human approval is claimed.
