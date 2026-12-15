# DU-04 Developer B4：TimelineEditor 初始化与阶段导航 CAS 竞态修复

角色：Developer 协作者（非独立 Reviewer；未声称 R-04/HC-04 通过）。

- 工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du04`
- 基线 HEAD：`4f767a3de8f16b2f1aa1a0495c24e94dfa1980ea`（本子任务修改未提交，叠加在其上；未重设工作区）
- 开始时间：`2026-12-15T21:48:54+08:00`
- 结束时间：`2026-12-15T21:57:40+08:00`
- 修改文件：
  - `web/src/pages/WorkspacePage.tsx`（TimelineEditor 挂载条件、`changeStage` busy 保护、页脚文案）
  - `web/src/components/TimelineEditor.tsx`（初始化 busy/onBusyChange 生命周期）
  - `web/src/pages/WorkspacePage.test.tsx`（新增深链/初始化锁回归；适配 D3 旧测试到新锁语义）
  - `web/src/components/TimelineEditor.test.tsx`（新增 4 条受控 Deferred 初始化锁回归）
  - 本目录报告与 `raw/` 日志
- 未改动：server、其他组件、主代理 `web/e2e/du04.spec.ts` 及其他 E2E、旧 DU02 测试断言、文档（除本报告/日志）；未 commit/push、未启动子代理、未读 Key/私有媒体/DU09、未调用 Provider。

## 官方 E2E 首个失败根因

证据：`docs/evidence/DU-04/flash-experiment/integrated-e2e-final.txt`、主代理保留在 `docs/evidence/DU-04/flash-experiment/regression-failures/` 的截图/上下文；`web/e2e/du01.spec.ts:21` 四阶段深链回归。

- 创意项目初始 `active_stage=planning`；直接 `goto /workspace/editing` 并 reload 后，WorkspacePage 加载 project/workspace 后即挂载 `TimelineEditor`，其初始化 `GET /timeline` 会 lazy-init 并推进 `project_revision`。
- 与此同时深链阶段同步 `PATCH /projects/{id}`（`active_stage=editing`）或用户点击阶段导航的 `getProject`→`PATCH` 可能与初始 `GET /timeline` 并发：GET 读到旧 project revision（2），随后 timeline GET 提交把项目推进到 revision 3，阶段 PATCH 以 expected_revision 2 提交返回 409，页面停在智能剪辑并显示保存冲突。
- 原 `TimelineEditor` 初始化 `getTimeline`→`onRefresh` 未调用 `onBusyChange`，导航按钮在初始化期间仍可点击；`WorkspacePage` 在深链阶段同步未完成（`project.active_stage !== requestedStage` 或 `saveState.status === "saving"`）时也可能挂载并初始化 TimelineEditor。

## 修复

1. **仅在工作区就绪、阶段已同步且非 saving 时挂载/初始化 TimelineEditor**（`WorkspacePage.tsx`）
   - 条件：`loadState.status === "ready" && requestedStage === "editing" && project.active_stage === requestedStage && !saving && workflow`。
   - 深链 `PATCH active_stage` 未完成前不挂载，因此不会发起初始 `GET /timeline` 与阶段同步并发写；阶段切换 `saveState=saving` 期间卸载/不初始化，避免保存中再触发 timeline 写。
   - 条件不包含 `workflowBusy`，因此 TimelineEditor 自身初始化通过 `onBusyChange(true)` 设置的 `workflowBusy` 不会造成“mount→busy→unmount→busy false→remount”循环。
2. **初始化锁导航并覆盖完整 getTimeline→onRefresh**（`TimelineEditor.tsx`）
   - 初始化 effect 改为 `useLayoutEffect`（在绘制前同步调用 `onBusyChange(true)`，关闭“刚挂载还未锁定导航”的点击窗口；此前首次 E2E 修复后仍偶发在智能剪辑→成片交付点击丢失即源于 passive effect 窗口）。
   - 从 `getTimeline` 开始即设置 `busyRef=true`、`setBusy(true)`、`onBusyChange(true)`，保持到 `await onRefresh()` 完成才释放；`controlsDisabled` 与 WorkspacePage `controlsDisabled/workflowBusy` 使四阶段导航按钮在初始化期间禁用。
   - 用 `initSequence` + 每次 effect 的 `ownsInitialization` 明确所有权：
     - 成功/`getTimeline` 失败/`onRefresh` 失败：`.finally` 仅在未 abort、仍是当前 init 且仍拥有初始化时清 `busyRef`、`setBusy(false)`、`onBusyChange(false)`；错误仍显示在 `loadError`。
     - 组件卸载/effect 重跑 abort：cleanup 立即 `controller.abort()` 并释放 `busyRef/onBusyChange(false)`；abort 后迟到 resolve/reject 不再 setState、不调用 `onRefresh`、不重复释放。
   - `conflictDraft` 的项目切换清理 effect 同步改为 `useLayoutEffect`（声明在初始化 effect 之前），保证新项目初始化不会读到旧项目冲突草稿。
3. **`changeStage` 防御性 busy 保护**（`WorkspacePage.tsx`）
   - 在原有 `saveLock`/load ready 保护上增加 `workflowBusy` 检查；按钮本身已由 `controlsDisabled` disabled，增加事件处理层保护。
   - **没有增加任何 409 自动重试或忽略逻辑**；阶段 409 仍进入既有冲突提示/“载入最新项目”交互。`App.test.tsx` 的 DU02 冲突回归原样通过。
4. **页脚文案**（按主代理补充要求）
   - `DU-03 · 真实粗剪与持久任务` → `多轨编辑 · 预览与导出`，产品页脚不再显示 DU 内部编号。

## 回归测试（真实 React 渲染 + 受控 Deferred）

### 首次红（修复前保留日志）
- `raw/frontend-navigation-first-failure.txt`：`npx vitest run src/pages/WorkspacePage.test.tsx src/components/TimelineEditor.test.tsx` 修复前 6 failed / 12 passed：TimelineEditor 4 条新测试期望 `onBusyChange=[true]` 实际 `[]`；WorkspacePage 深链测试在阶段同步 PATCH pending 时 `getTimeline` 已被调用 1 次；初始化锁测试因测试 harness `getByRole` 链式写法报错（随后修正 harness）。
- `raw/frontend-navigation-first-failure-2.txt`：修正 harness 后修复前 WorkspacePage 2 failed / 3 passed：深链 reconcile 未完成就调用 getTimeline；初始化 pending 时“拍摄规划”导航按钮未 disabled。产品失败日志保留。

### 新增测试
`workspacePage.test.tsx`：
- `waits for deep-link stage reconciliation before mounting or initializing TimelineEditor`：`getProject` 返回 planning rev1，深链 reconcile `updateProject` Deferred 挂起；断言 `getTimeline` 未调用、无“多轨时间轴”区域；resolve 为 editing rev2 后“已保存 · revision 2”，随后 `getTimeline` 恰好调用 1 次。
- `locks stage navigation during Timeline initialization through onRefresh and releases after success`：真实 WorkspacePage+TimelineEditor；模拟服务端在 timeline lazy-init 后 project revision 2→3；初始化 `getTimeline` Deferred 挂起时“拍摄规划”按钮 disabled、点击不触发额外 getProject/updateProject；resolve timeline 后、`onRefresh`（新的 getWorkspace）仍挂起时导航保持 disabled；resolve 后导航启用、`getTimeline` 仍只调用 1 次（无 busy 触发卸载重挂）；点击拍摄规划时 `getProject` 读到 rev3，`PATCH expected_revision=3` 成功到 rev4 planning，无 409。
- D3 旧测试适配新锁（未放宽 fence 断言）：
  - `does not let a delayed workspace refresh overwrite a newer saved edit`：新锁下“载入最新 pending 时继续编辑”已被正确阻止，改由初始 `onRefresh` 失败后工作区错误横幅“重试工作流”触发延迟 refreshWorkflow GET，再保存裁切返回 ws2；放行旧 ws1 后断言预览仍 Timeline rev2/project rev3/Clip `0.500s`，且旧响应未触发额外恢复 GET（调用数保持 5）。同项目 refreshWorkflow fence 断言保持。
  - 跨项目迟到响应拆成成功/失败两条测试：p1 初始 `onRefresh` refreshWorkflow Deferred 挂起（编辑控件已锁），由测试 harness 路由跳到 p2（等同地址栏/返回等路由变化，不依赖被禁用的阶段按钮）；p2 加载为项目二/timeline rev5/project rev7 后分别放行 p1 旧成功/旧失败；断言 p2 项目名、preview-mode、preview-revision、save-state 不变，无 workflow-load-error，p2 无额外 GET。
  - poll 旧响应测试保持不变并继续通过。

`TimelineEditor.test.tsx`（4 条新测试，均为受控 Deferred）：
1. 成功路径：挂起 `getTimeline` → 断言 `onBusyChange=[true]`；resolve 后 `onRefresh` 挂起期间仍 `[true]`、控件 disabled、`getTimeline` 仍 1 次；resolve `onRefresh` 后 `[true,false]`、控件恢复。
2. `getTimeline` 失败：释放 busy `[true,false]`、显示“读取失败”、不调用 `onRefresh`。
3. `onRefresh` 失败：保持 busy 到 reject 后释放 `[true,false]`、显示“刷新失败”。
4. 卸载/abort：初始化 pending 时 `unmount()` 立即释放 `[true,false]`；之后迟到 resolve 不调用 `onRefresh`、不重复释放。

### 命令与结果日志
| 时间（+08:00） | 命令/说明 | 结果 | 日志 |
| --- | --- | --- | --- |
| 21:50:46–57 | 修复前定向单测（WorkspacePage + TimelineEditor） | 6 failed / 12 passed（含 1 条测试 harness 错误；产品红已记录） | `raw/frontend-navigation-first-failure.txt` |
| 21:51:03–15 | 修复前 WorkspacePage 定向复测 | 2 failed / 3 passed（深链提前 getTimeline + init 期间导航未禁用） | `raw/frontend-navigation-first-failure-2.txt` |
| 21:52:13 左右 | 首版修复后定向（passive effect 锁 + 未适配 D3 锁语义） | 16 passed / 2 failed（D3 旧测试在 reload pending 时编辑被新锁阻止，属交互按新语义收紧；随后适配测试） | （终端输出；随后适配见下） |
| 21:53:15–25 | 适配 D3 测试并使用 layout effect 锁前定向 | WorkspacePage + TimelineEditor 19 passed | `raw/frontend-navigation-after-fix.txt` |
| 21:53:32–45 | `npm --prefix web run typecheck` | exit=0 | `raw/frontend-navigation-typecheck.txt`（首次） |
| 21:53:32–45 | `npx vitest run src/pages/WorkspacePage.test.tsx src/components/TimelineEditor.test.tsx src/App.test.tsx` | 3 文件 33 passed（含 DU02 冲突交互既有回归） | `raw/frontend-navigation-related-unit.txt` |
| 21:53:50–21:54:31 | 官方配置 `npx playwright test e2e/du01.spec.ts -g "four-stage navigation and project deep-link refresh stay usable" --repeat-each=3 --reporter=list`（passive effect 锁后） | 2 passed / 1 failed：成片交付点击在挂载瞬间被 busy 禁用丢失；失败保留 | `raw/frontend-navigation-e2e-du01.txt` |
| 21:55:01–12 | 初始化 effect 改 `useLayoutEffect` 后定向单测（3 文件） | 33 passed | `raw/frontend-navigation-related-unit.txt` |
| 21:55:17–53 | 官方配置同命令 `--repeat-each=3` | **3 passed** | `raw/frontend-navigation-e2e-du01-second.txt` |
| 21:55:58–21:56:45 | 官方配置同命令 `--repeat-each=5` | **5 passed**（43.4s） | `raw/frontend-navigation-e2e-du01-final.txt` |
| 21:56:51–21:57:02 | `npm --prefix web run typecheck` 最终 | exit=0 | `raw/frontend-navigation-typecheck.txt`（追加） |

E2E 运行说明：使用仓库官方 `web/playwright.config.ts` 与 `.venv\Scripts` 置于 PATH 最前；运行前确认 18002/15173/15174/19091 无监听，无并发 Vite 锁，未使用临时配置；官方 webserver 自行完成 `npm run build --prefix web` 与真实后端/worker 启动；运行后 18002/15173/19091 均已释放。未运行全量 E2E 或全量后端。

## 未测边界/交接
- 未运行全量 Playwright 18 条（由主代理统一跑）；建议主代理复跑全量时重点关注原 `du01.spec.ts` 四阶段、DU02 冲突交互、du03/du04 编辑与导出（初始化/阶段切换时序有变化）。
- 未运行后端测试（无 server 修改）；未做独立 Reviewer/HC 结论。
- 新锁语义下，TimelineEditor 初始化/“载入最新”刷新期间编辑控件与阶段导航都会禁用至 `onRefresh` 完成；若用户/自动化在 disabled 状态点击会被浏览器忽略，这是预期保护。失败/abort 后均恢复可操作（单测覆盖）。
- `WorkspacePage.test.tsx` 的 D3 跨项目迟到测试改为 harness 路由切换（不点击被锁定的阶段按钮）以继续覆盖 Workspace fence；不代表放宽原跨项目响应隔离断言。
