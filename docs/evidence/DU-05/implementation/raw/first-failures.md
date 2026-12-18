# DU-05 Developer 原始失败记录（保留首失败，不回写成功）

日期：2026-12-16。以下均是实现过程中实际出现的首次失败/中途状态；后续修复或复测结果另记，不能覆盖这些记录。

## 1. 后端新测试首轮

命令：`.venv\Scripts\python.exe -m pytest tests/p3/test_du05.py -q --tb=short`

首轮结果：2 failed, 3 passed。
- `test_du05_vertical_manual_volume_agent_trim_undo_redo_and_real_export`：provider 默认测试提案返回 `source_out=1_000_000`，测试期望 `500_000`。修复：测试显式设置 provider 提案为 `source_out=500_000`（未放宽产品断言）。
- `test_du05_property_protection_authorization_scope_single_use_and_invalidation`：正确授权返回 `409 proposal_not_pending`。根因：`_commit_candidate` 在批准事务中调用 `_invalidate_waiting_proposals` 时把当前正被批准的 `waiting_approval` Job 也标记为 `cancelled/proposal_stale`，随后更新 Job succeeded 匹配 0 行回滚。修复：`_invalidate_waiting_proposals` 支持 `exclude_job_id`，Agent/批准提交排除当前 Job，只失效其他待批准提案。

第二轮：1 failed（`approve` 幂等重放响应体 `created` 仍为 `True`，期望 `False`）；修复：重放返回 `replayed.model_copy(update={"created": False})`，保留原收据。

第三轮：1 failed（`test_du05_mixed_undo_redo_persists_across_restart_and_new_edit_clears_redo` 断言两个 start=0 字幕中第一个一定是“新分支”，因排序不确定撞到“混合历史”）；修复：按语义断言字幕集合为 `{"混合历史","新分支"}`，撤销后为 `{"混合历史"}`（未放宽产品语义）。

第四轮：5 passed in 17.38s。

## 2. 边界测试首轮

命令：`.venv\Scripts\python.exe -m pytest tests/p3/test_du05_boundaries.py -q --tb=short`

首轮：3 failed。
- 并发/权限测试解包 `_prepare_stack` 返回值数量写错（返回6项，测试解包5项）。
- 上下文测试对 `json.dumps(payload)` 断言未转义引号 `'"timeline_revision":3'`，实际 provider 原始 user prompt 中有该文本，外层 JSON 转义后不存在。修复：测试读取 provider payload 中原始 `AGENT_CONTEXT_JSON` prompt 文本断言。
第二轮：1 failed（并发测试期望 `timeline_command` 文档数为1，实际包含此前 add 的收据共2）；修复：按竞态前实际收据数 +1 断言，同时仍断言只增加一次 revision/一张快照。
第三轮：5 passed in 16.00s。

## 3. 属性级保护新测试首轮

命令：`.venv\Scripts\python.exe -m pytest tests/p3/test_du05.py::test_du05_property_level_protection_and_single_field_grant -q --tb=short`

失败：手动裁切后 `protected_properties` 为 `['duration_us','source_in','source_out']`，期望只保护 `['source_in','source_out']`。根因：通用差异把由源区间派生的 `duration_us` 也标为受保护，导致单字段裁切授权冗余。修复：手动差异中普通 Clip 源区间变化时跳过派生 `duration_us`，只有输出长度单独变化（循环音乐 `timeline_end_us`）才保护 `duration_us`。复测通过（3.41s）。

## 4. 前端类型/测试首轮

- `npm --prefix web run typecheck`：`client.ts` 未使用 `AgentContext` 导入、`AgentAssistant.tsx` 冲突属性类型被推断为 string 而非 ProtectedProperty 联合类型；修复后通过。
- `npm --prefix web test`：新增配置/组件测试首轮1项失败，原因是 AgentAssistant 运行中“发送给 AI”按钮因输入为空 disabled，测试未先输入指令；修复测试先输入指令后通过（`发送给 AI` 仅在有指令时可用是产品预期）。
- `npm --prefix web run check`：typecheck/test/build 通过（65原有+新增；最终数量见summary）。
- `client.du05.test.ts` 首轮失败为测试 mock 把第二次 fetch 配成 job 响应却拿去调 editTimeline 导致校验失败；修正测试为直接断言第一次409 error.details。

## 5. E2E首轮

命令（PATH前置DU05 `.venv\Scripts`）：`npm --prefix web run test:e2e -- e2e/du05.spec.ts`

首轮失败：Agent 裁切已由真实Worker提交（API workspace timeline revision 4、视频 source_out=500000），AI栏已显示“AI 已整批应用”，但断言视频Clip按钮仍显示`2.000s`时超时。后续加强前端：TimelineEditor在渲染期同步采用较新的 `workspace.timeline`（避免仅靠effect延迟），并在外部revision推进时保留未保存属性草稿；E2E修复后连续两次通过（12.7s/12.6s测试体，含启动约33s）；完整E2E累计结果见summary。首次失败未改写为通过记录。

## 6. 主会话b136614进入基线首失败（非Developer代码引入，原样保留）

见 `docs/evidence/DU-05/b136614/summary.md` 与 `raw/baseline-pytest.txt`、`raw/baseline-cache-repeat-{1,2,3}.txt`：全量首轮213 passed/1 failed/9 subtests passed，失败 `test_analysis_cache_restart_and_semantic_invalidation_matrix` 的 `cache-prompt-change` 约21.5秒后 `failed/provider_timeout`；同代码定向复跑3/3通过。首失败保留，根因未定，不标flaky、不改写基线为全绿。

## 7. 运行中人工中止记录

Developer曾在后台启动 `tests/p3` 全量（日志先写 `raw/du05-full-backend-1.txt`），运行到47%时因Developer随后修正了普通裁切不重复保护派生`duration_us`并新增属性级测试，为避免以旧代码结果充当最终累计回归，人工中止该进程并将日志保留为 `raw/du05-full-backend-1-aborted-developer.txt`；人工中止不计为测试失败通过或产品缺陷。

## 8. 第一次最终累计尝试的DU-04边界回归失败（已修复保留）

在修复派生duration_us并加入属性级测试后，Developer第一次重跑 `pytest tests/p3 -q --tb=short`（仅tests/p3目录，154项；日志`raw/du05-full-backend-final.txt`最初内容随后被正确根命令覆盖前已保留下述摘要，此处保留首失败事实）结果：`153 passed, 1 failed, 2 warnings in 408.48s`。
- 失败：`tests/p3/test_du04_boundaries.py::test_reorder_compacts_linked_groups_but_keeps_music_and_detached_subtitle`，断言detached字幕快照在reorder前后不变时，`protected_properties`由`['text','timeline_start','source_in','source_out']`被重排为`['source_in','source_out','text','timeline_start']`。根因：手动差异对未改变任何字段的既有Clip也调用`sorted(protected)`重排了已有列表。修复：仅在确有新增保护字段时更新（并对新增集合排序），未改变任何既有测试断言；定向复测该用例+DU-05 14项共15 passed in 37.95s。
- 同轮warning：`test_du05_contract.py`用`subprocess.run(text=True)`在Windows默认gbk下读取`export_openapi.py --check`中文输出引发线程`UnicodeDecodeError`（返回码仍0）。修复为显式`encoding="utf-8", errors="replace"`。
- 同时发现该命令只收集`tests/p3` 154项，而主会话基线命令是根目录`pytest -q`（含tests根下既有P2回归共214项+新增14=228项）。因此按基线等价根命令`pytest -q`重跑最终代码，实际结果228 passed/1 warning/9 subtests passed in 439.33s，日志为`raw/du05-full-backend-final.txt`（最终版）；本次153/1失败记录保留于本段不删除。
