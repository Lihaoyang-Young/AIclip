# 补充计划 01：保留 probe-01 的脚本簿记失败，补充旁路字段与证据快照后重跑

登记于 `probe-01` 完成后、`probe-02` 开始前。原 `measurement-plan.md`、阈值、算法、参数、输入公式与断言**全部不变**；`probe-01/` 原样保留为首次运行失败证据（脚本哈希 `94a0c7bacfd47d724b47d69bc8b725a02903be2351ac7559115280fc94c04675`，计划哈希 `690987e38815b67d9492c05dfe6b0a963339e2ab42659a9a229bc85b70e51fdd`）。

## probe-01 实际结果与首失败定位

`probe-01` 共 12 个 case，10 个 `passed_native_only`（N01/N02/N03/N05/N06/N07_32000/N07_44100/N07_48000/N07_96000/N07_44100_high_crest），2 个 failed（N04a_silence/N04b_below_gate）。两个 N04 的原始旁路处理、PCM 哈希相等、AAC 编码/完整解码/独立测量都已实际执行并落盘在 `probe-01/results.json`；失败原因仅为新探针脚本在 `bypass_silence_or_below_gate` 分支返回前遗漏设置 `state["attempts_used"] = 0`，导致向量断言访问该键时抛 `KeyError: 'attempts_used'`，**不是静音旁路算法或测量门槛失败**。保留该首失败，不把 `probe-01` 改写成全通过。

## 修复范围（仅脚本簿记/证据快照，不改算法或门槛）

1. 旁路分支在返回前显式写 `state["attempts_used"] = 0`（与初始 `attempts: []` 一致），仍保留 `target_met=false`、`normalization_status="silence_or_below_gate"` 及不施加增益/限幅的断言。
2. 运行目录额外保存所有 `measurement-plan-addendum*.md` 快照；`preregistration.json` 额外记录各补充计划 SHA-256。方便后续审计，不改变处理逻辑。
3. 用新 `--run-id probe-02` 重新执行同一 12 个公开合成向量；不覆盖 `probe-01`、不改既有 `preflight/` 或产品/共享文档。若后续再有脚本/参数变化，同样先补充计划并用新 run-id 保留首失败。
