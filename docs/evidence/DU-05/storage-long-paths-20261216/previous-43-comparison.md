# Previous 43 failures vs current root run

Statuses are observed per-node results, not claims of identical root cause.

Old log SHA256: `24f801857c8a916b6685fd3dc792320c6c13c02d2ae1880ed071dfa8ae4fb22b`

| Previous failed node | Current |
| --- | --- |

## Other current failures

- `tests/p3/test_du02.py::test_migration_checksum_future_version_partial_rollback_and_backup_failure`: server.database.MigrationError: Consistent pre-migration backup failed
- `tests/p3/test_du02.py::test_consistent_backup_atomic_write_and_immutable_publication`: server.database.MigrationError: Consistent pre-migration backup failed
- `tests/p3/test_du03.py::test_v1_to_v2_preserves_related_data_backup_and_failed_upgrade_rolls_back`: server.database.MigrationError: Consistent pre-migration backup failed
- `tests/p3/test_du03_workflow.py::test_collaborative_real_api_local_provider_ffmpeg_cache_and_failure_recovery`: AssertionError: ('internal_error', '任务执行失败，可安全重试')
assert 'failed' == 'waiting_approval'
  
  - waiting_approval
  + failed
- `tests/p3/test_du03_workflow.py::test_auto_mode_uses_server_side_approvals_without_waiting`: assert (True and True and False)
 +  where True = run_once()
 +    where run_once = <server.worker.Worker object at 0x0000011F7EF04C00>.run_once
 +  and   True = run_once()
 +    where run_once = <server.worker.Worker object at 0x0000011F7EF04C00>.run_once
 +  and   False = run_once()
 +    where run_once = <server.worker.Worker object at 0x0000011F7EF04C00>.run_once
- `tests/p3/test_du03_workflow.py::test_fine_mode_requires_preference_before_cut_and_render`: AssertionError: [{'job_id': '15347e820a48418c82f8c0e51c8eee6d', 'project_id': 'f9718c47-72e6-4eb2-b558-28c2739cda57', 'type': 'assessm...951e33d541e07e89', 'project_id': 'f9718c47-72e6-4eb2-b558-28c2739cda57', 'type': 'selection', 'status': 'failed', ...}]
assert 'prepare_edit' == 'preference_review'
  
  - preference_review
  + prepare_edit
- `tests/p3/test_du03_workflow.py::test_server_subtitles_persist_mapped_vtt_and_are_burned_into_real_frames`: AssertionError: [{"job_id": "4e28e491942b44bfa7b3e36c5641baab", "project_id": "a723b870-f0e2-4c23-bd9c-3fdedacda72c", "type": "assessment", "status": "succeeded", "input_revision": 4, "input_hash": "3455be5afbf8c79975bded244344e8ca3969649f791313abe182122f1601f03b", "attempt": 1, "progress": 1.0, "cancel_requested": false, "result": {"cached": false, "creation_plan_ref": {"hash": "d69bf8d9c53c7340391a9d72f2c6a483aa523d1cd516a472c7873c1d04455f11", "kind": "creation_plan", "revision": 1}, "provider...
[+1 more line; full report in element text]
- `tests/p3/test_du03_workflow.py::test_server_silent_input_skips_asr_and_exports_legal_silent_audio`: AssertionError: [{"job_id": "24eeb0a0a32145249060a47e3fb0db07", "project_id": "486c4bdb-dd2b-4094-a2fd-ff65bcadc127", "type": "assessment", "status": "succeeded", "input_revision": 4, "input_hash": "e601ccc95a58c3c50c6b2f1ad330e3ce063c52ef4814bc1f83d49033dd24678a", "attempt": 1, "progress": 1.0, "cancel_requested": false, "result": {"cached": false, "creation_plan_ref": {"hash": "b0877de015c306bd850a2640e58899d4d30a642952dda845e51d546e91441e8a", "kind": "creation_plan", "revision": 1}, "provider...
[+1 more line; full report in element text]
- `tests/p3/test_du03_workflow.py::test_server_asr_failure_warns_and_preserves_decodable_original_audio`: AssertionError: [{"job_id": "b0f47977617f4256ae599b583a279067", "project_id": "0deea47b-1a46-4ac4-9f56-65346d7c225b", "type": "assessment", "status": "succeeded", "input_revision": 4, "input_hash": "0efbce818f90ad5cef99c045bec536bb9a4ea9b164951da5b80563805f5d0295", "attempt": 1, "progress": 1.0, "cancel_requested": false, "result": {"cached": false, "creation_plan_ref": {"hash": "be8f6cdc927d60999b527a14caeb82cb1e67e9f2122533956a46c380af6c128f", "kind": "creation_plan", "revision": 1}, "provider...
[+1 more line; full report in element text]
- `tests/p3/test_du03_workflow.py::test_short_music_loops_and_muting_original_removes_its_tone`: AssertionError: [{"job_id": "9258876cf0394b9c88522c358419dc67", "project_id": "f0254761-c294-4917-8f77-54b465f95235", "type": "assessment", "status": "succeeded", "input_revision": 5, "input_hash": "c1de6d33f6c6a9dd6db75caa3e7ebd56cf4d91121b274432b7f2757e1c6137f1", "attempt": 1, "progress": 1.0, "cancel_requested": false, "result": {"cached": false, "creation_plan_ref": {"hash": "ffc6338ab4a9c04f6d3210679dc1202b75da6bbd2cdd65a0e0e8b88a98f0d183", "kind": "creation_plan", "revision": 1}, "provider...
[+1 more line; full report in element text]
- `tests/p3/test_du03_workflow.py::test_complete_workspace_restart_preserves_current_artifact_and_download`: AssertionError: [{"job_id": "ace26e1b81be4c62b2b924ee9eb42de7", "project_id": "94d9df8b-1d33-4e53-a62b-9edae68def30", "type": "assessment", "status": "succeeded", "input_revision": 4, "input_hash": "0e61e82c93f2d2772b3b3851085571d12e8070700198f5679bb11327b0b1ece9", "attempt": 1, "progress": 1.0, "cancel_requested": false, "result": {"cached": false, "creation_plan_ref": {"hash": "922751f24c2972ddace1a53be083ce15685eb448f02eee4dedff71d5edfcd8c9", "kind": "creation_plan", "revision": 1}, "provider...
[+1 more line; full report in element text]
- `tests/p3/test_du03_workflow.py::test_selection_cache_uses_semantic_plan_and_supersedes_old_waiting_job[same-second_options0]`: AssertionError: assert 'failed' == 'waiting_approval'
  
  - waiting_approval
  + failed
- `tests/p3/test_du03_workflow.py::test_selection_cache_uses_semantic_plan_and_supersedes_old_waiting_job[fade-second_options1]`: AssertionError: assert 'failed' == 'waiting_approval'
  
  - waiting_approval
  + failed
- `tests/p3/test_du03_workflow.py::test_selection_cache_uses_semantic_plan_and_supersedes_old_waiting_job[mode-second_options2]`: AssertionError: assert 'failed' == 'waiting_approval'
  
  - waiting_approval
  + failed
- `tests/p3/test_du03_workflow.py::test_server_validator_boundary_rounding_is_repaired_reviewed_and_rendered`: AssertionError: assert 'failed' == 'waiting_approval'
  
  - waiting_approval
  + failed
- `tests/p3/test_du03_workflow.py::test_server_validator_submicrosecond_boundary_round_trip_renders`: TypeError: 'NoneType' object is not subscriptable
- `tests/p3/test_du03_workflow.py::test_server_validator_exhaustion_preserves_previous_artifact_and_events[unknown-invalid_clip0-SOURCE_UNKNOWN]`: AssertionError: [{"job_id": "55db7424cfae465c9bb8d68713a9b6ea", "project_id": "6e0afd26-dddf-4ade-919a-007627c6c5b2", "type": "assessment", "status": "succeeded", "input_revision": 4, "input_hash": "e745b89f121a811102c356100b569f69d45c3a927390ab3f186051a045503768", "attempt": 1, "progress": 1.0, "cancel_requested": false, "result": {"cached": false, "creation_plan_ref": {"hash": "0520728a776d8a177c9ce6d706371689d7aaa262cfbcd51aa0d57d62490bc36a", "kind": "creation_plan", "revision": 1}, "provider...
[+1 more line; full report in element text]
- `tests/p3/test_du03_workflow.py::test_server_validator_exhaustion_preserves_previous_artifact_and_events[nan-invalid_clip1-TIME_FINITE]`: AssertionError: [{"job_id": "ebce43501183471186a13b8f91a69a6b", "project_id": "d4816b7c-b967-46bd-85a0-ffa141e78473", "type": "assessment", "status": "succeeded", "input_revision": 4, "input_hash": "40f402f7ee221f9a7f815e9d314e15b80f205641079c4a2f6be56a7d68100208", "attempt": 1, "progress": 1.0, "cancel_requested": false, "result": {"cached": false, "creation_plan_ref": {"hash": "7ea981a645fb587f61ed9e08e7d8347211b93780552757e43c1a5835f557ad15", "kind": "creation_plan", "revision": 1}, "provider...
[+1 more line; full report in element text]
- `tests/p3/test_du03_workflow.py::test_server_validator_exhaustion_preserves_previous_artifact_and_events[range-invalid_clip2-TIME_RANGE]`: AssertionError: [{"job_id": "1e337d0920314ff794031e4c214efd6e", "project_id": "b4549f1f-5877-4e45-b086-dc5ac3203d7c", "type": "assessment", "status": "succeeded", "input_revision": 4, "input_hash": "13707f67f68d60c351cb926e98bc374d62cbb487afc2a8418bd0f06a3535fc48", "attempt": 1, "progress": 1.0, "cancel_requested": false, "result": {"cached": false, "creation_plan_ref": {"hash": "0772770f3063868445979c241fd5db03423044a2005ec5a280570de2ef69e57e", "kind": "creation_plan", "revision": 1}, "provider...
[+1 more line; full report in element text]
- `tests/p3/test_du03_workflow.py::test_server_selection_cannot_invoke_render_tool_outside_stage`: AssertionError: assert ('failed' == 'failed'
  
    failed and 'internal_error' == 'invalid_edit_plan'
  
  - invalid_edit_plan
  + internal_error)
- `tests/p3/test_du03_workflow.py::test_retry_of_waiting_analysis_job_is_completed_by_current_approval[selection]`: AssertionError: {"job_id": "40a69a1fa9e449b1bd2a9469e2c774a9", "project_id": "bef9094d-0116-4d71-921c-582b216079e9", "type": "selection", "status": "failed", "input_revision": 8, "input_hash": "6a885e6d5c2db999bc6e0fc2a02a5ee266ed7126a4b492793880983951d268fa", "attempt": 2, "progress": 0.0, "cancel_requested": false, "result": null, "error_code": "internal_error", "error_message": "\u4efb\u52a1\u6267\u884c\u5931\u8d25\uff0c\u53ef\u5b89\u5168\u91cd\u8bd5", "retry_of_job_id": "76aff02bbfc440bfba13...
[+4 more lines; full report in element text]
- `tests/p3/test_du03_workflow.py::test_new_assessment_immediately_fences_old_selection_and_render[render]`: AssertionError: [{"job_id": "9335f1bcd75d4aa09630fc62f17c0a78", "project_id": "b6399364-f9bf-46e0-be79-c576dcbb1078", "type": "assessment", "status": "succeeded", "input_revision": 4, "input_hash": "fe4770c15b0aeb644d698d8a254cede26b5ba21fdd50114c807c5ec6a6193c38", "attempt": 1, "progress": 1.0, "cancel_requested": false, "result": {"cached": false, "creation_plan_ref": {"hash": "3b6d66c42cf210dd267f84e94a8608a8302915c68e9b819bd9bafeb3b855e3ac", "kind": "creation_plan", "revision": 1}, "provider...
[+1 more line; full report in element text]
- `tests/p3/test_du03_workflow.py::test_running_old_render_can_only_be_historical_after_goal_change`: AssertionError: [{"job_id": "6480d52bf73d410286fecb4e895b4c34", "project_id": "697b9a54-b7c9-4093-af67-903c291a19da", "type": "assessment", "status": "succeeded", "input_revision": 4, "input_hash": "72bcf6568879cb24fdaddb5aea2ab1b6aeee3d85268811c6b1528cc8e9b2f35e", "attempt": 1, "progress": 1.0, "cancel_requested": false, "result": {"cached": false, "creation_plan_ref": {"hash": "c5e18bf687659e13de6ef46c33d6502875a93f79eda3dc197ed7258d370fee46", "kind": "creation_plan", "revision": 1}, "provider...
[+1 more line; full report in element text]
- `tests/p3/test_du03_workflow.py::test_delete_completed_project_removes_approvals_artifact_and_media`: AssertionError: [{"job_id": "b22e84e93a414a74a6c8291c164dcc2a", "project_id": "2436f788-8529-4514-b413-a64dc9690110", "type": "assessment", "status": "succeeded", "input_revision": 4, "input_hash": "22ecdae1f8327890c5b6d7fdd1b0f6183f0227a898792526bb514e9dd9cb266b", "attempt": 1, "progress": 1.0, "cancel_requested": false, "result": {"cached": false, "creation_plan_ref": {"hash": "f3b762fce09497107c0edb482627662c29cd596bf356fe526d32501777a62178", "kind": "creation_plan", "revision": 1}, "provider...
[+1 more line; full report in element text]
- `tests/p3/test_du03_workflow.py::test_fade_single_or_too_short_clips_have_visible_safe_fallback[single-clips0-\u53ea\u6709\u4e00\u4e2a\u7247\u6bb5]`: AssertionError: [{"job_id": "0ed77de6ff374555b31be9650dac7bd6", "project_id": "99f8a5e0-18ed-4601-b1c5-be8cf929f2fd", "type": "assessment", "status": "succeeded", "input_revision": 4, "input_hash": "cf7a1de8366d59aed1224a08463d7652e32b092c70f413a7b8d3cbb6c2cd5574", "attempt": 1, "progress": 1.0, "cancel_requested": false, "result": {"cached": false, "creation_plan_ref": {"hash": "b0b5c68b97c00f6f1025ee8f3ca8a36829b183a9c6e5128539682f4cdd67eda3", "kind": "creation_plan", "revision": 1}, "provider...
[+1 more line; full report in element text]
- `tests/p3/test_du03_workflow.py::test_fade_single_or_too_short_clips_have_visible_safe_fallback[short-clips1-\u592a\u77ed]`: AssertionError: [{"job_id": "9489635ea0f1458abd76c94c4942d022", "project_id": "a292ce05-d96b-4989-b7b3-75f3d01a6791", "type": "assessment", "status": "succeeded", "input_revision": 4, "input_hash": "a042fb52b1318b90d266598be77e1c1c739bad710e44e8a8a5a95d3212629918", "attempt": 1, "progress": 1.0, "cancel_requested": false, "result": {"cached": false, "creation_plan_ref": {"hash": "780f76147d292a694426d140437db8d9bec8ad730872d3715307969cea43776a", "kind": "creation_plan", "revision": 1}, "provider...
[+1 more line; full report in element text]
- `tests/p3/test_du03_workflow.py::test_music_mix_fade_and_missing_or_corrupt_music_fallback[missing]`: AssertionError: [{"job_id": "37270b732b164f18ba6ab0271ac68033", "project_id": "7c631adb-6225-4e09-8567-f7faedee2c93", "type": "assessment", "status": "succeeded", "input_revision": 5, "input_hash": "3221d62583938ce0b0516b156e0b5e628334ddcd6e391695ddaf24f9e6d73e3a", "attempt": 1, "progress": 1.0, "cancel_requested": false, "result": {"cached": false, "creation_plan_ref": {"hash": "25248f58d7e589fa39272f790605d655e2c203c41d570b9981a7da36afc96386", "kind": "creation_plan", "revision": 1}, "provider...
[+1 more line; full report in element text]
- `tests/p3/test_du03_workflow.py::test_music_mix_fade_and_missing_or_corrupt_music_fallback[corrupt]`: AssertionError: [{"job_id": "714df56463044d64ada2ecc4af6543cf", "project_id": "82b3f485-1fdf-4d68-973f-c98224346c2f", "type": "assessment", "status": "succeeded", "input_revision": 5, "input_hash": "5106d5e54e69ffa59c9fbceda2656abb6817ea4cfe67e7b584664ebbb1acd7cf", "attempt": 1, "progress": 1.0, "cancel_requested": false, "result": {"cached": false, "creation_plan_ref": {"hash": "249ad5304982d58aa22a1743d37e001389e3fb3b4a128743fbc5af3111a10a7b", "kind": "creation_plan", "revision": 1}, "provider...
[+1 more line; full report in element text]
- `tests/p3/test_du04.py::test_real_proxy_fallback_is_decodable_cached_and_owner_scoped`: AssertionError: {"code":"proxy_failed","message":"浏览器代理暂时生成失败，请重试","retryable":true,"trace_id":"910e5459d8c540c2bff8660be4a73335"}
assert 503 == 200
 +  where 503 = <Response [503 Service Unavailable]>.status_code
- `tests/p3/test_du04_boundaries.py::test_two_user_permissions_media_ranges_and_idempotency_scope`: AssertionError: {"code":"proxy_failed","message":"浏览器代理暂时生成失败，请重试","retryable":true,"trace_id":"7e5d8466bb884ac2b8f619d8d65af894"}
assert 503 == 200
 +  where 503 = <Response [503 Service Unavailable]>.status_code
- `tests/p3/test_du04_proxy_recovery.py::test_corrupt_and_zero_byte_proxy_caches_are_repaired_with_real_media`: AssertionError: {"code":"proxy_failed","message":"浏览器代理暂时生成失败，请重试","retryable":true,"trace_id":"c8414bfd15f24e70994e3b01331dfda6"}
assert 503 == 200
 +  where 503 = <Response [503 Service Unavailable]>.status_code
- `tests/p3/test_du04_proxy_recovery.py::test_proxy_concurrent_cold_and_corrupt_cache_requests_are_consistent`: AssertionError: [(503, 144, 'cc76efc06e84e223a3237d8dd72f4f2c4ce1ccca5f1ac1367a3898106e3ed4d2', '{"code":"proxy_failed","message":"浏览器... '{"code":"proxy_failed","message":"浏览器代理暂时生成失败，请重试","retryable":true,"trace_id":"2e5fc879972c405c97a8b7307dfdf3cc"}')]
assert False
 +  where False = all(<generator object test_proxy_concurrent_cold_and_corrupt_cache_requests_are_consistent.<locals>.<genexpr> at 0x0000011F14984FB0>)
- `tests/p3/test_du04_proxy_recovery.py::test_proxy_staging_recovery_preserves_live_staging_active_producer_and_artifacts`: AssertionError: {"code":"proxy_failed","message":"浏览器代理暂时生成失败，请重试","retryable":true,"trace_id":"006eea9e78da4975bff8c99ff8362e0e"}
assert 503 == 200
 +  where 503 = <Response [503 Service Unavailable]>.status_code
- `tests/p3/test_du04_proxy_recovery.py::test_project_delete_reclaims_project_proxy_staging_and_cache_only`: assert (503 == 200)
 +  where 503 = <Response [503 Service Unavailable]>.status_code
