# DU-04 Developer A3 修复：R04-R1-F04 / R04-R1-F05（代理缓存完整性、并发恢复与 staging 回收）

- 角色：Developer协作者（非独立Reviewer；不修改 `review-r1-backend.md` 或 Reviewer 原始探针/日志，也不签 R-04 结论）
- 工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du04`
- 共享 HEAD：`4f767a3de8f16b2f1aa1a0495c24e94dfa1980ea`
- 产品基线：`269241e45f9a72c0ae2b0efde15709988bc158b8`
- 开始时间：2026-12-15T22:08:54+08:00
- 验证结束时间：2026-12-15T22:13:28+08:00
- 独占修改文件：`server/assets.py`、`server/services.py`（仅项目删除的派生 staging 回收）、新增 `tests/p3/test_du04_proxy_recovery.py`、本报告与本任务日志。未修改 `timeline.py`/`analysis.py`/`plans.py`/`timeline_subtitles.py`/`app.py`/前端/OpenAPI/现有测试/R1报告与原探针；未 commit/push；未读Key/私有媒体、未调用真实Provider、未触碰DU-09。

## 修复内容

### R04-R1-F04 代理缓存完整性与受控重建（`server/assets.py`）

- **持久 hash/size 旁路元数据**：受控代理缓存 `proxies/{project_id}/{cache_id}.mp4` 旁边原子写入 `{cache_id}.mp4.json`（经 `atomic_write_bytes`），记录 `schema_version=1`、`asset_id`、`cache_id`、`source_content_hash`、`content_hash`、`size_bytes`。命中前校验元数据字段、非零文件大小、Asset源hash一致，并以流式 `hash_file` 核对内容 hash（不调用 FFmpeg、不做全片解码，仅线性文件读取），可检测大小不同/相同大小内容篡改/零字节/缺失或不匹配 sidecar/旧版无 sidecar 缓存。
- **受控重建与并发/进程互斥**：缓存失效时在项目作用域 staging 目录 `work/proxies/{project_id}` 创建 `{cache_id}.lock`（`O_CREAT|O_EXCL` + token），跨线程/进程串行修复；等待方获得锁后重新校验（别的请求已修复则直接返回）。陈旧锁按 `max(300, 2*job_lease_seconds)` 宽限回收；等待超时返回可重试 503 `proxy_busy`。生成仍走真实 FFmpeg 并完整解码校验 staging，计算 hash/size 后在锁内清理损坏的旧派生目标并用 `AtomicFileStore.publish` 原子发布，再原子写 sidecar；staging 在 `finally` 清理。`RuntimeError/OSError/ValueError` 统一映射为可重试 503 `proxy_failed`，零字节缓存不再触发不可覆写永久500。
- **原片不可变与权限不变**：`proxy_path` 始终先走 `media_path` 校验 owner 与源文件 hash/size；只写 `proxies/` 派生缓存与 `work/proxies/{project_id}` staging，不触碰 `media/` 原片、artifact 或用户文件。

### R04-R1-F05 staging 回收与项目删除边界（`server/assets.py`、`server/services.py`）

- **staging 项目作用域**：新代理 staging 落在 `work/proxies/{project_id}/{cache_id}-{uuid}.mp4`，锁为同目录 `{cache_id}.lock`。
- **`reconcile_files`（Worker.recover 调用）**：新增计数 `proxy_staging_removed`。仅扫描 `work/proxies` 下的派生残留（含旧版本扁平 crash leftover 与新项目子目录 staging/lock），仅删除 mtime 达到 `max(300, 2*job_lease_seconds)` 宽限的文件；跳过本进程活跃 staging 集合，并跳过存在新鲜同前缀 lock 的跨进程活跃 staging；清理空目录。不扫描/删除 `media/`、`artifacts/`、有效 `proxies/` 缓存或 `work/` 其他内容。
- **项目删除清理**：`ProjectService.cleanup_deleted_files` 在现有 media/artifact/proxy 缓存清理之外，安全解析并仅删除已删除项目的 `work/proxies/{project_id}` 目录（`relative_to` 约束在 `work/proxies` 内，不删根目录、不碰其他项目），保持 tombstone 可重入；不删除其他项目原片、代理缓存、成片或 staging。

## 测试与原始日志（均在 `docs/evidence/DU-04/flash-experiment/`）

新增 `tests/p3/test_du04_proxy_recovery.py`，全部为真实 FastAPI TestClient + SQLite + Worker + 真实 FFmpeg/FFprobe/完整解码与 AAC 属性断言，本地 lavfi 合成1秒视频，无付费Provider/Key/私有媒体。

| 日志 | 命令 | 结果 | 说明 |
| --- | --- | --- | --- |
| `review-fix-proxy-first-fail.log` | `.venv\Scripts\python.exe -m pytest -q tests/p3/test_du04_proxy_recovery.py` | **4 failed**（15.09s） | 修复前首次失败并保留：坏非零缓存被200原样返回；并发损坏恢复后解码失败；staging recover 无 `proxy_staging_removed` 且旧残留未清；项目删除 recover 同样未清理。 |
| `review-fix-proxy-after.log` | 同上 | **4 passed**（19.04s） | 第一版修复后全绿；仅 `StarletteDeprecationWarning`。 |
| `review-fix-proxy-after-2.log` | 同上 | **4 passed**（17.98s） | 增加跨进程新鲜锁保护与额外work安全断言后的最终全绿；仅 `StarletteDeprecationWarning`。 |
| `review-fix-proxy-targeted-regression.log` | `.venv\Scripts\python.exe -m pytest -q` 定向运行 `test_du04.py::test_real_proxy_fallback_is_decodable_cached_and_owner_scoped`、`test_du03.py::test_worker_recovers_stale_upload_and_media_orphans_with_live_grace`、`test_du04_boundaries.py::test_two_user_permissions_media_ranges_and_idempotency_scope`、`test_du03_workflow.py::test_delete_completed_project_removes_approvals_artifact_and_media` | **4 passed**（13.24s） | 既有代理权限/Range/缓存回归、上传/media回收宽限、跨用户权限、已完成项目删除产物清理均通过。 |
| `review-fix-proxy-regression-2.log` | 定向运行 `test_du03_workflow.py::test_delete_cancels_queued_or_waiting_job_and_reclaims_only_target_project`、`::test_running_worker_delete_waits_for_cancellation_and_late_reply_cannot_resurrect`、`test_du03_jobs.py::test_recovery_preserves_ready_artifact_and_removes_pending_or_orphan_files`、`::test_lease_fencing_recovery_and_delete_late_completion` | **5 passed**（9.69s） | 删除取消/运行中等待/延迟回包隔离、Artifact/孤儿文件恢复、lease recovery 回归通过。 |

新增4项测试覆盖：

1. `test_corrupt_and_zero_byte_proxy_caches_are_repaired_with_real_media`：首次真实代理640×360 H.264/yuv420p/AAC 48k完整解码；替换为不同大小坏字节、相同大小全变字节、0字节缓存后请求均恢复为200可解码正确代理且缓存文件同步修复；owner校验（他人proxy 404）、原片字节/hash不变、staging无残留。
2. `test_proxy_concurrent_cold_and_corrupt_cache_requests_are_consistent`：4并发×3轮新项目冷缓存全部200且同hash、原片不变；并发4请求面对非零损坏缓存与零字节缓存均全部200、同hash、修复后真实解码有效、staging清空。
3. `test_proxy_staging_recovery_preserves_live_staging_active_producer_and_artifacts`：先真实导出成片；创建旧扁平/旧项目残留+新鲜项目残留+无关用户/工作文件；`Worker.recover()` 清旧留新、无关文件不动、上次成功成片下载字节不变、代理与原片可用；时间前移后陈旧新鲜残留被清；门控真实代理生成验证项目作用域 staging 与活跃生产者（旧mtime）不被recover误删，完成后成功返回且staging清理。
4. `test_project_delete_reclaims_project_proxy_staging_and_cache_only`：两项目各自真实代理与B项目真实成片；旧扁平残留经recover清理；删除A后A代理缓存目录与项目staging清除，B的代理缓存（字节hash不变且解码有效）、原片、成片下载、项目staging及源fixture均保留；A的media不可再读；无广域清work。

## 未测 / 限制

- 未运行全量pytest、前端类型检查/Vitest/E2E、OpenAPI脚本、真实服务器部署；未修改/重跑 Reviewer 原始探针（由主代理/Reviewer 复审）。
- 代理缓存命中采用流式 SHA-256 校验（无 FFmpeg全片解码），代价随代理文件大小线性增长；未做512MiB大文件/磁盘配额性能基准。
- 跨进程活跃 staging 保护依赖新鲜 lock 文件与 mtime 宽限（同进程另有活跃集合保护）；未使用真实 OS 强杀/多主机进程竞争测试，崩溃残留与活跃生产者通过真实文件/锁状态与线程门控模拟。
- 未测试真实非Windows文件系统权限/符号链接攻击；项目删除对正在进行的代理请求的跨进程竞态未作压力测试。
- 以上为Developer本地验证，不构成独立R-04或HC-04结论；F-06等其余Reviewer发现不在本任务范围。
