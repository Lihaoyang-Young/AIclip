# DU-05 independent resumed R2 — NOT APPROVED

**Fixed candidate `4180285ed15f71de72684827aa22ce0e1317ad76` is not approved.**
Product `b8a51fd450df7bd97d8dbb7be87d55b16ccfa594`; repair baseline
`5fbdd26774ea6bf8f42df3e1059464762c1ad30e`.
Original R1 failure and interrupted R2 F01 history remain unchanged.
HC04–08 deferred/not passed; no HC signature or DU05 completion.

## Reviewer identity, isolation and read scope

New independent Reviewer session, not Developer and not a resumed fork; no
subagents. New worktree `AIclip-recovery-du05-r2review-20261216`,
branch `review/phase3-du05-recovery-r2-20261216`, initially clean at the fixed
candidate. No product/formal-test/shared-document edits, commits, push, PR,
merge, public deployment, old `.env` key, private media, paid Qwen/ASR, DU09/10,
or another worktree's process used. Npm install/build is local to this worktree.
All reviewer evidence here, fresh media under this worktree's runtime.

Read AGENTS, PROJECT_PLAN, ROADMAP, DU05 task, PRD R018/R020–025,
ACCEPTANCE AT018/020–025 and G01–08, RTM, official architecture and both repair
contracts; original six R1 findings and interrupted R2 original scripts/results;
Developer first-red logs, final logs, root IR/results and raw media. Independently
checked complete `5fbdd26..4180285` product/test diff and the earlier R1 repair
implementation. `b8a51fd..4180285 -- server tests web contracts` is empty.
No storage or DU06 repair mixed into this fixed product.

## Blocking findings / limits

### DU05-R2-F02 — High — new supported null-group recovery boundary

[Full finding](finding-F02.md), `detached-first.log`, `detached-raw.json`,
`independent-detached.json`, `independent-media2.json`.

Current-only replacement legally detaches a video from the old-source group.
`timeline_recovery.py:96–102` then creates its new ASR cue with group null.
Explicit linked move succeeds but leaves the cue at 0–0.9s while its parent
video is at 1–2s; linked deletion leaves that cue after its parent is gone.
Real export succeeds and VTT stays 0–0.9s. Independent RGB at 0.2s is black
`[0,0,0]`; complete decode and 2s duration confirm this is not just IR serialization.
Old independent A audio staying unchanged is intended and must remain preserved.
No fix is made by this Reviewer.

### L01 — known cumulative Windows long-path limit — NOT CLOSED

Own default root pytest: **255 passed + 9 subtests**, no skips,
655.72s (`root-default.log/xml`, `batch1-exit.json`).
Own root with `--basetemp=runtime/r2review/long-root`:
**141 failed / 114 passed + 9 subtests**, 264.46s (`root-long.log/xml`).
First failure is consistent SQLite backup creation
`server/database.py:524` / migration rethrow at 557; an upload example is
HTTP500 rather than201 (`test_du03.py:299`). Subsequent failures span DU02–05,
including 13 recovery-mapping cases. Do not reclassify all141 as benign skips
or assert a single proven root cause for every failure.

The short/control green result does not fix the long-path candidate.
Developer's earlier141/114 and external storage-branch work are comparisons,
not this review's fix or passing result. The external storage branch was not
reviewed and does not apply to this SHA.

## Original findings: explicit closure boundaries

| Finding | Independently executed evidence | Conclusion at this SHA |
| --- | --- | --- |
| R1-E1 project CAS/idempotency | Root tests; adapted independent concurrent same-key200/202→oneJob, stale/future/rename race409, replay after project revision change200 and no Provider call | Original finding closed technically |
| R1-E2 loop independent duration | Root tests execute same-command and same-batch source+output duration edits, exact duration conflict/grant, single consumption, undo/redo; extra original repro waits with duration unchanged | Original finding closed technically |
| R1-E5 waiting publish/fencing | Root and extra pause after real dry-run: manual/undo/redo→cancelled proposal_stale; cancel→cancelled; lease loss→old worker cannot publish; recovery invalidates waiting proposal; auth fault rolls back | Original finding closed technically |
| R1-E6 / R2-F01 | Own original six move/trim/replace/delete undo/redo/manual variants all pass corrected assertions; root new14 and old volume/mixed-history/restart/oldArtifact cases pass on default path | Original six counterexamples repaired; **do not close E6/F01 overall**, new F02 and cumulative L01 remain |
| R1-E7 snapshot/frontend | `_after_timeline_read` actually reached, SQLite in_transaction true, concurrent real worker commit: response complete old r2/queued, next response r3/succeeded; canonical constituent parity; own81 UI tests and real Chromium stale-snapshot/draft probe | Original finding closed technically |
| R1-E8 scope/cap | Root20/21/multi-field/exact-scope/single-use tests; independent1000 real public-API Clips accepted,1001 rejected413; actual legal50-command delete produces200 grants, missing/duplicate rejected, exact201/replay200, one undo restores1000;8000 Schema bound/8001 API413 | Original finding closed technically. 8000 is the Schema bound, **not** a claim of8000 real conflicts consumed |
| R1 E3/E4 controls | Own extra third-command failure leaves Timeline/docs/project unchanged; auth commit failure fully rolled back then201 with exactly1 consumption | Controls passed, not new defects |

## Recovery semantics actually checked

- Source Asset/window/position/group per historical instance, not copied output
  coordinates. Original six variants plus same-source multi-instance formal tests.
  Additional synthetic matrix separates two repeated A windows, B Asset and a
  rate2 instance; half-open endpoint excludes outside cues.
- 240 independent rational half-up checks at rates1,2,3/2,1/2, including odd-us
  cases; source duration is rounded once. This is projection testing, not a claim
  that future DU06 speed-edit UI or all speed rendering is accepted.
- Missing historic source coverage stays pending, partial known cue mapped
  correctly, export409; later explicit recovery succeeds. No ASR in GET/undo/redo.
  Successful empty chunk covers silence; failed chunk remains pending/no render.
- Formal default-root tests execute manual standalone text, source cue text/time/
  deletion and undo/redo; later gap recovery preserves entire user-edited Clip.
  Recovery is not an undo step; volume-only uses no duplicate ASR.
- Immutable original snapshots/receipts are compared byte/hash-wise; injected
  second historical write failure rolls back documents/stacks/currentIR/history,
  then explicit recovery retry and export succeed. Restart and failed/new export
  retain the old successful Artifact. Waiting authorization proposals are fenced
  when recovery advances revision.
- Raw Developer seven outputs independently decoded/probed/RGB/PCM checked as
  **Developer comparison**, separate from own fresh move/redo/F02 exports and own
  root runs. Seven fresh root outputs and source chunk audit finalized below.

## Run accounting

| Run | Result |
| --- | --- |
| Root pytest, default temp, non-P3-only | 255 passed +9 subtests;0 skips;1 Starlette/httpx deprecation warning |
| Root pytest, long runtime basetemp | 141 failed /114 passed +9 subtests; NOT PASSED |
| Own npm ci / npm check | ci0;typecheck,13 files/81 tests,build pass |
| OpenAPI / generated TS / docs | check pass, generated own TS byte-identical, docs checker pass |
| Original semantic repro | Six corrected variants passed; move/redo real decode/VTT |
| Extra concurrency/control | E1/E2/E3/E4/E5 and cap passed; E7 final canonical run passed |
| Extra projection | Final valid fixture240 cases passed; first invalid synthetic input failure preserved |
| Extra new boundary | F02 failed required mapping assertion; raw media and IR saved first |
| Short tmp-name control | 255 passed +9 subtests,0 skips,563.03s; path-control only, not a long-path repair |
| Official full browser suite | 19 passed,2.6m; no timeout increase; own frontend/API/worker/loopback Provider |
| Extra real browser | Visible mismatch rejection, immediate resync r2→r3, unsaved1.25 draft preserved,0 pageErrors |
| Fresh root media | Seven own root outputs decoded/probed/RGB/PCM/VTT/hash and actual successful source-chunk coverage verified |
| Recovery fault + waiting proposal | Own extra fault after waiting invalidation/first history write: entire docs/stacks/project/waiting Job exactly restored; successful retry invalidates old proposal and both old/new-revision approvals409 |

Own first failures were preserved, not silently removed:

1. Extra E7 snapshot assertions passed but predecessor parity comparison used
   `default=str`, then lacked response-model defaults for RenderOptions. First
   two failures retained; final comparison canonicalizes the old service output
   through the same public WorkspaceResponse model. No product assertion weakened.
2. First projection synthetic fixture included a caption beyond its declared
   successful coverage; corrected fixture covers that caption, still outside
   all video windows, keeping half-open exclusion and idempotency assertions.
3. First Playwright command did not start tests: reviewer config under docs
   was parsed as CommonJS and rejected import.meta. `.ts` attempt/log retained;
   `.mjs` attempt uses official tests/timeouts unchanged.

## Requirements / gates and untested scope

R020–025 original defects above have targeted repair verification, not overall
acceptance. R018/R022 cumulative F02 and L01 prevent approval. G01 reviewed with
no removed/weakened formal tests; G02/G05 not wholly passed while long root is
red; all scheduled own runs now completed. G04 has own permissions/CAS/scope/
atomicity regression evidence but does not waive F02. G06/G07 report real results
and failures; G03 real FFmpeg is tested, but **new paid Qwen/ASR is unauthorized
and untested**, loopback is only engineering verification. G08 HC04–08 deferred,
not passed; no Human creative-quality, deployment/performance or final-model
acceptance. No public server or user18004 touched.

## Final run supplement

Completed 2026-12-16, local Windows. Python3.13.14, Node24.22.1/npm11.19.1,
Playwright1.66.0, FFmpeg2026-10-22-git-bf0e831606 full_build.

- `batch3-exit.json`: short-control root0, extra browser0.
  `root-short-control.log/xml` records255 passed +9 subtests in563.03s.
  The review-only fixture changes only temporary directory names under
  `runtime/s/tN`; formal tests/assertions/product are unchanged. This is an
  explicitly labeled environment control, not default-path or long-path success.
- `ui-resumed.log`, `e7-ui-resumed.json/png`: real own Chromium/server/worker,
  one deliberately mixed transport response(r2 IR + actual applied r3 result).
  A held follow-up response exposes the visible mismatch error; the original
  unsaved1.25s field remains before and after immediate resync. Final preview/
  toolbar r3,3 workspace reads,0 pageErrors. Synthetic transport injection is
  separated from the independently tested real SQLite snapshot race.
- `batch4-exit.json`: own fresh media audit0; official E2E second command0.
  `official-e2e-second.log` and `official-e2e.json`: all19 official tests passed,
  no skip/retry/timeout increase. Includes register/project ownership, rough-cut
  approvals/worker/render, all existing Timeline/browser/audio/proxy/409 draft
  regressions and DU05 transaction/protection/undo/redo/context/conflict/export.
  Allocated ports15173/18002/19091 were free before launching; no user18004.
- `fresh-root-media-audit.log`, `fresh-root-media-index.json`,
  `fresh-root-ir-{move,trim,replace,delete,redo,manual,multi}.json` are
  **own** short-control outputs, not copied Developer success. Durations
  respectively1,1,1,2,2,1,1.5s; red RGB[253,0,0], redo blue[0,0,254] with black
  deletion gap. H264/yuv420p720p30/AAC48k stereo, full decode, PCM measurements,
  VTT and hashes recorded. Source-cache intervals equal the union of actual
  successful `transcription_meta.json` chunk records; cache captions are inside
  those successful intervals. ASR call counts1,2,2,3,2,1,1; intentional later
  explicit gap recovery accounts for the extra calls.
- `probes-atomic-wait.log` / `independent-atomic-wait.json`: fault injection
  reached second immutable history write after waiting-proposal invalidation.
  Failed recovery left all documents/currentIR/history/project and the entire
  waiting Job exactly unchanged. Next explicit recovery succeeded, old waiting
  proposal cancelled/proposal_stale/result null; old-revision approval409
  revision_conflict and new-revision approval409 proposal_stale,0 authorization/
  consumption docs,2 total ASR calls for the failed+successful attempts. Undo
  keeps recovered subtitles/pending false without ASR.

**Final decision: R2 not approved; F02 High and known long-path cumulative L01
remain open. Original six F01 examples pass, but E6/F01 is not signed closed over
the supported recovery/edit surface. Return for Developer repair at a new fixed
SHA; no HC or DU completion signed.**
