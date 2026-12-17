# PR #26 R2 独立复核报告 — DU06 视觉关键帧预览文案修复

## 结论

**仅复查 R1 签核后新增的一项 E2E 修复：固定修复工程通过，无阻断/新增 Findings。** 固定产品修复 `0aad467f397cfa354056f5de8e1d8b761f4d94bb`（证据 HEAD `586cb04e9371f3bb5e21986bfd82e4608b0d645b`）仅改 `web/src/components/TimelinePreview.tsx` 3 行逻辑：拆分 `visualApproximate`/`audioApproximate`，纯视觉关键帧恢复「近似预览（关键帧）」，音频淡化/音量与 R031 避让/归一化路径保持原语义；未改 `du06/du07` E2E 断言、未引入 DU08/Registry。Reviewer 独立运行前端定向与官方 DU06 E2E 整条（2 tests）均通过。

**不签**远端新 CI（查询时 `tests IN_PROGRESS`）、HC07/人耳听感、真实服务器/Provider/第三阶段。R1 固定工程 `1c0df21/156374e` 与原 Reviewer R1 证据 `9b1b9a815cfff0104b81bdb658cf07dc7699d81a` 保留只读，不重写。

## 固定对象、隔离与实际 diff

- 原 R1 固定产品/证据：`1c0df21c80b3df4b16f8e601366e3b6bd4ca32df` / `156374ef7ab95d4563199faa8e98234d10b1fa54`；R1 独立证据 `9b1b9a815cfff0104b81bdb658cf07dc7699d81a`。
- R2 固定产品修复：`0aad467f397cfa354056f5de8e1d8b761f4d94bb`；R2 固定证据 HEAD：`586cb04e9371f3bb5e21986bfd82e4608b0d645b`（父 `0aad467`）。
- Reviewer 新隔离树 `C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-du07-pr26-r2review-20261217`，分支 `review/phase3-du07-pr26-r2-20261217`，从 `586cb04` 新建（创建前确认路径/branch 不存在），未覆盖旧 R1 树/分支；Developer 树只读。
- 实际 diff `156374e..586cb04`：仅 `web/src/components/TimelinePreview.tsx`（3增3删）与 Developer `docs/evidence/DU-07/pr26-main-integration-20261217/` 的 `e2e-followup.md`、6个 raw 原始失败/复测文件、`summary.md`；`web/e2e`、正式 tests、`server`、`contracts`、`core`、`.github` diff 为空。Registry 仍 `du07.1`，`TimelinePreview.tsx` 无 DU08 功能/字段/Registry 引用。

## 远端原始失败读取与根因

- 实际读取 `raw/remote-ci-49950953652-e2e-failure.log`、`raw/remote-du06-label-error-context.md` 并打开查看 `raw/remote-du06-label-failure.png`：
  - Run 49950953652（Head `156374e`）后端/前端等步骤成功，E2E **29 passed / 1 failed**；唯一失败 `web/e2e/du06.spec.ts:35`，在 `:96` `expect(locator('.preview-revision')).toContainText("近似预览（关键帧）")`。
  - Expected `"近似预览（关键帧）"`；Received `"近似预览（关键帧/音频淡化） · Timeline revision 5 · 渲染预览/精确音画请用上方低清渲染预览核对（避让/归一化以FFmpeg为准）"`；失败仅因 R031 新增合并式 `approximate` 文案把纯视觉关键帧也标成“关键帧/音频淡化”，不是渲染/媒体失败。
  - 远端错误截图可见 DU06 交叉溶解与推近界面正常、顶栏「渲染预览 · Timeline revision 5」，失败在底部状态文案，与日志一致。
- Developer 的 `e2e-followup.md`、`raw/du06-label-fix-e2e-01.log`/`du07-label-fix-e2e-01.log`/`label-fix-web-check-01.log` 已读取，仅作为原始回执，非 Reviewer 通过依据。

## 修复代码审查（仅 TimelinePreview 3 行）

- `web/src/components/TimelinePreview.tsx:63–64`：
  - `visualApproximate` 只检查视频 clip 的 `transform/fade_in/fade_out`；
  - `audioApproximate` 只检查音频 clip 的 `volume/fade_in/fade_out`。
- `:390` 状态文案优先级：`hasAudioProcessing`（normalize/ducking）→「渲染预览（避让/归一化以FFmpeg为准）」；`gainLimitedVolume` →「近似预览（音量受限）」；`audioApproximate` → 原「近似预览（关键帧/音频淡化）」；`visualApproximate` →「近似预览（关键帧）」；否则代理/即时预览原逻辑。`complex` 与下方提示未改。
- 结论：纯视觉关键帧恢复旧精确文案；有音频淡化/音量时仍保留原音频淡化文案；R031 normalize/ducking 仍优先渲染预览且不显示即时预览；`TimelinePreview` 音频/视频播放逻辑、Registry、DU08 均未变化。

## Reviewer 实际独立运行

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 前端 `npm run typecheck` | 通过 | `web-typecheck-01.log` |
| 前端定向 6 文件（TimelinePreview/RenderedPreview/NormalizationConsent/WorkspacePage 三套） | **6 files / 31 tests passed（6.26s）**，含 TimelinePreview.test 中 R031 ducking/normalize 渲染预览标签断言 | `web-targeted-01.log` |
| 官方 DU06 E2E 整条 2 tests（独立端口 15911/18911/19911，`reuseExistingServer=false`） | **2 passed（46.8s；原失败用例 16.5s，第二用例 7.0s）**；端口前后 listener 0 | `e2e-du06-r2-01.log` |
| 本人 E2E 产物截图 | `du06-effects.png` SHA `28ba7b80...`，已实际打开查看：DU06 界面正常、顶栏渲染预览、无失败态 | `runtime/pr26-r2-review-20261217/du06-effects.png` |
| 远端 PR #26 新 CI 查询 | Head `586cb04`，PR OPEN，`tests IN_PROGRESS`（2026-12-17 01:53:23 起），CodeRabbit SKIPPED；**未签认远端 CI** | `remote-pr26-status-final.json` |

- 未机械重跑 Developer 完整 Web 124；未重跑 Developer 的 DU07 官方 E2E 2 条（其原始日志已读；Reviewer 已跑 TimelinePreview R031 标签单测并通过，且本次产品/测试 diff 不含音频逻辑与 E2E 断言）。未跑 DSP245、全仓、其余 E2E。
- 说明：仅 TimelinePreview 组件文案拆分，无 `web/e2e`、正式 tests、`server`、`contracts` 改动；本 Reviewer 未修改产品/正式测试/旧证据。

## Findings

- **无新增 Findings / 无阻断。** 原远端唯一 DU06 E2E 文案兼容失败已由固定 `0aad467` 修复，并在 Reviewer 独立 DU06 E2E 2 tests 中验证通过。

## 未运行 / 限制

- **不签**远端新 CI 结果（仍 pending）、HC07/人耳听感、真实服务器/2h/盘满/UNC/跨账号、真实 Provider/ASR、完整第三阶段。
- 未重跑完整 Web 124、DU07 官方 E2E 2 条、DSP245、全仓、其余 E2E；这些不在本次单项 E2E 修复签核范围，仅确认其未受本次代码 diff 影响或引用 Developer/先前固定证据。
