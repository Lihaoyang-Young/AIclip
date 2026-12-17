# DSP review fixes — frozen D1 (2026-12-16)

Scope: internal DSP only, baseline f3492b6; no product/API/IR/Renderer/storage changes.
R2 and all AT/HC remain pending. Original review scripts/evidence are read-only.

## R001 / internal v2 migration

Two mutable media destinations cannot implement a transaction. Replace that API
semantics with immutable version directories and ONE JSON reference replacement.
`output_pcm_path` / `output_aac_path` become validated logical naming hints;
they are NEVER overwritten (including old v1 outputs). The reference filename is
`<logical PCM filename>.pair.json`. Successful results return the immutable
`pcm_output`, `aac_output` and `pair_manifest` Paths; JSON remains path-free.
Consumers must use those result Paths or resolve ONE manifest read, not reconstruct
`normalized.wav` or read the reference twice. No current production caller exists;
the formal DSP tests and evidence consumers are the only migration targets.

Prepare both files in a fresh version directory, fsync, verify hashes, prepare a
bounded manifest, verify source identity, check cancellation/deadline, then ONE
`os.replace(manifest_temp, reference)` is the commit linearization point. No
cancellable/fallible media work after that point. Cancellation before this gate
aborts; cancellation racing with/after the atomic syscall may lose to commit and
success must be returned. Old immutable versions and all old references held by
readers remain valid. No automatic GC. Failed unpublished preparations may be
removed, but process death can leave unreferenced files: restart reads only the
single reference, ignores orphans, and counts ALL orphans/staging/history in quota.
Do not delete directories on restart. This is process-crash consistency on a
local filesystem supporting atomic same-directory replacement, NOT a claim of
power-loss durability on arbitrary/network filesystems.

Regression migration: original I01/I02 mutable-target error expectation is obsolete,
but BOTH old bytes must remain unchanged even on success; lock the current manifest
and force the second *new immutable* destination's actual sharing violation to
exercise the original failure invariant. I03 is split into cancellation during
preparation (abort) and cancellation after reference replacement (commit wins).
Original scripts/red logs remain unmodified and are not relabelled green.

## R002 / frozen content and hard writes

Before probing: bounded streaming private byte snapshot, source descriptor/path
identity + metadata before/after, digest binding. All FFmpeg stages consume ONLY
this snapshot. Verify source descriptor/path metadata and full digest again before
commit; changed/replaced/grown/in-place-written input fails without publication.
The snapshot is private server work, not a claim that a trusted source path is
immutable. Mutation after final source verification cannot change bytes already
processed; the result digest always identifies the frozen bytes.

Snapshot bytes are bounded by initial source size, a fixed input byte cap and
remaining quota. Scan stops immediately when decoded frames exceed expected/global
limit (no truncation-success). PCM output is drained through Python and rejected
before a write exceeds the validated frame-derived cap. AAC must also be drained
through a bounded sink; a small local ADTS-to-M4A packager may replace FFmpeg's
seekable file writer, preserving encoder delay/end trimming and independent decode
checks. Every write checks quota, low disk, cancellation and deadline. Packet/table
sizes and stdout/stderr captures have fixed limits; no polling-only quota claim.

Peak budget = retained workdir bytes (including orphan/history) + private source
snapshot + rotated PCM/AAC pair + bounded mux index/manifest overhead. Source
duration is never trusted to authorize writes. Same-workdir writers must be
serialized by a kernel-released interprocess guard; external processes must not
write private staging. Actual unrelated disk exhaustion still fails safely.

I06/I07 variants must trigger actual replacement and prove NO publication and no
quota overshoot; earlier rejection is stronger, not a reason to require expensive
rendering first. Test during snapshot, after scan/measure, before/during render,
same-length content changes, silence, in-place writes and growth.

## R003 / numeric errors

Overflow, NaN/Infinity, bool, type and range violations must all raise the existing
AudioDspValidationError at config/timeout/GainKeyframe/default gain entry points,
with their existing safe codes. No relaxed assertions or deleted red tests.

## Acceptance of this repair

Run original 42 formal tests (resource expectations migrated exactly to the new
larger budget), new strict R001–R003 tests, independent unaffected variants,
real PCM/AAC remeasurement, cancellation/timeout, quota, input hashes, OS locks,
publication faults and process-death restart at preparation/commit boundaries.
Keep first failures. Synthetic small/medium/long measurements are not a 2h claim.
Windows symlink privilege 1314 is an explicit skip, never bypassed.

## Implementation clarification / regression mapping (before final fixed-SHA run)

- Windows final source verification and reference switch are fenced by a real
  read-only/share-read source handle: writes and delete/replace cannot win the
  last syscall window. Source hashes always identify the private snapshot.
  The Windows interprocess workdir guard is an exclusive delete-on-close file,
  not a recursive mutex or stale PID file; actual worker death releases it.
  POSIX is not exercised here; its advisory workdir lock is implemented, but
  final source-writer coordination is not claimed against uncooperative POSIX
  writers. This must be reviewed before any Linux product integration.
- AAC packaging uses native FFmpeg AAC-LC/192k ADTS packets through the bounded
  sink, then a fixed M4A container with 1024-frame priming edit and exact final
  sample duration. The packet-size index has at most `ceil(N/1024)+1` entries;
  it is bounded metadata (1,350,004 bytes at the 2h theoretical limit), not a
  full PCM array. PCM pipe WAV RIFF/data/fact lengths are finalized in place.
  No loudness/true-peak/sample-count tolerance changes.
- Exact additional disk estimate:
  `source_bytes + 128 + 8*N + max(4096, ceil(0.75*N)) + 65536 + 16384`.
  Existing history/orphans/current reference are counted separately. Media
  preparation uses same-filesystem moves, not a second disk copy. At most
  snapshot + current PCM + current AAC (3 staging files), with manifest outside
  staging. All extending writes are checked before writing.
- `test_reviewer_v2.py` runs ALL original independent + followup cases, including
  the original red counterexamples, without final-suite deselection/xfail.
  I01/I02 now force actual first/second NEW destination locks and assert the
  previous CONSUMABLE reference and BOTH immutable members stay unchanged.
  Legacy locked PCM/AAC bytes are additionally tested in the strict new suite.
  I03 runs before commit, during preparation, and after commit (commit wins).
  I06 retains exact original after-measurement replacement timing; I07 retains
  exact before-render 1s -> 30s replacement timing. Both MUST actually swap;
  both reject `input_changed` after processing only the frozen 1s source, and
  I07 checks the complete workdir remains within the revised snapshot budget.
  R003's original three typed-error assertions are unchanged. The original
  reviewer files and original first-red records remain separately preserved.
