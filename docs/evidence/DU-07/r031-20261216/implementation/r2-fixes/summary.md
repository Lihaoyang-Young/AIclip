# DU-07 R031 Developer R2 修复证据（针对独立 Review 退修 PRE01 / UI01）

日期：2026-12-16  
状态：**Developer 修复与定向本地实测完成，待原独立 Reviewer 对固定新 SHA 复查；不自签 R031/AT031/完整 DU-07/HC-07。**

## 固定对象

- 上一轮固定产品/测试 SHA：`77a1e0a77e2ca20d5e1e331cfa346439199398ae`；上一轮证据 HEAD：`16ac1aa5319106a1bc7497f1eaf316c57e7b396a`（均只读保留，未改写）。
- 独立 Reviewer 退修报告证据 commit（其 worktree 只读）：`0da9f981845c25b5c6ec921037aa894520af6748`；报告 `docs/evidence/DU-07/review-r031-20261216/report.md` 与 `test_review_r031_extra.py` 已亲自读取并复跑。
- 本轮产品修复 commit：`2e9c5d08f136262b77f0d6a131f62a9b4e57ba78`
- 本轮测试类型修正 follow-up：`c09a311ffe16a98d654fc1fc00757ae0192e7029`
- **最终固定产品/测试 SHA：`c09a311ffe16a98d654fc1fc00757ae0192e7029`**（branch `feat/phase3-du07-r031-20261216`，worktree `C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-du07-r031-20261216`）。
- 基础 DSP 基线：`4683d900238948679f4f389b66836c7c470535bf`；已审 DSP 两模块与 4 份正式 DSP tests 相对该基线 diff 为空（`dsp_diff_exit=0`），未改动 DSP 模块/正式 DSP 测试。

## 退修发现与实际修复

### R031-PRE01（Medium，阻断）：资源预检时序

**修复前真实首红**（在本轮产品修复前，于旧固定 `16ac1aa` 的隔离树复跑 Reviewer 反例脚本）：`first-red-reviewer-extra.log/xml`，`1 failed in 5.40s`；`first-red-reviewer-extra-records/resource-precheck-stage-order.json` 记录 `job_status=failed`、`error_code=normalization_resource_limit`、`artifacts=0`，但 `stages` 已包含 `渲染Timeline片段`、`合成Timeline画面`、`渲染音频片段`、`混合Timeline音频`，`mix_stages` 记录 `audio-mix.wav` 在进入混合阶段前不存在。  
另在旧树上先加入正式 R2 回归并保存首红：`first-red-r2-formal.log/xml`，`4 failed in 15.43s`（旧实现缺新 helper/配额冻结，且 oversize 首红已进入媒体渲染阶段）。未改 Reviewer 旧失败/worktree。

**产品实现**（`server/timeline_render.py`、`server/timeline.py`、`server/preview.py`）：

1. 新增单一保守估算 helper `estimate_normalization_budget(timeline, existing_bytes, source_sizes)` 与 `NormalizationResourceBudget`：
   - 按冻结 Timeline 精确总样本 `N = round(quantized_duration_us(timeline) * audio_sample_rate / 1e6)` 计算（normalize 仅允许 48k，2h 边界 N=345,600,000）。
   - 有效音频 Clip 口径与 `_audio` 一致（未 muted 且 `volume>0`）：每个 Clip 计入 s16 stereo WAV 上界 `1024 + clip_samples*4`；`loop` Clip 额外计入源区间 s16 拷贝上界 `1024 + source_samples*4`（source 区间按 Timeline 采样率/rounding 上界，覆盖 loop 源长于目标 Clip 或短源循环放大）。
   - 混音 `mix_bytes = 1024 + N*8`（完整 f32 stereo PCM），避免依赖尚未生成的精确 `audio-mix.wav` 大小。
   - DSP 估算调用已审 `estimate_work_bytes(N, input_bytes=mix_bytes_upper)`；该估算覆盖 DSP 冻结 source 副本、不可变 PCM/AAC pair/旋转版本、manifest/缓冲上界。
   - 视频暂存预算为冻结视频 Clip 的朴素有界上界：每 Clip `max(asset_size_bytes, 2 MiB) * 3 + 1 MiB`（来自冻结 Timeline 引用 Asset 的 `size_bytes`），另加固定 1 MiB 渲染/字幕/命令清单开销；不构建视频编码器预算框架。
   - `peak_growth = stems + mix + dsp + video + overhead`，`peak_total = existing_bytes + peak_growth`；`existing_bytes` 为传入 job workdir 下已有全部文件的递归字节数（含历史/其他文件，`_directory_bytes` 支持长路径）。
2. 新增 Job 配额冻结：
   - `normalization_job_quota_bytes()` 返回服务器固定上限 `MAX_QUOTA_BYTES`（未改常量值 64GiB）；`create_export` 与 `PreviewService.create` 仅对 normalize 任务在入队时把 `normalization_quota_bytes` 写入服务器生成的 Job input。
   - Renderer 从 claimed Job input 读取并严格校验整数 `1..MAX_QUOTA_BYTES`；缺字段的旧 normalized 冻结 Job 回退固定 `MAX_QUOTA_BYTES` 上界（不信任客户端字段，不修改旧 off/旧 fixture 输入 hash）。
3. **写入前预检**：`TimelineRenderer._render` 在创建任何目录/临时文件、`TemporaryDirectory`、`_video`、`_audio`、`_build_mix` 或调用 FFmpeg 之前执行：
   - 校验 48k 与冻结配额；
   - `peak_total_bytes > frozen_quota` → `ServiceError(413, "normalization_resource_limit", ...)`；
   - 用 `_disk_free_bytes` 查 workdir 所在卷与系统短临时工作区所在卷；同卷要求 `free >= peak_growth + DISK_RESERVE_BYTES`，不同卷分别要求 workdir `render_bytes + reserve`、临时盘 `mix_bytes + dsp_estimate + reserve`；不足同码失败；
   - 预检失败时尚未创建 job workdir/temp 目录，零新增媒体/临时文件，不触发任何 `_run` 阶段。
   - 移除 `render()`/`PreviewService.render()` 在 `_render` 前的目录创建；`_render` 预检通过后才创建 workdir。
4. **实际 mix 后保留精确复核与 DSP 逐写保护**：
   - `_mux` 生成精确 `audio-mix.wav` 后仍以实际 `mix_size` 调 `estimate_work_bytes`，按 `_directory_bytes(cwd.parent)` 与同一冻结配额复核，并复查 workdir/临时盘磁盘余量。
   - 传入 `normalize_audio(..., quota_bytes=frozen_quota)`（上限仍不超过未改的 `MAX_QUOTA_BYTES`）；短私有 DSP 工作区 hardlink/复制、逐写资源保护与无论成败清理保留。
   - `normalization off` 路径未加预检/未改 R030 先精确 PCM mix 再封装路径与发布语义。

**定向正式回归**（`tests/p3/test_du07_r031.py` 新增 4 项）：

- `test_r031_r2_precheck_rejects_before_media_writes_and_preserves_old`：真实生成旧成片后，仅故障注入 `estimate_work_bytes -> MAX_QUOTA_BYTES+1`；断言 Job `failed/normalization_resource_limit`、`stages == []`、该 Job workdir 无任何文件、旧 Artifact/current/download 字节/SHA 不变。
- `test_r031_r2_frozen_quota_and_low_disk_reject_before_writes_and_preserve_old`：入队时注入 1,000,000 字节冻结配额并恢复运行时默认后再执行，断言 Job input 保存冻结值、执行时仍按冻结值拒绝；随后注入低磁盘余量同样在 `_run` 前拒绝；两项均断言零阶段、无工作文件、旧成片与下载字节保持。
- `test_r031_r2_budget_covers_multitrack_loop_and_2h_boundary`：2h/345,600,000 样本、原声+两条音乐（其中一条 30s 源 loop 到 2h）多轨边界，断言 stems 上界含全部 stem 与 loop 源副本、mix≥N*8、DSP≥已审 estimate、peak 分解一致且含 existing_bytes。
- `test_r031_r2_exact_budget_boundary_still_renders_real_normalization`：冻结配额恰好等于预算 `peak_total_bytes`、磁盘余量恰好等于 `peak_growth + DISK_RESERVE_BYTES`，断言真实渲染执行视频/音频/mix/归一化封装，`normalization.status=target_met`、`decoded_samples=96000`、成功 Artifact 下载 hash 一致，不伪造 skip。

### R031-UI01（Low）：TimelinePreview 底部状态条

**修复前首红**：`first-red-ui-preview.log`，`2 failed | 13 passed (15)`，ducking-only 与 normalize-only 均实际出现“即时预览 · … · 渲染预览/…”。

**修复**（`web/src/components/TimelinePreview.tsx`）：底部 `.preview-revision` 在存在启用 ducking 或 `audio_master.normalization=="normalize"` 时前缀改为 `渲染预览（避让/归一化以FFmpeg为准）`；后续提示为 `精确音画请用上方低清渲染预览核对（避让/归一化以FFmpeg为准）`，不再出现“即时预览”。非 audio-processing 的既有即时/近似/代理文案与 WorkspacePage 顶栏语义不变；`Timeline即时预览` 既有控件 aria-label 未改。

**最小前端测试**（`web/src/components/TimelinePreview.test.tsx` 新增 2 项）：分别只启用 ducking、只启用 normalize，断言 `.preview-revision` 含“渲染预览”、不含“即时预览”、保留低清核对与 FFmpeg 提示。

## 实际运行结果（最终固定 SHA `c09a311ffe16a98d654fc1fc00757ae0192e7029` 上）

- **R031 全量定向回归** `final-r031.log/xml`：**22 passed, 1 warning in 155.83s (2:35)**；包含原 18 项真实 FFmpeg/ducking/linear/dynamic/fence/授权/旧 raw 等回归 + 4 项本轮资源预检/配额/2h 预算/精确边界真实渲染。未降低/删除原断言。
- **R030 严格抽样** `final-r030-sample.log/xml`：`tests/p3/test_du07_r030_review_fixes.py` **5 passed, 1 warning in 32.54s**；保持 R030 样本/包时序/copy 约束。
- **Web 受影响检查** `final-web-check.log`：`npm run check` typecheck 通过；**18 test files / 102 tests passed (12.41s)**；Vite build 通过（1.21s）。
- **Reviewer 反例复跑（固定最终 SHA）** `reviewer-extra-final.log/xml` + `reviewer-extra-final-records/resource-precheck-stage-order.json`：**1 passed, 1 warning in 4.29s**；实际值 `job_status=failed`、`error_code=normalization_resource_limit`、`stages=[]`、`mix_stages=[]`、`artifacts=0`。
- **OpenAPI** `openapi-check.log`：`CHECK OK ... (paths=31)`，错误契约/版本未变，未改生成物。
- **文档检查** `docs-check.log`：通过（54 历史 blob、62 映射、14 DU、1038 活动链接）。
- **DSP 不变**：`git diff --exit-code 4683d900238948679f4f389b66836c7c470535bf c09a311... -- server/audio_dsp.py server/audio_dsp_mux.py tests/p3/test_du07_dsp_*.py` 为空；`MAX_QUOTA_BYTES`/`DISK_RESERVE_BYTES`/时间/样本门槛值未改。
- 证据文本均在 `docs/evidence/DU-07/r031-20261216/implementation/r2-fixes/`；最终运行产生的合成媒体/输出留在 ignored `runtime/r031-20261216/r2-final-*`，仅以 `runtime-media-manifest.json` 记录 137 个媒体文件路径/字节/SHA-256，不提交视频/截图/Base64/秘密。

## 首红/中间失败保留

- `first-red-reviewer-extra.log/xml` + records：修复前 Reviewer 反例真实首红（进入视频/stems/mix 后才拒绝）。
- `first-red-r2-formal.log/xml`：修复前正式 4 项新回归首红（旧实现无新 helper/冻结配额等；oversize 场景同样暴露时序）。
- `first-red-ui-preview.log`：UI 首红（ducking/normalize 仅场景底部仍“即时预览”）。
- `intermediate/final-web-check-typecheck-fail.log`：产品修复后首轮 Web check 暴露新增测试 Effect 类型索引写法不符 `tsc`（ViTest 运行本身通过），改为导入 `Effect` 类型形成 test-only follow-up `c09a311`；最终 `final-web-check.log` 在最终 SHA 重新全量通过。
- `intermediate/r2-resource-tests-01-stage-name-fail.log/xml`：新增边界测试断言误以为阶段名无 Clip id 后缀，修正测试前缀断言后 `02` 通过；产品行为已真实执行视频/音频/混合。
- `intermediate/final-r031-on-2e9c5d0.log/xml`、`intermediate/reviewer-extra-precommit-fixed.log/xml`、`intermediate/precommit-key-tests.log/xml`、`intermediate/r2-resource-tests-02.log/xml`：产品代码相同、后续仅 TS 测试类型修正前的中间绿灯，最终均以 fixed `c09a311` 上 `final-*` 为准。

## 未运行 / 限制

- **独立 Reviewer 复查尚未执行**；不签 R031/AT031/完整 DU-07/HC-07，等原 Reviewer 对固定 `c09a311` 与证据 HEAD 亲自复测。
- 按任务要求未重跑 E2E 大矩阵：本轮未重跑 `web/e2e/du07-r031.spec.ts`、`web/e2e/du07.spec.ts` 或其余 E2E；此前 `77a1e0a` 的 E2E 是历史证据，不等同本轮 R2 重新运行。
- 未重跑 DSP245、DSP 正式 tests、全仓三根或其余 22 E2E；DSP 模块/正式测试仅核对零 diff。
- 2h 边界仅验证保守预算模型与 2s 真实精确边界渲染，未实际生成 2h 媒体/真实磁盘写满；视频暂存预算为基于冻结 Asset `size_bytes` 的有界启发式上界（3×、floor 2MiB、每 Clip 1MiB 开销），不是视频编码器输出字节的数学保证；实际 mix 后精确复核与 DSP 逐写保护仍在，早期 quota/disk 拒绝由保守预算保护。
- 未做真实 Qwen/Agent/ASR/付费 Provider/人类听感/HC-07、服务器 POSIX/UNC/跨账号会话、所有播放器/硬件、断电测试。
- 旧 `77a1e0a` 创建的 normalized Job 若无 `normalization_quota_bytes` 字段，运行时回退固定 `MAX_QUOTA_BYTES` 上界；新 Job 均冻结该字段。旧二进制不能读取含 R031 新非默认字段的快照，回滚限制沿用 D1/ARCHITECTURE。
- 未操作 DU08/DU09/DU10/main、未 push/PR/merge/公网部署；未读取 `.env`/私有媒体/18004/陌生进程。
