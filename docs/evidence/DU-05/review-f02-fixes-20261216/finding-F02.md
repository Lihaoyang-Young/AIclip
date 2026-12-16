# DU05-R2-F02 — High — recovered cue without a linked parent

Fixed candidate: `4180285ed15f71de72684827aa22ce0e1317ad76`;
product: `b8a51fd450df7bd97d8dbb7be87d55b16ccfa594`.
Independent reviewer; product and formal tests unchanged.

## Location and cause

`server/timeline_recovery.py:96–102` imports a source-linked ASR cue using
`linked_group_id=video.linked_group_id`, including a legal null group.
`server/timeline.py:776–784` treats a null-group parent as current-only even
when the subsequent command explicitly requests linked editing.
The legal null group arises from current-only video replacement at
`server/timeline.py:979–984`.

## Actual reproduction

Approved absolute Python, cwd this worktree:

`python docs/evidence/DU-05/review-r2-resumed-20261216/independent_probes.py detached`

1. Synthetic legacy red video, pending subtitles; approve cut.
2. Upload synthetic blue video; replace only the video/current track.
   Video now references B with group null; old A audio stays independent.
3. Reject the original frozen restoration job; explicitly recover current IR.
   Restoration succeeds and emits B ASR cue at `[0,900000)` with group null.
4. `move_clip(video, timeline_start=1000000, link_mode=linked)` succeeds:
   video is `[1000000,2000000)`, but B cue remains `[0,900000)`.
5. Real FFmpeg export succeeds, full decode succeeds, VTT is still
   `00:00:00.000 --> 00:00:00.900`.
6. `delete_clip(video, link_mode=linked)` succeeds, while B's ASR cue remains.

The first failed assertion and all pre-assertion IR/job outputs are retained:
`detached-first.log`, `independent-detached.json`, `detached-raw.json`.
Fresh media: `runtime/r/det/detached-move-export.mp4`.
No fabricated transcript or direct product/database mutation was used.

## Impact and required verification

R018/AT018 source mapping and R022 cumulative recovery remain unsafe for a
supported edit sequence: subtitles can describe an absent source or appear on
black before their parent. Independent old A audio is not the defect; it must
remain untouched by any fix.

Repair parent-instance linkage or define and implement an equally safe explicit
policy; do not silently leave newly recovered source cues independent. Retest
null-group move/trim/delete and their undo/redo, current-only replacement's old
independent audio/subtitles, all six original F01 variants, media/VTT, protection,
immutability and rollback at a new fixed SHA. This reviewer does not edit product.
