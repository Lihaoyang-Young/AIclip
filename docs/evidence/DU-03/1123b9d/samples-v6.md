# DU-03 S2 默认评估 prompt v6（真实重跑前冻结）

冻结时间：2026-12-15 15:55（本机）；产品 `1123b9d4f60283627730a9dde4320b90731c4e45`。任何v6真实输出之前登记。旧版本失败和验收标准不变。

所有素材/goal/30秒/prompt=null/Skill/mode/RenderOptions/模型/Schema/事务不变。仅默认prompt追加；S1 custom不变。

- 版本：`du03-default-assessment-grounding-v6`
- 完整文本：`raw/prompt-v6-frozen.json`
- 完整SHA-256：`8e77540d8a6c8bcac5ff3957d7f5d02441c0ce02895aff1f9b126617aec19f31`
- Core短hash：`8e77540d8a6c8bca`，来源preset。
- S1 custom hash仍为 `548a494a1a996766a5a1647efbffce1daf93cd26e858fca04d4a12f4f7cc32f7`。

v5原文后追加：

```text
纯缺口（source_ids=[]）的evidence必须为空字符串，不得把‘素材中无…’等缺口说明写入evidence；缺口说明只能写入action、purpose、fallback。混合节点保留source_ids时，evidence只写这些素材实际可见或可听的内容。
```

不修改parse_creation，不把v5拒绝响应改写为通过。v6须在新项目/目录完整重跑两轮并独立审查。
