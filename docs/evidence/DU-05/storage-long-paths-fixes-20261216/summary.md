# Storage review repairs — Developer verified, independent review PENDING

Baseline: `c7a01c49eb21ad1aa15df72a172f84c3ca83538e` (NOT APPROVED).
Tested product/test commit: `710d8b0da12f1f4a7d04d9489d38a568830fec39`.
Branch: `fix/phase3-storage-longpaths-review-20261216`.
Windows 11 build 26300, Python 3.13.14, existing DU05 venv.
Final evidence commit follows the tested commit and changes only this evidence
directory; product/test SHA-256 values are recorded in every final run JSON.

## Implemented

- **SR-STOR-01 Medium:** `_io_path` uses UTF-16 code units at the existing 248
  boundary (`surrogatepass` avoids changing Windows filename representability).
  Actual NTFS astral metadata and immutable writes now succeed. No exception
  suppression, shortened fixture/staging name or fake filesystem success.
- **SR-STOR-02 Low:** explicitly retain necessary internal absolutization of
  long relative operands. Short absolute forms retain their input operands;
  metadata still returns the caller's relative Path, immutable publication
  retains its existing resolved-root return. This was a helper documentation
  discrepancy, **not** a public prefix-leak finding.
- Added 17 tests without changing any original storage/DU02/DU03 test.
  Original containment, failure safety, key validation, prefix/UNC/ASCII
  transformation and immutable publication behavior are unchanged.

## First red and final actual results

All tests below were run by this Developer, not by a new independent Reviewer.
Each run has unique untouched `.log`, `.xml` and `.json` files with full argv,
cwd, HEAD, input hashes, paths, counts, return code and duration.

| Run (filename prefix) | Before fix | Final | Final pytest seconds |
| --- | --- | --- | --- |
| `reviewer-unicode` (original read-only Reviewer file) | 2 failed | 2 passed | 1.97 |
| `unicode-relative` (new product regressions) | 10 failed / 7 passed | 17 passed | 2.24 |
| `storage` (original 36 passing storage cases + DU02 storage/backup) | not rerun pre-fix | 37 passed / 3 skipped | 3.74 |
| `du02` (entire original file) | not rerun pre-fix | 13 passed | 21.07 |
| `official` (two original official cases, exact comparable basetemp) | not rerun pre-fix | 2 passed | 6.54 |
| `du03` (original test_du03.py + test_du03_workflow.py) | not rerun pre-fix | 49 passed | 191.03 |

These selections overlap; do not sum them into a distinct-test total.
Three storage skips: two real directory-symlink tests lack privilege
(WinError 1314); one needs a POSIX host. Real inside/outside Windows junction
tests pass. Four API-related runs each report the existing Starlette/httpx
deprecation warning; no dependency was changed to hide it.

The original two astral cases keep the **same 238 Python-character /
288 UTF-16-unit target**, 228/278-unit root, 136-unit single component
(below NTFS's 255), and 109-character basetemp as the Reviewer. Native
preflight mkdir/write/read succeeds before both baseline WinError 3 failures
at storage mkdir. The new tests separately cover a not-yet-created root,
same target lengths, 176-unit component, replacement, idempotence/conflict,
bad hash, injected replace/link failure, old-file retention and zero pending
files. Exact astral drive/UNC helper vectors cover 247/248/249/259/260/301
units; UNC vectors are **not** real share I/O.

Long relative target = 317 Python characters, absolute operand = 419 UTF-16
units in the recorded run. Real metadata and immutable writes/readback pass;
metadata return remains relative, immutable return remains resolved absolute.
The official basetemp is exactly **116 characters**, matching the earlier
successful comparable run, not claiming the deeper failing root is repaired.

`results.json` independently verifies original raw log/XML hashes and final
source/test hashes and records 15 tiny synthetic `.dat` artifacts from only
the explicitly registered Unicode/relative temp roots. Original red Reviewer
artifacts are still `old`, `old`; final Reviewer artifacts are `new`, `old`,
`new`. All registered Unicode roots have zero `.tmp-`/`.pending-` leftovers.
No private media or long encoded payloads are embedded.

The initial runner printed a GBK UnicodeEncodeError **after successfully
writing both first-red report sets**. Those raw reports are intact. Only
runner stdout was corrected to UTF-8; no test assertion/fixture changed.
The 10 first-red new-test failures are expected product defects (two real
mkdir failures and eight helper boundary failures), not test defects.

## Evidence and reproduction

From this worktree, using the explicitly supplied Python:

```powershell
& 'C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du05\.venv\Scripts\python.exe' docs/evidence/DU-05/storage-long-paths-fixes-20261216/run_checks.py final reviewer-unicode unicode-relative storage du02 official du03
```

The runner creates new UUID temp directories/log names and does not reuse
pytest basetemp. It disables cache/bytecode writes when importing the original
Reviewer's file; the source hash remains `04b0e522a40deba70cb341bb0c6f5fee8b96073174e2e1142679ce32951bb118`.
Use `results.json`, stage JSONs and `sha256-final.json` for the final manifest.
`sha256.json` is the earlier collection snapshot; its listed bytes are retained.
See `commands.log`, `commands-final.log`, `contract-delta.md`, `review.md`
and `human.md` for scope, exact commands and unpassed gates.

## Still unresolved / not run

- Historical c7a01 full-root **243 passed / 34 failed / 3 skipped** remains
  unresolved evidence, NOT overwritten or reclassified.
- STORAGE-LP-01 (SQLite backup), LP-02/03 (workflow/proxy) and LP-04 (raw media
  consumers) are separate followups. `database.py`, `assets.py`,
  `artifacts.py` and proxy code are untouched.
- Full-root/deeper workflow/proxy reruns, original Reviewer's separate 60-case
  suite, actual POSIX/UNC share, frontend/browser/E2E, deployed server, real
  paid model and human creative/UI review were not performed in this repair.
  Existing formal DU03 tests use synthetic media, real FFmpeg and a local
  provider fixture; they do not establish real paid-provider acceptance.
- Original Reviewer's 59 passed / 1 failed independent suite and 2 Unicode
  failures remain read-only history. Its long-relative equality assertion was
  based on the old docstring; it is not silently edited or claimed passed.
  The selected corrected contract has new actual long-relative I/O tests.
- Independent **new Reviewer has not run**. No R2, DU05, HC or phase completion.
  Latest recorded HC approval is HC03; HC04--08 remain deferred/unpassed.
- No push/PR/merge/deploy, remote/main mutation, agents, old `.env`/key/private
  media access, new paid provider, system setting change or user port 18004.
