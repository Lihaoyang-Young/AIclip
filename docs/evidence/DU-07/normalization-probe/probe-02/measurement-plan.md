# DU07 有界归一化预研：预登记测量计划（首次实验前写入）

登记时间：2026-12-16（UTC 命令日志另行记录）。角色：仅处理保留失败 V12 的有界归一化预研协作者；不是 DU07 产品 Developer、不是独立 Reviewer。工作区仅允许写 `docs/evidence/DU-07/normalization-probe/` 与 `runtime/du07-normalization-probe/`；不修改 `preflight/`、产品、测试、共享文档；不提交/push；不读旧 `.env`/Key；不调用网络/模型；不处理私有媒体。

本文件在**首次运行新合成输入之前**写入，后续不得改写；脚本启动时保存自身与计划 SHA-256 快照到当轮证据目录。任何参数/断言修改都必须先写补充计划并使用新 `--run-id`，保留第一次失败目录。

## 1. 已保留的失败与本次目标

前任 `preflight/native-03` 保留 V12 首失败：高 crest 20 s 输入（`0.005×440 Hz` 连续底噪 + 每 2 s 仅 2 ms 的 `0.8×11000 Hz` 突发，立体声双声道相同）经裸两遍 `loudnorm`（TP=-1.5）后，PCM/AAC 独立复测 **-26.69 / -26.70 LUFS**，真峰值 -1.63 / -1.57 dBTP；TP 合格但响度严重不达标。原失败目录和脚本快照不得覆盖或改写。

本次只验证一个**有界、可重复、可审计**的归一化候选策略能否在公开合成输入上实际达标，并给出产品集成提案；不把 native 通过写成 R031/AT031 通过，不作听感评价，不声称产品已实现。

### 固定目标与门槛（不弱化前任门槛）

- 目标：I = **-16.0 LUFS**；处理目标真峰值 TP = **-1.5 dBTP**（AAC 留编码余量），LRA=11 只是处理/测量参数，**不保证任意素材达到该响度范围**。
- 归一化成功必须同时满足（独立测量**实际输出**，不拿 `output_i`/目标字段冒充实测）：
  - 输出 PCM 独立 EBU R128 复测 `input_i`：`|I + 16| <= 0.3 LU`；
  - 输出 AAC 192k（48 kHz 立体声）**完整解码后**独立复测 `input_i`：`|I + 16| <= 0.5 LU`；
  - 输出 PCM 独立复测真峰值 `input_tp <= -1.4 dBTP`（目标 -1.5 + 0.1 dB 容差，与前任 V12 门槛一致）；
  - 输出 AAC 解码后独立复测真峰值 `input_tp <= -1.0 dBTP`。
- 独立测量方法：FFmpeg `loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json` 对**待测文件**执行测量并解析最后一个 JSON 块的全部 `input_*`、`input_lra`、`normalization_type`；其 `input_i/input_tp/input_lra` 是独立测得值。同时记录每轮 `input_*` 原始 JSON，不把 `output_i` 当结果。AAC/PCM 均保存原始命令、stdout/stderr、FFprobe JSON、完整解码 `-xerror` 结果与哈希。
- 长度/无新增意外静音：输出 PCM 样本数必须精确等于期望 48 kHz 样本数；AAC 完整解码样本数必须精确等于同一期望样本数；FFprobe 输出为 48 kHz、2 声道、AAC、容器 duration 与期望时长绝对差 ≤ 0.002 s。非故意静音的归一化向量中，任何 10 ms 窗 RMS 不得 ≤ 1e-4（约 -80 dBFS），并记录最小 10 ms RMS。故意静音/淡入淡出向量对故意静音窗单独做严格断言（见 N05）。
- 左右声道保真：所有输入输出显式保留 2 声道，不做 mono→stereo 隐式矩阵；N06 用左右不同内容与不同频段实测声道串漏、非限幅窗逐样本/频段保真与两声道非单声道化；N01/N07 额外核对声道未被复制/交换。
- 显式动态处理报告：每个成功/失败向量保存每轮尝试的完整测量、累计增益、限幅 ceilings、压缩/限幅作用量化（相对理想线性增益的逐样本最大衰减 dB、>0.05 dB 衰减样本占比、10 ms 受限窗数）、输入/输出 sample crest（`peak/RMS` dB）、输入/输出 `input_lra`、限幅参数，并显式标记 `dynamic_processing.applied` 与 `requires_ui_authorization`。线性增益模式必须报告 `applied=false` 且逐样本验证仅线性缩放。

## 2. 候选算法：`bounded_crest_normalizer_v1`

不采用“无限试凑直到成功”，不改目标，不删掉 V12 或换更弱输入。算法每次处理均在 48 kHz 立体声 float32 上执行，最后统一编码 AAC 192k 并独立复测。

### 2.1 规范化与输入探针

1. 用 FFprobe 读取原始输入（格式/采样率/声道/时长），计算 SHA-256；显式转换到 48 kHz、2 声道 `pcm_f32le` 规范 PCM（保留左/右声道，显式 `pan=stereo|c0=c0|c1=c1`；重采样 `aresample=48000`）。记录原始与规范 PCM 哈希/样本数/FFprobe。
2. 独立测量规范输入 I/TP/LRA/threshold 与完整 loudnorm JSON。
3. 若 `input_i` 非有限值（`-inf`/NaN）或输入 peak≤1e-8（静音/低于 gate）：**旁路归一化**。不计算增益、不运行限幅器；输出规范 PCM 原样（哈希相等）并照常编码 AAC、FFprobe、完整解码与独立复测。状态必须为 `silence_or_below_gate`（`target_met=false`，不是“响度达标”），不得产生有限伪值或无穷增益。

### 2.2 模式选择（预测 crest/headroom）

计算线性增益 `g_req = -16.0 - I_in`（dB），预测峰值 `TP_pred = input_tp + g_req`。

- 若 `g_req` 在总增益界 **[-24.0, +36.0] dB** 内，且 `TP_pred <= -1.5 dBTP`（且 `input_tp + g_req <= PCM_TP_MAX + 0.05` 作为测量余量），选择 **`linear_gain`**：只做一次均匀线性增益 `volume`（由 dB 换算的线性因子），不做动态处理。随后仍执行独立 PCM/AAC 校验；若校验发现测量误差导致 I 超出 PCM ±0.3 或 AAC ±0.5，可在最多尝试次数内按实测偏差修正增益；若线性增益导致 PCM TP > -1.4 dBTP，则下次转动态模式。
- 否则选择 **`bounded_dynamic_crest`**：受控动态增益 + 前视限幅器。预登记固定参数（首次实验前选定，不按结果挑参）：
  - 最大完整尝试次数 **MAX_ATTEMPTS = 6**（每次完整处理+独立 PCM 测量；PCM I 合格后才编码 AAC 并测 AAC；AAC 复测也计入尝试）。
  - 每步增益修正 `clamp(-16.0 - I_measured, -12.0, +18.0) dB`；累计增益必须限制在 **[-24.0, +36.0] dB**。到边界仍不能达标即停止并失败 `normalization_target_unmet`，不继续试凑。
  - 限幅器 `alimiter`：`level=0`（关闭自动电平），`latency=1`（延迟补偿，保持样本数与时间对齐），`asc=0`；固定 `attack=1.0 ms`（允许范围 [0.1, 5.0] ms）、`release=25.0 ms`（允许范围 [5, 100] ms）；初始限幅 ceiling **-2.0 dBFS**（允许范围 [-3.0, -1.5] dBFS），仅当 PCM TP > -1.4 dBTP 或 AAC TP > -1.0 dBTP 时每轮向下调 0.5 dB（不得低于 -3.0 dBFS）；不得上调。该限幅器是 sample-peak 限幅，真正峰值资格由最终独立 R128 TP 判定；ceiling -2.0 dBFS 为采样间峰值与 AAC 编码留 0.5 dB 余量。
  - 每轮从**同一规范输入**重新渲染：`volume=<10^(累计增益dB/20)>` 后接 `alimiter=limit=<ceiling linear>:attack=1:release=25:level=0:latency=1`，再显式 `pan=stereo|c0=c0|c1=c1`，输出 48 kHz 立体声 float32。这样避免多次级联限幅引入累积延迟/失真，且每轮只保留一份当前工作输出。
  - 循环：测当前 PCM I/TP；若 PCM I 在 ±0.3 LU 内且 PCM TP ≤ -1.4 dBTP，则编码 AAC 192k、完整解码并独立测 AAC I/TP；若 AAC I 在 ±0.5 LU 内且 AAC TP ≤ -1.0 dBTP，则成功并作为最终结果。任一条件未满足且未到 MAX_ATTEMPTS/边界：用最新有效测量（AAC 已测则优先用 AAC `input_i`，否则 PCM `input_i`）计算下一步修正；若 TP 超界则按上述步长降低 ceiling；记录本轮原始值后继续下一轮。若到 MAX_ATTEMPTS、累计增益/ceiling 边界仍不满足，返回失败 `normalization_target_unmet`，保存全部尝试、最后输出/测量，绝不标成功、不改容差、不用目标值代替测量、不带成功标签发布。
- 线性模式下每次尝试同样从规范输入用单一 `volume` 因子重渲染，便于保留每轮原始输出与测量。

### 2.3 动态处理显式报告与授权前提

- 对每轮输出与理想线性缩放输入 `input_sample * 10^(累计增益/20)` 比较，报告最大衰减 dB、衰减 >0.05 dB 的样本占比、受限 10 ms 窗数量，以及输入/输出 sample crest、LRA、peak、RMS、限额器参数。
- **适用前提/UI 授权**：当 `linear_gain` 不能满足 headroom 而进入 `bounded_dynamic_crest` 时，输出经历了超出线性增益的动态压缩/限峰（响度动态、瞬态与 crest 改变），必须作为用户可见、可授权/拒绝的归一化/动态处理设置；不得以“全局 master 不改 `Clip.volume`”为理由绕过已有手改音量、关键帧、fade、ducking 的保护/批准，也不得静默开启。候选策略本身不改写 IR 的 `Clip.volume`，但产品采用时必须把 master 动态归一化纳入独立受保护属性和一次性授权（见 `preflight/contract-proposal.md` 第4节）。若用户要求保护动态/淡入淡出/静音而不授权动态压缩，或目标与保护冲突，应显式失败 `normalization_target_unmet`/请求授权，不得消除刻意静音或抹平淡入淡出。本算法对数字静音只乘增益/限幅，不注入噪声，不填静音。
- 失败产品策略：归一化未达冻结容差即 `normalization_target_unmet`，本次渲染不发布成功成片，保留原片、上次成功成片/历史与原始测量；不自动换目标/降级冒充成功。普通未请求归一化的导出不受阻。

## 3. 公开合成输入向量（全为公式音调/零信号）

所有输入由 FFmpeg `aevalsrc`/`anullsrc` 公式生成，48 kHz 除外 N07 按样本率生成；无真实媒体/隐私。每个向量保存原始输入、规范 PCM、每轮输出/测量、最终 PCM/AAC/FFprobe/完整解码、SHA-256 与命令。除 N04 旁路外均要求上述固定目标/门槛。

| ID | 输入公式与时长 | 预登记断言/记录 |
| --- | --- | --- |
| N01 | 20 s 立体声双声道相同：`0.025*sin(2*PI*440*t)+0.015*sin(2*PI*1000*t)`（普通低 crest，类似前任 V07） | 预期 `linear_gain`（动态 `applied=false`）；960000 样本 PCM/AAC；I/TP 固定门槛；输出 PCM 对规范输入×线性因子逐样本最大绝对误差 ≤1e-5；L/R 一致且未交换；10 ms 最小 RMS >1e-4；记录动态报告 |
| N02 | 20 s 立体声双声道相同：`0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)`（**原封不动的高 crest V12**） | 预期进入 `bounded_dynamic_crest`（`applied=true`）；960000 样本；固定 I/TP 门槛；≤6 次尝试；无 10 ms 数字静音（最小 RMS>1e-4）；在首个突发前 [0.1,0.8] s 输出与 `规范输入×累计增益` 逐样本最大误差 ≤1e-4（验证无时间漂移）；记录每轮实值与动态报告 |
| N03 | 更强压力：20 s 立体声双声道相同：`0.005*sin(2*PI*330*t)+0.95*sin(2*PI*13000*t)*gte(t-floor(t),0.5)*lt(t-floor(t),0.5015)`（每 1 s 一次 1.5 ms 突发，共 20 次，峰值 0.95、更低底频/更高突发频） | 预期动态模式；960000 样本；固定 I/TP 门槛；≤6 次且不触边界；无 10 ms 数字静音；记录每次增益/ceiling/实际值；验证更强 crest 仍在不弱化门槛下达标或如实失败 |
| N04 | (a) 4 s 显式零信号立体声；(b) 4 s 立体声双声道相同 `10^(-90/20)*sin(2*PI*400*t)`（-90 dBFS，低于 gate） | 两个子例均必须 `silence_or_below_gate`，不进入归一化/不施加增益；PCM 输出与规范输入哈希相等；192000 样本 PCM/AAC 完整解码；独立测量 `input_i` 保持非有限字符串；输出 PCM/AAC 不出现新增可听能量（a：PCM RMS/peak=0，AAC 峰值≤1e-8；b：PCM RMS/peak 保持原值±1e-9，AAC 解码 peak≤1e-3、RMS≤1e-3 且不得放大到有限可测响度）；记录状态非“达标” |
| N05 | 10 s 立体声双声道相同 400 Hz 幅度 0.8，包络：0–0.5 s 线性淡入（0→1），0.5–4.0 s 保持 1，4.0–4.5 s 线性淡出（1→0），4.5–5.5 s 刻意数字静音，5.5–6.0 s 线性淡入，6.0–9.5 s 保持 1，9.5–10.0 s 线性淡出 | 480000 样本；固定 I/TP 门槛；验证增益后 PCM 对 `规范输入×累计增益` 最大绝对误差 ≤1e-5（线性模式）或记录动态模式；刻意静音中段 [4.6,5.4] s PCM peak/rms≤1e-7；AAC 解码静音中段 [4.75,5.25] s RMS 与 peak ≤1e-3；淡入/淡出窗 RMS 单调方向正确且与保持段相比明显较低（记录实际值）；保持段无新增数字静音（10 ms 最小 RMS>1e-3）；AAC 完整解码样本数精确 480000 |
| N06 | 12 s 立体声左右不同：左=`0.005*sin(2*PI*440*t)+0.8*sin(2*PI*11000*t)*gte(mod(t,2),1)*lt(mod(t,2),1.002)`；右=`0.003*sin(2*PI*1000*t)`（左高 crest，右纯 1000 Hz） | 预期动态模式；576000 样本；固定 I/TP 门槛；左右不串音：右声道 440 Hz 与 11000 Hz 投影 ≤1e-4，左声道 1000 Hz 投影 ≤1e-4（在至少一个稳定窗及合适全窗）；非突发窗 [0.1,0.8] s 左右输出分别与各自 `规范输入×累计增益` 最大误差 ≤1e-4（右若被联控限幅则在 [0.1,0.8] 仍无限幅作用）；左右声道不相等（全长样本差 RMS>0.01）；记录左/右各自峰值/RMS/频段幅值、动态报告与 10 ms 最小 RMS>1e-4 |
| N07 | 多采样率：(a) 32/44.1/48/96 kHz 各 8 s 立体声双声道相同 `0.03*sin(2*PI*440*t)+0.02*sin(2*PI*1000*t)`；(b) 44.1 kHz 12 s 高 crest 双声道相同 V12 公式（周期 2 s） | 全部规范化到 48 kHz； (a) 期望 384000 样本，(b) 576000 样本；PCM/AAC 完整解码样本数精确匹配；固定 I/TP 门槛；输出 440/1000 Hz 投影频段与输入频率一致、无额外串频（稳定窗非主频投影≤1e-4 或记录）；(a) 线性或动态均记录实际模式和逐样本缩放误差；(b) 记录动态模式/尝试/实值；每个率保存原始 ffprobe、规范输入/输出/测量/哈希/完整解码 |

所有向量在任何 assert 前先把原始指标写入 `results.json`；任一向量失败只标记该向量失败并继续其余向量，脚本最终非零退出；失败仍保留首失败，不覆盖。N02 的原失败输出（native-03）只作引用对照，不重写。

## 4. 可复现入口与证据布局

从仓库根用锁定环境执行（不装新库、不联网）：

```powershell
.venv\Scripts\python.exe docs/evidence/DU-07/normalization-probe/normalization_probe.py --run-id probe-01
```

- 脚本仅用 Python 标准库与 PATH 中 FFmpeg/FFprobe；不导入产品；不读 `.env`/Key/用户媒体；ROOT 由脚本固定位置推导；可移植到其他仓库根。
- 每轮证据：`docs/evidence/DU-07/normalization-probe/<run-id>/` 保存 `script-snapshot.py`、`measurement-plan.md` 快照、`preregistration.json`、`commands.log`、`commands.jsonl`、编号 stdout/stderr 原始日志、`results.json`、`media-manifest.json`（含媒体路径/字节/SHA-256）；媒体只保存在 `runtime/du07-normalization-probe/<run-id>/`，不嵌证据。已有 run-id 拒绝覆盖。
- 记录环境：git HEAD、git status、Python 版本/可执行路径、平台、FFmpeg/FFprobe 版本、脚本与计划哈希、每条命令 argv/退出码/耗时、每个输入/输出/AC/AAC 哈希。
- 资源估计：每轮 script 记录每个 ffmpeg 调用耗时与总时长；报告给出实际 20 s 向量耗时、临时文件大小、以及按 2 h 48 kHz stereo float32 外推（48k×2×4 B×7200 s=2.7648 GB/全长 PCM；最多 6 次尝试若保留全部临时文件则峰值约 16.6 GB，因此产品必须流式/覆盖临时工作文件并设置磁盘配额与清理，不把本实验全量读入内存的分析器直接用于 2 h 产品导出）。

## 5. 解释边界

本预研不执行真实产品 API/前端/Agent/权限/发布、不验证真实语音/音乐听感、不做独立 Reviewer 签核、不完成 D1 或 HC07，不声称 R031/AT031 通过。结果只证明该有界候选策略在列出的公开合成向量和本机 FFmpeg 版本上的实际行为与限制，供主会话交产品 Developer 采用/改造；产品实现、保护投影、授权 UI、流式资源治理与正式验收仍由产品 DU07 流程完成。
