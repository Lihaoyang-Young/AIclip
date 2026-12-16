# Real exception classification at fixed c7a01

`trace_failures.py` reran EXACTLY the prior root's 34 failed nodes with fresh
same-length basetemp. Result: 34 failed, 92.33s. It wraps actual service
boundaries to print exceptions before their existing public translation,
then re-raises unchanged. No tests/assertions/FS functions were replaced.

All 34 nodes are enumerated in `classification-34.json`; raw original chains
are in `trace34-first.log`, input argv in the trace JSON and result in XML.

| Finding | Nodes | Severity | Actual original cause / location at c7a01 |
| --- | --- | --- | --- |
| CALLER-LP-01 | 3 backup/migration tests | High | `sqlite3.OperationalError: unable to open database file` at `server/database.py:532 sqlite3.connect(temporary)`, chained to MigrationError. The long unique backup temporary path is passed through the legacy Windows namespace. |
| CALLER-LP-02 | 25 old workflow tests | High | Worker selection calls `Workspace.prepare_edit -> AnalysisService._analyze -> core.analyzer.analyze -> build_proxy`; `core/analyzer.py:133` raises `RuntimeError: ...没有输出文件` at `output.is_file()/stat()` after a successful FFmpeg invocation. 26 actual handler exception chains because one test has another attempt. |
| CALLER-LP-03 | 6 proxy/concurrency/recovery tests | High | `server/assets.py:621` raises `RuntimeError("proxy staging empty")` after FFmpeg generation/decode. It is chained to ServiceError(proxy_failed). Concurrent requests produce 10 actual service exception chains, not six independent test nodes. |

`native-vs-ordinary.json` independently inspects the same failed attempt's
files. For the selection `proxy_video_01.mp4`, ordinary `Path.is_file()` is
False, while the extended operand finds an actual 20,951-byte file. An
assessment proxy in the same test is visible through both forms. This explains
why assessment can succeed and selection fail; it is not a provider/model
failure and the output is not actually absent.

## Red tests before production changes

`red-callers-01.{log,xml}`: 5 failed. They cover long backup target/recovery,
deep database initialization, failure preservation, analysis real proxy and
browser proxy/owner/failure recovery. Initial fix: all 5 passed in 6.02s.
Additional independent pure path vectors/invalid names/shared exception and
post-real-copy backup interruption tests bring the combined targeted run to
53 passed / 3 pre-existing platform/privilege skips (12.60s).

## Frozen implementation increment

Extract the c7a01 local adapter to dependency-free `core/filesystem.py`.
This avoids the `storage -> cache -> database -> storage` import cycle.
`storage._io_path/_comparison_path` remain aliases, not changed publication
semantics. SQLite mkdir/connect/backup replace/cleanup use the same I/O policy.

Analysis proxy checks/readback/JSON, staged copies, cache hashing, browser
lock/staging/cache/media response, render/ASR internal files and artifact
checks/download use the shared adapter. Temporary-directory parents request
extended syntax even when the parent is short: their generated children may
cross MAX_PATH. No roots, filenames, schemas, models or SQL migration texts
are shortened/replaced. FFmpeg arguments/filter syntax are not rewritten:
the actual FFmpeg build already produces/decodes the long names.

Artifact containment still resolves symlinks first, then normalizes only
equivalent Windows namespace prefixes before the existing relative-to check.
No permission check, immutable hard-link, lease/CAS/fencing or authorization
was bypassed. Final full-root matrices are required; targeted green is not
accepted as the completed recovery.
