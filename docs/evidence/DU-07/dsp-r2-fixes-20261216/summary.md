# DU07 internal DSP R2 repair (R004/R005/R006 + E001)

**Developer repair evidence only. Independent R2 is NOT run by this worktree;
DU07/R031/AT030/AT031/HC-07 and the full DU07 product path are NOT approved.**
HC-04–08 remain deferred; the last human-passed DU remains HC-03.

## Fixed objects and isolation

- Worktree: `C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-recovery-du07-r2fix-20261216`.
- Branch: `fix/phase3-du07-dsp-r2-20261216`; initial fixed baseline
  `65f0d13964da3d8d6f7d8a6daac2ebfff400705b` (product `d7b6123`).
- Docs-only E001 fix commit: `0f9d0e7d247828f7ff3f403d3ed5a01c852b8ffb`.
- Paused WIP commit: `d5cec27c1665fed445568cea017f9746da56e214` (resumed only
  after explicit user authorization; WIP was not treated as final proof).
- **Final fixed product/tests SHA:** `163a5031da54806b245a981f00817168b1c24e8c`
  (parent product implementation `1f679cd1d8d1f6366cfbb9eadec70f39d595995f`).
- Only `server/audio_dsp.py`, new strict tests `tests/p3/test_du07_dsp_r2_fixes.py`,
  and this/new R1 evidence folders changed. No storage/Timeline/Renderer/IR/API/web
  or other DU worktree was edited. No dependencies installed, no subagents, no
  pushes/PRs/merges/deployments, no `.env`/keys/private media/Provider/paid ASR,
  no ports and no process 18004 interaction. Tests ran serially on Windows.

## Per-issue closure evidence (module only)

### R004 High — owned lock namespace, never adopt/delete existing files

- Removed filesystem `.audio.lock` adoption entirely. Windows uses a private
  kernel mutex keyed by the resolved workdir directory identity plus a process-local
  non-reentrant ownership set; release never deletes disk files. POSIX code uses
  a directory descriptor advisory lock, **not run/certified** here.
- Local strict suite covers `.audio.lock` as a real decodable input, uppercase
  `.AUDIO.LOCK`, real extended path, real NTFS hardlink alias, and an unknown
  preexisting file across success/cancel/quota/injected-encode failure. All bytes
  retained; source complete; no lock file created by the guard.
- Existing files with generated UUID/temp names are preserved if exclusive
  creation fails; cleanup only removes objects this call created (`owned_*`).
- Original unchanged R2 `test_extra.py` passes both source-named lock and existing
  lock path cases: source SHA before/after
  `8e8b2d404928267316819964b8ba4fd3443def388e333aaaf036b91b0b947392`, existing
  unknown file kept. Original concurrent guard/death regression remains included
  in formal/strict migrated suites.

### R006 High — preflight all path aliases; never overwrite AAC/reference collision

- Single `_path_plan` canonicalizes ordinary/extended/relative paths and existing
  identity (hardlinks); checks source, PCM hint, AAC hint, derived reference,
  version/staging/temp private namespaces and existing unknown reference before
  entering the guarded/write/tool phase. Conflicts return explicit
  `status="normalization_target_unmet"`, `mode="none"`,
  `failure_reason="output_namespace_collision"`, `outputs_published=false`,
  zero commands, no writes.
- Publication rechecks the plan and rejects unknown/invalid existing references;
  it only replaces a previously valid local pair reference. Source may still be
  a read-only file from an old immutable pair (tested).
- Original unchanged R2 logical alias and real fully decodable AAC collision tests
  pass. Real AAC before/after SHA
  `3cf39b795b5ae6ccabae24660da8d68ddd25a6799eb12452bb83be46b73e6b6b` and status
  `normalization_target_unmet`; unrelated current reference and old media kept.
- Strict tests further cover uppercase, relative-with-`..`, extended, real hardlink,
  input/reference alias, source/hardlink to hint, private version/staging/temp,
  version-root file, unknown reference, and old immutable result as next source.

### R005 Medium — strict bounded single-reference reader integrity

- `resolve_audio_pair` validates exact complete `du07.audio_pair.v2` schema:
  schema/version/input digest/samples/PCM/AAC; member keys exactly bytes+sha256;
  rejects duplicates, extra/missing keys, NaN, bool-as-int, huge/out-of-range ints,
  bad hex/path, traversal/absolute version, symlink/aliased reference/version/member.
- Reads reference once within fixed 16 KiB cap; derives both members from ONE
  version; hashes both with fixed streaming blocks and sample-derived size caps,
  then forced-format real FFprobe/decode/sample validation, with read fences and
  identity recheck. Optional typed `timeout_s`, `cancel_event`, `max_bytes`,
  `workdir` budgets; corruption -> `AudioDspValidationError(invalid_pair_reference)`,
  cancellation/timeout/resource errors remain typed. Relative `..` canonicalized;
  invalid workdir retains `invalid_workdir`.
- Integrity only, **not authentication**: a caller able to replace both reference
  and matching valid media can still provide another integrity-consistent pair.
  Owner/project/one-time authorization remains outside this internal module.
- Original unchanged R2 wrong hash, missing hash, same-size corrupt media, false
  samples and four bad reference tests pass. Final evidence for corrupt same-size
  media reports actual changed SHA vs recorded; all rejected. New strict tests
  cover 23 schema mutations plus data/digest/cap/cancel/timeout/once-read.

### R001 commit semantics preserved

- Successful full `NormalizationResult` construction and public JSON serialization
  are validated before the atomic reference replace; no reader/hash/decode/JSON
  build is done after commit. External resolver can fail later without rolling
  back or modifying committed data.
- Strict tests cover injected result-build/JSON failures before commit (old pair
  untouched), and postcommit deadline + cancel with result already built: success
  wins, old historical pair retained, previous reader resolves new pair.

### E001 Medium — canonical context attachments

Seven canonical Git blobs mapped by the fixed
`dsp-review-context-attachments-01.json` (source `257421d...`, archive anchor
`a5bdf918...`) were exported and committed in docs-only `0f9d0e7`. Narrow
`.gitattributes` preserves exact source CRLF/Git blob bytes. Old Markdown was not
edited; checker/assertions were not weakened. Final audit checks all seven
committed blob byte lengths and SHA256 equal canonical map. The fixed candidate
docs checker passed exit 0 (`docs-check-final-01.log`); original pre-fix failures
(`docs-baseline-red-01.log`, original R2 `docs-check-fixed-01.log`) remain.

## Failure history retained (not accepted as final proof)

1. Baseline original unchanged 22 R2 tests on v2 WIP: **8 failed / 14 passed,
   35.76s** (`baseline-red-01.log/XML`), import verified actual worktree module.
2. Intermediate WIP fixed extra: **22 passed, 41.32s** (`fixed-extra-01`);
   later source edits make it non-final only.
3. Resumed WIP strict first suite: **68 passed, 97.70s** (`strict-01`), extra on
   same WIP **22 passed, 35.43s** (`fixed-extra-02`).
4. New focused relative-path fixture attempts `focused-01/02` failed only because
   fixture had no `..` path; corrected `focused-03` passed. Retained.
5. First full cumulative `final-01`: **245 passed, 2 skipped, 1 teardown ERROR,
   714.15s**. All functional assertions passed, but test's `monkeypatch.chdir`
   left cwd at sibling when evidence teardown wrote output. Preserved. Test-only
   fix `163a503` restores cwd in finally; isolated `focused-04` passed with
   evidence enabled; product code unchanged. Final-01 is NOT counted green.

## Final fixed-SHA run

Command (from fixed worktree, existing DU05 venv absolute Python, UTC+8 Windows
2026-12-16, `PYTHONUTF8=1`, `PYTHONPATH=<this worktree>`):

```
python -m pytest -q tests/p3/test_du07_dsp_helpers.py tests/p3/test_du07_dsp_normalize.py tests/p3/test_du07_dsp_review_fixes.py docs/evidence/DU-07/dsp-review-fixes-20261216/test_reviewer_v2.py docs/evidence/DU-07/dsp-r2-fixes-20261216/test_extra.py tests/p3/test_du07_dsp_r2_fixes.py --basetemp=runtime/dsp-r2-fixes-20261216/final-02 --junitxml=docs/evidence/DU-07/dsp-r2-fixes-20261216/final-02.xml
```

Result: **245 passed / 2 skipped, 677.74s**, exit 0, at fixed product/tests
`163a5031da54806b245a981f00817168b1c24e8c`.

| Suite | Passed | Notes |
| --- | ---: | --- |
| formal helpers | 6 | pure typed math/config |
| formal normalize | 36 | real FFmpeg/FFprobe vectors/engineering |
| strict R001–R003 repair | 81 | real DSP/FFmpeg/process/files/locks |
| migrated original R1 Reviewer | 31 pass + 2 skip | symlink Windows privilege 1314 only |
| unchanged original R2 test_extra.py | 22 | copy byte-identical; includes real AAC collision + concurrent readers |
| new strict R004–R006 | 69 | path aliases/ownership/schema/integrity/budgets/commit |

`final-audit.json` confirms no failures, 328 strictly parsed JSON records,
3,435 recorded child-command entries all non-null exit codes (duplicate fixture
capture means not 3,435 distinct processes), original R2 files/script exact copies,
canonical E001 blobs exact, product/tests unchanged after fixed SHA, and docs
checker exit 0. Synthetic-only media final run inventory: 843 files /
630,911,567 bytes in gitignored `runtime/dsp-r2-fixes-20261216/final-02`; hashes
in `media-manifest-final-02.json`; no media/secrets/base64 committed.

## Independent real-media/resource measurements (final-02-records)

Native PCM/AAC independently re-measured in the existing strict resource cases:
PCM `-15.95 LUFS / -15.26 dBTP`, AAC `-15.95 LUFS / -15.18 dBTP`, exact 48 kHz
stereo samples, thresholds unchanged PCM ±0.3/TP≤−1.4, AAC ±0.5/TP≤−1.0.

| Input | Wall s | Budget bytes | Observed workdir peak B | Combined sampled RSS B |
| --- | ---: | ---: | ---: | ---: |
| 1s | 1.283 | 886140 | 784886 | 139304960 |
| 30s | 11.992 | 24202140 | 23757698 | 155701248 |
| 180s | 67.410 | 144802140 | 142585652 | 169037824 |

Resource tests show hard PCM/AAC ceilings, online quota/disk checks, snapshot
plus current PCM/AAC at most 3 staging files, at most 2 live children, bounded
stdout/stderr 64 KiB and >3 MiB high-volume child drain. Crash/ownership tests
preserve old references/members and unowned/unknown files. RSS is sampled and
includes pytest baseline; not an absolute OS/2h guarantee.

## Remaining limits / next independent review

- New independent Reviewer must verify the fixed product/test SHA above; do NOT
  self-sign R2, AT030/AT031, HC07 or DU07 product completion. Main session owns
  future product integration (ducking/J-L cut/IR/GUI/API/authorization/CAS/Job/
  Artifact and cumulative product regressions).
- POSIX/UNC/network filesystems, power-loss durability, actual disk exhaustion,
  alternate FFmpeg versions, real 2h, browser/hardware/player compatibility and
  real speech/music listening were NOT run. Windows symlink creation skips remain
  explicit skipped; no privilege bypass.
- `allow_dynamic` remains a caller-verified capability gate, not final user auth.
  Sample-peak limiter intentionally fails safely on high-frequency TP cases;
  no universal true-peak/fidelity claim.
- No automatic old-version GC; readers keep historical immutable pair references.
  Resolver integrity is not authentication or cross-project access control.
