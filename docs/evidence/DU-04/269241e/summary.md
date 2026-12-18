# DU-04 D-04-1 baseline and contract

Status: Developer baseline in progress; no DU-04 acceptance claimed.

- Required base: `main@269241e45f9a72c0ae2b0efde15709988bc158b8`.
- Branch/worktree: `feat/phase3-du04`, `AIclip-phase3-du04` only.
- Initial `git status --short --branch`: clean apart from the branch line; no tracked or untracked user changes.
- Authorized parallel start: 2026-12-15 human instruction starts DU-04 and DU-09 from this base. The separate authoritative plan records DU-03 HC-03 passed.
- Runtime discovered: Python 3.13.14; Node 24.22.1; npm 11.19.1; FFmpeg/FFprobe 2026-10-22 git bf0e831606 (gyan.dev full build). Locked application versions include FastAPI 0.167.0, Pydantic 2.14.4, React 19.3.1, TypeScript 5.9.3, Vite 8.4.2, Vitest 5.1.2, Playwright 1.66.0.
- Initial worktree had no `.venv` and no `web/node_modules`; system Python is used for the recorded baseline.
- First logging attempts did not execute a usable test result because the new `raw/` evidence directory did not exist; PowerShell `Tee-Object` reported the path error. Raw console evidence is retained in the session and the commands are rerun after creating the directory.

## Existing real path

React `WorkspacePage` → `/api/projects/{id}/workspace` and asset upload → `AssessmentJobCreateRequest` → persistent `JobService` → `Worker`/`AnalysisService` → legacy `Workspace` adapter → `core.editor` FFmpeg → `ArtifactService` verified immutable publication/download. Timeline API, schema, storage, renderer, and real timeline UI do not exist at baseline; the visible timeline is explicitly an empty placeholder.

## DU-04 contract being implemented

- Timeline IR v1 uses integer microseconds (`timebase=1000000`), half-open ranges, rational frame/playback rates, stable IDs, explicit asset hashes/source ranges, video/audio/subtitle tracks, link groups, and derived duration.
- One-time conversion accepts a persisted legacy EditPlan and its asset bindings. The active Timeline reference becomes official editing/render state; old plans remain immutable historical migration inputs.
- GUI/API commands cover trim, move, reorder, delete, replace, subtitle text/time, music add/position/length/volume, and original audio volume/mute. Video overlap, unknown assets, invalid source/timeline ranges, locked clips, and incompatible track/asset kinds are rejected server-side.
- Each batch executes on an isolated candidate and commits a new document, audit/idempotency record, project state pointer, and CAS revision in one `BEGIN IMMEDIATE` transaction. Replays return the original response; changed requests with the same key conflict.
- Formal exports and render previews freeze an IR revision and immutable asset references, run real FFmpeg, then FFprobe plus full decode. Failed renders never replace the last ready artifact.
- Immediate browser preview updates from the current IR without starting an export job; original asset playback remains available. Proxy fallback is exposed only when a real proxy exists.

## Rollback/error boundary

No command failure changes the committed Timeline or project revision. Render failure leaves original media and previous ready artifacts untouched. 401/403/404 behavior follows existing authentication, CSRF, and uniform ownership policy; stale Timeline revisions return 409 with `current_revision`; malformed edits return 422.

## Baseline results

Pending reruns; see `commands.log` and `raw/` for actual counts. No independent R-04 or HC-04 has occurred.
