# DU07 有界归一化独立 DSP 审查摘要（方案可作参考 / 有剩余风险）

**结论：方案可作参考，有剩余风险；不是 DU07 技术通过，不是 R031/AT031/HC07 通过，不是产品可部署证明。** 只写 `docs/evidence/DU-07/normalization-review/` 与 `runtime/du07-normalization-review/`；未改被审 `preflight/`、`normalization-probe/`、产品、测试、共享文档；未提交/push；无网络/私有媒体。

## 审查产物
- [measurement-plan.md](measurement-plan.md)（首次新向量前预登记，固定门槛未弱化）+ [measurement-plan-addendum-01.md](measurement-plan-addendum-01.md)（run-01 后登记脚本缺陷与修正压力向量，保留 run-01）
- [review_probe.py](review_probe.py)（独立脚本；只读加载被审 native 函数到临时审查根目录并独立复测）
- [audit-probe-02.json](audit-probe-02.json)：probe-02 12 case / 63 媒体 / 25 attempt 全量只读审计结果
- `run-01/`（保留首轮失败：审查脚本审计/统计缺陷、R01/R02 向量设计未触发 limiter、R03 触发 FFmpeg 自动探测异常）
- `run-02/`（补丁后完整一轮，12 向量无脚本异常；原始 `commands.log/jsonl`、`audit-commands.log/jsonl`、stdout/stderr、媒体清单、`review-results.json`、`unmet-vectors-independent-recheck.json`）
- [report.md](report.md)（详细风险/实值/修复建议）、[commands.log](commands.log)

## 主要结论
1. **probe-02 真实性审计通过**：严格 JSON 无 NaN/Infinity；63 媒体哈希全匹配；25 attempt 参数/边界全合法；独立 loudnorm 重测 `input_*` 与报告一致（差值 ≤0.02）；N02 对齐 1.41e-8/最小 RMS 0.04151/最大衰减 30.569 dB/26634 样本/40 块重算一致；N04 旁路哈希不变且 AAC 未放大；N05 线性误差 8.26e-9、刻意静音 0；N06 串漏 ≤1.07e-9、确认联动衰减 0.11785；N07b 576000 样本一致；269 命令/68.69 s/252,466,947 B 与报告一致。未发现目标字段冒充实测；`normalization_type` 全为 `"dynamic"` 只是测量元数据。
2. **已复测的边界/失败路径**：run-02 真实触发 ceiling 下调（-2.0→-2.5→-3.0）、`limiter_ceiling_floor_reached`（R02b 3 轮安全失败）、`gain_bound_reached_or_no_change` 上界 +36（R03b 2 轮）与下界 -24（R04 2 轮）、`max_attempts_exhausted`（R01b/R07 6 轮安全失败）、第 6 轮成功（R10 PCM/AAC -16.06、TP -1.65/-1.72）；失败均 `target_met=false`、无 final_output/成功文件。单侧右声道 PCM/AAC 精确 0（R08）；反相 AAC TP -1.79（R09）；0.5 s/1 s 线性达标（R06b/c）；R07 失败尝试 PCM 刻意静音精确 0、fade 单调保留。
3. **确定风险（详见 report.md）**：
   - **NR-01 高（产品策略未实现）**：native `normalize_vector` 无动态授权参数/拒绝分支；R05 无许可仍执行 5 轮动态并应用 limiter 达标，不能判“无动态许可安全失败”。
   - **NR-02 中**：run-01 R03 合法中间 WAV 被 FFmpeg 自动探测误判 mpegts（wav 99 vs mpegts 100，exit 3753488571），异常停在 `not_started` 未转显式失败；`ffprobe -f wav` 正常。需显式 demuxer/异常治理。
   - **NR-03 中**：R01b 6 kHz 相位对齐突发触发 ceiling 降至 -3.0 后响度平台（attempt3–6 PCM I 恒 -18.05、TP 恒 -1.60，gain 仍涨 4.25→10.4）耗尽 6 轮失败；无进展检测。
   - **NR-04 中**：R02b 12 kHz fs/4 45° 突发 ceiling 降 1 dB PCM TP 仍 -0.14/-0.17/-0.12 超 -1.4，`limiter_ceiling_floor_reached` 安全失败；sample-peak ceiling 不能保证高频 true peak。
   - **NR-05 中**：R06a 0.25 s 可听 1 kHz（peak -6.02 dBFS）因 loudnorm `input_i=-inf` 被标 `silence_or_below_gate` 旁路；AAC 仍有 rms 0.354/peak 0.512；需区分太短不可测与真静音/低 gate，不得当归一化成功。
   - **NR-06 中**：R07 7 s fade+刻意静音高 crest 动态 6 轮未达目标（末轮 PCM -16.58，差 0.58 LU）安全失败；静音/fade 保留但目标不保证。
   - **NR-07 中**：2 h 未运行；全量 Python 数组/逐样本循环（N02 20 s 动态重算 0.559 s，外推约 201 s/轮仅该段）、6 轮全留 PCM 16.59 GB 不能直接产品化，需流式/覆盖/配额/取消。
   - **NR-08 低**：filter 省略显式 `asc=0`（本机默认 false 等价）；`normalization_type` 误读风险。
4. **未复现/未运行**：AAC TP 超标未复现（最接近 N07b -1.35、N03 -1.41）；linear TP 超界→切动态未触发；产品权限/UI/发布回滚/CAS/取消/2 h/真实媒体听感/HC07/独立 Reviewer 均未运行或未实现；原 V12 失败（-26.69/-26.70 LUFS）与 probe-01 失败保留未动。

**总评：方案可作参考，有剩余风险。** 产品 Developer 需按 report.md 修复/实现授权门、格式/异常治理、真峰值/平台/短音频/资源策略，并走真实产品与独立 Reviewer 流程。
