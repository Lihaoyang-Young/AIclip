# Preserved first runs and follow-up policy

`red-01.log`: before production edit, 17 failed / 11 passed / 2 skipped.
Deep mkdir and temporary-only crossing cases fail on Windows; 4 malformed
non-clean keys reveal PurePosixPath normalization before validation.

After the initial storage-only edit:
- storage-20261216-101631-51c3b48b: new tests 36 passed / 3 skipped;
  existing DU02 backup case fails BEFORE storage calls, in
  `server/database.py:532 sqlite3.connect(temporary)`. Its timestamped backup
  basename exceeds Windows native-path limits in this deeper basetemp.
- official-20261216-101707-48bfe312: both uploads now publish, but subsequent
  raw-path consumer validation fails (`410 media_missing`, worker
  `failed/media_missing`). The leaf is longer than original length-check-02.
  These are broader unadapted consumer I/O limits, NOT repaired by this scope.

Do not edit database/assets/cache/worker to hide this, or discard these logs.
Final comparable-root checks use a fresh 15-character `length-<8hex>` leaf,
the EXACT length of original `length-check-02`, in the same worktree and
`runtime/du05-review-r2` parent (not a shorter storage root). New storage tests
still exercise logical targets above 300 regardless of basetemp.

Actual Windows symlink creation is denied by WinError 1314 (two skips).
Additional real junction inside/outside-container tests both pass without
elevation or OS configuration changes; they are not called symlink passes.
POSIX-host behavior is not executed on this Windows host.
