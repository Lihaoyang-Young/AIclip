# DU-07 R030 产品最短切片独立复核 — 退修

## 结论

**不签 R030 产品切片，不签完整 DU07 / R030 / AT030 / R031 / AT031 / HC07。** 主要音频 fade/crossfade/J-L Cut/保护/深路径实现真实可用；但官方真实 E2E 预览/导出存在非确定性 AAC 样本端点/PTS 异常，被测试放宽的样本差和公共前缀比较掩盖；另有 Registry 预览声明不一致与一个低风险 UI 归一化边界。未改产品/正式 tests/共享 docs/旧证据，未 push、未 PR/合并、未运行 R031/DU09/10。

## 固定对象与环境

- 新隔离 reviewer worktree：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-du07-r030-review-20261216`。
- 分支 `review/phase3-du07-r030-20261216`，从固定证据 HEAD `57834c2a88e766c828a10d76cfea049188175a37` 新建；创建前确认目录和 ref 均不存在，未覆盖。
- 固定产品/正式测试 SHA：`b795f981b4bfaabf66132a4c2a4c0d72882c16c1`；证据 HEAD 到产品/正式测试 diff 为空；产品 diff 为 13 个 core/server/web/tests 文件，无 Schema/DDL/OpenAPI 字段变化。
- R030 进入基线 `5f58158994168940088fed0fa3b079d158c26c20`；D1 冻结 `7b5d93183264e758631fbbd1a9e1e1041ed8ee6a`。
- 核对 `server/audio_dsp.py`、`server/audio_dsp_mux.py`、4 份正式 DSP tests 相对进入基线字节未改；本案未重跑 DSP 245/2，只继承原独立 R3 结论。
- Python：原 DU05 `.venv\Scripts\python.exe` 绝对路径；cwd 为 reviewer worktree，显式 `PYTHONPATH` 当前树。`web/node_modules` 仅从 Developer 本地复制，未 `npm ci` /装依赖、未改 lock/package。Windows / Python 3.13.14 / pytest 9.2.0 / FFmpeg、FFprobe `2026-10-22-git-bf0e831606-full_build-www.gyan.dev`。
- 只写本目录与新 `runtime/review-r030-20261216/`；媒体仅合成/本地 Loopback Provider 工程测试，不读 `.env`/Key/私有媒体，无真实付费 Provider/ASR，不碰 18004/陌生进程。测试与 E2E 串行；E2E 前核对 15673/18602/19691 均无 listener，结束后也无残留 listener。

## 本 Reviewer 实际执行

| 检查 | 实际结果 | 证据 |
| --- | --- | --- |
| 后端固定定向集（含原 R030 6 项及 DU04/05/06 受影响保护/媒体/预览回归 66 项） | **66 passed，1 warning，158.81s** | `backend-01.log/XML` |
| Web `npm run check`（typecheck + vitest + vite build） | **17 files / 95 tests passed**，typecheck/build 通过，测试13.83s | `web-check-01.log` |
| 官方 `web/e2e/du07.spec.ts` 真实端口，`reuseExistingServer=false` | **1 passed，34.2s（test 10.5s）**，随后独立解码/包审计发现 P001 | `e2e-01.log`、本文 P001 |
| 自有合成媒体/真实 API/pytest 独立反例 | 最终 `independent-04`：**2 passed / 1 failed，14.94s**；前两轮 collection 设置错误与修正过程全部保留 | `independent-01..04.log/XML`、`independent-0*-records/` |
| OpenAPI / docs | `export_openapi.py --check` OK（paths=29）；`check_phase3.py` 通过 54历史/62需求/14DU/1032链接 | `openapi-check-01.log`、`docs-check-01.log` |

独立 `test_product_r030.py` 首轮（01/02）是 reviewer 脚本 import path 设置错误，不计功能结果；03 的 crossfade 样本断言误用了未帧量化的 204000，实际 Timeline 4.25s 按30fps量化为128帧=4.266667s、精确204800样本，已用真实 probe/公式核对后只修正 reviewer 预期并保留03与04两套日志。未改产品/正式 tests/断言门槛。

## 新发现

### R030-P001 — High / 阻断：真实 E2E preview/export 非确定性产生 239 样本差与 AAC PTS 跳变，被公共前缀比较掩盖

- **位置**：`server/timeline_render.py:529–569` `_mux` 的封装/时间戳输出（AAC 192k + `-t`）；既有测试 `web/e2e/du07.spec.ts:191–192` 允许样本差 `<=1024` 且只比较公共前缀；`tests/p3/test_du07.py:256` 对跨淡化也仅断言 `len(pcm) >= 192000-2048`。D1 §3.5 明示要求精确预期样本/时长。
- **复现一（Developer 固定阶段原始 E2E 产物，只读）**：`docs/evidence/DU-07/audio-transitions-20261216/du07-audio-metrics-03.json` 已记录 `previewPcmSamples=239761`、`finalPcmSamples=240000`，但摘要只称公共 PCM 完全相同。本 Reviewer 对 Developer runtime e2e-media-03 两文件独立 `ffprobe -count_frames`/解码：两者均 H264 yuv420p、150帧、5.000000s、AAC LC 48k stereo、`initial_padding=1024`、音频 `duration_ts=240000`、236 packets（235 read frames）；**preview** 原始解码只有 **239761** 帧，包含非1024 PTS 间隔：第211包 `pts=215040` → 下一包 `216303`（差 **1263 = 1024+239**），末包 `discard_padding=879`（正常应为640）。final=240000且覆盖640。
- **复现二（本 Reviewer 独立固定阶段官方 E2E）**：固定代码、自有干净 runtime `e2e-media-01` 跑官方 `du07.spec.ts` 通过；自有日志 `e2e-media-independent-01.log`：预览/导出 SHA `e5138d...` / `481a51...`；**这次反转**，preview 原始解码=**240000**，**final=239761**，final 在第211包出现同样 `215040→216303` 的1263跳变与末包 `discard_padding=879`。两文件容器/帧/时长均5.000000s/150帧/240000 duration_ts；公共 PCM（较短长度479522 float值）最大差0.0，start RMS0.032616、middle0.353534、end0，与 E2E 允许差≤1024的断言相容。原始完整包记录见 `developer-e2e-packets.log`、`e2e-media-independent-01.log` 与我们的 `du07-audio-metrics.json`。
- **AAC priming 解释**：正常应 1024 priming + 234×1024 数据等 + 最后一包按 `discard_padding=640` 裁剪到恰好240000；异常文件额外把末包 discard 增到879并提前在4.48s产生239样本 PTS gap。`nb_frames` 与容器 duration 仍写236/240000，因此只信 ffprobe 概要或公共前缀会漏报。
- **影响/边界**：这证明**精确样本与预览/导出瞬时连续性承诺未满足**，且两次运行中 preview/final 交替命中，属于非确定性输出，不可靠现有 E2E 容差签绿。本例尾部5s区间属静音，原始 PCM 公共数据在可解码前缀一致，缺失后缀239在静音尾内，**未证明本例有可听爆音/丢词**；但任何音频延续经过4.48s附近或到片尾的内容，PTS 239样本缺口/额外尾裁可能产生约5ms中断或尾端差，需修复并真实测 audible-to-cut 向量。不将“容器duration正确/公共前缀一致”当作精确样本通过，也不夸称已听审。
- **修复要求**：定位并消除 `_mux`/FFmpeg AAC 封装产生的 PTS gap/额外 discard（保证所有输出包恒定时间步，尾部仅正确 priming trim；必要时分离已验证音频成片封装并检查 packet时长/侧数据）；官方测试改为断言精确预期样本与无 PTS gap（或清楚的 priming 等价），移除允许最多1024/2048差与只比公共前缀的掩盖。补一条音频延续到时间线末/4.48s临界并含可听信号的 preview/export 测试，并重新全解码。复测同一新固定 SHA。
- **状态**：未修复；两个独立运行/固定阶段真实产物复现，阻断未关闭。

### R030-P002 — Medium：Registry 预览元数据与产品前端渲染预览/近似标识不一致

- **位置**：`server/effects.py:223–234`（Registry `fade_in/fade_out` 仍 `"preview": "immediate"`、`"renderer":"ffmpeg-du06"`、`"tests":["tests/p3/test_du06.py"]`）对照 `web/src/pages/WorkspacePage.tsx` 对 audio fade 输出“渲染预览”、`TimelinePreview.tsx` 对 audio fade 设 `approximate`/`complex`、`RenderedPreview.tsx` 称“音频淡化待低清渲染”。R030 产品改动未同步 Registry 元数据（也没有新 track-specific 字段）。
- **复现**：独立 `test_review_namespace_stale_rollback_and_registry_preview_contract` 登录 GET `/api/effects`，实测 `fade_in/fade_out` 的 `preview="immediate"`；同一响应 `transform/volume` 为 `approximate`。`independent-04` 此断言失败，`independent-04-records/boundary-and-registry.json` 保留原始字典。未改旧 Schema/版本可与新增字段，但已有 API 契约声明失真。
- **影响**：另一客户端仅按 `/api/effects` 会认为 fade 无需近似/渲染预览，与当前产品 UI、D1 §3.5 的音频淡化需低清渲染提示/近似标注不一致；可发现性/测试归属也不完整。不是音频波形计算错误，也不改变现有浏览器实际渲染行为。
- **修复要求**：在不破坏既有 Schema/版本兼容前提下，明确音频 fade 的预览/渲染能力声明（在 Registry 元数据中表达近似/渲染需求或 track-aware 能力，并把 audio fade 真实测试引用补齐）；同步对应 Web/服务契约断言。若保持通用 immediate 字段不变，须在现有 API 文档中明确其语义仅指浏览器可即时近似且 UI 判断音频 fade 的规则，避免静默不一致。
- **状态**：未修复；实测与静态定位明确。

### R030-P003 — Low（非本轮新增阻断，交互边界记录）：保存既有非边界 fade 会静默重新锚定到片段首尾

- **位置**：`web/src/components/TimelineEditor.tsx:82–105, 299–300, 645–651`。
- **复现（静态推导）**：API/其它工具创建 `fade_in(start_us=300000,duration_us=200000)`（在2s clip内）后选中该 audio clip，UI 仅显示时长 `0.200`；即使不改值点击“保存音频淡入淡出”，`audioFadeCommands` 生成 `start_us=0,duration_us=200000`，把原有非边界淡入静默移到开头；非末端 `fade_out` 同理移到片尾。关键帧/音量命令不被该按钮改写（现有 `set_effect` 只替换对应 fade registry）。
- **影响**：D1 明确 GUI 淡入淡出控件是“片段首尾”，因此 GUI 自身生成和交叉淡化生成的 fade（fade_in=0、fade_out=end-D）重存语义正确；但外部 API 的非边界 fade 存回会改变包络，用户没有看到/修改 start_us。低风险交互一致性问题，不单独阻断 R030，但需在 HC/说明中明确或补保存前保留原 start 若 duration未改。
- **修复要求**：保存前若输入时长未改则保留既有 start_us，或明确显示非边界起点并提示首尾锚定；加前端单测覆盖现有非零 `start_us` fade 未改值保存不移动。未运行前端新反例，以上为源码静态复算。

## 实际通过的其他审查项

- **真实 fade/关键帧/静音/loop/混采/过载**：官方 66 中 R030 6项通过（有声 fade 与 volume keyframe 组合、交叉淡化权重/no drift、J/L、保护授权、44.1k mono+48k stereo/mute/overload、loop单次fade）；旧 DU04/05/06 保护/媒体/预览回归通过。未以测试替身替代真实 FFmpeg。
- **自有不等长立体声交叉淡化**：`independent-04` 通过，A 0.30/0.15 440/1100Hz 2s、B 0.20/0.25 880/660Hz 3s，D=0.75s在1.25–2.00s。实测左声道 A/B 稳态幅度 0.3001/0.2000；u≈0.133/0.5/0.867 权重分别 A `0.86651/0.49998/0.13323`、B `0.13335/0.49964/0.86603`，接缝1.60–1.65s RMS=`0.1160`；B前880<0.00003、A后440<0.00001；尾段4.05s处B归一化幅度0.99997；右声道独立频率保留0.15008/0.24991；视频与手写字幕未漂，精确解码204800样本（128帧量化为4.266667s）。见 `independent-04-records/independent-crossfade.json`（03的未量化预期误算已更正）。
- **自有深普通 data root 组合**：通过，data root 普通路径长365字符（无 `\\?\`），API 真实导出1280×720/60帧/2.0s与低清预览640×360/60帧/2.0s，PCM二者精确96000样本；早/中/末RMS `0.00406/0.08834/0.00406`；frame0均值0 vs mid73.2（opacity=0起）；1.8s左侧crop均值≈0.00007 vs中间81.33；正式Artifact=1。见 `independent-04-records/deep-preview-export.json`。该2s例两产物样本恰好一致，不抵消官方5s E2E的P001。
- **权限/回滚/旧版本**：自有测试 stale revision 返回409 `revision_conflict`，第二用户命令返回404，坏第二 fade原子422 `invalid_fade`，project_documents计数和revision不变；原有 DU05/06/DU07 的锁定/授权/undo 66 回归通过。Agent exact grants/单次消费/旧提案失效及保护等价由原 R030 保护用例与已有 DU05边界回归覆盖，本次66绿；未另编写重复授权框架。
- **前端/UI/E2E**：`npm run check` 真实通过17文件95项（含新增 DU07 3项及既有预览/编辑器/Workspace测试）；官方 E2E 流程确实完成上传、J/L current移动裁切、音频fade、已有重叠交叉淡化同批批次、渲染低清预览、正式导出hash匹配、撤销后旧成片仍下载；页面DOM/状态真实断言通过。未跑其他21个 E2E，不声明全UI回归。即时预览公式 `effects.ts` 与 renderer 对 fade/关键帧逐样本曲线静态一致，WebAudio没有路径泄漏，fade 会触发近似/渲染预览标识。
- **范围/绑定**：产品 diff 无新 Schema/DDL/OpenAPI 字段；OpenAPI29一致、docs检查通过；DSP两模块+4正式tests零差异；没有启用 `audio_dsp.normalize_audio`/ducking/R031产品接入。`allow_dynamic`仍不是授权；R030切片不证明 R031阈值/避让。

## 未运行 / 不签范围

未做真实人耳试听、HC07、真实语音/音乐创作质量；未调用真实 Qwen/ASR/付费 Provider（E2E/Agent 使用仅 loopback 工程测试）；未跑全仓根测试、全部 E2E、其他 DU09/workspace 或 main `2d94641` 兼容、POSIX/UNC/服务器部署、2h；未做真实2h/跨会话音频长资源；未证明任意浏览器/硬件/所有播放器兼容；sample limiter 不是编码后 true-peak 绝对保证。R031不开发不验收。固定产品/evidence 的既有失败现场（red-01/02、green-01/02、web-targeted/check-01、e2e-01等）只读保留，不回写。产品修正后须提供新固定 SHA 重新审 P001/P002（及 P003 处理决策）。

## 返回

- 待审证据 HEAD：`57834c2a88e766c828a10d76cfea049188175a37`
- 产品/正式测试 SHA：`b795f981b4bfaabf66132a4c2a4c0d72882c16c1`
- Reviewer worktree/分支：`AIclip-du07-r030-review-20261216` / `review/phase3-du07-r030-20261216`
- 结论：**退修，未通过产品复核**；本目录证据仅本 reviewer 生成，待显式提交，不 push。
