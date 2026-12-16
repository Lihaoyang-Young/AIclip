# DU07 有界归一化预研完整 native 结果报告（非产品验收/非听感评价）

日期：执行日志 UTC 2026-12-15/16；本地工作区 Windows。角色：仅处理保留失败 V12 的预研协作者，不是 DU07 产品 Developer 或独立 Reviewer。**本报告只证明公开合成向量上的本机 FFmpeg/DSP 行为；未实现产品、未完成 D1、未通过 R031/AT031、无独立 Reviewer 签核、无听音/HC07、未提交/push。**

## 1. 边界、入口与环境

- 只写 `docs/evidence/DU-07/normalization-probe/` 与 `runtime/du07-normalization-probe/`；未改 `preflight/`、产品、测试、共享文档；未读 `.env`/Key/私有媒体；无网络/新装库/模型调用。
- 预登记 [measurement-plan.md](measurement-plan.md) 在首次运行前写入；[measurement-plan-addendum-01.md](measurement-plan-addendum-01.md) 在 `probe-01` 后、`probe-02` 前写入，仅登记脚本簿记修复，不改目标、算法、参数、输入、容差或断言。脚本：[normalization_probe.py](normalization_probe.py)（仅 Python 标准库，调用 PATH 中 FFmpeg/FFprobe；不导入产品；固定从仓库根推导路径；拒绝覆盖已有 `--run-id`）。
- 复现（从仓库根，用锁定环境；每次必须新 run-id）：

  ```powershell
  .venv\Scripts\python.exe docs/evidence/DU-07/normalization-probe/normalization_probe.py --run-id probe-03
  ```

- 实际运行环境：Python `3.13.14`（`.venv\Scripts\python.exe`）；Windows-11-10.0.26300-SP0；FFmpeg `2026-10-22-git-bf0e831606-full_build-www.gyan.dev`；FFprobe 同版本。两次运行的 `git rev-parse HEAD` 日志均为 `95fdab723d11d43c176e8ee2a754017b1dd2df78`；开始时观察到工作区仅 `docs/evidence/DU-07/normalization-probe/` 为未跟踪（其他会话推进过 HEAD，不是本协作者提交）。
- 哈希：
  - 计划 `measurement-plan.md`：`690987e38815b67d9492c05dfe6b0a963339e2ab42659a9a229bc85b70e51fdd`
  - 补充计划 01：`e695b5fd5d30dff9956314dcf71cbfffabac410ae1fdcb026211a462ef484fac`
  - `probe-01` 脚本快照：`94a0c7bacfd47d724b47d69bc8b725a02903be2351ac7559115280fc94c04675`
  - 当前/`probe-02` 脚本快照：`8660e26caea545e35ded8231169b288f7eb7c7c336e9d756701baf556fe4be7b`
- 原始证据：`probe-01/`（保留首失败，484 文件索引）、`probe-02/`（485 文件索引）各有 `preregistration.json`、`commands.log`、`commands.jsonl`、编号 stdout/stderr 原始日志、`results.json`、`media-manifest.json`、计划/脚本快照。媒体只存 `runtime/du07-normalization-probe/probe-01/` 与 `probe-02/`，未嵌入证据。

## 2. 结果总览与首失败

| 运行 | 结果 | 说明 |
| --- | --- | --- |
| `probe-01` | 10 passed_native_only / 2 failed（exit 1） | N01/N02/N03/N05/N06/N07 全部通过；N04a/N04b 原始旁路处理、哈希、AAC 解码/测量已落盘，但新脚本旁路分支漏设 `attempts_used=0`，在向量断言处抛 `KeyError: 'attempts_used'`。**首失败原样保留，不改写。** |
| `probe-02` | **12 passed_native_only / 0 failed（exit 0）** | 仅修复旁路簿记并额外保存补充计划快照后重跑同一计划/脚本算法；所有向量断言通过。N01–N03/N05–N07 归一化目标达标（`normalization_status=target_met`），N04a/N04b 显式为 `silence_or_below_gate`（`target_met=false`），不是目标达标。 |

`probe-01` 与 `probe-02` 的 N04 原始输出均见各自 `results.json`；`probe-02/results.json` 为最终完整原始结果。`probe-01` 没有被覆盖。原 `preflight/native-03` 的 V12 失败（-26.69/-26.70 LUFS）与脚本快照也未被修改。

## 3. 候选算法、固定参数与实际执行

算法 `bounded_crest_normalizer_v1`（详见预登记计划）：

1. 显式转换原始输入到 48 kHz 立体声 float32 规范 PCM（`pan=stereo|c0=c0|c1=c1,aresample=48000`），记录 FFprobe/哈希/样本数；独立测量输入 I/TP/LRA（`loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json` 的 `input_*`）。
2. 若 `input_i` 非有限（`-inf`）或输入 peak ≤1e-8：`silence_or_below_gate` 旁路，不施加增益/限幅，PCM 原样复制（哈希相等），照常 AAC 编码/解码/测量；`target_met=false`，不造有限响度。
3. 否则计算 `g_req = -16 - I_in`，`TP_pred = input_tp + g_req`：若 `g_req ∈ [-24, +36] dB` 且 `TP_pred ≤ -1.5 dBTP` 走 `linear_gain`（只做均匀 `volume` 线性因子，无动态处理）；否则走 `bounded_dynamic_crest`（受控累计增益 + 前视限幅器）。
4. 动态模式固定参数：`MAX_ATTEMPTS=6`；每步增益修正 `clamp(-16 - I_measured, -12, +18) dB`；累计增益界 `[-24, +36] dB`；`alimiter` 固定 `level=0, latency=1, attack=1.0 ms, release=25.0 ms`，初始 ceiling `-2.0 dBFS`，允许范围 `[-3.0, -1.5] dBFS`，仅 TP 超界时每轮下调 0.5 dB（本批成功向量均未触发下调，保持 -2.0 dBFS）；每轮从同一规范输入重新渲染，不级联多次限幅。
5. 每轮测量 PCM I/TP；PCM I 在 ±0.3 LU 且 PCM TP ≤ -1.4 dBTP 后再编码 AAC 192k、完整解码并独立测 AAC I/TP，AAC `|I+16|≤0.5 LU` 且 TP ≤ -1.0 dBTP 才成功。最多 6 轮；到界或未满足返回 `normalization_target_unmet` 并保留全部尝试，不弱化门槛。

**关于 `normalization_type`**：测量调用不带 `measured_*` 参数，`loudnorm` JSON 中的 `normalization_type` 字段均为 `"dynamic"`（包括线性 `volume` 输出），它是该测量滤镜自身输出元数据，不能当成本探针的处理模式或线性证明。实际处理模式由 `mode/selected_mode`、`dynamic_processing.applied` 和逐样本/动态报告明确记录；结果值只取独立复测的 `input_i/input_tp/input_lra`（PCM 与 AAC 各自复测），未用 `output_*` 或目标字段冒充。原始测量 JSON 完整保留在 `probe-02/results.json` 每轮/最终输出中。

## 4. 全向量实际输出结果（probe-02）

所有归一化成功向量均满足固定门槛：PCM `|I+16|≤0.3 LU`、PCM TP≤-1.4 dBTP、AAC `|I+16|≤0.5 LU`、AAC TP≤-1.0 dBTP、PCM 与 AAC 解码样本数精确等于期望、FFprobe 输出 codec/sample_rate=48000/channels=2/duration 与期望差≤0.002 s、完整解码 `-xerror` 成功。下表 I/TP 均为独立复测 `input_*` 实值（LUFS/dBTP）；LRA 为 `input_lra` 实值。

| 向量 | 输入特征 → 模式 | 尝试 | 累计增益 dB | PCM I / TP / LRA(出) | AAC I / TP | PCM/AAC 解码样本 | 关键保真/边界实值 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| N01 普通低 crest | 20 s 双声道相同 440+1000 Hz；输入 I=-31.25 TP=-27.99 LRA=0.00 → `linear_gain` | 1 | +15.25 | **-15.95 / -12.74 / 0.00** | **-15.95 / -12.62** | 960000/960000 | 动态 applied=false、衰减占比 0；与输入×线性因子逐样本最大误差 `1.3748e-8`（≤1e-5）；10 ms 最小 RMS `0.11433`；L/R 最大差 `0.0` |
| **N02 原高 crest V12** | 20 s 双声道相同 `0.005×440 + 0.8×11000 突发[1,1.002)+2k`；输入 I=-21.65 TP=-1.62 LRA=2.90 → `bounded_dynamic_crest` | **5** | **+30.46** | **-16.06 / -1.65 / 0.10** | **-16.06 / -1.72** | 960000/960000 | 动态 applied=true；sample crest `32.89→16.51 dB`；最大瞬时衰减 `30.569 dB`，>0.05 dB 衰减样本占比 `1.3872%`，受限 10 ms 块 40/4000；首突发前[0.1,0.8] s 对齐最大误差 `1.4145e-8`；10 ms 最小 RMS `0.04151`；LRA 2.90→0.10 |
| N03 更强 stress | 20 s `0.005×330 + 0.95×13000` 每 1 s 1.5 ms 突发（20 次）；输入 I=-21.35 TP=-0.15 LRA=0.00 → 动态 | **5** | **+30.33** | **-16.15 / -1.64 / 0.00** | **-16.15 / -1.41** | 960000/960000 | 动态 applied=true；crest `31.19→16.63 dB`；最大衰减 `31.908 dB`，占比 `2.72625%`，受限块 80/4000；10 ms 最小 RMS `0.04427` |
| N04a 静音 | 4 s 显式零 → `bypass_silence_or_below_gate`，0 次 | 0 | 无 | PCM `-inf / -inf / 0.00` | AAC `-inf / -inf` | 192000/192000 | `silence_or_below_gate`，`target_met=false`；PCM 输出哈希等于规范输入；PCM RMS/peak=0；AAC 解码 RMS/peak=0 |
| N04b 低 gate | 4 s -90 dBFS 400 Hz → `bypass_silence_or_below_gate`，0 次 | 0 | 无 | PCM `-inf / -90.00 / 0.00` | AAC `-inf / -88.76` | 192000/192000 | `silence_or_below_gate`，`target_met=false`；PCM 输出哈希等于规范输入；PCM peak `3.16228e-5`/RMS `2.23607e-5` 未变；AAC 解码 RMS `2.23675e-5`/peak `3.64904e-5` 未被放大 |
| N05 动态 fade/静音 | 10 s 400 Hz 0.8，两段 0.5 s 线性淡入/淡出，中间 1 s 刻意数字静音；输入 I=-3.18 TP=-1.94 LRA=3.50 → `linear_gain` | 1 | -12.82 | **-15.98 / -14.76 / 3.60** | **-15.98 / -14.75** | 480000/480000 | applied=false；与输入×线性因子最大误差 `8.2579e-9`；刻意静音 PCM [4.6,5.4] RMS/peak=`0/0`；AAC 解码 [4.75,5.25] RMS/peak=`0/0`；保持段 10 ms 最小 RMS `0.12929`；淡入/淡出窗 RMS 对称序列 `0.026914→0.065076→0.103703→0.129293`（单调） |
| N06 双声道差异 | 12 s 左=V12 高 crest 公式，右=`0.003×1000 Hz`；输入 I=-24.65 TP=-1.62 LRA=2.90 → 动态 | **4** | **+32.10** | **-16.07 / -1.65 / 0.00** | **-16.07 / -1.78** | 576000/576000 | 动态 applied=true；crest `35.84→16.60 dB`；最大衰减 `32.209 dB`，占比 `1.35964%`，受限块 24/2400；稳定窗左右对各自输入×增益 max误差 `1.5547e-8`；L/R 差 RMS `0.16621`（非单声道化）；10 ms 最小 RMS `0.04119`；频段串漏/联动详见 §4.1 |
| N07-32k | 8 s 32 kHz 立体声 440/1000 → 48k 线性 | 1 | +13.35 | **-15.95 / -12.70 / 0.00** | **-15.96 / -12.65** | 384000/384000 | 原始输入 sample_rate=32000；线性缩放 max误差 `1.2248e-8`；输出 440/1000 幅度 `0.139515/0.093011`；非主频 500/1500 投影 `5.0e-17/8.8e-16`；10 ms 最小 RMS `0.11348` |
| N07-44.1k | 8 s 44100 Hz 立体声 440/1000 → 48k 线性 | 1 | +13.35 | **-15.95 / -12.70 / 0.00** | **-15.96 / -12.65** | 384000/384000 | 原始输入 sample_rate=44100；规范输出 384000；缩放 max误差 `1.3626e-8`；非主频 `2.7e-10/1.9e-10`；最小 RMS `0.11348` |
| N07-48k | 8 s 48000 Hz 立体声 440/1000 → 48k 线性 | 1 | +13.35 | **-15.95 / -12.70 / 0.00** | **-15.96 / -12.64** | 384000/384000 | 原始输入 sample_rate=48000；缩放 max误差 `1.2466e-8`；非主频 `5.0e-17/8.8e-16`；最小 RMS `0.11348` |
| N07-96k | 8 s 96000 Hz 立体声 440/1000 → 48k 线性 | 1 | +13.35 | **-15.95 / -12.70 / 0.00** | **-15.96 / -12.65** | 384000/384000 | 原始输入 sample_rate=96000；缩放 max误差 `1.3071e-8`；非主频 `1.2e-16/7.7e-16`；最小 RMS `0.11348` |
| N07-44.1k 高 crest | 12 s 44100 Hz 双声道 V12 公式（周期 2 s）→ 48k 动态 | **5** | **+30.52** | **-16.04 / -1.47 / 0.10** | **-16.04 / -1.35** | 576000/576000 | 原始输入 sample_rate=44100；规范/输出 576000；动态 applied=true；crest `32.90→16.45 dB`；最大衰减 `30.629 dB`，占比 `1.38906%`，受限块 24/2400；10 ms 最小 RMS `0.04197` |

### 4.1 N06 双声道差异与限幅联动实测

- 左右频段串漏（稳定窗 [0.1,0.8] 与 [1.2,1.8] s）：左 1000 Hz 投影 `6.10e-10`，右 440 Hz `2.12e-16`，右 11000 Hz `4.64e-10`（均远低于预登记 1e-4）；右声道 1000 Hz 主频在稳定窗幅度 `0.120815`（左 440 Hz `0.201359`），两声道内容与方向正确、未交换/未混成单声道。突发窗 [2.9,3.1] s 右 11000 Hz 串漏 `6.75e-10`、右 440 Hz `7.98e-5`。
- **联动动态衰减实测**：右声道全长与“理想缩放输入”最大偏差 `0.1178526`（稳定窗偏差仅 `1.5547e-8`）；左声道高 crest 突发触发限幅时，右声道 1000 Hz 在 0.2 s 突发窗的平均幅度从稳定 `0.120815` 降到 `0.112003`（同窗左 440 幅度 `0.201359→0.186747`），突发瞬间约 30 dB 级的联动压低体现在全长偏差上。说明本机 FFmpeg `alimiter` 对立体声采用**联动限幅增益**而非声道独立限幅：这保持左右比例但有“左声道瞬态压低右声道”的动态副作用，属于必须报告/授权的动态处理，不是声道串音。突发窗左 1000 Hz 投影 `1.35e-4` 为限幅时变增益/矩形窗调制分量，不作为稳定窗串漏。产品若需要不同链接策略（独立声道或侧链）必须另行实现/预登记验证。

## 5. 动态向量逐轮实测轨迹（保留每 pass）

每轮完整 PCM 测量与（PCM 达标后）AAC 独立测量原始 JSON 见 `probe-02/results.json` 对应 case 的 `attempts[]`；下表为关键字段摘录（`gain` 为累计增益 dB；`ceil` 为 dBFS）。

| 向量 | 轮次 | gain | ceil | PCM I | PCM TP | PCM LRA | AAC I / TP | 结果 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| N02 V12 | 1 | 5.65 | -2.0 | -21.65 | -1.65 | 2.80 | 未编码（PCM I 未达） | 续 |
| N02 V12 | 2 | 11.30 | -2.0 | -27.98 | -1.65 | 2.40 | 未编码 | 续 |
| N02 V12 | 3 | 23.28 | -2.0 | -22.37 | -1.65 | 0.60 | 未编码 | 续 |
| N02 V12 | 4 | 29.65 | -2.0 | -16.81 | -1.65 | 0.20 | 未编码 | 续 |
| N02 V12 | 5 | 30.46 | -2.0 | **-16.06** | **-1.65** | 0.10 | **-16.06 / -1.72** | **target_met** |
| N03 stress | 1 | 5.35 | -2.0 | -22.85 | -1.64 | 0.00 | 未编码 | 续 |
| N03 stress | 2 | 12.20 | -2.0 | -26.17 | -1.64 | 0.00 | 未编码 | 续 |
| N03 stress | 3 | 22.37 | -2.0 | -22.55 | -1.64 | 0.00 | 未编码 | 续 |
| N03 stress | 4 | 28.92 | -2.0 | -17.41 | -1.64 | 0.00 | 未编码 | 续 |
| N03 stress | 5 | 30.33 | -2.0 | **-16.15** | **-1.64** | 0.00 | **-16.15 / -1.41** | **target_met** |
| N06 双声道 | 1 | 8.65 | -2.0 | -31.18 | -1.65 | 2.60 | 未编码 | 续 |
| N06 双声道 | 2 | 23.83 | -2.0 | -23.69 | -1.65 | 0.50 | 未编码 | 续 |
| N06 双声道 | 3 | 31.52 | -2.0 | -16.58 | -1.65 | 0.10 | 未编码 | 续 |
| N06 双声道 | 4 | 32.10 | -2.0 | **-16.07** | **-1.65** | 0.00 | **-16.07 / -1.78** | **target_met** |
| N07 44.1k 高 crest | 1 | 5.65 | -2.0 | -21.65 | -1.53 | 2.80 | 未编码 | 续 |
| N07 44.1k 高 crest | 2 | 11.30 | -2.0 | -27.95 | -1.54 | 2.50 | 未编码 | 续 |
| N07 44.1k 高 crest | 3 | 23.25 | -2.0 | -22.38 | -1.46 | 0.70 | 未编码 | 续 |
| N07 44.1k 高 crest | 4 | 29.63 | -2.0 | -16.89 | -1.47 | 0.20 | 未编码 | 续 |
| N07 44.1k 高 crest | 5 | 30.52 | -2.0 | **-16.04** | **-1.47** | 0.10 | **-16.04 / -1.35** | **target_met** |

线性向量 N01/N05/N07-32/44.1/48/96k 均为 1 次尝试即通过；N04a/N04b 0 次尝试（旁路）。所有尝试（含失败前轮）的 PCM/AAC 文件、哈希和测量保留在 `probe-02/results.json` 与 `media-manifest.json`；无无限试凑，最多 5 轮即达标（上限 6）。

### 5.1 输入/输出哈希（probe-02；完整值亦在 results.json/media-manifest.json）

```text
N01 input=8d7c07743616fbfbaeb49e2951a19d6c745bda0b51d9735294f7a6de96769c8d pcm=0b07fe5feccac67b8640eab91bd8d562f8fa9022eb28d1ce8eb0ed39528b058c aac=2cd18851088e251450fece243e4c501b63739676a477384aa5eebe9afb51fcfd
N02 input=20dae5d854c4b2df5ebd9e76f9bbc87ae596383802b80257174346ef405ccab1 pcm=4f5c4aed3185f7db6f7e2f45f93608bf0e2e8f5b0559ee1198fc465706d4ae53 aac=d6dbf6175012d1a92da96dc4220999d65cefc76c174cf7ca68697d832da6cb23
N03 input=abb52238661a62d11a99e9909ce22689bbe07dc54085a66536148215fa671b94 pcm=f03b6271074f68454c1ee3cc8eaf46c4386dd44e8c85a23470e7d0c65a1f420a aac=2ce3a31fa1e98301b126ec4e7e40b89255c4b7ca90d312d22971f30dac07694c
N04a_silence input=canonical=pcm=ebc5de3d377e245801072632110d36eca89164ff9ee980fc96be2fcd885b294c aac=8abdbf2590fefc85aa6eaf1b091965a9e19eab7ad766995117877fea89d0b3a6
N04b_below_gate input=canonical=pcm=ee278c4e4114b5f8d34f03cb2b220bc2645839f8d146a9156013a8593e7d9531 aac=0437d7986b3452406978be5060bd8e26f1a9419afac838f460759baea90d0706
N05 input=2124d935df0599e45bef0608da925fdbf23f433d4aa450e30467ffef694b86b8 pcm=912f789490e4130598be59a82fef8d3b14041b916d6039d1f463ec9c0d2ea2f7 aac=ee4508d079924e648995c428b94016dbd5b60161c5c05fdb4d06ad01fb482eda
N06 input=b8599a362514251a353c4ffba71ea90565dc6e81bf1ce6baabbec780511b3299 pcm=f72e2a82c6f3afd518e2fabbf9fd21632eaa9bb3d7f0cd6781d82bcd5880b474 aac=5d3273a1334f380e43d900c0ba66760f85d1819bbaacc76fd064a6926dae3207
N07_32000 input=1550c142a6777e8cc12ea3b0b065042f0eb67543716824a0902d7b3c07ef3411 canon=65f55a975306df9a0747f08e7574251ec019c41ced72a1c47c0142bc0b7d9e8f pcm=0de22fbdae11c0716d0541ce519b41678be2d466cddc42d4ccdebb2b6b9d3775 aac=def420c0115a5cd9f66be622d95dce4c55b644049fa79783bbfb9bde876b106e
N07_44100 input=abcb76e128eb10e64fe8095a94c558faa946682318de8e0e0e34bc0ccae35699 canon=0a773ec3f12a8c889b2447863aa1b44f865cf9d74c9357e4ada59a293d2935eb pcm=61b6898305fd94eebdb9decad18ccfe9543cd6ad2ec9f07520fd48832a3093f5 aac=a46d12fce33787893b9dfe2dc472a9db1b2c0da9fdd67b8488c691f6edca32c4
N07_48000 input=canon=8fca41f6ce469602dbe609c2dd71e45ebf0d6fe8a04e91d555e5d87eb6ebc5ce pcm=77358f8066b9fafdc98845c4571c6e6a862f753c3c62c2787985124da663e46d aac=e9ad9ba2c920d658d240fca2f65bfffd77f0dfff1cebe9016efc213e5f9e10e3
N07_96000 input=1cc9909bbbed8803fd900a295bd81eaad7bf83265a86238ccca7af13a92709e0 canon=ac6cdd6e2d185032ea27a08b769d461892eca8081195041f1980cbbc1dfccca5 pcm=3f8140c625212d58f18e3bed114b6f4170c3bf5a790a54ab4a3e88a31ed9752d aac=da75bbbc3266ef691d9e05f566611051e7448637c822c65c8b20eccc5960c21c
N07_44100_high_crest input=95a4d35fa651ea8149d1ab95ab779be48956af96f8c2ff82286f1560d3968161 canon=b7c169061e23dba443d6d0735294dcf59172cdbae9cc692cd70090baa0003183 pcm=9cbf69978035fdff7321757b782b8e4d18aa487e8a92aa37f3ecb213bba7fd31 aac=dbbce1f0e68c9a64807feebbd74829cc93f3260548e6006311a7fc3e86518075
```

## 6. 显式动态处理报告、适用前提与 UI 授权

- 本批动态向量的显式报告（完整字段在 `results.json` 的 `dynamic_processing`）：
  - N02：累计增益 `+30.46 dB`，ceiling `-2.0 dBFS`，attack `1.0 ms`，release `25.0 ms`，level=0，latency=1；输入/输出 sample crest `32.8909→16.5141 dB`；输入/输出 sample RMS `-34.7817→-18.5141 dBFS`；输入/输出 sample peak `-1.8908→-2.0000 dBFS`（理想线性峰值 `+28.5692 dBFS`）；最大样本衰减 `30.5692 dB`，>0.05 dB 衰减样本占比 `1.3872%`，受限 10 ms 块 `40/4000`；输入/输出 LRA `2.90→0.10 LU`；`applied=true`、`requires_ui_authorization_for_dynamic_processing=true`、`requires_explicit_master_authorization=true`。
  - N03：累计 `+30.33 dB`，crest `31.19→16.63 dB`，最大衰减 `31.908 dB`，占比 `2.726%`，受限块 `80/4000`，LRA `0.00→0.00`，`applied=true`。
  - N06：累计 `+32.10 dB`，crest `35.84→16.60 dB`，最大衰减 `32.209 dB`，占比 `1.360%`，受限块 `24/2400`，LRA `2.90→0.00`，`applied=true`，并实测立体声联动衰减（§4.1）。
  - N07-44.1k 高 crest：累计 `+30.52 dB`，crest `32.90→16.45 dB`，最大衰减 `30.629 dB`，占比 `1.389%`，受限块 `24/2400`，LRA `2.90→0.10`，`applied=true`。
  - 线性向量 N01/N05/N07-32/44.1/48/96k：`applied=false`，衰减样本占比 `0.0`，受限块 `0`，PCM 对输入×线性因子误差≤1.4e-8；`requires_explicit_master_authorization=true`（仍需用户请求/授权 master 归一化，但无动态压缩/限幅）。
  - N04a/b：`applied=false`，旁路不施加增益/限幅，`requires_explicit_master_authorization=false`。
- **结论与适用前提**：本候选解决了保守“两遍 loudnorm 通用达标”的失败，但高 crest 路径的代价是极端动态压缩/限峰（crest 从 ~32–36 dB 压到 ~16.5 dB，LRA 压到 0–0.1 LU，瞬时最大衰减 ~30–32 dB；N06 显示本机 limiter 联动压低另一声道）。因此：
  1. 动态处理**必须**作为用户可见、可单独授权的选项；不能静默作为默认归一化行为，不能以“全局 master 不改 `Clip.volume`”为理由绕过手改 `volume`/关键帧/fade/ducking 的保护与一次性授权（沿用 `preflight/contract-proposal.md` 第4节的 `audio_gain_policy` 受保护投影/候选/授权/ CAS/undo 设计，实施前须按 DU06 真实 Schema 对齐）。
  2. 线性增益模式同样改变整体响度，master 归一化本身也必须受保护/授权；不能暗中绕过相同保护。
  3. 算法不消除刻意静音、不填空白、不抹平 fade（N05 实测数字静音 PCM/AAC 中段精确 0、fade 单调且逐样本线性缩放误差 8.3e-9）；但当目标与保护内容冲突、或用户未授权动态处理且线性不可行时，必须显式失败 `normalization_target_unmet`/请求授权，而不是移除保护、改目标或降级成功。
  4. 失败仍保持 `normalization_target_unmet`：本次运行所有向量成功达标，但脚本仍保留该失败语义（最多 6 次、增益界/ceiling 边界/未达门槛即返回失败并保留全部尝试）。产品发布策略：归一化失败/未授权时本次渲染不发布成功成片，保留原片、上次成功成片与历史/原始测量；普通未请求归一化的导出不受阻。
- 明确边界：本报告不是听感评价；极端高 crest 合成的动态变化在真实语音/音乐上的听感、是否可接受必须由产品 UI 授权、真实媒体试听与 HC07 验证，不能由这些 synthetic 测量代替。

## 7. 资源估计与限制

- 实测 `probe-02`：12 个 case 总耗时 `88.496 s`（脚本墙钟），共 269 条原始命令（ffmpeg 218、ffprobe 49、git 2）；命令记录耗时总和 `68.69 s`，单条最慢 `1041.8 ms`（loudnorm 测量命令）；媒体 63 个文件共 `252,466,947 B`（约 `240.8 MiB`），单文件最大 `7,680,092 B`（20 s 48 kHz 立体声 float32 WAV，有效载荷 `960000×2×4=7,680,000 B`）；20 s AAC 192k 约 `0.47 MB`（如 N01 attempt01 m4a `474,591 B`，N02 attempt05 m4a `474,374 B`）。
- 体积外推（产品必须另行流式/分块治理，不能直接照搬本实验）：
  - 2 h 立体声 48 kHz float32 全长 PCM：`48000×2×4×7200 = 2,764,800,000 B`（`2.7648 GB` / `2.575 GiB`）；单次 AAC 192k 约 `172.8 MB`（`164.8 MiB`）。
  - 若像探针一样保留最多 6 轮 PCM/AAC，则单次导出临时峰值可达约 `16.6 GB` PCM + 若干 AAC；**产品应每轮覆盖单个工作文件或分块处理/最终只保留测量 JSON 与哈希，设置磁盘配额、取消清理、租约/超时，不能保留 6 份 2 h 全长文件**。
  - 本脚本用 Python 逐样本数组分析，20 s 向量峰值内存尚可，但 2 h 全长用 Python list/array 分析不可行；产品应采用流式/分块或原生缓冲，输出 AAC 后再做独立 R128/TP 复测与完整解码发布门。CPU/时间应按实际 2 h 离线导出另测（探针仅给短向量实测；每向量最多 6 轮处理 + AAC 编码/解码 + 测量）。
  - 动态向量实测用 4–5 轮（上限 6）；失败保留全部尝试与哈希供审计。缓存 key 至少包括算法版本、目标/容差、FFmpeg 版本/滤镜参数、声道矩阵、重采样、AAC preset、输入哈希。

## 8. DU06/DU07 集成建议（全部待产品 Developer 实现，不是已实现）

### DU06（Registry/关键帧/保护/授权/预览/Agent）
1. 在 DU06 冻结的真实 Registry/Schema 上增加/适配 typed master 归一化配置（如 `Timeline.audio_master.normalization`）：包含目标 I/TP/LRA、容差、`algorithm_version`（如 `bounded_crest_normalizer_v1`）、是否允许动态处理（显式布尔授权策略）、FFmpeg/滤镜参数版本；不得用自由 JSON 绕过校验。目标/容差服务端冻结（工程提案 I=-16±0.5 AAC、TP -1.5 target/PCM -1.4/AAC -1.0），客户端不能放大容差伪通过。
2. 将 master 归一化（包括动态处理开关）纳入受保护属性投影：影响所有实际可听 Clip 的候选 diff 必须列出；任何新增/修改 master 或动态处理都必须走 DU06/DU05 的精确 old/new digest、一次性授权、CAS/lease、undo/redo、受保护 `Clip.volume`/keyframes/fade/duck 不静默绕过。授权被拒绝或冲突 -> 整批 409/422，不留半状态，不关闭归一化冒充成功。
3. 预览/Agent：简单界面显示“关闭 / 响度归一化 / 允许动态处理（响度目标 -16 LUFS，真峰值保护）”易懂选项；高级报告保存算法版本、模式、轮次、输入/输出测量、动态报告与失败原因。WebAudio 若不能精确复现动态限幅，必须标注低清预览近似并走真实 render job；Agent 提示/判别联合/授权字段同步，不能偷偷选动态处理。
4. 回归：保护音量/关键帧/fade/duck 被 master/动态间接修改时无授权拒绝；一次性授权、重试/幂等不重跑 DSP、取消/失败/过期 lease 保留原片与旧 Artifact；幂等键含算法/版本/测量参数。

### DU07（最终混音导出/归一化/测量/发布）
1. 在 `TimelineRenderer.render → publish` 的最终混音后、AAC 封装前接归一化阶段；输入为完整最终混音的规范化 48k stereo float32（显式声道、重采样、参考合同第5节顺序），不要对单段分别归一化冒充全片达标。
2. 实现 `bounded_crest_normalizer_v1` 的同构服务端逻辑（可直接移植本独立脚本的 FFmpeg 链/测量/边界逻辑到服务端流式实现）：先独立测量输入；静音/低 gate 显式旁路并返回 `silence_or_below_gate`；线性可行走纯线性 gain；否则需显式授权的有界动态模式（最多 6 轮、累计增益 [-24,+36]、步长 [-12,+18]、alimiter ceiling 初始 -2.0/范围 [-3.0,-1.5]、attack 1 ms/release 25 ms、level=0/latency=1），每轮重算/独立测 PCM，PCM 合格后编码 AAC192k、完整解码并独立测 AAC；不达门槛或到界必须 `normalization_target_unmet`，保存全部尝试、原始测量与哈希，不发布成功，不覆盖 old artifact/last_success/当前 preview。
3. 把独立 PCM/AAC R128 I/TP、完整解码、FFprobe 48k/stereo/AAC/duration、解码样本数精确、非预期数字静音检查作为发布前条件（与现有 pending→探测/完整解码→原子文件→DB 登记一致）；`loudnorm` JSON 的 `normalization_type` 原样记录但不用作成功判据/线性证明；非有限响度写 `null`+reason，不能写 raw `-inf` 浮点。最终结果/Job/Artifact 记录算法版本、目标、每轮 `attempts`、输入/输出 hash、动态报告、是否需授权、失败码。
4. 资源治理：2 h 成片用流式/分块/单工作文件覆盖（不要像探针保留所有轮 WAV），设磁盘配额/取消/超时/清理 pending；集成取消/租约 fence/CAS 与项目权限；缓存 key 包含算法/版本/FFmpeg/声道/重采样/AAC preset/IR hash。
5. 将 N01–N07 向量移植到产品真实 API/导出测试（真实 FFmpeg 完整命令，不 mock）：普通线性、原 V12 高 crest、更强 stress、静音/-90dBFS 旁路、fade/刻意静音、左右不同声道、32/44.1/48/96k；加权限/CAS/授权拒绝动态/保护 fades/duck 不改、失败保留 old artifact、幂等不重跑、取消/重启；保留真实语音+音乐试听与人类 HC07。P2 legacy 配乐坏文件回退后必须对实际回退混音重测并标明素材缺失，不复用旧测量。
6. 在 R031/AT031 与独立 Reviewer 均完成前，不得把本探针通过写成 DU07/R031 通过；产品验收仍需真实 API/UI/Agent/权限/听感/独立复核。

## 9. 限制与未运行项（如实登记）

- 未运行：产品 API/前端/构建/浏览器、DU06 Registry/关键帧/保护/授权/撤销、DU07 真实导出发布、Agent 提示、真实语音/音乐听感、独立 Reviewer 复测、HC07、2 h 流式压力测试。仅执行本机 FFmpeg 合成向量 native 探针。
- 仅验证本机 FFmpeg `2026-10-22-git-bf0e831606-full_build-www.gyan.dev`；`alimiter` 的联动行为、不同版本/参数的 AAC 真峰值可能变化，产品必须版本锁定并独立复测。
- 算法对高 crest 的极端动态压缩不是“无损保真”；N02–N03/N06/N07b 的 LRA/crest 大幅下降必须显式展示/授权；若产品要求保留动态/听感而用户不授权，正确结果是 `normalization_target_unmet`（保留旧成片）而非抹掉动态。
- 自适应 ceiling 下调（[-2.0→-3.0]）与增益/上限失败路径在预登记算法中实现并保留，但本批 12 向量未触发（所有成功向量保持 -2.0 dBFS；无失败向量）；真实素材需产品测试覆盖。
- 探针只做合成公式/零信号，无听音评价、无真实媒体/隐私素材。
