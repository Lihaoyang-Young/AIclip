# DU07 有界归一化方案独立审查：预登记测量与反例计划

登记时间：2026-12-16（UTC 命令日志另记）。角色：独立 DSP 方案审查协作者，**不是 DU07 产品 Developer、不是 DU07 独立 Reviewer 签通过**。只写 `docs/evidence/DU-07/normalization-review/` 与 `runtime/du07-normalization-review/`；不修改 `preflight/`、`normalization-probe/`、产品、测试或共享文档；不提交/push；不派子代理；不读 `.env`/Key/私有媒体；不触 DU09/合并/公网。

本文件在运行任何新的合成向量**之前**写入；后续不改写。若审查脚本需要修复，必须保留首轮目录并另写补充计划、使用新 `run-id`。本审查只对独立 native 方案做实际检查，不把结果当 R031/AT031 或 DU07 技术通过。

## 1. 审查对象与基线

- 工作区 HEAD：`aebc2a645b04e2a34e435774d9598d2111a1c953`（开始时观察 `feat/phase3-du05`）。
- 被审对象（只读）：
  - `docs/evidence/DU-07/normalization-probe/measurement-plan.md` SHA-256 `690987e38815b67d9492c05dfe6b0a963339e2ab42659a9a229bc85b70e51fdd`
  - `docs/evidence/DU-07/normalization-probe/measurement-plan-addendum-01.md` SHA-256 `e695b5fd5d30dff9956314dcf71cbfffabac410ae1fdcb026211a462ef484fac`
  - `docs/evidence/DU-07/normalization-probe/normalization_probe.py` 与 `probe-02/script-snapshot.py` SHA-256 均为 `8660e26caea545e35ded8231169b288f7eb7c7c336e9d756701baf556fe4be7b`
  - `probe-02/results.json` SHA-256 `fe8585c98bb7048c98abc3a05754bf10947cac934759cada57545e78b72c3a17`
  - `probe-02/media-manifest.json` SHA-256 `b6189a36a71bba16cc604ad7b60d611e09552aa10d6314074dad757dde6bd3ca`
  - `probe-02/commands.jsonl` SHA-256 `566d3cdee100852ffd50a4303954e3f78a3f43a473e9d6e7b34b428ce7c30279`
- 环境：Python 3.13.14（`.venv`）；FFmpeg/FFprobe `2026-10-22-git-bf0e831606-full_build-www.gyan.dev`；Windows。
- 既有失败保留对照：`preflight/native-03` 的 V12 两遍 loudnorm 结果（PCM/AAC -26.69/-26.70 LUFS，TP -1.63/-1.57 dBTP）与 `normalization-probe/probe-01` 簿记失败均不改写、不删除。

## 2. 固定门槛与原则（不得弱化）

与 `normalization-probe/measurement-plan.md` 完全相同，不因反例改写：

- 目标 I = **-16.0 LUFS**；处理 TP 目标 = -1.5 dBTP。
- 成功必须同时满足**实际输出独立复测** `input_*`：
  - PCM 独立 R128：`|input_i + 16| <= 0.3 LU`；`input_tp <= -1.4 dBTP`；
  - AAC 192k（48 kHz 立体声）完整解码后独立 R128：`|input_i + 16| <= 0.5 LU`；`input_tp <= -1.0 dBTP`；
  - 输出 PCM 样本数与 AAC 完整解码样本数均精确等于期望 48 kHz 样本数；FFprobe codec/sample_rate/channels/duration 合格；
  - 最终 `status` 只在以上全满足时标 `target_met=true`。
- 算法固定界：`MAX_ATTEMPTS=6`；累计增益 `[-24.0, +36.0] dB`；每步修正 `clamp(-16 - I_measured, -12.0, +18.0) dB`；限幅 `alimiter` `level=0, latency=1, attack=1.0 ms, release=25.0 ms`；ceiling 初始 `-2.0 dBFS`，范围 `[-3.0, -1.5] dBFS`，仅 TP 超界时每轮降 `0.5 dB`，不得上调。
- 不把 `target`/`output_*` 字段当作测量值；测量取 FFmpeg `loudnorm` 最后一个 JSON 块的 `input_i/input_tp/input_lra`，并另用 `ebur128=peak=true` 独立交叉核对关键输出。结果 JSON 必须严格有效：禁止裸 `NaN`/`Infinity`（字符串 `"-inf"` 等来自 FFmpeg 的原始值保留并显式解析为不可用，不用来算增益）。
- 任何向量结果（含失败）先落盘原始 `results.json`/命令日志/JSON，再评估断言；断言失败或被审方案失败是审查发现，不删除首失败、不降低门槛。
- 新向量由 FFmpeg 公式/零信号生成，短时长（≤20 s），不含真实/私有媒体；媒体仅放 `runtime/du07-normalization-review/`，证据目录只放脚本/计划/日志/JSON/报告。

## 3. 被审 native 方案的独立调用方式

审查脚本 `review_probe.py`（仅标准库 + PATH 中 FFmpeg/FFprobe）：
1. **只读审计 probe-02**：严格解析 `probe-02/results.json`（JSON 拒绝 `NaN/Infinity` 常量），核对 12 case 状态、最终 `input_*` 实测值与固定门槛、目标字段未冒充实测、PCM/AAC 哈希与 `media-manifest.json`/runtime 媒体一致（全部 63 文件哈希、大小），独立重测 N02/N03/N04/N05/N06/N07b 关键输出（`loudnorm` 与 `ebur128=peak=true`），独立重算 N02 样本对齐/最大衰减/受限样本比例/10 ms 最小 RMS、N06 频段投影、N05 线性误差/刻意静音、N04 旁路哈希，核对命令/资源统计。
2. **实际调用被审 native 逻辑**：从 `normalization_probe.py` 只读加载为 Python 模块，把模块级 `ROOT` 与本脚本证据根临时指向/重定向到 `runtime/du07-normalization-review/` 与 `docs/evidence/DU-07/normalization-review/` 内，复用其原始 `Probe`、`prepare_input`、`normalize_vector`、`measure_r128`、`decode_stereo` 等函数对下列新向量运行；不改被审脚本、不写其原证据/runtime 目录。所有 FFmpeg 命令、stdout/stderr、逐轮 `results.json` 保存在 `run-01/`；另用本审查脚本独立解码/测量验证每轮最终输出与失败断言。
3. **静态/参数审计**：检查 `normalize_vector` 签名是否有动态授权开关；核对每个 attempt filter 的增益/ceiling/attack/release/level/latency 与边界；检查 `ffmpeg -h filter=alimiter` 的实际默认值（已只读确认 `asc` 默认 false、`level` 默认 true、`latency` 默认 false；脚本显式设 `level=0, latency=1`，未显式写 `asc=0` 但默认等价）。

## 4. 预登记新向量（不机械重复 N01–N07）

所有向量 48 kHz、立体声、float32；公式用 `aevalsrc` 生成；时长/期望样本数如下。固定门槛见 §2。

| ID | 公式与时长 | 预登记目的与实际断言（不得弱化） |
| --- | --- | --- |
| R01_ceiling_drop_recover | 8 s 双声道相同：`0.005*sin(2*PI*440*t)+0.8*sin(2*PI*6000*t+1.1780972450961724)*gte(mod(t,1),0.5)*lt(mod(t,1),0.52)`；384000 样本 | 6 kHz 20 ms 突发按最坏采样相位偏置（理论采样间峰值约 +0.69 dB）；预期进入动态模式并触发至少一次 ceiling 从 -2.0 下调（期望 -2.5）后恢复达标。断言：固定门槛全部满足、attempts_used≤6、至少一轮 `ceiling_dbfs <= -2.5`、最终 ceiling∈[-3.0,-1.5] 且只按 0.5 步降；若失败/未触发 ceiling 下调，如实记为发现，不改门槛。 |
| R02_ceiling_floor_fail | 8 s 双声道相同：`0.005*sin(2*PI*440*t)+0.8*sin(2*PI*12000*t+0.7853981633974483)*gte(mod(t,1),0.5)*lt(mod(t,1),0.52)`；384000 样本 | fs/4 相位 45° 突发，理论采样间峰值 +3.01 dB，sample-peak `alimiter` 即使 ceiling 到 -3.0 dBFS 也无法满足 PCM TP≤-1.4。预期安全失败：`normalization_status=normalization_target_unmet`、`target_met=false`、`failure_reason=limiter_ceiling_floor_reached`（若为 `max_attempts_exhausted` 也记录）、attempts_used≤6、ceiling 单调降且不低 -3.0、无 `final_output`/成功发布标签、所有轮原始实测保留；若误报成功或 crash 为高严重度发现。 |
| R03_gain_upper_fail | 4 s 双声道相同：`0.001*sin(2*PI*1000*t)`（峰值 -60 dBFS）；192000 样本 | 预期 `input_i` 有限约 -60.7 LUFS、需求增益约 +44.7 dB 超过 +36 上界；预期安全失败：`normalization_status=normalization_target_unmet`、`target_met=false`、`failure_reason=gain_bound_reached_or_no_change`、attempts_used≤6、所有累计增益≤+36.0、末轮增益=+36.0、无 `final_output`；若超过 36 或误标成功为发现。 |
| R04_gain_lower_fail | 4 s 双声道相同：`4.0*sin(2*PI*1000*t)`（float32 超 0 dBFS，约 +11.35 LUFS）；192000 样本 | 预期需求增益约 -27.35 dB 低于 -24 下界；预期安全失败：`normalization_status=normalization_target_unmet`、`target_met=false`、`failure_reason=gain_bound_reached_or_no_change`、attempts_used≤6、所有累计增益≥-24.0、末轮增益=-24.0、无 `final_output`；若超 -24 或误标成功为发现。 |
| R05_no_dynamic_permission | 4 s 双声道相同 V12 短版：`0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)`；192000 样本 | 检查“无动态许可时是否安全失败”。先静态检查 native 脚本是否有动态授权参数/拒绝分支；再实际调用原始 `normalize_vector`（其无允许动态参数），记录 `linear_feasible`、`selected_mode`、`dynamic_processing.applied`、attempts_used、rendered filter。若脚本在无授权接口下直接选择/执行 `bounded_dynamic_crest`，报告为**产品策略未实现/当前 native 负向分支缺失**（不可假定可安全部署）；若无法通过脚本接口验证拒绝分支，明确标未验证而非通过。 |
| R06a/E01_short_0p25s | 0.25 s 双声道相同 `0.5*sin(2*PI*1000*t)`（峰值 -6.02 dBFS，明显可听）；12000 样本 | 极短音频 R128 gate 检查：记录 `input_i/input_tp/input_thresh` 原值、是否被误判 `silence_or_below_gate`、attempts、PCM/AAC 完整解码样本数、AAC 解码 RMS/peak、旁路时 PCM 哈希是否=canonical；固定门槛仅对真正 `target_met` 成功判定；若可听短音频因 R128 不可测/太短被旁路为“静音/低 gate”或解码长度不等，记录为限制/风险。 |
| R06b/E02_short_0p5s | 0.5 s 同上；24000 样本 | 同上。 |
| R06c/E03_short_1p0s | 1.0 s 同上；48000 样本 | 同上，观察可测时长边界。 |
| R07_fade_silence_dynamic | 7 s 双声道相同：`env(t)*(0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*gte(mod(t,0.5),0.30)*lt(mod(t,0.5),0.302))`，其中 `env(t)=if(lt(t,0.5),t/0.5,if(lt(t,3),1,if(lt(t,4),0,if(lt(t,4.5),(t-4)/0.5,if(lt(t,6.5),1,(7-t)/0.5)))))`；336000 样本 | 预期动态模式（高 crest 低底噪）；若达标：PCM 刻意静音窗 [3.1,3.9] s peak/rms≤1e-7，AAC 解码静音窗 [3.25,3.75] s peak/rms≤1e-3；淡入窗 [0.02,0.12]/[0.18,0.28]/[0.34,0.44] s RMS 严格递增且小于保持窗，淡出窗 [6.52,6.62]/[6.67,6.77]/[6.84,6.94] s RMS 严格递减，第二淡入 [4.03,4.13]/[4.18,4.28]/[4.34,4.44] s 递增；保持段无新增数字静音（10 ms min RMS>1e-3）。同时记录动态 applied/最大衰减/固定门槛；任何失败如实记录。 |
| R08_one_sided | 6 s 左声道 V12 高 crest 公式（同 R05 左式），右声道恒 0；288000 样本 | 只有一侧有声：预期动态模式并满足固定门槛；PCM 右声道 max|sample|≤1e-7、无串入；记录 AAC 解码右声道 RMS/peak（AAC 立体声编码泄漏实测，超过 1e-3 记为发现）；左声道目标/频谱 440/11000 仍在，左右未 mono 化。若未达标/失败如实记录。 |
| R09_antiphase_aac_tp | 6 s 左声道=+V12 高 crest 公式，右声道=-同一公式（反相）；288000 样本 | 相位/AAC 真峰值压力：预期动态模式；固定门槛（含 AAC TP≤-1.0）判定；记录 PCM/AAC TP、I、L/R 反相保持（PCM `max|L+R|` 与输入理想关系）、是否 mono 塌缩；若 AAC TP 或门槛失败为发现，不改门槛。 |
| R10_attempt_stress | 20 s 双声道相同：`0.003*sin(2*PI*440*t)+0.9*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)`；960000 样本 | 改变底噪/突发幅度以观察尝试收敛/上限：预期动态或若线性不可行则动态；记录每轮 gain/ceiling/I/TP 与 `attempts_used`；若到达 6 轮/边界：断言 `normalization_target_unmet`、`target_met=false`、attempts≤6、增益/ceiling 不越界、无 `final_output`；若达标：断言固定门槛与 attempts≤6。特别记录是否触发 `max_attempts_exhausted`（原 12 向量未触发）。 |

## 5. 报告输出与判定

审查脚本把每个向量原始状态（含所有 attempts、原始测量 JSON、解码样本数、哈希、资源耗时/字节）先写入 `run-01/results.json` 并增量落盘，再写每向量 `review_checks`；任何单向量异常捕获为 failed 并继续其余向量。另保存：
- `run-01/`：被审 native 函数重定向运行的原始 `commands.log`/`commands.jsonl`、编号 stdout/stderr、逐轮媒体清单、`preregistration.json`、计划/脚本快照、`review-results.json`；媒体在 `runtime/du07-normalization-review/run-01/`（短小合成文件，非大媒体）。
- `audit-probe-02.json`：只读核验结果（哈希、JSON、独立复测、对齐/动态重算、资源、参数）。
- `commands.log`：审查脚本自身执行命令与关键输出摘要。
- 最终 `report.md`：风险 ID/严重度/位置/复现/真实实值/修复建议；明确“未复现/未运行”项；结论只能是“方案可作参考/有剩余风险”，不是 DU07 技术通过。

## 6. 未验证/边界声明（预登记）

- 不运行真实产品 API/UI/权限/导出/发布，不验证 2 h 流式/资源压力，不做听感/HC07，不作独立 Reviewer 签核。
- 不修改或重置 `preflight/native-03`、`normalization-probe/probe-01/02` 的任何文件/失败；不把 `probe-02` 通过写成 R031/AT031 或产品通过。
- 阴性分支若被审脚本没有接口（如动态授权拒绝、产品侧发布回滚/取消），只能报告“产品尚未实现/当前 native 无接口、不可假定安全部署”，不能算已通过。
