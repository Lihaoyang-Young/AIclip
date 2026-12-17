# Independent Review handoff — DU07 R030 product slice

This is Developer evidence, NOT independent review approval. No independent
Reviewer has reviewed this product slice; do not sign DU07/AT030/AT031/HC07.

Fixed product/tests commit: `b795f981b4bfaabf66132a4c2a4c0d72882c16c1`
(entry baseline `5f58158994168940088fed0fa3b079d158c26c20`; D1 `7b5d931`).
Recommended independent verification:
- Run new `tests/p3/test_du07.py`, impacted DU06/DU04/DU05 regression and real
  GUI E2E on free ports with existing venv/node_modules, inspect outputs, not only diff.
- Verify audio fade sample formula, crossfade linear weights and seam, J/L current
  edits keeping video/subtitle timing, source bounds, mix/mute/overload/tail/loop,
  WebAudio immediate preview vs same-renderer low-res preview/export, undo/redo,
  protected manual fade/volume equivalence + single authorization/CAS/atomic rollback.
- Inspect Evidence raw XML/logs/repeated failures/metrics/media hashes; verify DSP
  modules/formal DSP tests unchanged and no R031 normalization/ducking enabled.
- Known unverified: real human listening, real Qwen/ASR/provider, full repo/POSIX/
  main DU09 merge compatibility, all-player compatibility. No R031/HC claim.
