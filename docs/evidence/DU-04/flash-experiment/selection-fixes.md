# DU-04 Developer A2 修复：F01/F02/F03 + F04 接线

- 角色：Developer协作者（非独立Reviewer；不签R-04/HC-04，也不将F04标为通过）
- 工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du04`
- 共享 HEAD：`44cdbbb7f37b6986851651b91fa081d00fb9bfa6`
- 产品基线：`269241e45f9a72c0ae2b0efde15709988bc158b8`
- 开始时间：2026-12-15T21:14:07+08:00
- 验证结束时间：2026-12-15T21:31:49+08:00
- 独占修改文件：`server/plans.py`、`server/analysis.py`、新增 `tests/p3/test_du04_selection.py`、本报告与本任务日志。未修改 `timeline.py`、`timeline_models.py`、`timeline_render.py`、`timeline_subtitles.py`、`jobs.py`、`worker.py`、前端、原测试、`backend.md` 或 DU-09；未 commit/push。

## 结论

- F01/F02/F03 已修复并由新增真实本地Provider测试验证：`tests/p3/test_du04_selection.py` 最终 **10 passed**；累计 `tests/p3/test_du03_workflow.py` 最终 **42 passed**。
- F04 已完成主代理要求的 `plans.py`/`analysis.py` 接线（`timeline_subtitles` handler 枚举 + cut 路径 pending 创建 `timeline_subtitles` Job + helper 恢复后经 `expected_timeline_ref` 继续创建 render + 重放幂等）；主代理随后已加入 `metadata.legacy_subtitles_pending` 标记、pending 手动导出阻止与 `TimelineService.selection_base_matches` 接口，本任务已切换为调用该统一接口。接线后 `tests/p3/test_du04_legacy_subtitles.py` **4 passed**、`tests/p3/test_du04_selection.py` **10 passed**、`tests/p3/test_du03_workflow.py` **42 passed**。以上均为 Developer 本地离线执行，不是独立 R-04 或 HC-04 结论。

## 修复内容

### F-01 只读初始化与审批重放/旧任务恢复

- **新 approval 原子固定 base**：`PlanService.approve` 在 `milestone="creation"` 的新批准事务内调用 `_ensure_timeline_for_selection`，在同一 `BEGIN IMMEDIATE` 事务中创建/迁移初始 active Timeline（默认 `metadata={"origin":"user"}`、空 tracks、rev1）并把 `active_timeline_id/ref` 与 `workflow_stage` 一起提交。不嵌套第二写事务，不额外多推进 project_revision；后续只读 `GET /timeline` 直接返回已存在 rev1，不再造成 base 漂移。
- **重放不重新捕获 base**：`_queue_next` 对已有同幂等键 Job（`selection:<approval_id>`、`subtitles:<approval_id>` 或 `render:<approval_id>`）在相应状态下直接返回当前项目，不重建输入/不触发 `idempotency_conflict`；creation/cut 批准重放返回 200、不新增 Job、不改变 Timeline/project_revision。
- **升级前旧 selection Job 恢复**：`PlanService.selection_base_ref` 统一调用主代理在 `TimelineService.selection_base_matches(connection, owner_id, project_id, base_timeline_ref) -> bool` 提供的单一判断（`import_legacy` 事务内同样复用）；对冻结输入缺少 `base_timeline_ref` 或显式 `null` 的旧任务，仅当 `active.revision==1`、Timeline `origin=="user"` 且空 tracks、timeline 最大 revision==1 且无 `timeline_command` 文档时才视为只读初始化兼容；返回 effective base 供后续转换/CAS。真正手改（哪怕之后又删除到空，revision>1 且有 timeline_command）仍 409 `timeline_conflict`，不会覆盖手动编辑。本任务不再保留重复判断逻辑。
- 审批事务内初始化 Timeline 复用既有 `_next_revision/_store/_convert_legacy` 等内部方法，不需要修改 `timeline.py` 额外接口。

### F-02 调用前复核 base，保留最终事务 CAS

- `AnalysisService._assert_selection_base` 校验项目 active、`selection_input_hash`/`creation_plan_ref` 未变，并调用 `PlanService.selection_base_ref`；不匹配立即 409 `timeline_conflict`（被新评估取代则 409 `stale_job`）。
- 在 `AnalysisService.select` 的 `_stage_workspace`/模型调用之前调用一次；在模型返回后、ASR `transcribe_selected` 调用之前再次调用。手动编辑发生在排队前或模型调用期间时，任务不会调用模型/ASR（模型已发出的调用无法撤回，但 ASR 计数保持0）。
- `PlanService.publish_edit` 在写事务内仍重新计算 effective base 并调用 `TimelineService.import_legacy`；最终 CAS 保留，手改冲突整事务回滚，不写 edit_plan/Timeline。

### F-03 ASR 字幕统一校验（复用 validate_captions）

- 在 `server/analysis.py` 新增可复用函数：
  `sanitize_asr_captions(rows, sources) -> tuple[tuple[Caption, ...], tuple[str, ...]]`
  - 复用 `core.schemas.validate_captions` 校验类型（非字符串/null 等）、空白、NUL、长度(<=250)、source_id、时间范围与数量上限；无效行丢弃，不把 `None` 变 `"None"`，不抛 `internal_error`。
  - 有丢弃时返回一条 warning：`已跳过 N 条无效字幕。`；与 `transcribe_selected` 原警告合并写入 Timeline metadata `warnings`。
  - 返回的 `Caption` 元组与 `TimelineService._convert_legacy` 兼容，可被 F04 `timeline_subtitles` 按需复用（当前 `timeline_subtitles.py` 自行调用 validate_captions 并使用自己的 `已丢弃 N 条无效识别字幕。` 文案，本任务未改该文件）。
- `AnalysisService.select` 在 ASR 返回后调用该函数再传给 `publish_edit`。

### F-04 接线（仅 plans.py / analysis.py）

- `AnalysisService.handlers` 在 `self.timelines is not None` 时加入 `"timeline_subtitles": LegacySubtitleRestorer(self).restore`。
- `PlanService._queue_next` 新增可选参数 `expected_timeline_ref=None`：
  - `milestone="cut"` 时读取当前 Timeline；若尚未 active 先调用 `timelines.get_or_create` 并刷新 `project_revision`/state（保留 legacy 迁移与 pending 标记生效后再判断），再严格校验 `expected_timeline_ref`，不匹配 409 `timeline_conflict`。
  - 若 `timeline.metadata.legacy_subtitles_pending is True`：创建 `timeline_subtitles` Job，冻结输入 `{edit_plan_ref, analysis_settings, timeline_ref, timeline, approval_id}`，`idempotency_key=f"subtitles:{approval_id}"`，`state_changes={subtitle_job_id, subtitle_input_hash, workflow_stage:"prepare_subtitles"}`，不创建 render。重放时若 timeline 仍 pending 且该 subtitle Job 已存在则直接返回原项目，不重新捕获变化后的输入。
  - Timeline ready（pending 非 true，包括恢复提交后 helper 调用同一 `_queue_next`）时走 render 路径，使用 `expected_timeline_ref` CAS 后的冻结 IR 创建 `render:<approval_id>` Job；已存在 render Job 时幂等返回，不会被历史 `timeline_subtitles` Job 挡住。
- 未改 `jobs.py` 重试 pointer 与 `worker.py` semaphore（主代理已完成）。主代理加入 `timeline.py` pending 标记、pending 导出阻止与 `selection_base_matches` 后，本任务运行 F04 测试与累计回归：`tests/p3/test_du04_legacy_subtitles.py` 4 passed（日志 `legacy-subtitles-after-wiring.log`）。仍需独立Reviewer与HC-04，不视为本任务签核。

## 测试与原始日志（均在 `docs/evidence/DU-04/flash-experiment/`）

环境：Windows / Python 3.13.14 / pytest 9.2.0 / 真实本地 FFmpeg 合成1秒测试视频；Provider与ASR均为本机 loopback 确定性 HTTP 桩，带 `analysis_calls`/`asr_calls` 计数器；未读Key/私有媒体，未调用付费Provider。

| 日志 | 命令 | 结果 | 说明 |
| --- | --- | --- | --- |
| `selection-first-fail.log` | `.venv\Scripts\python.exe -m pytest -q tests/p3/test_du04_selection.py` | **5 failed**（17.03s） | 修复前首次失败：F01 approval 后 Timeline 仍为 None；F02 旧 selection 在冲突前实际产生 `(analysis=2, asr=1)`/模型调用期间 ASR=1；F03 无效ASR行导致 `internal_error`。日志保留。 |
| `selection-after-fix.log` | 同上 | **5 passed**（17.12s） | F01-03 修复后、追加旧任务边界前。 |
| `selection-after-fix-2.log` | 同上 | **10 passed**（35.28s） | 加入 F01 升级前旧 Job/重试/手改后清空边界 + F04 接线后全绿；仅依赖 `StarletteDeprecationWarning`。 |
| `selection-after-fix-3.log` | 同上 | **10 passed**（34.25s） | 切换调用主代理 `selection_base_matches` 统一判断后的最终全绿。 |
| `legacy-subtitles-after-wiring.log` | `.venv\Scripts\python.exe -m pytest -q tests/p3/test_du04_legacy_subtitles.py` | **4 passed**（12.61s） | 主代理加入 pending 标记/导出阻止后，本任务F04接线结果；真实本地ASR计数、真实FFmpeg解码。 |
| `selection-du03-workflow.log` | `.venv\Scripts\python.exe -m pytest -q tests/p3/test_du03_workflow.py` | **42 passed**（184.65s） | F04 接线前累计 DU-03 workflow。 |
| `selection-du03-workflow-after-wiring.log` | 同上 | **42 passed**（192.64s） | F04 接线后累计回归；仅依赖 `StarletteDeprecationWarning`。 |
| `selection-du03-workflow-final.log` | 同上 | **42 passed**（181.99s） | 接入 `selection_base_matches` 统一接口后的最终累计回归；仅依赖 `StarletteDeprecationWarning`。 |

新增 `tests/p3/test_du04_selection.py` 覆盖（10项）：

1. `test_f01_readonly_timeline_init_does_not_conflict_and_replay_is_idempotent`：批准 creation 固定 base=rev1 空 Timeline；`GET /timeline` 只读不推进 revision；批准前后重放返回200且不新增Job/不重捕获base；selection 正常完成（真实本地Provider analysis=2/asr=1），Timeline rev2 有视频与原声/字幕，warning为空。
2. `test_f02_manual_edit_before_selection_rejects_attempt_and_retry_without_provider_calls`：批准后真实手改 rev2；selection 原任务与重试均 `failed/timeline_conflict` 且Provider计数保持`(1,0)`；手改Timeline保留、无edit_plan写入；手改后批准重放仍200且不新捕获base/不新增Job。
3. `test_f02_manual_edit_during_model_call_blocks_asr_before_it_starts`：选择模型调用在loopback被事件门控阻塞时手改Timeline rev2；释放后selection `timeline_conflict`，analysis计数2、**asr_calls=0**，无edit_plan/手改保留。
4. `test_f03_asr_rows_are_validated_and_invalid_rows_discarded_with_warning`：真实本地Provider返回有效+null+空串+空白+数字+NUL+超长+越界时间行；selection `waiting_approval`、仅2条有效字幕（文本归一化、时间映射正确）、无`"None"`、warning含`已跳过 7 条无效字幕`。
5. `test_f03_caption_validation_covers_source_type_and_time_ranges`：经 `transcribe_selected` 返回未知source、负时间、超出源时长、null、NUL等行；仅保留合法行，保留原ASR warning并追加`已跳过 5 条无效字幕`，Provider ASR调用保持0（该边界用monkeypatch注入原始行，非付费ASR）。
6. `test_f01_pre_fix_queued_selection_without_base_recovers_after_readonly_init`（参数 `missing`/`null`）：把已排队Job/项目状态还原为升级前冻结输入（无`base_timeline_ref`键或显式`null`、无active Timeline），随后仅 `GET /timeline` 初始化空rev1（无手工编辑），原Job成功完成`waiting_approval`、analysis/asr=(2,1)、Timeline rev2；原批准重放仍200幂等。
7. `test_f01_retry_of_pre_fix_terminal_selection_recovers_after_readonly_init`（`failed+missing`、`interrupted+null`）：旧Job终态后仅GET初始化空rev1，经真实`/jobs/{id}/retry`创建保持旧输入形状的attempt，执行成功、计数=(2,1)、Timeline rev2；原失败/中断记录保留。
8. `test_f01_manual_edit_then_delete_empty_rev_cannot_bypass_selection_conflict`：旧Job base缺失场景下先真实手改添加再删除至空（rev3，timeline_command=2）；selection及重试仍`timeline_conflict`且Provider计数保持`(1,0)`，空状态/manual编辑不被覆盖，无edit_plan写入。
9-10. 上述第1-5项中其余F01/F02/F03测试共同构成10项全绿；具体见测试文件与日志。

## 未测/限制

- 未运行全量pytest、前端类型检查/Vitest/E2E、OpenAPI脚本、真实服务器部署或付费模型/ASR；未读Key/私有视频，未触碰DU-09。
- F01升级前旧Job边界通过真实SQLite中还原旧冻结输入/状态形状模拟（未持有真实旧版本SQLite备份文件）。
- F04 测试（4项）由本任务在主代理完成 pending 标记与导出阻断后运行通过，但仅覆盖现有 `test_du04_legacy_subtitles.py` 场景；独立Reviewer尚未复核，且不属于本任务原F01-03范围，不据此单独宣布F04整体通过。
- F03 source/time 异常行的覆盖通过 monkeypatch `core.transcription.transcribe_selected` 注入（loopback ASR协议无法产生未知source等行），其余 null/空串/空白/类型/NUL/超长/时间异常通过真实本地 loopback Provider 走完整HTTP链路。
- 本报告为Developer修复记录，不是独立R-04结论。
