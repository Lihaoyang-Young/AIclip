# Archive verification

- Fixed product/tests SHA: `163a5031da54806b245a981f00817168b1c24e8c`.
- Main evidence commit before this note: `a9efb1108994b9c914e8a476da35a40bddb14a56`.
- Post-commit audit: 28 evidence files exact bytes in Git, 854 Git text LF
  normalization only, 0 unexplained changes; local bytes match `evidence-hashes.json`.
  Details in `git-blob-hashes.json`.
- Seven canonical E001 attachment blobs match map SHA256/length in both worktree
  and Git (`0f9d0e7`), original Reviewer Markdown unchanged.
- Product/test diff `163a503..HEAD` empty; final run `245 passed / 2 skipped`
  (`677.74s`) remains at fixed SHA. No media/secrets/base64 committed. Synthetic
  media only in ignored runtime; not independent R2 or product acceptance.
