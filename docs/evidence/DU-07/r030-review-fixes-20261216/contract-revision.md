# DU-07 R030 review fixes — frozen D1 revision (2026-12-16)

Scope: existing R030 product slice only; baseline evidence `57834c2a88e766c828a10d76cfea049188175a37`
(product `b795f981b4bfaabf66132a4c2a4c0d72882c16c1`). New isolated worktree
`AIclip-du07-r030-fixes-20261216`, branch `fix/phase3-du07-r030-review-20261216`.
Original Reviewer/report/scripts/raw artifacts are read-only. No DSP 245 rerun,
no R031/DU08, no paid Provider/Key/private media/new dependency/push/merge/1804.

## P001 — exact audio endpoints, no PTS gaps (High)

The previous R030 E2E's `<=1024` sample tolerance and common-prefix comparison
are invalid and will be replaced with exact full-length + packet assertions.
For Timeline quantized duration `quantized_duration_us(timeline)` and sample rate
`SR` (product 48 kHz), exact output audio samples:
`expected_samples = max(1, (quantized_duration_us * SR + 500000) // 1000000)`.
For 30 fps 5s -> 240000 samples (150 video frames); 4.25s -> 128 quantized frames
-> 204800 samples. Preview (640×360) and formal export (1280×720) share this exact
audio sample count and output pipeline.

For an AAC-LC 48k stereo MP4 output at `expected_samples`:
- default full FFmpeg decode to 48k stereo f32le MUST yield exactly
  `expected_samples * 2` float values (no `>= expected-1024/2048`, no prefix compare);
- audio stream `codec_name=aac`, sample_rate=48000, channels=2; `duration_ts` /
  container duration represent the expected duration;
- AAC packets: one priming packet pts=-1024 duration=1024 with skip_samples=1024
  (initial_padding=1024), then ceil(expected_samples/1024) data packets with
  strictly consecutive pts step 1024 (no 1263/PTS gap); last packet
  discard_padding = data_packets*1024 - expected_samples (240000 -> 640; exact
  multiple -> 0 and no nonconsecutive pts); all packets duration 1024; no other
  discard_padding. Report/retain raw packet JSON for audit.
- Audible-continuation vector crosses 4.48s (215040 samples) and reaches 5.0s:
  decoded windows around 4.40–4.48 and 4.48–4.98 remain audible, no tail cut;
  preview/export repeated bounded runs (at least 3 each) all exact and continuous.
  Noninteger-frame crossfade vector 4.25s/128 frames/204800 samples repeated as
  well. Existing crossfade weights/audio fade/J-L/deep365/rollback must remain.
- Root cause evidence: baseline combined filtergraph+AAC mux produced 239761/240000
  alternating; separate raw filter output was always 240000. `alimiter latency=0`
  shifts impulse by 239 samples and is rejected. Proposed minimal correct fix:
  render the complete mixed/limited audio to a private exact PCM WAV first (using
  existing filters including `alimiter` latency=1), then run final video+audio
  packaging from that PCM file; same `_mux`/`_render` service for preview/export.
  Do not async-resample away gaps; do not modify DSP modules/tests or create
  another mux framework. Cancellation/timeout between stages must clean temp and
  leave old artifacts untouched; existing artifact immutability/publish checks kept.

## P002 — Registry preview/render capability metadata (Medium)

Existing `/api/effects` returns fade_in/fade_out metadata; audio fade now has
approximate immediate browser preview and rendered FFmpeg audio output. Update
existing fields conservatively without adding Schema fields:
- fade_in/fade_out `preview`: `"approximate"` (video remains approximate-capable;
  UI displays approximate/render labels consistently);
- `renderer`: `"ffmpeg-du06-du07"` (shared real renderer);
- `tests`: include `"tests/p3/test_du06.py"` and `"tests/p3/test_du07.py"`.
Keep `REGISTRY_VERSION="du06.1"` and OpenAPI paths/schema unchanged. Synchronize
Web WorkspacePage/TimelinePreview conservative approximate detection for video
fades too; audio fades still trigger rendered-preview availability required by
R030. Add/extend formal contract tests and run original independent
`test_product_r030.py` unchanged (its `preview=="approximate"` assertion).

## P003 — preserve non-boundary fade start on unchanged save (Low)

`audioFadeCommands` currently reanchors `fade_in` to start=0 and `fade_out` to
end-duration even when only saving an existing external/API non-boundary fade.
Fix: if existing effect has same duration as the input for that fade, preserve
its existing `start_us` (and omit a no-op command); only changed duration uses
the documented GUI boundary anchor. Add a visible hint when selected clip has a
non-boundary fade explaining that changing duration reanchors to clip boundary,
while unchanged-duration save preserves original start. Frontend tests cover
external `fade_in(start_us=300000,duration_us=200000)` unchanged save keeps
start 300000 (no envelope change), changing fade_out does not move it, and
explicit duration change documents/reanchors to 0. Keep API generic start_us
support (renderer/D1 non-boundary fade semantics unchanged).

## Evidence / verification contract

First preserve baseline independent red (`2 passed/1 failed`), then new strict
packet/PCM/continuous-tail tests red on baseline, then minimal implementation.
Freeze new product/test SHA; run one bounded affected backend set, Web `npm run
check`, official `web/e2e/du07.spec.ts` on verified free ports 15673/18602/19691
(`reuseExistingServer=false`), openapi/docs checks, exact packet/PCM audit and
cancel/old-artifact/deep-path checks. Retain every unique failure/log/JSON/XML/
media hash under `docs/evidence/DU-07/r030-review-fixes-20261216/` or gitignored
runtime; no large media/base64/secrets committed. Do not self-sign R030/DU07/
AT/HC. Freeze SHA for original independent Reviewer recheck.
