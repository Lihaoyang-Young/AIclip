# Independent Review handoff — R031 implementation

Developer evidence only; NOT independent R031/AT031/full DU-07/HC-07 approval.
Original R030/Reviewer/DSP/DU06/DU09 scenes and D1 probes remain read-only.

Fixed product/tests SHA: `087b0d5f3a0f865ed675e2f52ac00562e1d038ab`.
Base: `4683d900238948679f4f389b66836c7c470535bf` (R030 source slice passed R2
evidence `2103d56`, only R030 slice). D1 addendum: `9989a7a...`.
DSP modules `server/audio_dsp.py`, `server/audio_dsp_mux.py` and 4 formal
`tests/p3/test_du07_dsp_*.py` remain byte-identical to audited `163a503`/base
`4683d90` (diff empty).

Please independently verify on the fixed SHA and final evidence HEAD:
1. Canonical legacy compatibility: actual old raw payload/ref + old export/
   preview/subtitle inputs (`tests/p3/fixtures/du07_r031_old_raw.json`), strict
   tamper/unknown-field/hash rejection, old row bytes unchanged; new field history
   undo/redo; rollback limitation honest.
2. Ducking: real 6s/288000-sample envelope (-6..-12.6 dB dialogue, ±0.5 dB gap/tail),
   pure silent/muted/no-original, loop, multi-music + 44.1k + release=2000/amount24,
   sidechain processed-original dependency protection and exact Agent grants;
   manual off retains effect/protection.
3. Normalization: linear 5s and dynamic 20s real final MP4 independent loudnorm/TP/
   full sample/AAC packet/priming/discard and decoded PCM exact equality with DSP
   AAC output; silence bypass target_met=false; target_unmet/resource/cancel keep old;
   DSP immutable pair resolve, -c:a copy no re-encode; R030 240000/204800 exact path.
4. Consent/single-use: scope preview exact protected list+digest, ack_scope_digest,
   separate preview/export purpose tokens, one-time consumption in enqueue txn,
   cache/idempotency not consuming/echoing new token, retry/auto-render guard,
   publish fence at mix/DSP/pre-publish boundaries and normalized preview fence,
   old Artifact/current/download preserved; receipt in publish transaction.
5. UI/Registry/OpenAPI: du07.1 ducking/normalization contract, 48 fields/48000
   mathematical capacity bound, global audio_master_policy only timeline.id,
   generated TS/OpenAPI 31 paths, consent dialog/protected labels, minimal controls.

Known unverified / not signed: independent review, real Qwen/ASR/paid provider,
human listening/HC-07, 2h real disk/cancel, POSIX/UNC/cross-account server,
all players/hardware, full DSP245/whole-repo roots/other 22 E2E; R030 claim only
its slice. Do not sign R031/AT031/full DU-07 from Developer summary.
