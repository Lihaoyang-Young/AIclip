# Archive verification

- Product/tests fixed SHA:
  `d7b6123b649088c85ee61be553bb4396b7ce45b4`.
- Main evidence commit: `ea310e80eea2343a46f3896ca587f5c17b621ed3`.
- Product/tests unchanged between these commits (`git diff d7b6123 HEAD -- server tests`
  empty). Working tree was clean after the main evidence commit.
- `evidence-hashes.json` records original local-run bytes. Repository attributes
  normalize text to LF. Actual post-commit audit found **28 exact-byte files /
  536 CRLF→LF-only files / 0 other changes**, fully listed in `git-blob-hashes.json`.
  Do not mistake expected text normalization for modified measurements or claim
  a local byte hash equals a normalized Git blob hash.
- Original copied Reviewer Python scripts are exact bytes both locally and in Git.
- No media, `.env`, secrets or long Base64 embedded. All 452 inventory media are
  synthetic and remain in the repair's ignored runtime only.
- Final fixed-SHA test result remains **154 passed / 2 privilege skips / 576.77s**.
  This archive-only verification does not add independent R2 or AT/HC approval.
