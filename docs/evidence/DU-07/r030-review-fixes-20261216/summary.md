# DU-07 R030 复核退修修复证据（2026-12-16）

**Developer 修复完成，待原独立 Reviewer 对固定新 SHA 复查；不自签 R030 / DU07 /
AT030 / AT031 / HC07。** 仅修 P001 High / P002 Medium / P003 Low；未扩 R031/ducking/
归一化产品接入，未改 DSP 两模块/4 正式 DSP tests、无新 Schema 字段/DDL/依赖，无 push/PR/
合并/公网/付费 Provider/Key/私有媒体/18004/陌生进程操作。

## 固定对象 / 工作区

- 原退修基线证据 HEAD：`57834c2a88e766c828a10d76cfea049188175a37`
  （产品 `b795f981b4bfaabf66132a4c2a4c0d72882c16c1`；D1 `7b5d931`）。
- 新隔离 worktree：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-du07-r030-fixes-20261216`；
  分支 `fix/phase3-du07-r030-review-20261216`，从 `57834c2` 创建。
- D1 修订冻结提交：`a719a1fdf3b13c63876537a9ff27caa33ee87ff6`
  （`contract-revision.md`，在实现/新严格反例之前冻结）。
- 产品实现/测试提交：`13067cb0a9fdf27bd872d3eb7cc4a0ecf589572d`。
- **最终固定产品/测试 SHA：`efe004b1a40784d2ba1a286c524f53febe8c69ca`**。
  相对 `13067cb` 仅修正 `web/e2e/du07.spec.ts` 新增严格包审计的零基包索引断言
  (`(index-1)*1024`)，server/web/src/正式pytest测试均未改；因此后端74与Web check97
  在 `13067cb` 实测，E2E在最终 `efe004b` 实测。
- Python：原 DU05 `.venv\Scripts\python.exe` 绝对路径，cwd 当前 worktree；
  node_modules 为旧 Developer/本地副本本地 junction，package/lock 字节一致，无安装。
- 所有合成媒体保留在 ignored `runtime/r030-review-fixes-20261216/`；无大媒体/Base64/秘密入库。

## P001 High — 精确 PCM 全长 / AAC 包时间连续 / 可听片尾

### 根因定位与最小修复

- 独立核对原 Reviewer 报告/脚本/日志及旧 Developer、Reviewer 真实产物：
  preview/final 交替出现 239761 vs 240000 默认解码样本；异常包第 211/212 索引处
  `pts 215040 -> 216303`（1263=1024+239），末包 discard_padding=879（正常640），
  容器却仍 150 帧/5.000s/duration_ts240000；旧测试 `<=1024` 与公共前缀比较掩盖。
- 实测 trace/FFmpeg 实验（`runtime/probe_*.py` 仅诊断脚本，未提交）：
  * 原始音频过滤图直接输出 raw PCM（含 `apad/alimiter latency=1`）长度稳定 240000；
  * 同一 FFmpeg 将 filtergraph 与 AAC/MP4 直接封装，`alimiter=...:latency=1` 时反复出现
    239761/PTS跳变/discard879（独立 probe baseline 6/8 bad，变体8/10 bad）；
  * 仅改 `alimiter latency=0` 虽长度240000，但脉冲对齐由 sample1000移到1239（延迟239），
    不可接受且会破坏音画对齐，已拒绝；
  * 将混音/限幅先输出为私有精确 PCM WAV（保留 `alimiter latency=1`），再由同一 FFmpeg
    从该 PCM WAV与基础视频封装，6/6 次全长240000、包步长1024、末discard640，无跳变。
- 实现于现有 `server/timeline_render.py::_mux`：仅在有音频时增加一个私有
  `audio-mix.wav` 混音阶段（现有过滤链/`amix`/`apad`/`atrim`/`alimiter latency=1` 不变），
  混音后 `context.check(progress=0.85)`，再 `-i base -i mix.wav -map 0:v:0 -map 1:a:0`
  做原视频封装/AAC192k/字幕/`-movflags +faststart`；preview 与 export 共用 `_render/_mux`。
  无音频分支不变；新增 staged 文件在原有 temp 目录由 TemporaryDirectory 清理；取消/失败
  不发布，旧成功 Artifact 不动；不修改 DSP 模块/不造第二 mux 框架/无 async resample 掩盖。
- 测试收紧：新 `tests/p3/test_du07_r030_review_fixes.py` 严格要求精确
  `expected_samples = (quantized_duration_us*48000+500000)//1000000` 全默认解码长度、
  全包 pts（首包-1024 skip1024，随后从0每包+1024直到 ceil(N/1024)）、每包 duration1024、
  末 discard_padding=`ceil(N/1024)*1024-N`（240000->640；204800->0）、无 PTS gap；
  同时保留 full `-xerror` 解码。官方 `web/e2e/du07.spec.ts` 移除 `<=1024` 容差与公共前缀
  比较，断言 preview/final 全长 `240000*2` floats、完整包审计、公共+全长最大振幅差
  `<1e-5`；原 `tests/p3/test_du07.py` 交叉淡化 `>=192000-2048` 改为精确 `==192000`。

### 修复前后实际结果

- 原独立反例（复制字节一致脚本）：基线 `baseline-red.log` = **2 passed / 1 failed**
  (Registry P002)；修复后 `independent-green.log` = **3 passed**（含不等长立体声交叉淡化
  精确204800样本、深365字符data root preview/export各96000、P002 registry）。
- 新严格首红 `strict-red.log/xml`：**3 failed / 1 passed**：
  * 5s 尾部静音边界向量 preview-0 默认解码 `239761 != 240000`；
  * 4.25s/128帧交叉淡化向量 preview-0 默认解码 `204561 != 204800`；
  * P002 Registry `fade_in.preview=="immediate"`；
  * 5s 持续到片尾单音频向量当时通过（保留作修复后防回退）。
- 修复后 `strict-green.log/xml`: **4 passed**（第一批，含 P001 tail-padding/continuous/
  noninteger crossfade/P002）；增加取消测试后 `strict-green-02.log`: 4 passed/1 failed 仅因
  测试 fixture 变量名遮蔽 `_worker` helpers，修正后 `cancel-green.log`: 1 passed；
  `final-backend-01` 中完整新5项全部 passed。
- 新严格详情（`final-backend-records/`）：
  * `P001-tail-padding-preview-export.json`：6 输出（3×640×360 preview + 3×1280×720 final）
    全部 decoded240000、packet236（1 priming +235 data）、pts contig无gap、last discard640；
    音频在4.40–4.48 RMS≈0.3537、4.48–4.50≈0.3527，4.60–4.95静音0；preview/final全长差≤1e-5。
  * `P001-continuous-tail.json`：连续有声到5s，4 输出（2preview+2final）全部240000/连续包/
    discard640；4.40–4.48、4.48–4.98、4.98–5.00均可听；preview/final全长一致。
  * `P001-noninteger-crossfade.json`：4.25s按30fps量化128帧=204800样本，4输出(2preview+
    2final)全部精确204800、200 data packets+priming、discard0、无PTS gap，4.00–4.20可听。
  * `P001-cancel-between-mix-and-package.json`：真实导出旧 Artifact
    `011a3f29...` SHA `e7dd1eb...` 126310B 保留且下载200；新修订导出在
    `混合Timeline音频` 完成后取消 -> job failed `error_code=cancelled`，无新
    `output.mp4`，正式 artifacts 仍1。旧输出保护/取消清理保留。
- 最终官方 `e2e-final-02.log`（端口15673/18602/19691先查无占用，结束后无残留；
  `reuseExistingServer=false`）：**1 passed，34.8s（test 13.1s）**。
  preview/final 解码均精确 **240000 样本**（5.000s/150帧，preview640×360、final1280×720，
  AAC48k stereo，initial_padding1024，duration_ts240000），包均236、首pts-1024、最后
  239616、无gap、末discard640；preview/final RMS start0.032616/mid0.353534/end0 相同，
  全长公共/完整最大差异≤1e-5；撤销交叉淡化批次保持J/L位置与原fade-in，旧artifact200。
- 独立媒体包审计 `final-e2e-packets-audit.json`（standalone ffmpeg/ffprobe）两文件 valid=true，
  SHA256 preview `eacae43...`、final `d82297a...`；对旧 Developer e2e-media-03 审计
  `baseline-old-developer-e2e-packets-audit.json` 保留 preview invalid（239761/gap1263/discard879）
  与 final valid 对照。原 Reviewer 反序（preview valid/final invalid）见原报告/原始日志。

## P002 Medium — Registry 预览/渲染元数据同步

- `server/effects.py::registry()` 不改版本/参数 Schema：
  fade_in/fade_out `preview="approximate"`、`renderer="ffmpeg-du06-du07"`、
  `tests=["tests/p3/test_du06.py","tests/p3/test_du07.py"]`；transform/volume 既有
  `preview="approximate"` 保持；`REGISTRY_VERSION="du06.1"`。
- 前端 `TimelinePreview`/`WorkspacePage` 对 video fade 也统一标为近似/渲染提示；
  audio fade 仍触发低清渲染预览入口；`RenderedPreview` 文案不变合同。
- `test_r030_p002_registry_fade_metadata_matches_preview_capability` 正式断言 API/registry
  元数据；原独立 `test_product_r030.py` 未修改，`final-independent-records/boundary-and-registry.json`
  现记录 `fade_in/fade_out preview=approximate`、renderer `ffmpeg-du06-du07`、tests 含du06/du07，
  该独立测试现通过。`scripts/export_openapi.py --check` OK paths=29（无字段漂移）。

## P003 Low — 非首尾 fade 保存不静默重锚

- `web/src/components/TimelineEditor.tsx` 的 `fadeParameters/hasNonBoundaryFade/audioFadeCommands`：
  保存前若输入时长与该 fade 既有 duration 相同，保留既有 `start_us`（不改包络）；完全无变化
  不发 no-op 命令；只有时长显式改变才按 GUI 片段首尾锚定。选中含非首尾 fade 的音频时显示
  `检测到已有非首尾淡变：不改该淡变时长保存会保留原起点；修改时长会按片段首尾重新锚定。`
  API 通用 start_us 语义不变。
- 新增前端单测 `TimelineEditor.du07.test.tsx` 2项：外部
  `fade_in(start_us=300000,duration_us=200000)` 未改保存不发命令/不移动；仅改 fade_out
  时只发 fade_out 不重写 fade_in；显式把 fade_in 改0.3s才重锚 start=0。
- **Web `web-check-final-01.log`/`web-typecheck-final.log`：typecheck通过，17 files / 97 tests
  passed（新增P003 2项），vite build通过**。先前 `web-targeted-01.log` 30 passed；
  `web-typecheck-01.log`通过。

## 最终固定 SHA 验证汇总

- 最终产品/测试 SHA `efe004b1a40784d2ba1a286c524f53febe8c69ca`（实现父
  `13067cb0a9fdf27bd872d3eb7cc4a0ecf589572d`；仅 `web/e2e/du07.spec.ts` 测试修正差异）。
- **后端累计 `final-backend-01.log/xml`：74 passed，207.51s（1 warning）**：
  test_du07_r030_review_fixes 5 + test_du07 6 + test_du06 11 + test_du06_media 12 +
  test_du06_contract 12 + test_du06_boundaries 4 + test_du06_recovery 1 +
  test_du04_contract_fixes 6 + test_du05_contract 3 + test_du05_boundaries 5 +
  test_du05 6 + 原 Reviewer `test_product_r030.py` 3（未改断言；通过/深路径/回滚/权限）。
- **Web**：最终 `web-check-final-01.log` 17 files / 97 tests passed + typecheck/build；
  最终 `web-typecheck-final.log` 通过。
- **E2E**：`e2e-final-02.log` 1 passed 34.8s；最终媒体 SHA/包审计见
  `final-e2e-packets-audit.json`、`media-manifest.json`。
- **OpenAPI**：`openapi-check-01.log` CHECK OK paths=29；**docs checker** 在最终证据提交前
  重跑记录 `docs-check-final.log`（见下）。
- 全量原始证据：`baseline-red*`、`strict-red*`、`strict-green*`、`independent-green*`、
  `target-pre-freeze*`、`web-*`、`e2e-final-01.log`（新增零基断言笔误失败保留，仅测试修复）、
  `e2e-final-02.log`、`final-backend*`、`original-review/`、`final-backend-records/`、
  `media-manifest.json`、`backend-runtime-media-hashes.json`。媒体仍只读保留/ignored runtime。

## 未运行 / 限制

- 待原独立 Reviewer 对 `efe004b...` 与新证据 HEAD 复查；不自签 R030/DU07/AT/HC。
- 未运行 DSP 245/2（模块与4测试未改，继承 R3）；未跑全仓三根/其余22 E2E；未跑 R031/DU09/
  DU10/main 2d94641；未做真实 Qwen/付费 ASR/Provider、私有媒体、`.env`/Key。
- 未人类试听/未做真实语音/音乐听感；未证明任意播放器/硬件、POSIX/UNC/2h；线性交叉淡化
  非 equal-power；sample limiter 非编码后 true-peak 绝对保证。原 Reviewer 报告所有通过范围
  仍保留，本修复不回收其独立结论，需重新固定 SHA 复核。
