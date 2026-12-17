# DU-08 接入 HC07 已通过 main：冲突与预检可发现性证据

状态：**Developer 本地整合与回归完成；独立增量 Review 已 PASS、无阻断。完整远端 CI 和 HC08 仍未完成/未通过。PR27 保持开放，不合并。**

## 固定对象与授权边界

- DU08 原证据 Head：`a047fbd0818cd525036271c9cc0486cef5c65605`；原独立 R2：`8e930cd7411fe5d15af6a2c1308b2832831b0304`。
- 最新 main：`f0ca94b0d69ba76356710c8bd029d3c9282843d6`，来自组员合并 PR29；最终 HC07 验收版本为 `b9a3361077ec58256ff193200bf4f5e707cd6880`。
- 普通 merge：`e79bf132d695146a00457de4305c36d76d3a05f9`，双亲保留 `a047fbd` 与 `f0ca94b`。
- 预检可发现性产品/正式测试：`45cce6d352009b351e967f7a47757da40ba14b2f`。
- 未调用付费 Qwen/ASR、未读取旧 Key/`.env`/私有媒体；不操作 DU09 产品、DU10、main 或部署。DU09 仅运行既有回归以验证冲突整合。

## 七个实际冲突及处理

首次 merge 原样日志见 [merge-first.log](raw/merge-first.log)，实际冲突为：

1. `README.md`：采用 HC04～07/09 已通过的当前事实，叠加 DU08 原 R2 与整合中状态。
2. `docs/ARCHITECTURE.md`：保留 DU07 最终 DSP/授权边界及 DU08 Registry、时钟、多层契约。
3. `docs/DECISIONS.md`：保留两侧历史决定并新增本次普通 merge/预检 reveal 决策。
4. `docs/ROADMAP.md`：保留 main 的 DU04～06/09 通过状态，登记 HC07 通过及 DU08 待复核/CI/HC08。
5. `docs/RTM.md`：R030/R031 标为实际通过，R032～034 保留原 R2 并明确整合未验收。
6. `web/src/components/TimelinePreview.tsx`：同时保留 DU07 音频与 DU08 扩展画面/多层渲染提示。
7. `web/src/pages/WorkspacePage.tsx`：同时保留 DU09 `planning` 分支和 DU08 `timelineNeedsRenderedPreview` 超集判定。

OpenAPI 从整合后的真实 `app.openapi()` 重建，**33 paths**；`web/src/api/generated.ts` 由锁定的 openapi-typescript 7.13.0 重新生成。

## 组员预体验建议的首红与修复

[PR27 组员评论](https://github.com/Lihaoyang-Young/AIclip/pull/27#issuecomment-7811901830)确认原 `a047fbd` 上淡白、PIP/原声静音、2x、组合效果和导出正常，但预检结果难找；该预体验不签 HC08。

- [首次失败](raw/effects-preflight-first-red-01.log)：**2 failed / 2 passed**。成功预检没有任何产品 `scrollIntoView` 调用；失败 alert 不在转场操作区，也无 reveal。
- `45cce6d` 仅改 `EffectsInspector`、其正式组件测试、DU08 官方 E2E、样式及决策记录。所有预检成功后产品自行 reveal“提交前确认”；转场失败在同一 `inspector-grid` 内以 `role=alert` 就近显示并 reveal。未改预检只读、CAS、命令或应用语义。
- [组件修复后](raw/effects-preflight-green-01.log)：**4 passed**。
- DU08 官方 E2E 新增 `toBeInViewport`，无测试辅助滚动；[预检截图](media/du08-preflight.png)已实际查看，提交前确认和应用按钮可见。

## 固定内容实测

| 检查 | 实际结果 | 原始证据 |
| --- | --- | --- |
| merge 后完整 Web | **21 files / 130 tests passed**，typecheck/build 通过 | [日志](raw/web-check-01.log) |
| 预检修复后完整 Web | **21 files / 131 tests passed**，typecheck/build 通过 | [日志](raw/web-check-after-preflight-01.log) |
| DU04～08 受影响后端累计 | **117 passed / 0 failed / 1 warning，447.13s** | [日志](raw/backend-cumulative-01.log) / [XML](raw/backend-cumulative-01.xml) |
| DU06～09 受影响真实 Chromium/Worker/FFmpeg | **12 passed / 0 failed，2.6m** | [日志](raw/e2e-affected-after-preflight-01.log) |
| OpenAPI / 生成 TS | 33 paths，一致，生成命令通过 | [OpenAPI](raw/openapi-check-01.log) / [TS](raw/ts-generate-01.log) |
| 文档/历史检查 | 54 Tag blobs、62需求、14 DU、1181链接检查通过 | [日志](raw/docs-check-final.log) |

后端 117 在 merge `e79bf13` 上执行；后继 `45cce6d` 只改前端/文档，因此不冒称在该 SHA 重跑后端。最终 12 条 E2E 和 Web131 的产品工作树与 `45cce6d` 内容一致。

## 真实媒体与截图

- [DU08 metrics](media/du08-metrics.json)：preview/final 均 **105 帧 / 3.5 秒**；preview 640×360，final 1280×720 H.264/yuv420p；final 解码 **168000** 个 48kHz 立体声样本，晚段绿色 RGB `[0,127,0]`。
- [preview](media/du08-preview.mp4)、[final](media/du08-final.mp4)、[预检截图](media/du08-preflight.png)及[最终编辑器](media/du08-editor.png)均为本地合成素材和真实 FFmpeg 输出；无私有媒体。
- 最终编辑器截图已实际查看：V1/V2 行均可见，V2 高度满足断言，低清预览和导出成功状态存在。HC08 的创作者体验仍须组员复验。

## 独立 main 整合 Review

- [独立报告](../main-integration-review-20261217/report.md)：固定 `2af8a0a` **PASS，无阻断，发现ID列表为空**；Reviewer原提交 `ef00153c86d89eb530fabda139b43f4969208c16`，普通cherry-pick整合为 `ad8c8c0a723222fcd243114f36a77585418a8ca2`。
- Reviewer独立运行完整Web131、DU08后端8、DU07/R030/R031 42、DU05/DU06契约及DU09后端56、正式E2E12、原R2反例/扩展6＋protection60 1，全部0 failed/0 skipped。
- 独立OpenAPI双亲审计、生成幂等、PR29 blob保护、原R2源码保护及真实媒体PCM/AAC/像素审计均通过；详见[审查索引](review.md)。

## 检查失败与保留边界

- 全量 `git diff --cached --check` 曾命中 main 带入的 DU07/DU09 原始失败证据尾随空白，[原输出](raw/diff-check-inherited-first.log)保留；未改写历史证据。本轮实际编辑文件的 scoped `diff --check` 通过。
- 独立 main 整合 Review 已通过；尚未完成完整远端 CI 或 HC08。未跑本地全仓 Python/全量 Playwright，最终以新远端 CI 为准。
- 不签真实 Provider/ASR、服务器/POSIX/UNC、真实 2h/盘满、全播放器或第三阶段。
