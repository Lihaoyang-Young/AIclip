# DU-04 Developer D3：WorkspacePage 旧 workspace/timeline 响应覆盖与跨项目误写修复

角色：Developer 协作者（非独立 Reviewer；未声称 R-04/HC-04 通过）。

- 工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du04`
- D3 开始 HEAD：`44cdbbb7f37b6986851651b91fa081d00fb9bfa6`；D3 期间主代理提交基线 `b7be9bd571f236d37f4913fbeda707fba42c5570`；本子任务 D3 修改未提交，位于该基线之上。
- 开始时间：`2026-12-15T21:36:18+08:00`
- 结束时间：`2026-12-15T21:42:10+08:00`
- 修改/新增文件：
  - `web/src/pages/WorkspacePage.tsx`（仅 workspace 响应 fence/提交逻辑）
  - 新增 `web/src/pages/WorkspacePage.test.tsx`
  - 本目录 `docs/evidence/DU-04/flash-experiment/frontend-stale-response.md` 与 `raw/` 相关日志
- 未改动：已交付 B2 组件（`TimelineEditor.tsx`、`TimelinePreview.tsx` 及其单测）、server、主代理 `web/e2e/du04.spec.ts`、其他 E2E/文档；未新增或运行 E2E、未 build、未 commit/push、未启动子代理、未调用 Provider。`WorkspacePage.tsx` 中主代理并行加入的 `legacy_subtitles_pending` 提示块/optional 访问不属于本 D3 patch，本 D3 只改动画/轮询响应 fence 相关 refs、`applyWorkspaceResponse`、`refreshWorkflow` 与 load effect。

## 只读确认与可复现性（修复前）

结论：**可复现，不是猜测修改**。用真实 React 渲染 `WorkspacePage`（含真实 `TimelineEditor`/`TimelinePreview`/`WorkflowPanel`/`AssetPanel`/`AuthProvider` 与 `MemoryRouter` 路由）+ 模块级 mock API 网络，用受控 `Deferred<Workspace>` 精确控制迟到 promise。修复前 3 条场景全部在目标断言处失败：

1. **“载入最新”触发的旧 workspace GET 迟到覆盖新保存**：点击 TimelineEditor“载入最新”后其 `onRefresh` 发出 workspace GET（挂起）；选择 Clip 裁切到 0.5s，真实命令返回 timeline rev2 / project rev3，新 `onRefresh` 返回 workspace(rev3, timeline2)；此时放行旧 GET（rev2, timeline1）：
   - 修复前结果：`.preview-mode` 从 `即时预览 · Timeline revision 2` 回退为 `即时预览 · Timeline revision 1`；`.save-state` 从 `revision 3` 回退为 `revision 2`（TimelineEditor 内部 envelope fence 只保护编辑面板，WorkspacePage 的 `workflow.timeline` 预览与 `project` 仍被旧响应覆盖）。
   - 首次失败日志：`raw/frontend-stale-first-failure-2.txt`（`Expected: Timeline revision 2 / Received: 即时预览 · Timeline revision 1`）。
2. **跨项目迟到响应误写**：p1 页发起两个挂起的 workspace GET（一个稍后成功、一个稍后失败），导航到 p2（project rev7 / timeline rev5 / 项目二）后放行 p1 的旧成功与旧失败响应：
   - 修复前结果：p2 页面项目名/版本被改为“项目一 / revision 2”（旧 p1 workspace 写入当前 p2 路由），旧 p1 失败还会把 `workflowError` 写到 p2。日志 `raw/frontend-stale-first-failure-2.txt` 中失败时 DOM 显示 `项目一`、`已保存 · revision 2`。
3. **load/轮询同一 effect 内旧响应乱序覆盖新响应**：带运行中 Job（`shouldPoll=true`）的 workspace 触发轮询；同一 load effect/controller 下旧轮询 P0（rev2/timeline1）保持挂起，定时器发出新轮询 P1（project rev3/timeline2）并先返回，随后旧 P0 返回：
   - 修复前结果：最终 `.preview-mode` 为 `Timeline revision 1` 而非 2，证明 `load()` 内直接 `setWorkflow(loaded)` 也会被迟到旧响应回滚。
   - 首次失败日志同上。

另：`raw/frontend-stale-first-failure.txt` 保留了测试脚手架首次运行失败（`UserMenu` 需要 `AuthProvider`），这是测试 harness 问题，已在测试中包入真实 `AuthProvider` 并 mock `getMe` 后重新复现产品问题；未作为产品缺陷。

## 修复内容

位置：`web/src/pages/WorkspacePage.tsx`。

- 新增组件内 fence 状态：
  - `activeProjectIdRef`：每次渲染同步当前路由 `projectId`，立即识别跨项目迟到回调。
  - `appliedWorkspaceRef`：记录当前项目最近已接受的 `{projectId, projectRevision, timelineRevision}`。
  - `latestWorkspaceRef` / `latestProjectRef`：记录最新已接受 workspace/project，供同步比较与返回最新快照。
  - `workspaceRequestSeq`：请求启动序号，用于忽略已被更新请求取代的旧错误。
- 新增 `applyWorkspaceResponse(requestProjectId, loaded)`，所有 workspace GET 结果统一经它提交：
  1. 若当前路由 `projectId` 不等于请求项目 ID，或响应 `loaded.project.project_id` 不等于请求项目 ID → 丢弃（跨项目响应永不写当前项目）。
  2. 若同项目已接受响应的 `project_revision` 或 `timeline.revision`（`timeline?.revision ?? 0`）更高 → 丢弃（旧响应不覆盖更高 Timeline/project revision）。
  3. 若当前已知 `project` 的 `project_revision` 高于响应 → 丢弃（避免 workspace 迟到回退项目状态）。
  4. 接受（相等 revision 或更高 revision；相等 revision 时仍接受以保留轮询中的 Job 进度/Artifact 更新）：更新 refs，`setWorkflow(loaded)`，清 `workflowError`，`setProject` 使用函数式更新且同项目若已有更高 `project_revision` 保留现值。
- `refreshWorkflow()`：
  - 捕获发起时的 `requestProjectId` 与 `requestSeq`；成功后 `applyWorkspaceResponse`。
  - 若响应被 fence 判定过期且同项目已有更新快照，返回 `latestWorkspaceRef.current`（供 `WorkflowPanel` 等调用方后续 CAS 使用最新快照，而不是返回旧响应）；跨项目旧调用返回原 `loaded`（旧组件已卸载，不产生状态写入）。
  - 失败时仅当当前路由项目仍等于 `requestProjectId` 且该请求仍是最新启动请求时才 `setWorkflowError`。
- load/定时轮询 effect：
  - 捕获 `requestProjectId` 与每次 `load()` 的 `requestSeq`；成功后经 `applyWorkspaceResponse` 提交；失败同样受“当前项目匹配 + 最新请求序号 + controller 未 abort”三重约束。
- 未改 TimelineEditor/TimelinePreview；TimelineEditor 内部 envelope fence 继续保留，WorkspacePage fence 补齐其上游 `workflow.timeline` 与 `project` 单真源。

## 回归测试（真实 React 渲染，非镜像函数测试）

位置：`web/src/pages/WorkspacePage.test.tsx`（mock API 模块边界，真实渲染 WorkspacePage 及其子组件、真实路由与 AuthProvider；用 Deferred 精准控制迟到承诺）。

1. `does not let a delayed Load Latest workspace GET overwrite a newer saved edit`：完整执行“载入最新→旧 workspace GET 挂起→选择 Clip 裁切保存→新 onRefresh 返回→放行旧 GET”。断言预览 `preview-mode`/`preview-revision` 保持 Timeline revision 2、项目保存态保持 revision 3、Clip 仍为 0.500s，且未触发多余恢复性 workspace GET（`newCalls === 2`）。
2. `ignores delayed success and error responses from a previous project after navigating`：p1 挂起成功/失败两个 workspace GET，导航 p2 后放行；断言仍显示“项目二”、Timeline revision 5、project revision 7，无 `.workflow-load-error`，p2 不增加额外 GET。
3. `does not let an older delayed poll response overwrite a newer poll response`：同 load effect 控制器下 `newerPoll` 先返回 ws2、`stalePoll` 后返回 ws1；断言保持 Timeline revision 2 / project revision 3。

## 命令与结果（原始日志）

| 时间（+08:00） | 命令/说明 | 结果 | 日志 |
| --- | --- | --- | --- |
| 21:38:58–21:39:16 | `npx vitest run src/pages/WorkspacePage.test.tsx`（首次；测试 harness 缺 AuthProvider） | 3 failed（测试脚手架错误，非产品复现；已保留） | `raw/frontend-stale-first-failure.txt` |
| 21:39:28–21:39:38 | 同上（修复前，补齐 AuthProvider 后） | **3 failed**：三场景均在旧响应覆盖断言失败 | `raw/frontend-stale-first-failure-2.txt` |
| 21:40:01–21:40:10 | 修复后首次定向运行 | 2 passed / 1 failed（仅测试 p2 基线调用次数断言写死 2，实际基线 3；UI 断言已通过；随后改为记录基线前后不变） | `raw/frontend-stale-after-fix.txt` |
| 21:40:13–21:40:33 | 调整测试基线计数断言后定向运行 | 3 passed | `raw/frontend-stale-after-fix.txt`（追加） |
| 21:40:52–21:41:04 | `npm --prefix web run typecheck` | exit=0（全项目类型检查通过） | `raw/frontend-stale-typecheck.txt` |
| 21:41:08–21:41:27 | `npx vitest run src/pages/WorkspacePage.test.tsx` 连续 2 次 | 每次 3 passed（稳定） | `raw/frontend-stale-final-targeted.txt` |
| 21:41:30–21:41:42 | `npx vitest run src/App.test.tsx src/pages/WorkspacePage.test.tsx`（相关回归） | 2 文件 17 passed | `raw/frontend-stale-related-unit.txt` |

## 未测边界与交接

- 按指示未运行 E2E、未 build，未新增 `web/e2e/du04-stale-workspace.spec.ts`；真实浏览器与官方全量 E2E 由主代理统一运行。上述 mock 网络精确控制迟到 promise 的真实 React 渲染测试已覆盖复现路径。
- 同项目旧请求**失败**（error）在更新请求已成功后是否抑制 `workflowError`，代码通过 `requestSeq === workspaceRequestSeq.current` 处理，但专门的真实渲染断言只覆盖了跨项目旧失败；跨项目旧成功/旧失败和同项目旧成功均已有断言。
- 未执行独立 Reviewer 审查或 HC-04；未 commit/push；未调用 Provider。
