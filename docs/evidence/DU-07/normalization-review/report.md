# DU07 有界归一化方案独立 DSP 审查报告（方案可作参考 / 有剩余风险）

日期：2026-12-16（本地 Windows）。角色：独立 DSP 方案审查协作者（非 DU07 产品 Developer、非 DU07 独立 Reviewer 签核）。**结论：方案可作有剩余风险的参考，不是 DU07 技术通过，不完成 R031/AT031/HC07，不证明产品可部署。**

范围：只读审查 `docs/evidence/DU-07/normalization-probe/`（plan/addendum/script/summary/report/raw probe-02）并在独立新目录生成反例；只写 `docs/evidence/DU-07/normalization-review/` 与 `runtime/du07-normalization-review/`。未修改 `preflight/`、`normalization-probe/`、产品、测试、共享文档；未提交/push；未派子代理；未读 `.env`/Key/私有媒体；未碰 DU09/合并/公网；未调用网络/模型/新库。原 `preflight/native-03` V12 失败与 `normalization-probe/probe-01` 失败保留未动。

## 1. 预登记、基线与证据索引

- 工作区 HEAD：`aebc2a645b04e2a34e435774d9598d2111a1c953`（开始时观察 `?? docs/evidence/DU-07/normalization-probe/`，运行前其他会话已将其提交为 aebc2a6；本审查未提交）。
- 被审脚本：`normalization_probe.py` / `probe-02/script-snapshot.py` SHA-256 均为 `8660e26caea545e35ded8231169b288f7eb7c7c336e9d756701baf556fe4be7b`；`probe-02/results.json` SHA-256 `fe8585c98bb7048c98abc3a05754bf10947cac934759cada57545e78b72c3a17`；环境 Python 3.13.14 / FFmpeg-FPprobe `2026-10-22-git-bf0e831606-full_build-www.gyan.dev`。
- 预登记 [measurement-plan.md](measurement-plan.md)（SHA-256 `0a6d80a1...`，首次新向量前写入）；run-01 后、run-02 前 [measurement-plan-addendum-01.md](measurement-plan-addendum-01.md)（`6f155d8d...`，仅登记审查脚本缺陷与修正后的压力向量，未改门槛/未删 run-01）。
- 固定门槛全程未弱化：I=-16.0 LUFS；PCM `|I+16|≤0.3`、`TP≤-1.4 dBTP`；AAC 完整解码 `|I+16|≤0.5`、`TP≤-1.0 dBTP`；样本数精确；6 次、累计增益 `[-24,+36]`、步长 `[-12,+18]`、ceiling 初值 `-2.0`、范围 `[-3.0,-1.5]`、仅 TP 超界每轮降 0.5。
- 交付物：[review_probe.py](review_probe.py)（独立标准库脚本；只读加载被审脚本到临时重定向的审查根目录，不写被审目录）；[audit-probe-02.json](audit-probe-02.json)；`run-01/`（保留首轮脚本/向量设计失败）；`run-02/`（补丁后完整执行，无 execution_errors）；`run-02/recheck/`；原始命令日志 `run-02/commands.log/jsonl`（264 条被审调用）与 `run-02/audit-commands.log/jsonl`（150 条独立审计）、`run-02/recheck/audit-commands.log/jsonl`（6 条独立复测）；`run-01-wrapper.log`/`run-02-wrapper.log`；[commands.log](commands.log)。
- 媒体只存短小合成文件于 `runtime/du07-normalization-review/`（run-01 67 文件 156,028,896 B；run-02 73 文件 178,756,950 B；单文件最大 7,680,092 B），无真实/私有媒体、无大视频；证据目录约 3.3 MB 仅日志/JSON/脚本。

## 2. 原 probe-02 测量真实性与算法约束审计（只读独立复测）

`audit-probe-02.json` 由独立脚本对 `probe-02/results.json`、`media-manifest.json`、全部 runtime 媒体与原始命令日志核验，**未发现测量造假、目标字段冒充实测、哈希不一致或越界参数**：

- **JSON/字段**：`results.json` 严格解析（拒绝裸 `NaN`/`Infinity`）通过；`normalization_type` 在 71 个测量 JSON 中全为 `"dynamic"`（含 N01/N05/N06 等线性处理输出），只是 loudnorm 测量端元数据；脚本 `target_checks` 只取独立测量的 `input_i/input_tp`，`target` 目标字段独立存放，未被当实测值。非有限结果保留为 FFmpeg 原始字符串（N04a/b 共 6 处 `-inf`/`inf` 等），`finite_float` 转为不可用；写入用 `allow_nan=False`。
- **媒体/哈希**：media-manifest 63 个文件大小/SHA-256 全部匹配（总 252,466,947 B；最大 7,680,092 B）；`results.json` 中全部 input/canonical/25 个 attempt/final 的 PCM/AAC 路径哈希与 runtime 文件逐一匹配，无缺失/改写。
- **独立复测**：对 N01/N02/N03/N04a/N04b/N05/N06/N07b 的最终 PCM/AAC 用本审查独立 `ffmpeg loudnorm` 重测，与报告 `input_*` 全部一致（差值 ≤0.02，实际多为 0.00）；独立 `ebur128=peak=true` 交叉核对 I/TP 差值 0.00–0.07 dB（舍入/算法差异），全部通过；解码样本数全部与报告精确一致（N02 960000、N05 480000、N06/N07b 576000、N04 192000）。
- **N02 独立重算**：gain=+30.46 dB；首突发前对齐最大误差重算 `1.4145400878406988e-08`（报告同值）；10 ms 最小 RMS `0.0415106814684882`（报告同值）；最大瞬时衰减 `30.5692422470925 dB`、>0.05 dB 衰减样本 26634（占比 `0.013871875`）、受限 10 ms 块 40（与报告对应值差值 ≤3.6e-15/0）；20 s 信号 Python 逐样本动态重算耗时 0.559 s（资源外推见 NR-07）。
- **N04 旁路**：canonical/final PCM 哈希相等；PCM/AAC `input_i` 均为 `"-inf"`；N04a PCM/AAC peak/rms=0；N04b PCM rms `2.236068e-05`/peak `3.162278e-05` 未变，AAC rms `2.236745e-05`/peak `3.649038e-05`，未放大；`target_met=false`、`attempts_used=0`。
- **N05/N06**：N05 gain -12.82，与输入×线性因子最大误差重算 `8.25794047032424e-09`（报告同值），PCM/AAC 刻意静音窗 peak/rms 均为 0；N06 稳定窗频段串漏最大 `1.074e-09`（门槛 1e-4），右声道全长相对理想缩放最大偏差重算 `0.11785260590292`（报告同值），确认本机 `alimiter` 联动压低右声道（非声道串音），频率/声像未塌缩。
- **参数/边界**：25 个 attempt 全部累计增益在 [-24,36]、步长在 [-12,18]、ceiling 在 [-3,-1.5] 且未越界；动态 filter 参数均为 `attack=1.0:release=25.0:level=0:latency=1`、`limit=10^(ceiling/20)`；`volume` 因子与增益一致；线性 attempt 无 `alimiter`。`alimiter` 未显式写 `asc=0`，但本机 `ffmpeg -h filter=alimiter` 确认 `asc` 默认 false（行为等价，审计见 NR-08）。**probe-02 全部动态向量 ceiling 恒为 -2.0，0 次 ceiling 下调；无任何失败向量**（该两路径由本审查 run-02 补测）。
- **资源**：`commands.jsonl` 269 条（ffmpeg 218/ffprobe 49/git 2），耗时总和 68.689673 s；最慢单条 `1041.826 ms`（N06 AAC loudnorm）；stderr/stdout 原始日志无缺失；preregistration 的脚本/计划/补充计划哈希与文件匹配；与报告资源数字一致。2 h 外推：单次 float32 PCM `2,764,800,000 B`，6 轮 `16,588,800,000 B`，AAC192k 约 `172,800,000 B`；未运行 2 h/流式（见 NR-07）。

## 3. 独立新向量实测（run-01 首轮保留；run-02 补丁后完整）

run-01 保留：R01/R02 原 20 ms/1 s 高占空向量实测 I=-11.65，方案合法走 `linear_gain` 一次达标（PCM -15.95/-5.57、AAC -15.95/-5.63；R02 PCM -15.95/-5.47、AAC -15.95/-5.94），未到限幅分支（是审查向量设计问题）；R03 触发 FFmpeg 自动格式探测异常（见 NR-02）；R04/R05/R06/R07/R08/R09/R10 已见下（run-02 修复审查统计后复测）。

run-02（12 向量全部执行无脚本异常；固定门槛不变）：

| 向量 | 输入实测 → 模式 | 轮次/结果 | 真实输出/状态与关键实测 | 审查用途/判定 |
| --- | --- | --- | --- | --- |
| R01b_ceiling_drop_recover | I=-17.65 TP=-1.22 → 动态 | 6 轮，`max_attempts_exhausted` | ceilings `[-2.0,-2.5,-3.0,-3.0,-3.0,-3.0]`；gain `1.65,2.7,4.25,6.3,8.35,10.4`；PCM I `-17.05,-17.55,-18.05,-18.05,-18.05,-18.05`；TP `-0.60,-1.10,-1.60,-1.60,-1.60,-1.60`；unmet、target_met=false、无 final_output/成功文件；独立复测 attempt3/6 I=-18.05 TP=-1.60 | 成功触发 ceiling 下调；但出现响度平台后耗尽 6 轮失败（NR-03） |
| R02b_ceiling_floor_fail | I=-17.65 TP=-1.79 → 动态 | 3 轮，`limiter_ceiling_floor_reached` | ceilings `[-2.0,-2.5,-3.0]`；gain `1.65,1.62,1.67`；PCM I `-15.97,-16.05,-15.95`（I 合格），TP `-0.14,-0.17,-0.12`（全部超 -1.4）；无 AAC 编码；unmet、无 final_output；独立复测一致 | 成功触发 ceiling 降到 -3.0 下限后安全失败；显示 sample-peak ceiling 对 fs/4 最坏相位 TP 基本无效（NR-04） |
| R03b_gain_upper_fail | I=-60.05 TP=-60.00 → 动态 | 2 轮，`gain_bound_reached_or_no_change` | gain `18.0,36.0`；PCM I `-42.05,-24.05`（均不达标），TP `-42.00,-24.00`；全增益≤36；unmet、无 final_output/成功文件；独立复测末轮一致 | +36 dB 增益上界安全失败路径复测通过 |
| R04_gain_lower_fail | I=+12.05 TP=+12.04（float32 峰值4.0）→ 动态 | 2 轮，`gain_bound_reached_or_no_change` | gain `-12.0,-24.0`；PCM I `-2.05,-11.95`（末轮目标差 4.05 LU），TP `-2.00,-11.96`；全增益≥-24；unmet、无 final_output；独立复测一致 | -24 dB 增益下界安全失败路径复测通过 |
| R05_no_dynamic_permission | V12 短版 I=-21.65 TP=-1.62；linear_feasible=false | 动态 5 轮，`target_met` | native 签名无授权参数、源码无授权拒绝分支；仍执行 5 次 alimiter；PCM -16.05/-1.65，AAC -16.05/-1.72；`dynamic_processing.applied=true` | 无动态许可的拒绝分支**当前 native 无接口/产品未实现**，不能判安全失败（NR-01） |
| R06a_E01_short_0p25s | 0.25 s 1 kHz 幅度 0.5（峰值 -6.02 dBFS）I=`-inf` TP=-6.02 | 0 轮旁路 | `bypass_silence_or_below_gate`、状态 `silence_or_below_gate`、target_met=false、PCM 哈希=canonical；PCM/AAC 各 12000 样本；AAC rms `0.3541`/peak `0.5121`（可听非静音） | 可听短音频被误归“静音/低 gate”旁路（NR-05） |
| R06b_E02_short_0p5s | I=-6.05 TP=-6.02 → 线性 | 1 轮达标 | gain -9.95；PCM -15.95/-15.97；AAC -16.05/-15.77；PCM/AAC 各 24000 样本；固定门槛与独立复测全通过 | 短音频可测边界在 0.25–0.5 s 之间 |
| R06c_E03_short_1p0s | I=-6.05 TP=-6.02 → 线性 | 1 轮达标 | gain -9.95；PCM -15.95/-15.97；AAC -16.01/-15.77；各 48000 样本；全通过 | 同上 |
| R07_fade_silence_dynamic | 7 s fade+1 s 静音+高 crest；I=-22.52 TP=-1.62 → 动态 | 6 轮，`max_attempts_exhausted` | gains `6.52,12.28,17.78,23.55,27.80,29.79`；PCM I `-21.76,-21.50,-21.77,-20.25,-17.99,-16.58`；TP 恒 -1.65；unmet、无 final_output；独立复测 attempt6 I=-16.58 TP=-1.65；attempt6 PCM 静音窗 [3.1,3.9] peak/rms=0，fade 窗单调（0.01654→0.05057→0.08532<0.10913；0.09405→0.06142→0.02486 等），保持段 min 10 ms RMS 0.03859 | 刻意静音/fade 保留通过，但目标 6 轮未达（末轮差 0.58 LU）安全失败（NR-06） |
| R08_one_sided | 左 V12 / 右恒 0；I=-24.65 TP=-1.62 → 动态 | 4 轮，`target_met` | gain 33.62；PCM -16.07/-1.65；AAC -16.07/-1.74；PCM/AAC 各 288000；PCM 右声道 max=0、AAC 右声道 peak/rms=0；左 440 幅度 0.23987、突发窗 11k 幅度 0.03178，L/R 差 RMS 0.16973 | 单侧静音声道 PCM/AAC 均精确保留，无串声/单声道化，达标 |
| R09_antiphase_aac_tp | 左右 ±V12 反相；I=-21.65 TP=-1.62 → 动态 | 5 轮，`target_met` | gain 30.51；PCM -16.07/-1.65；AAC -16.07/-1.79；各 288000；PCM max\|L+R\|=0；AAC 解码 max\|L+R\|=0.03354（量化残差，非塌缩） | 高频反相 PCM/ AAC 真峰值均合格，未复现 AAC TP 超标；残余风险仍在 |
| R10_attempt_stress | 20 s 底噪 0.003+0.9×11k 2 ms 突发/2 s；I=-20.65 TP=-0.62 → 动态 | **6 轮，`target_met`** | gains `4.65,10.3,15.95,27.9,34.1,34.91`；前5轮 PCM I `-21.65,-21.65,-27.95,-22.20,-16.81`；第6轮 PCM -16.06/-1.65，AAC -16.06/-1.72；各 960000；约束全满足 | 验证第 6 次上限内成功路径及步长/增益界内收敛 |

## 4. 风险发现（ID/严重度/位置/复现/影响/修复建议）

### NR-01（高，产品集成阻断风险；负向分支未实现）动态处理授权门缺失
- **位置**：`normalization_probe.py` L452–456 模式选择、L534–545 动态/ceiling 分支；`normalize_vector` 参数仅 `(p, name, input_path, expected_samples, state)`，源码无 `allow_dynamic`/`authorization_required` 判断（`static-audit.json`：`has_dynamic_permission_parameter=false`、`source_has_if_on_permission=false`）。
- **复现**：run-02 `R05_no_dynamic_permission`（4 s V12 短版）；未传任何授权开关直接调用 native `normalize_vector`。输入 I=-21.65/TP=-1.62，`linear_feasible=false`，`selected_mode=bounded_dynamic_crest`，5 轮 alimiter 后 `target_met=true`（PCM -16.05/-1.65，AAC -16.05/-1.72，`dynamic_processing.applied=true`）。run-01 原始 N02/N06 等同样无授权门。
- **影响**：当前 native 方案无法证明“无动态许可时安全失败”；若产品直接移植而无独立授权策略/UI，用户未同意动态压缩限幅也会被执行（高 crest 下最大瞬时衰减 ~30–32 dB、LRA/crest 大幅改变）。这是**产品策略尚未实现/当前脚本缺接口**，不是已验证的安全拒绝；不得以“探针通过”假定可部署。
- **修复建议**：在调用任何动态渲染前强制检查显式 `allow_dynamic` 授权（绑定 IR 修订/字段/一次性授权）；`false` 且线性不可行时立即返回 `authorization_required`/`normalization_target_unmet`，0 次动态渲染、不产生替代成片、保留原片/旧成功产物；同时保护 `Clip.volume`/关键帧/fade/duck，补真实 API 拒绝、撤销、CAS、旧产物保留回归。不要把 R05 或 native probe 当作该分支已通过。

### NR-02（中，健壮性）合法中间 WAV 被 FFmpeg 自动探测误判为 mpegts，异常未转显式失败
- **位置**：`normalization_probe.py` L285–295 `decode_stereo`（`ffmpeg ... -i <wav>` 自动探测）、L278 `measure_r128`、L390–404 `render_attempt` 输出 `.wav`；`normalize_vector` L482 解码 attempt 时未捕获该异常。
- **复现**：run-01 `R03_gain_upper_fail`（4 s 1 kHz 幅度 0.001）第 1 轮渲染后文件 `runtime/du07-normalization-review/run-01/sandbox-root/runtime/du07-normalization-probe/run-01/R03_gain_upper_fail-attempt01.wav`（1,536,092 B，SHA-256 `0a6353fef54cdf69bc58be4ef3e1171c4ef8c46843b7aaf3abc2fa330102eea0`，合法 RIFF/WAVE f32le 4 s）被自动探测：`wav` score=99 但 `mpegts` score=100（float 数据中周期出现 `0x47` 字节），随后 `046-ffmpeg` exit `3753488571`，stderr `[in#0/mpegts] could not find codec parameters ... End of file`；向量停在 `status=running/not_started`，无 `normalization_target_unmet`、无失败码/最终测量。`ffprobe -f wav` 同文件 exit 0、duration=4.000000。
- **影响**：内容相关的 FFmpeg 自动格式探测异常会让归一化直接抛异常而非有界失败结果；若产品无外层错误治理，可能造成渲染失败/状态不一致。属真实复现问题，但非数据损坏/误报成功（该轮未生成成功标签）。
- **修复建议**：对所有已知中间格式显式指定 demuxer/format（如 `-f wav -i` 或直接 raw `f32le` 管道/流式缓冲），或显式校验文件头与强制格式；把所有 DSP/探测/编码异常统一转为可审计失败（`normalization_target_unmet`/内部错误码）并保留输入与旧产物；增加周期低电平信号回归；锁定 FFmpeg 版本。

### NR-03（中，功能/收敛）ceiling 下调后高 crest 内容响度平台，空耗到 6 轮 `max_attempts_exhausted`
- **位置**：`normalization_probe.py` L527–551 修正/循环与 L540–545 ceiling 下调；缺少“测量无改善/平台”检测。
- **复现**：run-02 `R01b_ceiling_drop_recover`（8 s，0.005×440 + 0.8×6 kHz 相位对齐 5 ms 突发/2 s）。输入 I=-17.65/TP=-1.22；第1轮 gain1.65 ceil-2.0 → I-17.05 TP-0.60；第2轮 gain2.7 ceil-2.5 → I-17.55 TP-1.10；第3轮 gain4.25 ceil-3.0 → I-18.05 TP-1.60（TP 合格）；第4–6轮 gain 6.3/8.35/10.4、ceil 恒 -3.0，但 I 恒 -18.05、TP 恒 -1.60；最终 `normalization_status=normalization_target_unmet`、`target_met=false`、`failure_reason=max_attempts_exhausted`、无 `final_output`；独立 loudnorm 复测 attempt3/6 均 -18.05/-1.60。
- **影响**：ceiling 降得太低使被限幅突发响度封顶，增加增益只抬高低 gate 底噪而不改变积分响度；算法无法识别停滞，浪费 4 轮后仍失败。失败语义本身安全（未误报成功、保留全部 attempts），但说明该有界策略不能保证高频高 crest 素材达 -16；若产品要覆盖此类素材需改进或明确不可达提示。
- **修复建议**：检测连续轮次 I/TP 无显著改善或增益增加而 I 不升时提前返回明确不可达原因（如 `no_progress_at_ceiling`），避免空耗与临时文件；评估真峰值感知限幅而非硬降 sample ceiling；产品层展示 `normalization_target_unmet` 并保留原片/旧成片。

### NR-04（中，能力边界）sample-peak ceiling 下调无法压住 fs/4 最坏相位采样间峰值，安全撞 -3.0 下限失败
- **位置**：`normalization_probe.py` L397–401 `alimiter` sample-peak 链、L540–545 ceiling 步降；计划以 -2.0 dBFS sample ceiling 预留 0.5 dB 真峰值余量的假设在强高频突发下不成立。
- **复现**：run-02 `R02b_ceiling_floor_fail`（8 s，0.005×440 + 0.8×12 kHz 相位 45° 5 ms 突发/2 s）。输入 I=-17.65/TP=-1.79；3 轮 ceiling `-2.0→-2.5→-3.0`，gain `1.65/1.62/1.67`，PCM I `-15.97/-16.05/-15.95`（I 合格），但 PCM TP `-0.14/-0.17/-0.12`（始终超 -1.4，ceiling 降 1 dB TP 几乎不变）；第3轮后 `failure_reason=limiter_ceiling_floor_reached`、`normalization_status=normalization_target_unmet`、`target_met=false`、无 AAC 编码/无 final_output；独立复测末轮 I=-15.95 TP=-0.12。
- **影响**：对 12 kHz fs/4 最坏相位高频突发，sample-peak 限幅 + ceiling 最多 1 dB 下调无法满足 -1.4 dBTP；算法正确安全失败而非误发，但意味着该能力对这类内容不可用；若未来产品放宽 ceiling 下限或跳过 TP 校验会直接引入真峰值超标风险。
- **修复建议**：若需覆盖高频/最坏相位素材，采用 oversampled/true-peak-aware 限幅或更保守 ceiling/多次测量策略并重新预登记验证；保留 PCM/AAC 独立 TP 硬门；把 `limiter_ceiling_floor_reached` 作为明确用户可见失败原因保留原片/旧成片。

### NR-05（中，语义与保护）可听短音频因 R128 gate 被误标 `silence_or_below_gate` 旁路
- **位置**：`normalization_probe.py` L426–448（`input_i is None` 即走 `silence_or_below_gate` 旁路，未区分真静音/低 gate 与“太短 R128 不可测”）。
- **复现**：run-02 `R06a_E01_short_0p25s`（0.25 s 1 kHz 幅度 0.5，峰值 -6.02 dBFS、PCM RMS 0.3536，明显可听）：loudnorm `input_i="-inf"`、input_tp=-6.02、input_thresh=-70.00；方案 `bypass_silence_or_below_gate`、`normalization_status=silence_or_below_gate`、`target_met=false`、0 轮；PCM 哈希=canonical；PCM/AAC 各解码 12000 样本；AAC rms 0.3541/peak 0.5121（并未变静音）。对照 `R06b` 0.5 s 与 `R06c` 1 s 同信号 `input_i=-6.05` 可正常线性达标（0.5 s PCM -15.95/-15.97、AAC -16.05/-15.77；1 s AAC -16.01/-15.77）。
- **影响**：若产品把 `silence_or_below_gate` 当可接受的旁路成功（如 probe N04 用例的通过语义），0.25 s 可听短音频会被静默跳过归一化且标成“静音/低 gate”；用户/Agent 无法区分“真静音低 gate”与“R128 不可测太短”。这是 native 方案真实行为，不是脚本缺接口；但产品如何处理短音频尚未实现。
- **修复建议**：旁路条件区分真实静音/低门限（如全零或峰值/能量低于阈值）与 R128 积分不可测（短于最小测量窗/低于 gate 的有限信号）；后者返回独立状态/失败（如 `normalization_unmeasurable_too_short`）或按产品协议明确提示后旁路，不得称 silence；UI/Job/发布逻辑不得把 `target_met=false` 的旁路当归一化成功；对 0.1–0.5 s 边界加回归。

### NR-06（中，功能边界）带 fade/刻意静音的动态高 crest 素材 6 轮未达目标，但保留静音/fade
- **位置**：`normalization_probe.py` L473–551 最多 6 次循环与增益/ceiling 逻辑。
- **复现**：run-02 `R07_fade_silence_dynamic`（7 s，0.005×440+0.8×11 kHz 2 ms 突发/0.5 s，0.5 s 线性淡入/淡出，中间 [3,4) s 数字静音，总 336000 样本）。输入 I=-22.52/TP=-1.62；6 轮 gains `6.52,12.28,17.78,23.55,27.80,29.79`，ceil 恒 -2.0；PCM I `-21.76,-21.50,-21.77,-20.25,-17.99,-16.58`（末轮差目标 0.58 LU >0.3），TP 恒 -1.65；`failure_reason=max_attempts_exhausted`、`normalization_status=normalization_target_unmet`、`target_met=false`、无 final_output；独立复测 attempt6 I=-16.58/TP=-1.65。保留的 attempt6 PCM 独立解码：静音窗 [3.1,3.9] peak/rms=0；淡入 RMS 0.01654→0.05057→0.08532<保持 0.10913，淡出 0.09405→0.06142→0.02486，第二淡入 0.01854→0.05057→0.08532<0.10913；保持段 10 ms min RMS 0.03859；336000 样本。
- **影响**：正面确认算法即使失败尝试也未填静音/抹 flat fade（PCM 保留）；负面确认有界 6 轮/峰值限制下此类含保护包络内容可能无法达目标，不能宣称任意高 crest 都达标。产品必须把 `normalization_target_unmet` 当失败（保留原片/旧成片、不发布新成片），并向用户说明未达目标；若用户不授权动态，应更早拒绝而非执行。
- **修复建议**：保留硬失败语义与 attempts/diagnostics；产品侧对 `normalization_target_unmet` 不替换原片/旧 Artifact；若需提高覆盖率，需重新预登记更多轮/不同算法并做真语音音乐验证，而不是悄悄放宽 6 轮或容差；对故意静音/fade 增加动态模式产品回归。

### NR-07（中，资源可扩展性；2 h 未运行）全量 Python 数组与保留全部轮次不能直接用于 2 h 成片
- **位置**：`normalization_probe.py` L163–207 `dynamic_metrics` 逐样本 Python 循环、L285–295 `decode_stereo` 全量 `array` 解码、L390–404 每轮保留独立 PCM/AAC、L341–348 manifest 全量哈希；被审报告 §7 已承认但未实测。
- **复现/实测**：本审查只读审计确认 probe-02 63 文件 252,466,947 B、269 命令、总耗时 68.69 s；N02 20 s 信号动态指标独立 Python 重算耗时 0.559 s（线性外推 2 h=7200 s 约 201 s/轮仅该段 Python 循环，不含解码/编码/测量）；2 h 48k stereo float32 PCM 单份 2,764,800,000 B，6 轮全留 16,588,800,000 B + AAC 约 172.8 MB/份；本审查 run-02 短向量（20 s 最大）73 文件 178,756,950 B。**未运行 2 h 流式/配额/取消/内存压力测试。**
- **影响**：若产品直接照搬探针读写 2 h 全量数组/保留全部轮次，会造成高内存、磁盘峰值、长耗时/超时；属于已知待产品治理风险，不能以短向量通过推断可扩展。
- **修复建议**：产品用流式/分块或 native 缓冲，覆盖单工作文件、设置磁盘/内存配额、取消/超时清理与 lease/fence；输出前独立 AAC 解码/TP/样本数校验可流式扫描；按 2 h 真素材另测 CPU/时长/峰值磁盘并登记。

### NR-08（低，审计/可复现；非行为错误）filter 文本未显式写 `asc=0` 且 loudnorm 元数据易误读
- **位置**：`normalization_probe.py` L397–401（`alimiter` 参数省略 `asc=0`；计划 §2.2 要求 `asc=0`）；`measure_r128` 的 `normalization_type`。
- **复现/实测**：`ffmpeg -h filter=alimiter` 显示 `asc` 默认 `false`、`level` 默认 `true`、`latency` 默认 `false`；脚本显式设 `level=0`、`latency=1`，省略 `asc` 在当前版本行为等价（全部 attempt 参数审计通过）。probe-02 71 个测量 JSON 的 `normalization_type` 全为 `"dynamic"`，包括线性 N01/N05/N07；不能据此判断处理模式。
- **影响**：依赖 FFmpeg 默认值/元数据含义可能在升级版本或下游审计中造成不一致/误证；当前本机版本未造成行为偏差。
- **修复建议**：产品/脚本显式传 `asc=0` 并锁定 FFmpeg 版本；明确模式只取 `selected_mode`/`dynamic_processing.applied`/实际 filter 记录；`normalization_type` 仅作原始测量元数据。

## 5. 已复测确认的良好/安全行为（可作参考的部分）

- 原 probe-02 12/12 native 结果测量真实：哈希/媒体/独立 loudnorm 与 ebur128 复测/JSON 严格性/目标字段隔离/参数界全部通过；V12 原高 crest 经 5 轮动态达 PCM -16.06/TP -1.65、AAC -16.06/-1.72，代价是极端动态压缩（N02 最大瞬时衰减 30.569 dB、受限样本 1.387%、受限 10 ms 块 40/4000、crest 32.89→16.51 dB、LRA 2.90→0.10），必须显式授权（NR-01 当前缺失）。N06 本机 alimiter 联动压低另一声道已独立复核（稳定窗无串频，右声道全长最大偏差 0.11785）；线性 N01/N05/N07 逐样本保真/静音/频率投影/多采样率样本数全部通过。
- **边界/失败路径已实际复测**：ceiling 下调已触发（R01b 两次降至 -3.0，R02b 两次降至 -3.0）；`limiter_ceiling_floor_reached` 安全失败（R02b 3 轮，无 final_output/成功文件）；+36 dB 上界安全失败（R03b 2 轮，gain 18→36，PCM 末轮 -24.05 不达标，unmet）；-24 dB 下界安全失败（R04 2 轮，gain -12→-24，PCM 末轮 -11.95 不达标，unmet）；`max_attempts_exhausted` 安全失败（R01b/R07 第 6 轮 unmet、无 final_output）；第 6 轮成功路径（R10 peak 6 轮达标，PCM -16.06/TP -1.65、AAC -16.06/-1.72，所有增益≤36、ceiling -2.0）。所有上述失败均保留 attempts/原始测量且状态 `target_met=false`，未发现误报成功或超界。
- **静音/声道/相位**：N04 静音/-90 dBFS 旁路 PCM 哈希不变且 AAC 未放大；R06a 暴露短音频语义问题（NR-05），但 PCM/AAC 样本数仍精确；R07 失败尝试 PCM 刻意静音精确 0、fade 单调保留；R08 单侧右声道 PCM/AAC 输出精确 0，无串声/单声道化；R09 反相 PCM 残差 0、AAC 真峰值 -1.79 合格；N05 线性刻意静音 PCM/AAC 中段 0。
- **资源/证据**：probe-02 命令/耗时/媒体大小与报告一致；本审查 run-02 短合成媒体 178.8 MB 单文件最大 7.68 MB，证据仅 JSON/日志/脚本。

## 6. 未复现 / 未运行 / 不得宣称通过

- **AAC true peak 超标未复现**：高频/反相压力（R09 11 kHz 反相 AAC TP -1.79、R08 left-only AAC TP -1.74、原 N03 13k AAC TP -1.41、N07b AAC TP -1.35）均满足 ≤-1.0；最接近余量 N07b 0.35 dB、N03 0.41 dB；AAC 源 PCM 均独立实测合格。残余风险存在于其他高频/编码器版本/素材，未证明绝对安全；未在 R02b 触发 AAC 复核（PCM TP 已失败，按设计不编码 AAC）。
- **linear TP 超界→切动态模式路径未触发**（原 probe-02 与本审查所有向量）：probe-02 无线性 TP 失败；run-01 R01/R02 实际线性 TP 合格，R05 直接动态；该分支未实测。
- **未实现/未验证的阴性产品分支**：动态授权拒绝/授权失效/一次性授权/CAS/撤销、发布失败保留原片/旧 artifact、取消/超时清理、Agent/UI 提示、真实短音频处理策略、产品前端/API/导出均未在本工作区实现或运行；NR-01/NR-05 等只能标“产品尚未实现/当前 native 缺接口”，不能假定可安全部署。
- **未运行**：2 h 流式/资源压力、真实语音/音乐听感/HC07、真实产品全链路、其他 FFmpeg 版本、独立 Reviewer 全量复测、DU09/合并/公网。原 `preflight/native-03` V12 失败与 `probe-01` 失败仅保留引用，未重写。

## 7. 总评与后续门槛

本方案的有界失败语义、独立测量/哈希审计、静音旁路不放大、线性保真、样本对齐、声道/相位保持，以及 ceiling 下调/floor/gain-bound/max-attempts 显式失败路径均可作产品实现参考；但当前 native 脚本**不是可部署产品**：NR-01 授权门缺失（高）、NR-02 自动探测异常、NR-03/NR-04 高频/真峰值/平台失败、NR-05 短音频误分类、NR-06 有界收敛失败、NR-07 2 h 资源治理均需产品 Developer 实现/修复并在真实 API/权限/发布链路回归。结论：**方案可作参考，有剩余风险；本审查不构成 DU07/R031/AT031/HC07 技术通过或独立 Reviewer 签通过。**
