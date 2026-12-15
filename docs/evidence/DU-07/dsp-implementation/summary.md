# DU-07 DSP 安全归一化模块实现证据摘要（非 DU-07 完成）

**结论边界**：本次只实现不依赖 DU-06 未来 Schema 的生产级可复用 DSP 内部模块 `server/audio_dsp.py`、样本级辅助数学和真实 FFmpeg/FFprobe 测试；**不是 DU-07 全流程实现，不是 R031/AT031/HC-07 通过，不是独立 Reviewer R-07-2 签核**。R-07-2 未执行；HC-07 延期/未通过。未修改 `server/timeline_render.py`、`timeline_models.py`、`timeline.py`、`agent.py`、`app.py`、`web/`、共享 `tasks/`、`RTM.md`、`ROADMAP.md` 或 DU05/06 文件；未新建 HTTP/CLI 渲染入口；未 push。

## 1. 提交、基线与环境

- 工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du07`，分支 `feat/phase3-du07`，进入 SHA `659497f474beba3eaf870c6a4ad808170671e2c2`。
- D1 冻结契约提交（先于实现/测试）：`303235804562e0c8b343e12b35661bd5533ba404`（`contract.md`，22824 B）。
- 实现与真实测试提交（代码/测试测试时干净提交）：`be7192960035cc3a440ccc20b77c6c9e02ea432c`。
- 本证据目录在实现提交之后新增；未改变代码/测试；最终证据提交位于 `be719296...` 之上（最终 HEAD 以主会话归档记录为准）。
- 环境：DU-05 锁定 `.venv` Python 3.13.14 / pytest 9.2.0 / Windows；FFmpeg & FFprobe `2026-10-22-git-bf0e831606-full_build-www.gyan.dev`；仅标准库 + PATH 中 FFmpeg/FFprobe，无新依赖、无网络/Provider/旧 `.env`、无新付费 Qwen ASR。

## 2. 已实现内容（对照独立 DSP 审查 8 项风险）

生产模块 `server/audio_dsp.py`：

- **NR-01 动态授权门**：`NormalizationConfig` 显式 `mode("off"/"normalize")/目标/allow_dynamic/固定 algorithm_version/preset_id`，目标/容差由服务端冻结 preset 固定不可扩大，全部数值严格 finite/拒 bool/有界。动态处理需要 `allow_dynamic=True` 且线性不可行时在任何动态渲染前返回 `status="authorization_required"`、`mode="none"`、`attempts_used=0`、无 `alimiter` 命令、不发布/不改目标（`R05` 实测）；线性尝试后才发现 TP 超界且未授权也拒绝动态（代码分支，未由公开向量触发）。模块文档/契约明确：`allow_dynamic` 不是最终用户授权，owner/project/revision/受保护属性/单次授权/CAS/锁必须由未来统一命令服务核验；模块不能绕过保护。
- **NR-02 格式探测治理**：所有中间/输入 WAV 读取强制 `-f wav`，AAC 编码 `-f ipod`、读取/测量/完整解码/ffprobe 强制 `-f mov`，原始流显式 `-f f32le`；所有 DSP/编码/探测异常转显式失败 `status="normalization_target_unmet"`、`failure_reason="dsp_pipeline_failed"`（公开安全诊断 + 内部 `pipeline_error_code`），不遗留失败半状态。`R03b`（4 s 1 kHz 0.001，旧方案触发 mpegts 误判）实测 2 轮安全失败、中间 WAV 正常读取；注入编码故障测试转为显式失败并保留目标。
- **NR-03 平台/无进展**：动态模式每轮对照上一失败轮 PCM I/TP；ceiling 下限且增益增加≥0.5 dB、I/TP 稳定（≤0.05）立即 `no_progress_at_ceiling`；一般连续 2 次无改善转移 `no_progress_plateau`。`R01b` 4 轮（而非空耗 6 轮）安全失败，末轮 PCM -18.05/-1.60；`R10` 仍第 6 轮成功，未被误杀。
- **NR-04 sample limiter 真峰值边界**：保留固定 sample-peak `alimiter`（`attack=1.0/release=25.0/level=0/latency=1/asc=0`，ceiling -2.0 初值、仅 TP 超界降 0.5、界 [-3.0,-1.5]），PCM/AAC 独立 R128 TP 硬门；`R02b` 12 kHz 相位压力 3 轮 ceiling -2.0→-2.5→-3.0 后 `limiter_ceiling_floor_reached` 安全失败（PCM -15.95/-0.12，TP 超 -1.4），不编码 AAC、不发布、不伪成功；报告明确 sample-peak 非任意素材 true-peak 保证。未引入未验证的 oversampling limiter。
- **NR-05 静音/低 gate/短音频语义**：流式 PCM 统计区分：`peak<=1e-8` 数字静音旁路；`input_i` 非有限且长度<0.4 s、peak>1e-4 归独立 `unmeasurable_too_short` 失败（0.1/0.25 s 实测，不发布/不称静音）；`peak<=1e-4` 低 gate 旁路；其它低于 R128 gate 旁路。`silence_or_below_gate` 旁路明确 `target_met=false`、0 轮、不加增益/限幅、PCM 规范流哈希等于输入且 AAC 完整校验；`0.5 s` 可测并线性达标。
- **NR-06 fade/刻意静音与硬失败**：不填静音/不抹 fade，只乘增益/限幅；`R07` 7 s fade+静音高 crest 6 轮 `max_attempts_exhausted` 安全失败，末轮 PCM -16.58/-1.65、静音 10 ms 窗统计保留、不覆盖既有目标；`N05` 线性 fade+静音逐样本缩放误差≤1e-5、PCM/AAC 静音窗达标。
- **NR-07 流式与资源治理**：生产实现只用固定小缓冲流式扫描/双流对照/哈希（16 KiB 队列块、2048 帧/块、1 MiB 哈希块；`array` 仅块级）；绝不整片 `read/list/array`。staging 私有随机目录内每轮 `a/b` 轮换、渲染前删除旧轮，最多同时 2 个大文件（PCM WAV+AAC M4A），不保留 6 轮大文件；证据只留 JSON/哈希/脱敏命令。输入流式哈希只读；输出路径校验必须位于调用者隔离 workdir 且非输入；发布用 `os.replace` 仅成功/显式旁路后原子替换；失败/取消/超时/配额/异常 `finally` 清理 staging 且不改既有目标。估算 `128+8N+max(4096,ceil(.75N))+65536` 字节，默认配额 8 GiB/最大 64 GiB、磁盘预留 32 MiB；每阶段后实测 staging 峰值并记入诊断。2 h 估算 3,024,065,664 B（2.816 GiB），**实际 2 h/真实媒体未运行**。
- **NR-08 元数据误读/默认值**：`alimiter` 显式 `asc=0`；`normalization_type` 仅作测量元数据并标 `normalization_type_interpretation="loudnorm_measurement_metadata_only"`，代码从不据此选模式/推断线性（`N01` 输入测量元数据实际为 `dynamic`，结果仍为 `linear_gain`、动态 applied=false；`R06a` 元数据为 `linear`，结果仍是 `unmeasurable_too_short`）。
- **统一取消/超时**：`cancel_event` 与整体 `timeout_s`（默认 3600 s、界 `(0,43200]`）由统一 `_ExecutionContext.check()` 在每一步/0.05 s 命令轮询/流式读取检查；杀子进程、清理、抛公开安全 `AudioDspCancelled(code="cancelled")`/`AudioDspTimeout(code="timeout")`。
- **结果/诊断**：`NormalizationResult` 含 `status/mode/target_met/failure_reason/bypass_reason/mode_selection/attempts_used/attempts/input_sha256/canonical_input_pcm_sha256/output hashes/样本数/final_output/dynamic_processing/diagnostics`。`to_dict()/to_json()` 严格无裸 NaN/Inf、无 Path/绝对路径/stderr；loudnorm 非有限原值只以字符串进入 `non_finite_raw`。
- **线性/动态副作用报告**：线性模式每轮真实 FFmpeg 双流逐样本对照 `input*factor`（阈值≤1e-5），报告 `linear_max_abs_error/linear_samples_compared/linear_within_tolerance/fidelity_claim="sample_verified_uniform_linear_gain"`，不从 I 值推断无损；动态模式流式报告 `max_sample_reduction_db/samples_reduced_gt_0_05db/sample_fraction/limited_10ms_blocks/总块/输入输出 crest/RMS/peak/LRA/limiter 参数`，`fidelity_claim="dynamic_limiting_side_effects_reported"`。旁路 `fidelity_claim="bypass_no_gain_no_limiter"`。
- **样本级辅助数学（无第二 Registry/IR 依赖）**：`GainKeyframe`/`GainCurve`/`compile_gain_curve`（linear/hold/smoothstep、样本级时间、严格递增/重复/越界/NaN/bool 拒绝，首点前 `default_value`、末点保持）、`fade_gain`（linear/smoothstep）、`crossfade_weights`（linear/equal_power）；纯函数，不读写 Timeline IR，不注册效果。Ducking 明确未在此模块先造重复接口，留待 DU-06 冻结后与真实 FFmpeg sidechain/统一引擎集成。

## 3. 真实测试与实测结果

- 测试文件：`tests/p3/test_du07_dsp_helpers.py`（6 项纯校验/数学）、`tests/p3/test_du07_dsp_normalize.py`（36 项真实 FFmpeg/FFprobe 向量与工程负向）。
- **最终命令**：`.venv\Scripts\python.exe -m pytest tests/p3/test_du07_dsp_helpers.py tests/p3/test_du07_dsp_normalize.py -v --durations=10`
- **结果**：exit 0，**42 passed in 158.80s (0:02:38)**（`pytest-final.log`）；无 skip。首红日志 `first-red.log` 保留（实现前导入 `server.audio_dsp` 失败，2 collection errors）；后续修改未放宽/删除任何断言。
- 测试替身仅用于故障注入：取消定时事件、超时预算、monkeypatch `_disk_free_bytes` 低磁盘、monkeypatch `_encode_aac` 注入编码失败；归一化/测量/编码/解码均为真实 FFmpeg/FFprobe。
- 负向工程测试覆盖：off 0 命令不改输出；非法参数/NaN/Inf/bool/越界/输出越出 workdir/输入样本数不符（不写 workdir）；既有目标在未达目标/未授权/取消/超时/配额/低磁盘/注入编码故障后字节不变且无 staging 残留；5.1 声道与损坏输入公开安全报错；资源峰值 `observed_staging_files_peak==2` 且字节峰值≤估算、接近实际文件总和（N01/N02/R10 等证据含 `resource` 实测值）；`R03b` 所有 PCM 扫描/测量命令强制 `-f wav` 在 `-i` 前。
- 25 个真实合成向量捕获于 `vector-results.json`（严格 JSON 已程序校验无 NaN/Inf/路径）+ `vector-commands.jsonl`（416 条脱敏命令）+ `capture-vectors.log`；总耗时 131.607 s。首次捕获脚本 `vector-01` 因脚本参数写错把 4 个动态向量传成 `allow_dynamic=False`，产品按设计返回 `authorization_required`；已原样保留于 `vector-01-script-arg-error/`，只修正脚本参数后 `vector-02` 重跑，未改产品/测试断言。

### 3.1 公开向量与反例实测（来自 vector-results.json，本机 FFmpeg）

| 向量 | 状态 / 模式 | 轮次 / 增益 dB / ceiling dBFS | 最终 PCM I / TP | 最终 AAC I / TP | 关键实测 |
| --- | --- | --- | --- | --- | --- |
| N01 普通低 crest | target_met / linear_gain | 1 / +15.25 | -15.95 / -12.74 | -15.95 / -12.62 | 线性误差 1.3748e-8≤1e-5；样本 960000/960000；动态未用 |
| N02 原 V12 | target_met / bounded_dynamic_crest | 5 / 5.65,11.30,23.28,29.65,30.46 / 全 -2.0 | -16.06 / -1.65 | -16.06 / -1.72 | 最大衰减 30.569 dB、受限占比 1.387%、受限 10 ms 块 40；960000 精确 |
| N03 强 stress | target_met / bounded_dynamic_crest | 5 / 5.35,12.20,22.37,28.92,30.33 / 全 -2.0 | -16.15 / -1.64 | -16.15 / -1.41 | 最大衰减 31.908 dB、受限占比 2.726%、受限块 80；960000 |
| N04a 4 s 静音 | silence_or_below_gate / bypass | 0 | 非有限 | 非有限 | PCM 流哈希=规范输入；PCM/AAC peak/rms=0；192000 精确；target_met=false |
| N04b -90 dBFS | silence_or_below_gate / bypass | 0 | 非有限 | 非有限 | PCM peak 保持 3.162e-5，AAC 未放大；192000 精确；target_met=false |
| N05 10 s fade+数字静音 | target_met / linear_gain | 1 / -12.82 | -15.98 / -14.76 | -15.98 / -14.75 | 线性误差 8.258e-9；PCM 静音窗≤1e-7、AAC≤1e-3、fade 单调；480000 |
| N06 左右不同 | target_met / bounded_dynamic_crest | 4 / 8.65,23.83,31.52,32.10 / 全 -2.0 | -16.07 / -1.65 | -16.07 / -1.78 | 最大衰减 32.209 dB；L/R 保持非同声道/无串频；576000 |
| N07 32k/44.1k/48k/96k 普通 | target_met / linear_gain | 各 1 / 各 +13.35 | 各 -15.95 / -12.70 | -15.96 / -12.64~-12.65 | 线性误差 1.22e-8~1.36e-8；各 384000；原采样率探测正确 |
| N07 44.1k 高 crest | target_met / bounded_dynamic_crest | 5 / 5.65,11.30,23.25,29.63,30.52 / 全 -2.0 | -16.04 / -1.47 | -16.04 / -1.35 | 规范化 576000；最大衰减 30.629 dB |
| MONO 2 s | target_met / linear_gain | 1 / +4.75 | -15.95 / -15.25 | -15.95 / -15.19 | 单声道复制 L/R 无 -3 dB 损失；96000 |
| R01b ceiling 平台 | normalization_target_unmet / no_progress_at_ceiling | 4 / 1.65,2.70,4.25,6.30 / -2.0,-2.5,-3.0,-3.0 | 末轮 -18.05 / -1.60（TP 合格 I 未达标） | 未编码 | 未空耗第 6 轮；无 final_output/输出 |
| R02b 12 kHz 相位压力 | normalization_target_unmet / limiter_ceiling_floor_reached | 3 / 1.65,1.62,1.67 / -2.0,-2.5,-3.0 | 末轮 -15.95 / -0.12（TP 超 -1.4） | 未编码 | 绝不伪达标；3 轮安全失败，无输出 |
| R03b 1 kHz 0.001 | normalization_target_unmet / gain_bound_reached_or_no_change | 2 / +18.0,+36.0 / 全 -2.0 | 末轮 -24.05 / -24.00 | 未编码 | 所有 PCM 读取强制 `-f wav`；无 NR-02 误判/异常；无输出 |
| R04 4.0×1000Hz | normalization_target_unmet / gain_bound_reached_or_no_change | 2 / -12.0,-24.0 / 全 -2.0 | 末轮 -11.95 / -11.96 | 未编码 | 增益界 -24 硬界安全失败 |
| R05 V12 短版无动态许可 | authorization_required / mode none | 0 | 未渲染 | 未渲染 | `linear_feasible=false`；无 `alimiter`/render 命令；0 staging 文件；既有目标未改 |
| R06a 0.1 s / 0.25 s 可听 | unmeasurable_too_short / mode none | 0 | 未渲染 | 未编码 | `r128_unmeasurable_too_short`，非 silence；无输出/目标未改 |
| R06b 0.5 s 可听 | target_met / linear_gain | 1 / -9.95 | -15.95 / -15.97 | -16.05 / -15.77 | 24000 样本精确；可测边界成立 |
| R07 7 s fade+静音高 crest | normalization_target_unmet / max_attempts_exhausted | 6 / 6.52…29.79 / 全 -2.0 | 末轮 -16.58 / -1.65 | 未编码 | 末轮静音 10 ms 窗统计保留；最大衰减 29.899 dB；既有目标未改 |
| R08 单侧（右 0） | target_met / bounded_dynamic_crest | 4 / 8.65,24.19,32.87,33.62 / 全 -2.0 | -16.07 / -1.65 | -16.07 / -1.74 | PCM/AAC 右声道保持 0/≤1e-3；288000 |
| R09 反相立体声 | target_met / bounded_dynamic_crest | 5 / 5.65,11.30,23.44,29.69,30.51 / 全 -2.0 | -16.07 / -1.65 | -16.07 / -1.79 | PCM max\|L+R\|≤1e-6，AAC 残余≤0.1；288000 |
| R10 20 s 压力 | target_met / bounded_dynamic_crest | **6** / 4.65,10.30,15.95,27.90,34.10,34.91 / 全 -2.0 | -16.06 / -1.65 | -16.06 / -1.72 | 第 6 轮成功；证明 no-progress 未误杀；960000 |

资源峰值实测示例（`diagnostics.resource`，均来自实际 staging 文件 stat，非估算冒充）：N02 估算 8,465,664 B、观测峰值 8,154,466 B、峰值文件数 2；R10 估算 8,465,664 B、观测 8,155,457 B、2 文件；R01b 末轮失败仅 PCM 1 文件 3,072,092 B（无 6 轮累积）；R05/R06a 0 文件。2 h 公式峰值 3,024,065,664 B 未实测。

## 4. 失败/修复记录与真实限制

- 首次红：实现前测试收集因 `server.audio_dsp` 不存在失败（`first-red.log` 保留）；实现后所有向量通过；后续编辑后全量复跑仍 42 passed。未删除失败测试、未放宽断言。
- 捕获脚本首错：`vector-01` 脚本参数把 N02/N03/N06/N07-high 错传 `allow_dynamic=False`，产品按其保护策略返回 `authorization_required`；已保留 `vector-01-script-arg-error/` 并在修正脚本后以 `vector-02` 重跑；未改产品代码/测试断言。
- **未运行/限制**：未实际导出 2 h 真实媒体（只做估算/流式测试短向量）；未做真实语音/音乐听感、浏览器/UI/E2E、产品 API/SQLite/CAS/授权/发布链路、DU-06 Registry/关键帧/预览、跨 FFmpeg 版本、4 轮累计回归或 P2 音乐回退产品测试；未验证"线性预测可行但实测 TP 超界后切动态"分支的真实向量（代码已实现授权/拒绝与切换，公开向量未触发）；R02b 证明 sample-peak limiter 对高频相位压力不能保证 TP，模块安全失败但不覆盖该类素材；未实现 oversampling true-peak limiter；Ducking 未实现；GainCurve/fade/crossfade 仅为纯数学帮助函数未接入 TimelineRenderer；独立 Reviewer R-07-2 未执行；HC-07 延期/未通过；不声明 R031/AT031/DU07 完成或任意素材归一化达标。

## 5. 后续与 DU-06 / DU-05 固定产品整合步骤

1. 等待主会话协调并固定 DU-05 修复分支与 DU-06 Registry/关键帧/预览 SHA；以固定基线重新核对，不在本分支改他们的文件。
2. 在固定产品 `TimelineRenderer` 的完整最终混音之后、AAC 封装之前调用 `server.audio_dsp.normalize_audio(...)`（内部函数，不新增 HTTP/CLI 入口）；传入服务端从冻结 Timeline/Registry 投影构造的 `NormalizationConfig`，并在统一命令/任务服务核验 owner/project/revision、受保护 `audio_gain_policy`（含手工 volume/关键帧/fade/duck/crossfade/遗留 Clip.volume）、精确 old/new digest、单次授权、锁与 CAS 后才允许 `allow_dynamic=True`；客户端不能扩大目标/容差/参数或传 FFmpeg 表达式/路径。
3. 传入隔离 job `workdir`、Timeline 总样本 `expected_samples`、`context.cancel_event`、Settings 级 `timeout_s/quota_bytes`；将 `AudioDspCancelled`/`AudioDspTimeout` 映射到现有 Worker `JobCancelled`/失败语义，将 `AudioDspError` 映射公开安全错误码；`authorization_required` → 等待/拒绝授权且不发成片；`normalization_target_unmet`/`unmeasurable_too_short`/`dsp_pipeline_failed` → 本次失败，保留原片、上次成功 Artifact/历史，不覆盖既有目标；`silence_or_below_gate` 旁路显式告警且 `target_met=false` 不标归一化成功。
4. 将 `result.to_dict()`（已严格有限/无路径/脱敏命令）存入 Job/Artifact 诊断；算法/preset/FFmpeg 版本进入缓存键/证据；按需补产品级保护/授权/CAS/回退/累计回归与真实 API 导出、试听/HC-07。
5. 在 DU-06 真源类型冻结后，决定音量曲线/fade/crossfade 帮助函数是复用到 Registry 编译器还是并入统一动态音量实现（避免双接口），并用真实 FFmpeg sidechain 或统一引擎实现 ducking、对齐绝对样本与保护尾；重跑 DU-05/DU-06/P2 音乐失败回退累计回归。本模块定向测试绿不替代 R031/AT031 或 DU07 整体验收。
