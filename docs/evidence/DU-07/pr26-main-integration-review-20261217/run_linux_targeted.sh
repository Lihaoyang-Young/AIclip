#!/usr/bin/env bash
set -uo pipefail
cd /home/lpp/pr26-review-linux-01
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=/home/lpp/pr26-review-linux-01
export PATH="/home/lpp/ffmpeg-btbn-9.1-pinned/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
unset LD_LIBRARY_PATH || true
PY=/home/lpp/aiclip-pr26-linux/.venv/bin/python
EV=/mnt/c/Users/lpp/AppData/Local/Temp/opencode/AIclip-du07-pr26-review-20261217/docs/evidence/DU-07/pr26-main-integration-review-20261217
{
  "$PY" --version
  ffmpeg -version | head -n 1
  "$PY" -m pytest -q \
    tests/p3/test_du02.py::test_openapi_exposes_du06_routes_and_unknown_api_error_shape \
    tests/p3/test_du04_boundaries.py::test_edit_during_running_export_keeps_artifact_historical_and_old_success_safe \
    tests/p3/test_du07_dsp_review_fixes.py::test_r001_real_second_new_destination_sharing_violation \
    tests/p3/test_du07_dsp_review_fixes.py::test_r001_real_first_new_destination_sharing_violation \
    'tests/p3/test_du07_dsp_review_fixes.py::test_r001_actual_reference_permission_failure_preserves_consumable_pair[lock]' \
    'tests/p3/test_du07_dsp_review_fixes.py::test_r001_actual_reference_permission_failure_preserves_consumable_pair[readonly]' \
    'tests/p3/test_du07_dsp_review_fixes.py::test_r002_real_source_commit_fence_blocks_last_syscall_window[replace]' \
    'tests/p3/test_du07_dsp_review_fixes.py::test_r002_real_source_commit_fence_blocks_last_syscall_window[inplace]' \
    tests/p3/test_du07_dsp_review_fixes.py::test_interprocess_guard_rejects_writers_and_recovers_after_process_death \
    'tests/p3/test_du07_dsp_review_fixes.py::test_real_synthetic_resource_and_independent_pcm_aac_measurement[1]' \
    'tests/p3/test_du07_dsp_r2_fixes.py::test_r004_lock_named_source_and_real_aliases_are_read_only[plain]' \
    'tests/p3/test_du07_dsp_r2_fixes.py::test_r004_lock_named_source_and_real_aliases_are_read_only[extended]' \
    'tests/p3/test_du07_dsp_r2_fixes.py::test_r004_lock_named_source_and_real_aliases_are_read_only[hardlink]' \
    tests/p3/test_du07_dsp_r2_fixes.py::test_r004_workdir_alias_uses_same_kernel_guard_and_unknown_files_survive \
    --tb=short -p no:cacheprovider --basetemp=/home/lpp/pr26-review-linux-target-01 \
    --junitxml="$EV/linux-target-01.xml"
} > "$EV/linux-target-01.log" 2>&1
exit $?
