# DU-09 independent follow-up review

Reviewer: independent `du09_review` agent. Baseline: `1e1d601d34239d46c474841e0ca5d256bbdfec10`. Implementation target subsequently verified: `3913fd1b52dc918fde618128ea0f9b8eb7bdde4d`. Status: **findings fixed; complete DU acceptance remains BLOCKED**.

## Fix verification

- RV09-01 / P1: PlanningPanel cleanup now releases parent busy. Independently executed actual PlanningPanel component test unmounts during generation, checks false busy, then resolves late response and verifies no reactivation. PASS in compatibility environment.
- RV09-02 / P2: all regeneration targets now pass object_at before provider invocation. Independently executed DU09 negative test; invalid target is rejected before fixture call. PASS.
- RV09-03 / P2: contradictory shot/checklist progress changes now return 422 planning_progress_conflict before publication. Independently executed HTTP/domain suite verifies old plan unchanged. PASS.

No additional confirmed blocking code defect found in the reviewed revision. The explicit “active clarification” product wording should be evaluated against the visible interaction; initial hidden fixed questions are not evidence of contextual model dialogue.

## Independent execution

1. Python regression: `du09_offline_runner.py pytest tests/p3/test_du09.py tests/test_editor.py tests/test_contract.py tests/test_pipeline.py tests/test_e2e.py -q --junitxml=outputs/du09-review-clean-regression.xml`. Result: **52 passed + 9 subtests**. TEMP/TMP set to `D:/AIclip/.wp02-tools/du09-review-temp`; real FFmpeg 8.1.2 enabled. Raw log: outputs/du09-review-clean-regression.log.
2. First regression used default sandbox TEMP containing `#!sandbox...`; four historical FFmpeg concat cases failed because `#` in a concat manifest path was parsed as a comment. Preserved outputs/du09-review-regression.log and XML. No production changes or weakened assertions were made to hide this; same suite passed with clean TEMP.
3. Typecheck: TypeScript 5.6.2 with cached React 18 types, `node D:/AIclip/.wp02-tools/du09-typescript/package/lib/tsc.js --project D:/AIclip/.wp02-tools/du09-typecheck.json`. No errors. This covers PlanningPanel and shooting client and dependencies; it is NOT the complete locked frontend check.
4. Frontend: compatibility Vitest 2.1.2, React 18, jsdom. Independently ran PlanningPanel.test.tsx (5) and shooting.test.ts (4): **9 passed**. Raw log: outputs/du09-review-frontend-final.log. Original attempts failed on scratch config resolution; corrected only scratch config to use actual Vitest entry and jsx-dev-runtime alias.
5. Original independent probes additionally tested SQLite CAS race, trigger-injected partial-write rollback, owner isolation, reload, request replay, scope escape and manual protection.

## Honest limits

Python uses original-source FastAPI 0.167.0 with cached Pydantic 2.14.3/httpx 0.28.1 and a test-only Windows IOCP poll loop because the sandbox wakeup socket is unavailable. HTTP handler tests are in-memory ASGI requests, not a running browser/server proof. Media regression uses actual FFmpeg; provider boundary fixtures are explicitly offline.

Full exact-lock frontend install/typecheck/build, actual browser E2E, real provider success and HC-09 have NOT passed. The recorded real provider result is blocked/planning_provider_failed; no secrets were read into this review. This review cannot approve the DU or invite HC-09 until these required gates are resolved.
