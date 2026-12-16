# Caller-chain independent review handoff

Independent review of this full caller candidate has NOT executed.
The older c7a01 storage finding/67ee8f3 re-review is external and separate;
neither is approval of this larger caller/FFmpeg/reconcile change.

Read contract-01, contract-02, findings, raw diagnostic chains and all first
failed matrices before the final matrix. Baseline c7a01 is preserved as a
review point, caller checkpoint is 2e05350, coordinated Unicode merge002a4df.
Final exact candidate SHA will be supplied with clean status by Developer.

## Required independent checks

- Reproduce 3 SQLite/25 workflow/6 browser-proxy actual original causes from
  the synthetic local trace and compare classification-34.json per node.
- Extracted core.filesystem adapter must preserve UTF16 units/surrogatepass,
  relative logical returns, already-prefixed drive/UNC, POSIX behavior and
  lexical-vs-resolved containment separation. No provider/schema/key changes.
- Database backup must use actual SQLite WAL-aware snapshot, integrity-check,
  atomic replace and failure cleanup. Test original bytes + previous backup
  retention after partial/complete snapshot failure, and restore a real copy.
- Storage immutable os.link is unchanged. Ensure helpers/consumers do not
  silently convert errors into successes, including hash read exceptions.
- Browser cache still independently validates hash/size, does full new
  decode, retains source/old output on failure, enforces owner and Range,
  releases lock and cleans own staging, and fences active/live producers.
- Native walking and deletion must retain resolved-root checks, normalized
  only for namespace equivalence; no symlink target outside the root becomes
  reclaimable. Check actual file bytes with native I/O, not raw is_file=False.
- FFmpeg's cwd/URL/filter grammar is different from filesystem operands.
  Inspect exact path-only transformations, concat manifests, subtitle escaping
  and actual frames/decode. No timeout/resource threshold change.
- Existing fixture adapters must not shorten product roots, reduce assertions
  or skip old failures. See fixture-assertions-final.json: only same-project
  extended-prefix equivalence and same-root LONGER astral fixture differ.
- Run SAME full collection in default/equal/deeper roots; inspect final
  source+test hashes/collection audit and all43/all34 per-node statuses.

## Known environment limits

Two actual directory symlink creation tests cannot run: WinError1314.
Actual Windows junction inward/outward tests run independently.
POSIX-only check is skipped on Windows; real UNC share unexecuted (pure UNC
vectors run). No elevated permissions, OS policy or registry changes used.
Browser E2E/UI, real paid Qwen/ASR, deployment and HC are not executed here.
Core Python test_e2e is a real FFmpeg regression, not browser/server E2E.

No R2, DU05 or HC approval is claimed by Developer.
