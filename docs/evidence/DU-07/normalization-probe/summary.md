# DU07 有界归一化预研交接摘要（未实现产品/未完成 R031）

**范围**：仅处理 `preflight/native-03` 保留失败的 V12 高 crest 有界归一化预研；不是产品 Developer 实现、不是独立 Reviewer 审查、不是听感/HC07，不声称 DU07/R031/AT031 通过。只写入 `docs/evidence/DU-07/normalization-probe/` 与 `runtime/du07-normalization-probe/`；未改 `preflight/`、产品、测试、共享文档，未提交/push，无网络/新库/旧 Key/私有媒体。

## 交付物

- [measurement-plan.md](measurement-plan.md)：首次运行前预登记候选算法、最多 6 次尝试、参数界、目标 I=-16±0.5 LUFS（PCM±0.3/AAC±0.5）、PCM TP≤-1.4 dBTP、AAC TP≤-1.0 dBTP、长度/非预期静音/声道保真/动态报告要求。
- [measurement-plan-addendum-01.md](measurement-plan-addendum-01.md)：`probe-01` 首失败后的簿记修复登记；不改目标/参数/算法/输入/断言。
- [normalization_probe.py](normalization_probe.py)：可移植独立脚本（仅 Python 标准库 + PATH 中 FFmpeg/FFprobe，不导入产品；新 `--run-id` 拒绝覆盖；每轮保存计划/脚本快照、命令 argv/日志、原始测量/哈希/媒体清单）。
- [report.md](report.md)：完整 native 结果报告（含全向量实值、逐轮 pass、哈希、动态报告、资源估计、DU06/07 集成建议与限制）。
- `probe-01/`：**保留首次运行失败**（10 passed / 2 failed）。N04a/N04b 原始旁路处理与测量已落盘，但新脚本旁路分支漏设 `attempts_used=0`，在向量断言抛 `KeyError: 'attempts_used'`；原样保留不改写。
- `probe-02/`：修复簿记并额外保存补充计划快照后重跑，**12 passed_native_only / 0 failed（exit 0）**；所有归一化向量 `normalization_status=target_met`，N04a/b 显式 `silence_or_below_gate`（`target_met=false`）。原始结果见 `probe-02/results.json`、`media-manifest.json`、`commands.log/jsonl`、编号 stdout/stderr。

复现（从仓库根、使用锁定 `.venv`；每次必须新 run-id，不能覆盖 probe-01/02）：

```powershell
.venv\Scripts\python.exe docs/evidence/DU-07/normalization-probe/normalization_probe.py --run-id probe-03
```

环境：Python 3.13.14 / Windows-11-10.0.26300-SP0 / FFmpeg 2026-10-22-git-bf0e831606-full_build-www.gyan.dev；两次运行日志 HEAD `95fdab723d11d43c176e8ee2a754017b1dd2df78`。脚本哈希 `8660e26c...`，计划哈希 `690987e3...`，补充计划 `e695b5fd...`，probe-01 旧脚本快照 `94a0c7ba...`。

## 候选算法与实际结果

算法 `bounded_crest_normalizer_v1`（详见计划）：规范 48k 立体声 float32 → 独立 R128 测输入；非有限响度/peak≤1e-8 显式 `silence_or_below_gate` 旁路（无增益/限幅，PCM 哈希不变）；线性可行（`g_req∈[-24,+36] dB` 且预测 TP≤-1.5 dBTP）只做均匀 `volume`；否则受控动态模式：最多 6 轮，累计增益界 [-24,+36] dB，每步 [-12,+18] dB，从同一规范输入重渲染 `volume + alimiter(limit=ceiling, attack=1ms, release=25ms, level=0, latency=1)`，ceiling 初始 -2.0 dBFS、允许 [-3.0,-1.5] 仅 TP 超界时每轮降 0.5 dB；PCM 合格后编码 AAC 192k、完整解码并独立复测，全部达门槛才成功；否则 `normalization_target_unmet` 并保留全部尝试。本批动态向量均用 4–5 轮、ceiling 未触发下调。

**原 V12 高 crest 原生通过（probe-02，N02，输入公式与 preflight 相同）**：动态模式，5 轮，累计增益 +30.46 dB，最终 PCM **-16.06 LUFS / TP -1.65 dBTP / LRA 0.10**，AAC 解码 **-16.06 LUFS / TP -1.72 dBTP**，PCM/AAC 均精确 960000 样本、FFprobe 48k/2ch/AAC、完整 `-xerror` 解码通过；首突发前对齐最大误差 1.41e-8；10 ms 最小 RMS 0.04151。动态报告：sample crest 32.89→16.51 dB，最大瞬时衰减 30.569 dB，>0.05 dB 衰减样本占比 1.387%，受限 10 ms 块 40/4000，LRA 2.90→0.10。**代价是强动态压缩/限峰，必须显式 UI 授权；不是无损。**

其余 probe-02 实测速览（完整表/逐轮值/哈希见 [report.md](report.md) 与 `probe-02/results.json`）：

| 向量 | 模式/尝试 | PCM I/TP | AAC I/TP | 关键校验 |
| --- | --- | --- | --- | --- |
| N01 普通低 crest | linear/1（+15.25 dB） | -15.95 / -12.74 | -15.95 / -12.62 | 动态=0；线性误差 1.37e-8；960000 样本 |
| N02 原 V12 | dynamic/5（+30.46 dB） | -16.06 / -1.65 | -16.06 / -1.72 | 960000；对齐 1.41e-8；最小 RMS 0.04151 |
| N03 更强 stress（0.95×13k 每 1s 1.5ms） | dynamic/5（+30.33 dB） | -16.15 / -1.64 | -16.15 / -1.41 | 960000；crest 31.19→16.63；最大衰减 31.91 dB |
| N04a 4s 静音 / N04b -90 dBFS 4s | bypass/0 | PCM -inf / -inf 或 -90 | AAC -inf / -88.76 | `silence_or_below_gate`、`target_met=false`、PCM 哈希=输入；AAC 未放大 |
| N05 动态 fade+1s 刻意静音 | linear/1（-12.82 dB） | -15.98 / -14.76 | -15.98 / -14.75 | 线性误差 8.26e-9；刻意静音 PCM/AAC 中段 0；fade 单调对称；480000 样本 |
| N06 左右声道差异（左 V12/右 1000Hz） | dynamic/4（+32.10 dB） | -16.07 / -1.65 | -16.07 / -1.78 | 576000；稳定窗串漏≤~1e-9；发现本机 alimiter 联动压低右声道（见下） |
| N07 32/44.1/48/96k 普通 8s | linear/1 各（+13.35 dB） | -15.95 / -12.70 | -15.96 / -12.64~-12.65 | 384000；原始采样率记录；线性误差≤1.36e-8；非主频投影≤2.8e-10 |
| N07 44.1k 高 crest 12s | dynamic/5（+30.52 dB） | -16.04 / -1.47 | -16.04 / -1.35 | 原始 44100 → 规范 576000；完整解码/FFprobe 通过 |

**N06 立体声限制发现**：左右无串频（稳定窗右 440/11000 投影 ~1e-16~4.6e-10，左 1000 ~6.1e-10），但左突发触发限幅时右声道同步被联动压低（右稳定幅度 0.1208，全长相对理想缩放最大偏差 0.11785，突发窗 0.2 s 平均右 1000 幅度降至 0.1120）；是联动限幅动态副作用而非声道串扰，产品需显式报告/授权或另行验证所需链接策略。

## 动态授权、失败策略与产品集成建议

- **授权适用前提**：高 crest 动态模式改变响度动态（crest ~32–36→16.5 dB、LRA→0–0.1 LU、瞬时衰减~30–32 dB），必须作为用户可见、可单独授权的归一化/动态处理选项；线性 master 增益也需明确授权。不得以“master 不改 `Clip.volume`”绕过手改 `Clip.volume`/关键帧/fade/duck 的保护与一次性授权；按 `preflight/contract-proposal.md` 第4节的 `audio_gain_policy` 投影/候选/授权/CAS/undo 落地，并按 DU06 真实 Schema 对齐。目标与保护内容冲突、或用户不授权动态且线性不可行时，显式 `normalization_target_unmet`/请求授权，不消除刻意静音/fade、不改容差、不降级成功。
- **失败发布策略**：归一化未达门槛/到界必须 `normalization_target_unmet`，本次渲染不发布成功成片，保留原片、上次成功成片/历史与原始测量；不覆盖 old Artifact；普通未请求归一化导出不受阻。本次 12 向量全部通过（N04 为显式旁路），但脚本保留上述失败语义与全部尝试证据。
- **DU06 集成**：在冻结真实 Registry 上 typed master 归一化配置（目标/容差/algorithm_version/是否允许动态/store 参数版本/FFmpeg 版本缓存 key）；纳入受保护属性投影、精确 old/new digest、一次性授权、CAS/lease、undo/redo、候选 diff 列出所有受影响 Clip；Agent/提示/授权字段同步；UI 只给易懂的关闭/响度归一化/允许动态处理，预览不能精确复现时标低清近似；保护/拒绝分支留测试。
- **DU07 集成**：归一化放在完整最终混音后、AAC 封装前；流式/分块/单工作文件覆盖（不要像探针保留所有轮 WAV）；独立测 PCM + AAC 完整解码 + FFprobe（48k/2ch/AAC/duration）+ 样本数精确 + 非预期静音作为发布前条件；结果/Job/Artifact 保存每轮尝试、输入/输出 hash、`normalization_type` 原始测量 JSON、动态报告、算法/FFmpeg 版本、失败码；非有限值写 null+reason；`normalization_type` 字段只是 loudnorm 测量元数据（本批测量均输出 dynamic），不得当处理模式或线性证明；把 N01–N07 移植到真实 API/导出/权限/CAS/保护/回退回归；P2 legacy 坏配乐回退后对实际混音重测。R031/AT031 与真实试听/HC07 仍待产品流程，不得以本预研替代。

## 资源与限制

- 实测 probe-02：12 case 88.5 s；269 条命令（ffmpeg 218/ffprobe 49/git 2）；媒体 63 文件共 252,466,947 B（约 240.8 MiB），单 20 s WAV 最大 7,680,092 B，20 s AAC192k 约 0.47 MB。2 h 48k stereo float32 全长 PCM 为 2.7648 GB；若保留最多 6 轮临时文件约 16.6 GB，产品必须流式/覆盖/分块+配额+取消清理，不能照搬本脚本的 Python 全量数组分析器。
- 仅本机 FFmpeg 版本、仅公开合成公式音调/零信号、无真实媒体/听感；自适应 ceiling 下调与增益界失败路径本批成功向量未触发，仍待产品真实素材测试覆盖；无产品 API/UI/Agent/权限/发布实现，无独立 Reviewer 复测，无 HC07。
