# DU-04 Developer B5：TimelineEditor 旧计划字幕显式恢复入口

角色：Developer 协作者（非独立 Reviewer；未声称 R-04/HC-04 通过）。

- 工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du04`
- 基线 HEAD：`5fd7fa664e3395e6b20f4957d8a1774cb9e6e818`（本子任务修改未提交；工作区中 server/client/generated 等改动由主代理并行产生）
- 开始时间：`2026-12-15T22:17:33+08:00`
- 结束时间：`2026-12-15T22:21:20+08:00`
- 修改文件（仅此 2 个产品/测试文件 + 本证据）：
  - `web/src/components/TimelineEditor.tsx`
  - `web/src/components/TimelineEditor.test.tsx`
  - `docs/evidence/DU-04/flash-experiment/frontend-subtitle-recovery.md` 与 `raw/frontend-subtitle-recovery-*` 日志
- 未改动：其他页面/组件、`web/src/api/client.ts`、OpenAPI/契约、后端、旧 E2E；未新增或运行 E2E、未运行 build；未 commit/push、未启动子代理、未读 Key/私有媒体/DU09、未调用 Provider。

## UI 行为

位置：`TimelineEditor.tsx`。

1. **Pending 判定与入口显示**
   - 使用当前 envelope 的 `timeline?.metadata?.legacy_subtitles_pending === true` 判定。
   - pending 时渲染 `role="region" aria-label="旧计划字幕恢复"` 区块（不隐藏）：
     - 解释文案：`旧计划字幕尚未恢复，恢复完成前暂不能导出当前 Timeline。请先在“素材准备”确认开剪；若恢复被取消或因编辑冲突失败，可点击右侧按钮基于当前 revision 重新排队，现有手改会保留。`
     - 按钮文字：`恢复旧计划字幕`。
   - pending 时“导出当前 Timeline”按钮 `disabled`，并带 `title="旧计划字幕尚未恢复，请先恢复旧计划字幕后导出"`；恢复入口仍可见且可用（非 busy/disabled 时）。
   - 非 pending（`metadata` 缺失/空/`legacy_subtitles_pending:false`/非 true）不渲染恢复区块与按钮，导出按钮行为保持原样。
2. **点击恢复**
   - 不自动发请求；仅在用户点击时调用 `recoverTimelineSubtitles(projectId, input)`。
   - 从点击时当前 `envelope.timeline` 读取 `timeline_id` 与 `expected_revision`（不是旧 workspace 快照），并每次生成新 key：`subtitle-recovery-${crypto.randomUUID()}`；不重放旧批准 key、不绕过 cut 授权（授权由后端 `approval_required` 409 校验，UI 不自行判定/跳过）。
   - 复用组件 `busy/busyRef/requestSequence/onBusyChange`：点击后立即 `busyRef=true`、`setBusy(true)`、`onBusyChange(true)`（parent `workflowBusy` 导航锁保持），等待 `recoverTimelineSubtitles` 返回后仍保持 busy 直至 `await onRefresh()` 完成，最后在 `finally` 释放并恢复控件/导航；`onRefresh` 失败也释放 busy。
3. **成功/重放反馈与原轮询衔接**
   - `result.created === true`：显示 `已排队恢复旧计划字幕任务，完成后会自动刷新时间轴状态。`（notice `role=status`）。
   - `result.created === false`（同键/已有活动恢复任务重放）：显示 `旧计划字幕恢复任务已在队列中，完成后会自动刷新时间轴状态。`
   - 成功调用原 `onRefresh()`；WorkspacePage 收到包含 queued/running 任务的 workspace 后沿用既有 `shouldPoll`/`refreshWorkflow` 轮询；任务完成使 `legacy_subtitles_pending=false` 且 timeline revision 增加后，现有 workspace adoption effect 自动刷新 envelope 并隐藏恢复区块。TimelineEditor 不新增独立轮询器。
   - 若恢复已受理但 `onRefresh()` 失败：保留“已排队”notice，同时显示 `旧计划字幕恢复任务已排队，但刷新工作区失败：…。请稍后点“载入最新”。`，释放 busy。
4. **失败反馈与草稿保护**
   - 捕获 `ApiError` 404/409：显示后端可理解消息 + `当前旧计划字幕仍待恢复，现有手改和草稿仍保留。`；409 追加 `请按提示在“素材准备”确认开剪或载入最新版本后重试。`，404 追加 `请确认项目仍存在且当前账号可访问后重试。`
   - 失败不修改 envelope、不重置 `selectedId`、不清空任何输入状态/冲突草稿；恢复入口保持显示，busy 释放后可重试。

## 新增单测（真实 React 渲染 + mock API 模块 + 受控 Deferred）

`web/src/components/TimelineEditor.test.tsx` 新增 5 条：

1. `shows the legacy subtitle recovery entry with guidance and disables export only while pending`：pending 时显示区域/说明（素材准备、确认开剪、取消、编辑冲突、当前 revision、现有手改会保留、恢复完成前暂不能导出）、按钮可点击且**未点击前不调用 recover**、导出 disabled + title；unmount 后非 pending 不显示区域/按钮且导出 enabled。
2. `queues legacy subtitle recovery from the current envelope with a fresh UUID key and holds busy through onRefresh`：envelope revision 4 → body `{timeline_id:"timeline-1",expected_revision:4,idempotency_key: subtitle-recovery-<uuid>}`；点击后 busy `[true]`、按钮 disabled；resolve 202 后 `onRefresh` 调用且仍 busy，notice 含“已排队”；resolve `onRefresh` 后才 `[true,false]` 并可再次点击；第二次点击 key 为新的不同 UUID，created=false 显示队列中。
3. `releases busy, keeps the pending recovery entry and preserves the draft on 409`：先编辑裁切输入 0.5 形成草稿；409 approval_required 后 alert 含后端消息、`载入最新版本后重试`、`现有手改和草稿仍保留`；输入仍 0.5，恢复区域/按钮仍在且可重试，导出仍 disabled，busy 释放，未额外调用 onRefresh。
4. `explains a 404 recovery failure without losing the draft or hiding recovery`：404 后 alert 含原消息、`确认项目仍存在`、草稿保留提示；输入仍 0.5，按钮恢复可用，busy 释放。
5. `keeps the queued notice and releases busy if the post-recovery workspace refresh fails`：恢复 202 后 onRefresh reject → busy 释放、notice 含已排队、alert 含“旧计划字幕恢复任务已排队”与刷新失败，恢复按钮仍可用。

## 命令与日志

| 时间（+08:00） | 命令/说明 | 结果 | 日志 |
| --- | --- | --- | --- |
| 22:18:44–22:19:02 | 修复前 `npx vitest run src/components/TimelineEditor.test.tsx` | **5 failed / 13 passed**：新 5 条均在缺失恢复区域/按钮处失败（首次红保留） | `raw/frontend-subtitle-recovery-first-failure.txt` |
| 22:19:13–25 | 首版 UI 实现后同命令 | 1 failed / 17 passed：仅测试查询 `getByText(/已排队/)` 同时命中 alert 与 status（测试查询歧义）；产品行为正确 | `raw/frontend-subtitle-recovery-after-fix.txt` |
| 22:19:30–42 | 测试改为按 `role=status` 断言后同命令 | **18 passed** | `raw/frontend-subtitle-recovery-final.txt` |
| 22:19:46–22:20:00 | `npx vitest run src/components/TimelineEditor.test.tsx src/pages/WorkspacePage.test.tsx src/App.test.tsx` | 3 文件 **38 passed**（含 B4/D3/DU02 回归） | `raw/frontend-subtitle-recovery-related-unit.txt` |
| 22:19:46–22:20:01 | `npm --prefix web run typecheck` | exit=2：测试从 client 导入未导出的 `JobCreateResponse`（TS2459） | `raw/frontend-subtitle-recovery-typecheck.txt` |
| 22:20:06–22:20:18 | 改从 `api/contracts` 导入 `JobCreateResponse` 后 `npm --prefix web run typecheck` + 定向单测 | typecheck exit=0；18 passed | `raw/frontend-subtitle-recovery-typecheck.txt`、`raw/frontend-subtitle-recovery-final.txt`（追加） |
| 22:20:30–22:20:42 | 补充断言（未点击不自动请求、409 含载入最新提示、404 含确认项目提示）后最终定向单测 + 全项目 typecheck | **18 passed**；typecheck exit=0 | `raw/frontend-subtitle-recovery-final.txt`、`raw/frontend-subtitle-recovery-typecheck.txt`（追加） |
| 22:20:46–22:20:58 | 最终相关回归三文件 | **38 passed** | `raw/frontend-subtitle-recovery-related-unit.txt`（追加） |

## 未测边界/交接

- 按指示未新增/运行 `web/e2e/du04-subtitle-recovery.spec.ts`，未运行 E2E 或 build；真实旧快照/DB 注入、202/200 去重与审批授权全链路由主代理后端 API 测试与全量 E2E 验证。
- 组件成功流依赖真实 WorkspacePage `shouldPoll` 对 queued/running job 的原轮询；单测验证了 `onRefresh` 被等待到完成后再释放 busy，但未在组件单测中模拟后续轮询完成并清除 `legacy_subtitles_pending`（由现有 WorkspacePage 轮询/D3 测试及主代理 E2E 覆盖）。
- 未运行全量单测/后端测试；未做独立 Reviewer/HC 结论；未 commit/push。
