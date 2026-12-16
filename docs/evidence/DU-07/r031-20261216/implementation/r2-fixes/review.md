# Independent re-review handoff — R031 Developer R2

Developer evidence only; NOT independent R031/AT031/full DU-07/HC-07 approval.
Old `77a1e0a`/`16ac1aa`, Reviewer evidence `0da9f981845c25b5c6ec921037aa894520af6748`
and Reviewer worktree remain read-only.

Fixed product/tests SHA: `c09a311ffe16a98d654fc1fc00757ae0192e7029`
(product fix `2e9c5d08f136262b77f0d6a131f62a9b4e57ba78` + test-only TS Effect typing
follow-up `c09a311ffe16a98d654fc1fc00757ae0192e7029`).

Please recheck targeted fixes:
1. R031-PRE01: normalize preflight occurs before any workdir/temp/stem/mix/video write
   or FFmpeg call; quota includes effective stems + loop source upper bound + exact-length
   f32 mix + audited DSP estimate + bounded video scratch; existing workdir bytes and disk
   reserve checked; frozen `normalization_quota_bytes` persisted at export/preview enqueue;
   exact budget/disk boundary performs real render; post-mix precise recheck and DSP
   per-write protection retained; off path unchanged. Reviewer extra script now records
   stages=[]/mix_stages=[]/failed normalization_resource_limit/artifacts=0.
2. R031-UI01: TimelinePreview bottom `.preview-revision` uses 渲染预览 for enabled
   ducking or normalize, no 即时预览, low-res/FFmpeg check retained; topbar unchanged;
   2 component tests added.
3. New formal resource tests in `tests/p3/test_du07_r031.py` (4) and full R031 file
   (22 passed on fixed SHA), R030 strict sample (5 passed), Web check (18 files/102 tests),
   OpenAPI 31 paths/docs check; DSP modules/4 formal tests diff empty vs 4683d90.

Known unverified / not signed: independent re-review; E2E not rerun in R2 per instruction
(prior 77a1e0a E2E is historical); DSP245/full repo/other E2E not rerun; real 2h disk
fill only modeled by budget helper + 2s exact boundary real render; video scratch
allowance is a bounded source-size heuristic, not exact codec output bound; real
Qwen/ASR/paid provider/human listening/HC-07/POSIX/UNC/cross-account/all players
not verified. Do not sign R031/AT031/full DU-07 from Developer summary.
