# DU05 resumed independent R2

Fixed candidate `4180285ed15f71de72684827aa22ce0e1317ad76`.
**NOT APPROVED.** [Full review](review.md).

- New [DU05-R2-F02 High](finding-F02.md): a legally detached video receives
  recovered ASR subtitles with no parent group; linked move/delete leaves
  wrong-time/orphan cues. Actual export/VTT/RGB/full decode confirms.
- Original six F01 repros now pass, but E6/F01 is not closed overall.
- Default root255 passed +9 subtests; own short-name control255 passed +9.
  **Long root141 failed /114 passed +9** remains a separate cumulative blocker.
- Own web81/typecheck/build, OpenAPI/generated/docs, official19E2E, extra real
  browser stale-snapshot/draft and API concurrency/authorization tests pass.
- Seven own fresh root FFmpeg outputs audited, separate from Developer media.
  Extra complex-recovery failure rolls back waiting proposals/docs/history/
  project exactly; successful retry fences stale approval.

Only evidence/runtime written; no product/formal-test edits, commit, push,
paid Provider, private media, public deployment or HC signature. HC04–08
deferred/not passed; DU05 not complete. Developer must supply a new fixed repair
SHA for re-review. All first failed Reviewer fixtures/commands remain recorded.
