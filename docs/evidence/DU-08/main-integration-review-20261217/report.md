# DU08 / main 整合独立 Reviewer 报告

## 结论

**PASS：固定提交 `2af8a0a63c6e355aaaac59ffdb9442ab40ff432c` 的 DU08 接入 HC07 已通过 main 的整合技术范围无阻断发现。** 七个冲突、预检可发现性增量、生成契约、原 DU08 R2 三项修复及受影响累计回归均未发现回退；没有删除失败测试、代滚放宽或权限/授权语义暗改。

**发现 ID 列表为空：无 Blocker / High / Medium / Low 产品发现。** 本报告不签 HC08、人耳听感或创作质量、真实 Provider/ASR、真实服务器、远端 CI、完整第三阶段，也不授权 merge/push/PR27 base 操作或进入 DU10。

## 固定对象与隔离

- 固定审查目标：`2af8a0a63c6e355aaaac59ffdb9442ab40ff432c`。
- 原 DU08 产品/正式测试：`12f8dddc0dd4ec5a90b9524035762518ee0f7561`；原证据：`a047fbd0818cd525036271c9cc0486cef5c65605`。
- 原独立 R2：`8e930cd7411fe5d15af6a2c1308b2832831b0304`；SPEED01、AGENT01、BOUND01 已在原范围 PASS。
- HC07 通过并合入的 main：`f0ca94b0d69ba76356710c8bd029d3c9282843d6`；普通 merge：`e79bf132d695146a00457de4305c36d76d3a05f9`，双亲已核对为 `a047fbd` / `f0ca94b`。
- 预检产品/正式测试修复：`45cce6d352009b351e967f7a47757da40ba14b2f`。
- Reviewer 新树：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-du08-main-review-20261217`；新分支：`review/phase3-du08-main-integration-20261217`。创建前路径和分支均不存在，从固定目标创建。
- 只新增本目录证据及 ignored runtime；未修改主工作树、原 DU08/R2 现场、整合工作树、main、产品或正式测试；未 push/merge/部署，未读取旧 Key、`.env` 或私有媒体，未调用付费 Provider/ASR。

## 实际阅读范围

实际读取 AGENTS 协议、PROJECT_PLAN、ROADMAP、tasks/DU-08、PRD R032～034、ACCEPTANCE G-01～G-08 与 AT032～034、ARCHITECTURE/RTM/DECISIONS 当前记录；从 `8e930cd` 读取原 R2 报告、摘要、命令与退出码；读取 `a047fbd..2af8a0a` 和 `f0ca94b..2af8a0a` 完整相关 diff、`45cce6d` 全 diff、当前实现和正式测试。

同时逐项读取 Developer main-integration 的 summary/commands/review/human、首次 merge 冲突、预检首红与修复后日志、Web/后端/E2E/OpenAPI/docs 原始日志、metrics、media manifest 和 manifest.sha256。固定 Developer manifest 的 **20/20** 文件 SHA-256 独立复算一致，见 [fixed-evidence-manifest-check](raw/fixed-evidence-manifest-check-01.json)。完整文本 diff 与聚焦产品 diff 均归档于 `raw/`，不含二进制/Base64 payload。

## 1. 七个冲突与双侧能力保留

### WorkspacePage

- `planning` 分支、`PlanningPanel`、规划页布局 class、规划页不渲染 Timeline/Agent/Workflow 的 main 行为均存在。
- `timelineNeedsRenderedPreview` 是双侧超集：非 hard_cut 转场、归一化、多个 populated 视频轨、音频 fade/ducking、视频 rotate/color/blur 均进入渲染预览提示；近似/即时分支仍保留。
- `web/e2e/du09.spec.ts` 六项在真实 Chromium/Worker/FFmpeg 服务组中通过，覆盖多清单联动、刷新、冲突草稿、局部规划、直接进入素材和失败重试。DU09 后端与受影响契约合计实跑通过，见实测表。

### TimelinePreview

- `du08Rendered` 同时识别多层、五种扩展转场和 rotate/color/blur；`complex` 仍包含 cross_dissolve/fade_black、音频 fade、ducking 与 normalization。
- 状态文案同时保留“避让/归一化以 FFmpeg 为准”和“扩展效果、多层画面与精确音画请用上方低清渲染预览核对”，未用 DU08 文案覆盖 DU07 音频提示。
- 官方 DU08 E2E 实际确认 `.preview-mode` 为渲染预览，并生成真实低清/正式媒体。

### PR29 授权布局与 retry

`NormalizationConsent.tsx`、`RenderedPreview.tsx`、`RenderedPreview.test.tsx`、`du07-hc07.spec.ts` 在 `f0ca94b` 与固定目标间 blob 完全相同；两份 DSP 产品模块及两份正式 DSP 修复测试也逐字相同，见 [main-preservation-blobs](raw/main-preservation-blobs-01.json)。本轮 HC07 正式 E2E 实跑再次覆盖：线性失败、不同宽度/窄屏许可布局、直接点击主渲染按钮重试、preview/export 分目的单次许可及旧成片保护。

其余五个文档冲突的当前事实与任务状态一致：HC07 已通过；DU08 原 R2 仅属原固定范围；main 整合需独立复核；HC08 和远端 CI 未被预体验/截图代签。本报告只补独立整合结论，不把这些待办改写成人类通过。

## 2. OpenAPI、生成 TS、权限与 DSP 语义

- 从真实合并应用执行 `scripts/export_openapi.py` 与锁定 `openapi-typescript 7.13.0`，`--check` 为 **33 paths**。
- OpenAPI 生成前后 SHA-256 均为 `d11134719cded7dfe193f20851a74c90c67f7ceaf1964d0fc58896ac2a284882`；生成 TS 前后均为 `c55fcedfd899714062d94a6a64746f50a96f2adf216f8873e3afb8f7a5e08d05`；scoped `git diff --exit-code` 为空，见 [idempotence](raw/generated-idempotence-01.json)。
- 独立双亲语义审计 [openapi-parent-audit](raw/openapi-parent-audit-01.json)：
  - 相对原 DU08，31 个原路由定义全部保留，仅增加 DU09 `plans` / `plan-commands`，无删除或原路由改写。
  - 相对 HC07 main，33 个路由定义和 securitySchemes **全部完全相同**；因此会话/CSRF/权限路由声明未暗改。
  - components 仅 14 个预期 DU08 Schema 变化：扩展效果/转场、播放速率、层序、add_video_track、精确授权字段全集与 60000 capacity。
  - `NormalizationAuthorizationCreateRequest/Response`、`NormalizationScopePreviewRequest/Response`、`TimelineExportRequest`、`JobRetryRequest`、Timeline/Authorization 响应等保持不变；无 purpose/token/retry/revision/CAS 新旁路。
- 相对 main 的 `timeline_render.py` 增量仅为 DU08 画面编译/多层路径；AAC 精确尾裁剪代码未被合并改写。DU07＋R030＋R031 全量 **42/42** 通过，包含真实 DSP/AAC、用途授权、单次消费、陈旧发布 fence、失败清理和旧 Artifact 保留。

## 3. 预检成功/失败可发现性与断言强度

- `45cce6d` 产品在所有预检成功写入 `pending` 后，由 `useEffect` 对“提交前效果变化”区域执行产品自身 `scrollIntoView({block:"nearest"})`。
- 转场预检失败使用 `errorOrigin="transition"`，alert 与“预检转场与时间变化”按钮位于同一个 `inspector-grid`，并同样由产品 effect reveal；general 错误仍走原区域，不混淆来源。
- 预检请求仍只调用 `previewTimelineCommands`，携带 Timeline id、expected revision 和新幂等键；应用仍需显式点击，陈旧 revision 禁用应用。没有改命令、CAS、revision 或授权语义。
- Developer 首红原始日志为 **2 failed / 2 passed**：成功 reveal 调用 0 次，失败 alert 无局部 class/位置；修复后组件 **4/4**。本 Reviewer 完整 Web 又实际运行这些断言。
- 官方 `du08.spec.ts` 相对 `a047fbd` 只新增 confirmation locator、`toBeInViewport()` 和截图；既有时间、媒体、PCM、层高等断言未删未弱化。全文件无 `scrollIntoView`、`scrollTo` 或测试辅助滚动。成功截图已实际打开，确认提交前信息和应用按钮在视口内。

## 4. 独立真实媒体与截图检查

本 Reviewer 正式 DU08 E2E 重新生成 [preview](media/du08-preview.mp4) / [final](media/du08-final.mp4)，实际打开 [预检](media/du08-preflight.png)、[最终编辑器](media/du08-editor.png)、[preview 联系表](media/du08-preview-contact.png)、[final 联系表](media/du08-final-contact.png)、[旋转组合联系表](media/du08-effects-contact.png) 与 [淡白联系表](media/du08-transition-contact.png)。

独立 [PCM/AAC/像素审计](raw/media-audit-01.json)结果（标准输出见 [media-audit-02.log](raw/media-audit-02.log)）：

| 项目 | preview | final |
| --- | --- | --- |
| 编码/尺寸 | H.264 yuv420p，640×360 | H.264 yuv420p，1280×720 |
| 帧率/帧数/时长 | 30fps / 105 / 3.500000s | 30fps / 105 / 3.500000s |
| 音频 | AAC 48k 立体声 | AAC 48k 立体声 |
| 实际解码样本帧 | 168000 | 168000 |
| AAC 包 | 166；首 pts -1024 / skip 1024 | 166；首 pts -1024 / skip 1024 |
| 末包 | pts 167936，duration 64，discard 960，呈现终点 168000 | 同左 |
| 全解码 | 通过 | 通过 |

- preview/final 全长 PCM 最大绝对差 **0.0**。
- 两者像素均为：0.5s 基底 `[253,0,0]`、PIP `[0,0,255]`；1.0s 旧 PIP 区恢复 `[253,0,0]`；2.0s/3.0s 旧 PIP 区 `[0,127,0]`。因此 2x 后 1 秒叠加结束，晚段没有冻结蓝色 PIP。
- IR 实核 V1/V2 z_order `[0,1]`；V2 同时有 transform/rotate/color/blur，vivid、sigma 4；rotate 在 `0/500000/1000000us` 为 `0/45/0°`；rate 2x、duration 1s；蓝色联动原声 muted。联系表实际看到矩形→旋转→反向旋转的形状变化和淡白中间帧。
- 新 preview/final 与固定 Developer 媒体逐字节相同：preview `fe5565dfc6800bbfbd6ae67358538b2d2b375389153c2fa0a6b0ca22975e503a`；final `519ead2802c96be555b9a50e9552c58a098f563d42fd9f601829f3cad3d6362a`。
- 最终截图实际可见 V1/V2、静音原声、渲染预览成功、3.5 秒 Timeline 与导出入口；这只是技术可发现性核对，不代替 HC08 创作体验。

## 5. 原 R2 三项与历史失败保留

`server/effects.py`、`server/timeline.py`、`server/timeline_models.py` 和 `tests/p3/test_du08.py` 与原产品 `12f8ddd` blob 完全相同；`a047fbd..2af8a0a` 对旧 DU08 local/R2-fixes 证据无修改，见 [r2-source-preservation](raw/r2-source-preservation-01.json)。原 R2 独立证据仍由固定 `8e930cd` 只读保存，本整合未改写其首次失败或反例。

从 `8e930cd` 原样物化到 ignored runtime 后，本树实跑：

- 原三项 R1 反例＋R2 三项扩展：**6/6**。records 实核：
  - SPEED01：视频与原声分别按自身 old rate 重定时；rotate/volume 时间、值和 smoothstep/linear 保持；源字幕 0.5x 映射到 start 1s/dur 2s，独立字幕不动。
  - AGENT01：playback_rate old/new 为 JSON 字典，digest 匹配；缺字段、多字段、错 Clip 全 409 且无 revision/授权写入；正确 exact grants 201、单次提交/消费，幂等重放 200 created=false；119 个字段 JSON-safe。
  - BOUND01：精确 4 和 1/4 接受，大整数略越界及 5/0.2 拒绝；API 越界全 422 且 revision 不变。
- 原 R2 protection60 / z_order / effective Agent 审批探针：**1/1**。

原始记录位于 `raw/r2-recheck-records/`。原首红、Reviewer 首跑错误和本轮所有首败均保留，未删除或放宽测试。

## 6. Reviewer 实际运行汇总

| 检查 | 实际结果 | 原始日志 |
| --- | --- | --- |
| 完整 `npm run check --prefix web` | **21 files / 131 tests passed**；0 failed/skipped；typecheck/build 通过 | [web-check](raw/web-check-01.log) |
| `tests/p3/test_du08.py` 全量 | **8 passed**，0 failed/skipped，44.09s | [du08](raw/du08-02.log) / [XML](raw/du08-02.xml) |
| DU07＋R030＋R031 全量 | **42 passed**，0 failed/skipped，246.40s | [DU07](raw/du07-r030-r031-02.log) / [XML](raw/du07-r030-r031-02.xml) |
| DU05/DU06 契约＋DU09 后端 | **56 passed**，0 failed/skipped，49.96s | [contracts-du09](raw/contracts-du09-01.log) / [XML](raw/contracts-du09-01.xml) |
| 正式 DU06/DU07/DU08/DU09 E2E | **12 passed**，0 failed/skipped，2.5m；DU08 1、DU07-HC07 1、DU07-R031 1、DU07 1、DU06 2、DU09 6 | [E2E](raw/e2e-affected-01.log) |
| E2E 端口 | 16418/18418/19418 前后均 **0 listener**；配置 reuseExistingServer=false | [before](raw/e2e-ports-before-01.json) / [after](raw/e2e-ports-after-01.json) |
| 原 R2 反例＋扩展＋protection60 | **6＋1 passed**，0 failed/skipped | [R2-6](raw/r2-recheck-02.log) / [R2-protect](raw/r2-protect-01.log) |
| OpenAPI --check / 真实重建 / TS 幂等 | 33 paths；前后 hash 相同；无 diff | [check](raw/openapi-check-01.log) / [generate](raw/ts-generate-01.log) |
| 双亲 OpenAPI 语义审计 | PASS；路由/权限不变，14 个预期 DU08 Schema 变化 | [audit](raw/openapi-parent-audit-01.json) |
| 独立媒体 PCM/AAC/像素审计 | PASS；数值见上节 | [audit](raw/media-audit-01.json) |
| 固定 Developer manifest | **20/20** SHA-256 匹配 | [manifest-check](raw/fixed-evidence-manifest-check-01.json) |
| `scripts/check_phase3.py` | **通过**：54 Tag blobs、62 需求映射、14 DU、1219 链接；Reviewer 复制链接与最终日志自引用首败均保留 | [first](raw/docs-check-01.log) / [final-first](raw/docs-check-final-first.log) / [final](raw/docs-check-final.log) |

环境：Python 3.13.14、FastAPI 0.167.0、Pydantic 2.14.4、pytest 9.2.0、NumPy 2.5.5；Node 24.22.1、npm 11.19.1；Windows FFmpeg/ffprobe 9.0.2 full build。仅一个 FastAPI TestClient 的 Starlette/httpx 依赖弃用 warning，不是产品测试失败。

## 7. Reviewer 自身首败（不是产品发现）

1. 后端首轮给 `--basetemp=runtime/main-integration-review/...` 时父目录不存在，DU08 为 2 passed/6 setup errors，DU07 组为 4 passed/38 setup errors。创建父目录后，同一产品/测试为 8/8 与 42/42；首败日志/XML 保留。
2. 原 R2 probes 首轮收集缺少 `tests/p3` 导入路径，未执行测试；只补 Reviewer PYTHONPATH 后 6/6，原 probes 未改。首败保留。
3. 媒体审计脚本首轮把证据 ROOT 多取一级，ffprobe 找不到文件；只修 Reviewer 脚本后原媒体审计 PASS。首败保留。
4. 文档首轮只命中本 Reviewer 复制的 `original-r2-summary.md` 相对链接仍指向改名前文件；修正该副本链接，不改历史原文件。最终日志第一次又因报告已链接它、但检查开始时文件尚未生成而失败；该首败另存为 `docs-check-final-first.log`，在文件已存在且所有链接稳定后重跑。首败均保留。
5. 暂存后 `git diff --cached --check` 首次仅因 `manifest.sha256` 的 CRLF 把每行报成尾随空白；原输出存为 `staged-diff-check-first.log`。仅把 Reviewer 清单生成器改为显式 LF 并重建，未改写原始测试日志或历史证据。

这些均不是固定目标产品缺陷，没有通过修改产品/正式测试消除失败。

## 8. 未运行与边界

- 未执行远端 CI、push、PR 操作、main 合并或部署；本 PASS 不表示远端 CI 已通过。
- 未执行全仓所有 Python 测试、全量 Playwright、DSP245 或四份独立正式 DSP 测试套件；实际运行范围以第 6 节为准。
- 未做真实 Qwen/ASR/付费 Provider、真实服务器、POSIX/UNC、真实 2h/盘满/断电、全播放器测试。
- 未做人耳听感、创作质量或 HC08；组员原分支预体验不是 HC08，本 Reviewer 截图检查也不是。
- 不进入 DU10，不宣布 DU08 全部人类验收或第三阶段完成。

## 最终签署范围

在上述实际阅读、双亲 diff、代码/blob 核对、独立正反测试、真实浏览器/Worker/FFmpeg 与媒体审计范围内，**固定 `2af8a0a` 的 main 整合增量无阻断，PASS。** HC08、完整远端 CI 与其他明确未运行项仍须分别完成。
