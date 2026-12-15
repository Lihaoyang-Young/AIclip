# DU-03 S2 默认评估 prompt v5（真实重跑前冻结）

冻结时间：2026-12-15 15:41（本机）；产品 `027f4d5304aae661da647455eb96c607944e0455`。任何v5真实输出之前登记。旧版本失败和验收标准均保留。

素材/order/hash、goal、30秒、prompt=null、campus 1.0、collaborative、RenderOptions、模型、Schema、两轮及原子事务不变。仅默认prompt追加；S1 custom不变。

- 版本：`du03-default-assessment-grounding-v5`
- 完整文本：`raw/prompt-v5-frozen.json`
- 完整SHA-256：`6d1da0965096de37809538eeb40d6b3556451f6f8562abe6c5991b472e12abb1`
- Core短hash：`6d1da0965096de37`，来源preset。
- S1 custom hash：`548a494a1a996766a5a1647efbffce1daf93cd26e858fca04d4a12f4f7cc32f7`（不变）。

v4原文后追加：

```text
每一轮（包括只含现有素材的第一轮）的summary都必须以‘时长算式：’明确列出各节点建议秒数并相加等于目标秒数；evidence时间区间不能替代该算式。任何颜色都不得凭局部形状或颜色猜测锥体；除非能直接辨认完整圆锥形物体，否则不得使用锥体或锥状。红圆环堆叠在黄色底座上仍是红圆环，不得写成橙色锥体；橙色电缆或电源设备不是赛场锥体。若采访约9.4秒开始溶解，使用0–9秒或更短，不得写0–12秒；其他镜头同样在切点前结束。人群仅站立时不得写观看、围观或观众反应。
```

每轮summary和各step时长、混合缺口字段、所有既有事实/结果规则均须满足。v5在新项目/目录完整重跑两轮并独立审查，不随机重抽v4。
