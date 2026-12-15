# DU-03 S2 默认评估 prompt v4（真实重跑前冻结）

冻结时间：2026-12-15 15:24（本机）；产品代码 `39bf3fe03ce653b5dff01bb58fd0b77c398e6698`。任何v4真实输出之前登记。v1/v2/v3失败保留，P3-AT013不放宽。

素材/order/hash、goal、30秒、prompt=null、campus 1.0、collaborative、RenderOptions、模型 `qwen3.8-omni-flash`、Schema、两轮流程和原子事务均不变。仅默认prompt追加；S1自定义不变。

- 版本：`du03-default-assessment-grounding-v4`
- 完整prompt/Skill/goal：`raw/prompt-v4-frozen.json`
- 完整SHA-256：`d439fb9167110a09ee9e71b1d453a8f946bd0ee3123be5612d1234c73e08f4db`
- Core短hash：`d439fb9167110a09`，来源必须preset。
- S1自定义完整hash仍为 `548a494a1a996766a5a1647efbffce1daf93cd26e858fca04d4a12f4f7cc32f7`。

v3原文后追加：

```text
若画面直接可见黄色六边形底座及竖直立柱/箭头柱，必须分别使用这些名称；不得称为黄色锥状标记或锥体，也不得把底座与立柱合并成锥状物体；无法确认时仅写黄色物体。每项证据描述必须停留在单一镜头内；人物采访在溶解或转场前结束，硬切只写切换，不得写成摇镜。没有明确字幕等直接身份证据时，一律写人群或人员；不得仅据外观写学生、观众或军人，穿迷彩服的人只能按其可见服装描述。
```

继续保留v1～v3全部约束。推动/接触只有直接可见才使用，且不得升级为夹取/搬运。第一轮混合节点补拍action/purpose/fallback语义不变。v4必须新项目/目录完整重跑两轮，独立核对原始输出和原片；不随机重抽v3。
