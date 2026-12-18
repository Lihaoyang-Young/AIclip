# DU-08 Independent Review handoff

Developer evidence only. Fixed product/formal tests: `46646c2693a81f345d33cdf1ba24fea9b6e17c61`. Final evidence HEAD is the commit containing this handoff. D1 `95f9140`, addendum01, R031 reviewed fix merge `efa4392`.

Please read PRD R032-034, ACCEPTANCE AT032-034/G, ARCHITECTURE DU08, task DU08, full diff from R031 fixed base, formal tests and raw logs/media manifest. Do not sign from this summary.

Minimum independent focus:
1. All five transitions actual product GUI/API render, one-overlap timing, spatial midpoint and short/adjacent boundaries; no menu-only support.
2. 0.5x/2x exact video frames/audio samples/source-linked and independent subtitles, keyframe/fade retime, zero-offset microsecond regression, overlap/cancel/failure old-output protection.
3. Dynamic rotate and brightness start/mid/end with shared interpolation; color presets/contrast/saturation/blur and 2+ effect combination; strict NaN/range/unknown rejection and maximum4 effects.
4. Two simultaneous layers, transparent PIP pixels (not opaque black), z-order changes actual output, linked/muted/none audio, max4 tracks, unique z, unsupported overlay crop/fade/transition explicit; preview/export same renderer.
5. Legacy raw/frozen jobs and DU04-07 behavior, protection60/60000 exact grants, z_order track interpretation, playback_rate and effective rotate/color cross-representation Agent conflicts, CAS/idempotency/undo/redo.
6. GUI dynamic track rows (V2 red height16px was a real failure), V1/V2 ordering, rendered/approximate labels including DU06 visual-only and R031 audio; OpenAPI31/generatedTS/Registry du08.1.

Do not rerun DSP245/full roots/all E2E by default. Run targeted DU08, affected R031/R030 and independent media probes sufficient to confirm findings. Keep independent first failures, report ID/severity/location/reproduction/impact and tests not run. No product edits by Reviewer, paid Provider, .env/private media, push/PR/merge/DU09/10.

Known limits: no human listening/HC08, real Qwen/ASR, latest main integration, real2h/disk-full/POSIX/UNC/cross-account/server/all-player tests; overlay crop/fade/transition explicitly unsupported; old binaries cannot forward-read new effects/commands.
