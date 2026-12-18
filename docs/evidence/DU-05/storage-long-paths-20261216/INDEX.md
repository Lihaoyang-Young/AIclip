# Evidence index

- `contract.md`: frozen before the first red tests/product edit.
- `design.md`: local adapter, immutable publication and compatibility rationale.
- `inputs-manifest.json`: hashes of the three observed untouched diagnostic
  inputs, old original R2 root log and fixed/local Git references.
- `red-01.log`: first red result, 17 failures.
- `default-storage-01.{log,xml}`: 37 passed / 3 skipped.
- `default-du03-01.{log,xml}`: complete two files, 49 passed.
- `official-20261216-102004-fce9230d.{log,xml,json}`: formal unchanged official
  cases, fresh original-length long basetemp, 2 passed.
- `storage-20261216-102004-ec597d2f.{log,xml,json}`: 36 new checks passed,
  3 skipped, existing unrelated SQLite backup failure preserved.
- `du03-20261216-101922-590b797f.{log,xml,json}`: long root, 23 passed / 26 failed.
- `root-20261216-101922-41eb9368.{log,xml,json}`: full root, 243 passed /
  34 failed / 3 skipped, plus 9 successful subtests.
- `previous-43-comparison-02.{md,json}`: VALID per-node comparison of all 43;
  18 now pass, 25 still fail, 9 additional current failures.
- `previous-43-comparison.{md,json}`: INVALID first parser attempt (0 old
  nodes due CRLF handling). Preserved for transparency; MUST NOT be used as
  a successful comparison. Parser now handles CRLF/BOM and refuses zero nodes.
- First deeper timestamped `official` and `storage` reports: preserved failures,
  detailed in `followup-01.md`. Not superseded/deleted by the comparable run.
- `remaining-io-observer-01.log`: inconclusive exception-observer diagnostic;
  not a formal green run (see limitations).
- `run_checks.py`, `compare_failures.py`, `observe_io_errors.py`: reproduction
  and diagnostic scripts. Always use fresh basetemp; runner uses UUID and
  exclusive report/log files, records exact argv/cwd/platform and file hashes.
- `commands.log`, `summary.md`, `limitations.md`, `review.md`, `human.md`:
  commands, results, unresolved scope and explicitly unexecuted gates.

No media blobs are embedded. Actual FFmpeg outputs remain in unique ignored
runtime/default-pytest directories; reports contain synthetic test assertions.
