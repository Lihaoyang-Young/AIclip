# Previous 43 failures vs current root run

Statuses are observed per-node results, not claims of identical root cause.

Old log SHA256: `24f801857c8a916b6685fd3dc792320c6c13c02d2ae1880ed071dfa8ae4fb22b`

| Previous failed node | Current |
| --- | --- |
| `tests/p3/test_du03.py::test_audio_asset_upload_probe_and_media_download` | passed |
| `tests/p3/test_du03_workflow.py::test_custom_assessment_prompt_keeps_goal_and_exact_skill_nodes` | passed |
| `tests/p3/test_du03_workflow.py::test_default_assessment_prompt_grounding_and_preset_metadata` | passed |
| `tests/p3/test_du03_workflow.py::test_collaborative_real_api_local_provider_ffmpeg_cache_and_failure_recovery` | failure |
| `tests/p3/test_du03_workflow.py::test_auto_mode_uses_server_side_approvals_without_waiting` | failure |
| `tests/p3/test_du03_workflow.py::test_fine_mode_requires_preference_before_cut_and_render` | failure |
| `tests/p3/test_du03_workflow.py::test_server_subtitles_persist_mapped_vtt_and_are_burned_into_real_frames` | failure |
| `tests/p3/test_du03_workflow.py::test_server_silent_input_skips_asr_and_exports_legal_silent_audio` | failure |
| `tests/p3/test_du03_workflow.py::test_server_asr_failure_warns_and_preserves_decodable_original_audio` | failure |
| `tests/p3/test_du03_workflow.py::test_short_music_loops_and_muting_original_removes_its_tone` | failure |
| `tests/p3/test_du03_workflow.py::test_concurrent_identical_assessment_submission_creates_one_job_and_conversation` | passed |
| `tests/p3/test_du03_workflow.py::test_simultaneous_fresh_key_assessments_share_one_atomic_job` | passed |
| `tests/p3/test_du03_workflow.py::test_analysis_timeout_is_visible_and_retry_succeeds_without_stale_pointer` | passed |
| `tests/p3/test_du03_workflow.py::test_complete_workspace_restart_preserves_current_artifact_and_download` | failure |
| `tests/p3/test_du03_workflow.py::test_selection_cache_uses_semantic_plan_and_supersedes_old_waiting_job[same-second_options0]` | failure |
| `tests/p3/test_du03_workflow.py::test_selection_cache_uses_semantic_plan_and_supersedes_old_waiting_job[fade-second_options1]` | failure |
| `tests/p3/test_du03_workflow.py::test_selection_cache_uses_semantic_plan_and_supersedes_old_waiting_job[mode-second_options2]` | failure |
| `tests/p3/test_du03_workflow.py::test_new_assessment_supersedes_old_waiting_and_goal_aba_stays_consistent` | passed |
| `tests/p3/test_du03_workflow.py::test_analysis_cache_restart_and_semantic_invalidation_matrix` | passed |
| `tests/p3/test_du03_workflow.py::test_analysis_cache_does_not_reanalyze_render_only_or_project_metadata_changes` | passed |
| `tests/p3/test_du03_workflow.py::test_server_validator_boundary_rounding_is_repaired_reviewed_and_rendered` | failure |
| `tests/p3/test_du03_workflow.py::test_server_validator_submicrosecond_boundary_round_trip_renders` | failure |
| `tests/p3/test_du03_workflow.py::test_server_validator_exhaustion_preserves_previous_artifact_and_events[unknown-invalid_clip0-SOURCE_UNKNOWN]` | failure |
| `tests/p3/test_du03_workflow.py::test_server_validator_exhaustion_preserves_previous_artifact_and_events[nan-invalid_clip1-TIME_FINITE]` | failure |
| `tests/p3/test_du03_workflow.py::test_server_validator_exhaustion_preserves_previous_artifact_and_events[range-invalid_clip2-TIME_RANGE]` | failure |
| `tests/p3/test_du03_workflow.py::test_server_selection_cannot_invoke_render_tool_outside_stage` | failure |
| `tests/p3/test_du03_workflow.py::test_existing_but_stale_approval_is_rejected_before_job_queue[False]` | passed |
| `tests/p3/test_du03_workflow.py::test_existing_but_stale_approval_is_rejected_before_job_queue[True]` | passed |
| `tests/p3/test_du03_workflow.py::test_s2_gap_pickup_traceability_and_scoped_cache_invalidation` | passed |
| `tests/p3/test_du03_workflow.py::test_s2_assessment_rejects_fabricated_evidence_for_missing_footage` | passed |
| `tests/p3/test_du03_workflow.py::test_retry_of_waiting_analysis_job_is_completed_by_current_approval[assessment]` | passed |
| `tests/p3/test_du03_workflow.py::test_retry_of_waiting_analysis_job_is_completed_by_current_approval[selection]` | failure |
| `tests/p3/test_du03_workflow.py::test_new_assessment_immediately_fences_old_selection_and_render[selection]` | passed |
| `tests/p3/test_du03_workflow.py::test_new_assessment_immediately_fences_old_selection_and_render[render]` | failure |
| `tests/p3/test_du03_workflow.py::test_running_old_render_can_only_be_historical_after_goal_change` | failure |
| `tests/p3/test_du03_workflow.py::test_delete_cancels_queued_or_waiting_job_and_reclaims_only_target_project[False]` | passed |
| `tests/p3/test_du03_workflow.py::test_delete_cancels_queued_or_waiting_job_and_reclaims_only_target_project[True]` | passed |
| `tests/p3/test_du03_workflow.py::test_running_worker_delete_waits_for_cancellation_and_late_reply_cannot_resurrect` | passed |
| `tests/p3/test_du03_workflow.py::test_delete_completed_project_removes_approvals_artifact_and_media` | failure |
| `tests/p3/test_du03_workflow.py::test_fade_single_or_too_short_clips_have_visible_safe_fallback[single-clips0-\u53ea\u6709\u4e00\u4e2a\u7247\u6bb5]` | failure |
| `tests/p3/test_du03_workflow.py::test_fade_single_or_too_short_clips_have_visible_safe_fallback[short-clips1-\u592a\u77ed]` | failure |
| `tests/p3/test_du03_workflow.py::test_music_mix_fade_and_missing_or_corrupt_music_fallback[missing]` | failure |
| `tests/p3/test_du03_workflow.py::test_music_mix_fade_and_missing_or_corrupt_music_fallback[corrupt]` | failure |

## Other current failures

- `tests/p3/test_du02.py::test_migration_checksum_future_version_partial_rollback_and_backup_failure`: server.database.MigrationError: Consistent pre-migration backup failed
- `tests/p3/test_du02.py::test_consistent_backup_atomic_write_and_immutable_publication`: server.database.MigrationError: Consistent pre-migration backup failed
- `tests/p3/test_du03.py::test_v1_to_v2_preserves_related_data_backup_and_failed_upgrade_rolls_back`: server.database.MigrationError: Consistent pre-migration backup failed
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
