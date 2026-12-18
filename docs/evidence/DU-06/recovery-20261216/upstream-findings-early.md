# R2 early confirmed blocker (fixed 5fbdd26774ea6bf8f42df3e1059464762c1ad30e)

DU05-R2-F01 / High / R1-E6 remains open.

Location: `server/timeline.py:356–401` (rebase_history_for_recovery),
particularly 383–387 appending an unchanged current recovered cue to every old
before/after snapshot. The copied cue is not mapped against that snapshot's
actual video instance/source range/position/group, nor excluded when its parent
is deleted/replaced. Metadata is marked pending=false regardless.

Reproduction: approved Python interpreter, CWD fixes worktree:
`python docs/evidence/DU-05/review-r2/repro_rebase.py`.
Actual complete result `rebase-variants.json`, IR in the linked runtime paths.
All six variants execute without fixture error; real FFmpeg exports fully decode.

- move: video moved to 1s, recovery cue [1s,1.9s]. Undo video move returns video
  [0s,1s] but cue remains [1s,1.9s]. Export succeeded, duration1.9s rather than1s;
  VTT1.000–1.900, i.e. subtitle on black tail, not aligned to source.
- trim: undo source trim restores source[0,1s] but copied cue source[.5,1s] is
  still shown at timeline0 rather than.5s.
- replace: undo returns original Asset A video while the copied cue still refers
  to replacement Asset B, with same linked group. Export succeeds with wrong-source cue.
- redo deletion: restore with both clips present, redo linked deletion of clip A;
  A's source cue survives on black at0–.9s despite parent video absent.
- delete undo: restored video formerly deleted receives no recovered caption
  while pending=false (historical coverage gap; do not invent unavailable transcript).
- manual standalone subtitle variant preserves/drops manual text according to
  undo as expected; that control does not establish semantics of other histories.

Impact: R022/AT022 undo/redo, R018/AT018 source/timeline caption mapping and
linked delete/replace cumulative regression. Original volume-only E6 path is
fixed but insufficient. Do not sign E6 closed.

Required repair: make history recovery state derived from each historical
snapshot's actual parent video/source/time mapping, preserve explicit manual
subtitles and their undo semantics, do not attach captions to absent/replaced
parents. If historical source intervals lack transcript, define a safe explicit
recoverable policy rather than false pending=false or copying unrelated cues.
Retain immutable old snapshots/receipts, authorization invalidation, atomic
rollback, no unnecessary ASR, old successful artifact, and run these variants
with real exports/frame/VTT checks on a new fixed SHA.
