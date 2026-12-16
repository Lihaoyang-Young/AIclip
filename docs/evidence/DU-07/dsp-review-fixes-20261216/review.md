# DU07 DSP R2 handoff

Developer repair, **NOT independent review approval**.

- Original Reviewer session: `ses_d83645471ffeCuYhCV7dnhiPLQ`.
- Original target: `f3492b6af78f26bc59a1a1865d587ee0c8009c3c`.
- Fixed product/tests: see `target-commit.txt` (`d7b6123`).
- Review scope: DSP-R001, DSP-R002, DSP-R003, ordinary diagnostic buffer bound.
- Full unchanged original report/scripts/raw critical JSON/logs copied locally,
  with byte hashes in `original-review-copy-audit.json`.
- Independent R2 has **not run**. The original Reviewer must inspect fixed SHA,
  actual diff, `contract-v2.md`, original red logs, final raw commands/JSON/media
  basetemp and rerun strict vectors independently.

Required R2: no v1 destination reconstruction; pair-reference commit, second new
target lock, old current-reference lock/readonly failure, cancellation windows,
real worker exit before/after commit, restart orphan quota, snapshot input identity
and digest, online PCM/AAC caps, real source last-window handle fence, numeric
overflow types, original independent counterexamples including I06/I07 exact timing.

Formal 42 green alone cannot sign R2; neither Developer tests nor this handoff
substitute for the independent session. No DU07/AT030/AT031/HC07 approval claimed.
