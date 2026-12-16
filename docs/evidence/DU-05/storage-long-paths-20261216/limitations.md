# Remaining limitations (Developer findings, not independent review)

All paths/outputs below are from synthetic local tests. Severity describes
impact if this path shape is used, not a claim of DU acceptance.

| ID | Severity | Location / reproduction | Observed impact / next verification |
| --- | --- | --- | --- |
| STORAGE-LP-01 | High | `server/database.py:532`, current root JUnit: 3 backup/migration tests; also both long-root storage runs | `sqlite3.OperationalError: unable to open database file` before storage code; backup/migration blocked by raw backup path. Default DU02 backup test passes. Outside authorized product edit; needs separate scoped repair and migration/rollback regression. |
| STORAGE-LP-02 | High | 25 old failed workflow nodes in `previous-43-comparison-02.md`; reproduce `run_checks.py du03` | Selection/workflow failures including generic `internal_error`; default-root all 49 tests pass. Raw cause NOT confirmed per-node; do not equate all with the original pending-file open. Needs independent diagnostic/repair. |
| STORAGE-LP-03 | High | 6 proxy cases in current root XML / per-node comparison | API returns 503 `proxy_failed`, including concurrency/recovery cases. Unchanged AssetService uses raw staging/lock/FFmpeg/cache I/O; which exact boundary fails is NOT yet established by a raw traceback. Needs separate scoped diagnosis; not repaired here. |
| STORAGE-LP-04 | High | First, deeper `official-20261216-101707-48bfe312` run | Upload publication succeeds but media verification returns 410 / job `media_missing`. Storage adapter does not change returned logical paths or every consumer in the app. Preserved failure, not hidden by final comparable-length-root checks. |
| STORAGE-LP-05 | Verification gap | Two actual symlink tests, WinError 1314 | Account cannot create directory symlinks. Real Windows junction outside/inside checks pass; this does not turn symlink skips into passes. |
| STORAGE-LP-06 | Verification gap | POSIX host and real UNC share | POSIX-specific test skipped on Windows; UNC transformation vectors pass without contacting a share. Real UNC filesystem/permissions and POSIX runtime unexecuted. |

`remaining-io-observer-01.log` reruns one selection and one proxy failure with
a read-only OSError trace observer, using a fresh same-length long basetemp.
Both assertions still fail, but the observer printed no matching OSError.
It is inconclusive: NOT evidence that no filesystem/path issue exists.
No formal tests, exceptions, assertions or filesystem behavior were patched.

Full root pytest was executed once on the final product/test bytes. It is
NOT green. Frontend/build/E2E, paid real Qwen/ASR, server deployment, human
review and independent Reviewer were not executed by this storage task.
Other Developer's subtitle/history High findings were not modified.
