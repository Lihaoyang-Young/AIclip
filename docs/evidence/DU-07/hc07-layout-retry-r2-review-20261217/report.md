# DU-07 / HC-07 第二轮退修独立 Reviewer 报告（R2）

状态：**固定退修工程范围 AI Review PASS，无阻断；保留 1 项 Low。** 本结论只覆盖 `0d6dfab..1fdbbf6` 的失败布局、直接重试、宽/窄窗口许可和旧成片保护及其相关回归，**不签 HC-07、Edge 人工、人耳创作质量、真实服务器、远端 CI、整个 DU-07 或第三阶段**。

## 1. 固定对象与独立性

| 项目 | 固定值 |
| --- | --- |
| 人类退修基线 / 比较基线 | `0d6dfab4969c780134db35ac4fe61c71678f2261` |
| 产品 / 正式测试提交 | `0bb829965762f821917a2e696f8d33636e708191` |
| 审查目标 | `1fdbbf6a3a267cef54908054541db6da80b0fa04` |
| 独立工作树 | `C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-du07-hc07-r2review-20261217` |
| 独立分支 | `review/phase3-du07-hc07-r2-20261217` |
| 审查者 | 独立 Reviewer 子会话；未派生其他子智能体 |

工作树从目标提交建立；审查开始时主工作树只读核对，未修改主工作树。暂停恢复后再次核对：HEAD 仍为 `1fdbbf6`，除本审查证据目录外无产品/测试工作树修改。未 push、merge、操作 main/PR27、部署或进入 DU08。

## 2. 实际阅读的契约、差异和原始材料

本人实际阅读，而非只采用 Developer 总结：

- `AGENTS.md`、`docs/PROJECT_PLAN.md`、`docs/ROADMAP.md`、`tasks/DU-07.md`。
- `docs/PRD.md`：P3-R014、R024、R030、R031 及权限/失败保护非功能要求。
- `docs/ACCEPTANCE.md`：G-01～G-08、媒体与内容判断、AT014、AT023、AT024、AT030、AT031。
- `docs/ARCHITECTURE.md`：Timeline/CAS、DU07 Registry、避让、归一化、AAC、purpose/单次授权、发布 fence、旧 Artifact 保护契约。
- `docs/RTM.md`、`docs/DECISIONS.md` 与本次状态变化。
- 完整 `0d6dfab..1fdbbf6` 文本 diff，保存于 `raw/baseline-to-target-full.diff`；二进制 PNG/MP4 另行实际打开或解码检查。
- Developer 证据目录 `docs/evidence/DU-07/hc07-layout-retry-20261217/` 的 `human.md`、`summary.md`、`commands.log`、HC07 指南、PR29 原始评论快照、全部首红/中间失败/最终日志、Playwright error context、最终尺寸 JSON、旧成片 JSON、媒体 metrics。
- 实际打开 Developer 首红图、最终 1440×700、1100×700、360×640 失败区图，1440/1100/360 导出许可图及窄屏预览许可/保护范围图；又打开本 Reviewer 独立运行产生的对应截图。
- 正式代码与断言：`RenderedPreview.tsx`、`NormalizationConsent.tsx`、`styles.css`、`RenderedPreview.test.tsx`、`du07-hc07.spec.ts`、`du07.spec.ts`、`du07-r031.spec.ts` 及相关后端授权测试。

暂停文件 `C:\Users\lpp\AppData\Local\Temp\opencode\hc07-r2-pause-20261217.md` 已阅读；恢复时先盘点并保留既有未提交证据，没有把“日志存在”当作通过。

## 3. 差异与范围审查

### 3.1 产品/测试实际变化

`0d6dfab..0bb8299` 仅以下 5 个产品/正式测试文件：

1. `web/src/components/RenderedPreview.tsx`
2. `web/src/components/NormalizationConsent.tsx`
3. `web/src/styles.css`
4. `web/src/components/RenderedPreview.test.tsx`
5. `web/e2e/du07-hc07.spec.ts`

`0bb8299..1fdbbf6` 对 `server/`、`tests/`、`contracts/`、`web/` 的 diff 为空；目标提交只增加/更新文档与证据。`git diff --check 0d6dfab..1fdbbf6` 退出码 0。

### 3.2 未改变的硬契约

完整差异中 `server/`、`tests/`、`contracts/` 均无变化，因此本轮没有修改：

- normalization `purpose`、scope digest、单次 token 消费、错误 purpose 拒绝或通用 retry 权限边界；
- expected revision、Timeline/project CAS、stale Job 发布 fence；
- DSP/避让算法、`du07_frozen_v1`、`-16 LUFS` 目标、TP/LRA 目标与容差；
- AAC copy/mux、首 priming、末 discard、精确样本或 OpenAPI。

这不是仅靠文档声明：本人执行了上述 Git 空差异核对，并独立复跑授权/旧成片后端负向用例和真实媒体路径。

## 4. 三项人类阻断与旧成片逐项复核

### 4.1 线性失败后的挤压、竖排和重叠

产品将主按钮与状态放入可换行 `.rendered-preview-heading`，将失败详情与“配置本次归一化许可”放入独立 `.rendered-preview-feedback`；原固定 Grid 隐式行改为纵向 flex，允许预览容器纵向滚动。相关文本和按钮设置最小宽度、换行及非收缩约束。

本 Reviewer 的真实 Chromium/FFmpeg 路径测得：

| 视口 | status | failure message | configure |
| --- | --- | --- | --- |
| 1440×700 | 634.61×21px | 668×21px | 200×40px |
| 1100×700 | 380.61×21px | 414×42px | 200×40px |
| 360×640 | 318×21px | 318×280px | 318×40px |

二维相交断言通过；配置按钮均在视口内且 `writing-mode: horizontal-tb`。实际截图未见首红中的竖排、108px 高按钮或相互遮挡。原始文件：`media/du07-hc07-failure-layout-*.json`、`media/du07-hc07-failed-*.png`。

**结论：原阻断不再复现。**

### 4.2 失败后不刷新，直接点击主“渲染低清预览”

- 组件测试覆盖 failed 后再次点击主按钮、重新确认并成功创建第二次 preview；相关 2 文件/7 测试通过。
- 正式综合 E2E 明确不点击另一个“配置”快捷按钮、不刷新页面，直接从主按钮重开许可，勾选动态，创建不同于首个 denied Job 的新 Job，并成功生成 FFmpeg 低清预览。
- Reviewer 额外观察产品自己的挂载 `scrollIntoView({block:"nearest"})`，而不是只看测试辅助滚动。`raw/auto-reveal-scroll-v2.json` 记录 4 组许可挂载；React 开发 StrictMode 使每组 effect 记录两次，共 8 条。直接重试的窄屏挂载矩形为 `x=21,y=257,width=318,height=375.6875,bottom=632.6875`，在 360×640 内。
- 更严格的 `no-helper` 探针屏蔽测试辅助 `{block:"start"}` 后，直接重试仍完成并走到后续导出步骤；范围加载后的窄屏底边为 641px，仅 1px 超出，未再出现“需刷新才能重试”。

**结论：无需刷新的功能路径和预览许可自动 reveal 均已实测；原阻断不再复现。**

### 4.3 Edge 1440×700 / 1100×700 导出许可 24px、正文 0

本轮只能签 Chromium 工程复测，不能代签 Edge 人工。Chromium 中，时间轴许可禁止 flex 纵向压缩，宽屏最大高度使用视口上限，正文内部滚动，操作区固定，按钮最小宽度 80px。

正式路径在将对话框滚动到可见位置后测得：

| 视口 | dialog | body | actions | dialog bottom |
| --- | --- | --- | --- | --- |
| 1440×700 | 1440×315px | 1414×240px | 1414×41px | 659px |
| 1100×700 | 1100×315px | 1074×240px | 1074×41px | 639px |
| 360×640 | 360×416px | 334×302px | 334×80px | 416.28px |

动态勾选、重新读取、确认、取消均可到达；按钮宽度、高度、横向溢出和 writing mode 断言通过。实际截图中正文不再是 0，操作区可见，保护属性列表可在正文内部滚动。动态授权后的正式导出成功。

严格探针同时发现：若把“打开即完整位于视口”解释为禁止任何手动页面滚动，1440×700 在异步 scope 展开后底边为 759px，需再向下滚约 59px；正式辅助函数此前已代滚。这记为 **Low F01**，见第 7 节。它不再现原人类反馈的“仅 24px、正文 0、滚动也无法阅读”，正文/勾选立即可见，操作区手动滚动后可操作，因此本 Review 不将其升为原阻断复发。

**结论：原 24px/正文 0 阻断已解决；初始位置残留见 Low F01，Edge 体验仍由 HC07 人类判断。**

### 4.4 成功成片后再次失败，旧成片仍可下载

正式综合 E2E 先完成动态正式导出，再发起不勾选动态的线性导出并真实失败：

- 后一 Job：`normalization_dynamic_authorization_required`；
- `last_success_artifact_id` 保持原成功 Artifact ID；
- 原下载 URL：HTTP 200；
- 成片交付页仍指向同一 URL：HTTP 200；
- 两端下载均为 315439 字节，并与成功时保存的文件逐字节一致。

本 Reviewer 独立结果见 `media/du07-hc07-old-artifact-safety.json`。另有后端定向用例覆盖旧 Artifact 字节保留、错误 purpose、token 重放和通用 retry 不复制动态权限，2 passed。

**结论：要求的旧成片保护通过。**

## 5. 授权、revision/CAS 与真实媒体复核

### 5.1 授权与版本

- 代码差异未触及后端授权/CAS。
- 综合 E2E 的 preview/export 授权 ID 不同，正式导出不能默默复用预览许可。
- 独立后端用例实际验证：错误 purpose 返回 409 `normalization_authorization_scope_mismatch`；同 token 第二次创建 Job 返回 409 `normalization_authorization_consumed`；通用 retry 返回 409 `normalization_authorization_required`；坏 scope digest 返回 409。
- 本轮 UI 变化仅控制布局、挂载可见性和重新打开同一 purpose 的对话框，没有加入新权限、隐藏授权或自动勾动态。

### 5.2 实际媒体，而非只看文字结论

本 Reviewer 用指定 Windows FFmpeg/FFprobe 9.0.2 生成并下载了合成媒体，实际执行完整解码：

- HC07 动态 preview 和 final 均完整解码，退出码 0。
- final 为 H.264/yuv420p、1280×720、30fps、360 帧、12 秒；AAC-LC、48kHz、双声道、576000 样本、315439 字节。
- preview/final 均 564 个 AAC packet，首 PTS -1024，末包 duration/discard 512，decoded/presented 均 576000；测试逐样本比较最大差 0。
- 独立 loudnorm 复测 final：`input_i=-16.03 LUFS`、`input_tp=-1.12 dBTP`，符合既有 `-16 LUFS`、AAC 容差及峰值上限；此处只把 loudnorm JSON 当作测量，不把其 `normalization_type` 元数据冒充原处理模式。
- 既有 DU07 5 秒路径和 R031 2 秒路径也分别完整解码成功；DU07 preview/final 均 240000 样本，R031 均 96000 样本，preview/export AAC 精确尾部断言通过。
- 实际打开播放器截图/编辑器图并检查媒体指标；未做人耳创作质量签字。

原始证据：`media/du07-hc07-metrics.json`、`media/du07-audio-metrics.json`、`media/du07-r031-metrics.json`、`raw/ffprobe-final.json`、`raw/loudnorm-final.log`。

## 6. 本人实际执行和退出状态

| 检查 | 实际结果 | 进程状态 | 原始日志 |
| --- | --- | --- | --- |
| `npm ci` | added 134；audit 135；0 vulnerabilities | 完成，exit 0 | `raw/npm-ci-01.log` |
| 相关组件测试 | 2 files / 7 tests passed | exit 0 | `raw/component-tests-01.log` |
| 完整 `npm run check` | typecheck 通过；21 files / 125 tests passed；production build 通过 | exit 0 | `raw/web-check-01.log` |
| 正式 HC07 综合 E2E | 1 passed / 50.1s，0 skip | exit 0 | `raw/du07-hc07-e2e-01.log` |
| 正式 DU07 + R031 E2E | 2 passed / 32.0s，0 skip | exit 0 | `raw/du07-cumulative-e2e-01.log` |
| 后端动态授权/旧成片定向 | 2 passed / 54.57s；0 skip；1 个既有 Starlette 弃用警告 | exit 0 | `raw/backend-auth-artifact-01.log` |
| 自动 reveal 观察探针 v2 | 正式场景 1 passed；4 组/8 条记录均通过矩形断言 | exit 0 | `raw/auto-reveal-probe-03.log` |
| 自动 reveal 探针首次配置 | ESM 配置错误，未启动测试 | **exit 1，审查工具失败** | `raw/auto-reveal-probe-01.log` |
| 自动 reveal 探针第二次 | 业务场景走完，Reviewer 错把 StrictMode 双 effect 预期为 4，实际 8 | **exit 1，审查工具断言失败** | `raw/auto-reveal-probe-02.log` |
| 屏蔽测试辅助滚动的严格探针 | 预览重试成功；1440 导出底边 759 > 701，留下 F01 | **exit 1，审查负向探针** | `raw/no-helper-scroll-probe-01.log` |
| 4 个独立 final/preview 完整解码检查 | 无解码错误 | exit 0 | 命令见 `commands.log`；HC07 另有 ffprobe/loudnorm 文件 |
| Git 范围/空白检查 | 目标证据提交无产品差异；无 backend/contract/test 变化；diff check 通过 | exit 0 | `commands.log` |

注意：组件 7 测试是完整 Web 125 的子集；自动 reveal 包装器复用同一条 HC07 正式场景，不把重复执行虚增为新的正式覆盖。

## 7. 发现

| 发现 ID | 严重度 | 位置 | 复现与实际结果 | 影响 | 修复/复查状态 |
| --- | --- | --- | --- | --- | --- |
| DU07-HC07-R2-F01 | **Low，非阻断** | `web/src/components/NormalizationConsent.tsx:25-29,31-51`；`web/e2e/du07-hc07.spec.ts:89-99` | 运行 `probe/playwright-no-helper.config.ts`，只屏蔽测试辅助 `dialog.scrollIntoView({block:"start"})`，保留产品自己的 mount `nearest`。1440×700 scope 已加载时 dialog 为 `y=444,height=315,bottom=759`，超过 700px 视口底 59px；截图中正文和动态勾选可读，底部操作区需手动页面滚动。正式 helper 会先代滚，所以常规 E2E 不证明“scope 展开后打开即全部在视口”。 | 初始可见性/测试严格性残留；不破坏正文可读、滚动后勾选/按钮操作、单次授权、导出或旧 Artifact。与原 24px/正文 0 的 P0 交互阻断不同。 | 本轮未改产品/正式测试；保留原始失败。建议后续在 scope 更新后重新 reveal，并在正式测试增加辅助滚动前的矩形断言。若修复，须重跑 HC07 综合路径和三种视口。当前按原始“可滚动到达并操作”要求不阻断固定工程 PASS；人类可在 HC07 评价初始位置。 |

除 F01 外，未发现新的权限、旧产物、DSP/AAC/响度或回归阻断。

## 8. 未运行/未签边界

- 未运行完整 Python 全量套件、完整全量 Playwright 套件或远端 CI；本轮独立运行的是上述 Web 全量、3 条正式 DU07 E2E 和 2 条后端定向。
- 未做 Edge 人工实测；所有自动浏览器结果均为本机 Chromium。
- 未签人耳听感、真实校园素材创作质量或 HC07；合成媒体只证明技术路径。
- 未验证真实服务器、公网部署、跨平台/全播放器、真实付费 Qwen/ASR；未读取旧 Key、`.env` 或私有媒体。
- 未操作 main、PR27、merge、push、部署，未进入 DU08。

## 9. 最终结论

**AI Review PASS（仅限固定退修工程范围），无阻断，1 项 Low 留存。** 三项原始严重功能回归均不再复现，旧成片、purpose/单次授权、revision/CAS、DSP/AAC/响度未发现新风险；现有证据足以请求修复后远端 CI 和同一 HC07 人类复验，但不等于这些项目已通过。
