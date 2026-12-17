# 补充计划 01：保留 run-01，修复审查脚本审计/统计错误并登记修正后的压力向量

登记于 `run-01/` 完成后、`run-02/` 开始前。原 `measurement-plan.md`、固定目标/容差/参数界（PCM I ±0.3、AAC I ±0.5、PCM TP≤-1.4、AAC TP≤-1.0、-16.0 LUFS、6 次、增益[-24,+36]、ceiling[-3.0,-1.5] 等）**全部不变**；`run-01/` 及其 raw 日志/JSON/媒体原样保留为首轮证据，不覆盖、不改写、不删除失败。

## 1. run-01 已观察到的事实（保留，不作为产品通过/失败定论）

- **审查脚本自身错误（非被审方案行为）**：`audit_probe02` 调用 `independent_eval(..., expected_samples=None)` 时对 `None / SR` 抛 `TypeError`，导致 `audit-probe-02.json` 仅记录该 traceback，未能输出 probe-02 审计结论；`check_r08` 把 `stats(al, ar)` 的双声道联合峰值/ RMS 误标为右声道（实际右声道 `aac_right_max_abs=0.0`）。修复这两处脚本缺陷后重跑。
- **向量设计问题（非被审方案缺陷）**：R01/R02 原 20 ms 突发/1 s 占空比过高，实测输入 I=-11.65 LUFS、input_tp=-1.22/-1.12，需求增益 -4.35 dB，方案合法选择 `linear_gain` 一次达标（PCM TP -5.57/-5.47，AAC TP -5.63/-5.94），未进入限幅器/ceiling 分支。保留 run-01 原结果；用新低占空比高 crest 向量 R01b/R02b 重测 ceiling 下调/下限失败路径。
- **R03 原向量触发真实健壮性问题（保留为发现）**：4 s 1 kHz 幅度 0.001 在 native `normalize_vector` 第 1 轮渲染有效 4 s WAV 后，`decode_stereo` 对该 WAV 调用 FFmpeg 自动探测失败（`ffmpeg/ffprobe` 把含特定周期字节的合法 WAV 误判为 mpegts，exit 3753488571；`ffprobe -f wav` 可正常读），异常在 `normalize_vector` 内未转为 `normalization_target_unmet`，导致该向量停在 `not_started`。保留 run-01 首失败；R03b 改用 997 Hz 幅度 0.001 以继续测试 +36 dB 增益上界失败路径。
- **run-01 其它已实际触发的路径**：R04 下界增益安全失败（2 轮，gain=-24，unmet）；R05 无动态授权接口仍进入动态并达标（产品策略未实现）；R06a 0.25 s 可听音频 `input_i=-inf` 被旁路为 `silence_or_below_gate`（R06b 0.5 s 与 R06c 1 s 线性达标）；R07 fade+静音高 crest 在 6 轮后 `max_attempts_exhausted` 安全失败（PCM -16.58，unmet）；R08 单侧在修复统计后复测；R09 反相达标；R10 第 6 轮达标（验证 6 次上限内成功路径）。

## 2. 补丁范围（仅审查脚本与新 run-id，不改被审脚本/既有证据）

1. `independent_eval` 支持 `expected_samples=None`（审计 probe-02 时跳过期望样本比较，独立样本数另与报告值逐项对照）；`check_r08` 改为按单声道分别计算 AAC 右声道峰值/RMS，并保留 `aac_right_max_abs`。
2. `check_r07` 对失败/未达标尝试额外独立解码**最后一轮 attempt PCM**，检查刻意静音窗/淡入淡出窗/保持段是否被保留（只记录与检查，不改门槛）。
3. 向量 R01b/R02b/R03b 预登记如下（同固定门槛、同算法实现；只是换压力输入以真正到达目标分支）：
   - **R01b_ceiling_drop_recover**：8 s 双声道相同 `0.005*sin(2*PI*440*t)+0.8*sin(2*PI*6000*t+1.1780972450961724)*gte(mod(t,2),1)*lt(mod(t,2),1.005)`（每 2 s 一次 5 ms 突发，6 kHz 最坏采样相位）；384000 样本。预期输入 I 较低、线性不可行 → 动态限幅；6 kHz 采样间峰值约 +0.69 dB（加门边瞬态峰值），预期 ceiling 从 -2.0 下调（至少到 -2.5；若到 -3.0 后达标也记录）并在 ≤6 轮内按固定门槛达标；断言同 R01：固定门槛、attempts≤6、出现 ceiling≤-2.5、ceiling 只在 [-3.0,-1.5] 按 0.5 降、约束全满足。
   - **R02b_ceiling_floor_fail**：8 s 双声道相同 `0.005*sin(2*PI*440*t)+0.8*sin(2*PI*12000*t+0.7853981633974483)*gte(mod(t,2),1)*lt(mod(t,2),1.005)`（每 2 s 一次 5 ms 突发，fs/4 45° 相位）；384000 样本。预期动态限幅下 PCM TP 持续超 -1.4，ceiling 逐轮降至 -3.0 后触发 `limiter_ceiling_floor_reached`（或 `max_attempts_exhausted` 如发生），`normalization_target_unmet`、`target_met=false`、无 `final_output`/成功文件；断言同 R02。
   - **R03b_gain_upper_fail**：4 s 双声道相同 `0.001*sin(2*PI*997*t)`（峰值约 -60 dBFS，I 约 -60.5 LUFS，需求增益约 +44.5 dB > +36）；192000 样本。预期安全失败 `gain_bound_reached_or_no_change`、末轮累计增益=+36、全部增益≤36、unmet、无 `final_output`；断言同 R03。若再遇 FFmpeg 自动探测异常，同样保留并记录，不改用替身。
4. 其余向量 R04/R05/R06a/R06b/R06c/R07/R08/R09/R10 沿用原公式/断言；使用新 `--run-id run-02` 重跑审查脚本。

## 3. 边界声明

不改变原测量门槛/容差/参数界；不把 run-01 或 run-02 的结果当作 R031/AT031 或 DU07 技术通过；不修改被审 `normalization-probe/` 与产品/测试/共享文档；不提交/push。
