# DU-03 真实 S2 prompt v2（结构失败，事实通过）

运行HEAD `ddac135f6caeb73751c7cb99652f0326f7f6a622`，产品代码 `8eff7bc8b162aa2d00839bac106c61ee26b71ba0`；API/Worker于14:47/14:48重启加载。项目 `04327faa-8675-4fe8-9bfa-82f042be4d00`；Job `a2e6e655b5024fa48417d6c0701657cb` / `f1489ef29ec746d98cceebdfe707d8b4`。

## 冻结与真实调用

- 两轮严格保持v2冻结goal、30秒、prompt=null、campus 1.0、collaborative、RenderOptions及公开素材。
- 两个 `analysis_meta` 均 `prompt_source=preset`、短hash `31b911a0a847fc18`，对应冻结完整SHA-256 `31b911a0a847fc18c57367fa0ce36b9105709b83583bcbc8adf2e02c07715637`。
- 第一轮15184 total tokens/108.492秒；第二轮15041/64.416秒，合计30225。两轮cached_tokens=0且应用cached=false，各一次真实Qwen；费用未知。
- 前两Asset ID/hash/storage保持不变，pickup新Asset `5002749890b64ca19bdb1c14380a9e7e`；旧Job superseded，revision 1→2。

## 事实核对

第二轮不再出现黄色环/锥体或夹取搬运幻觉：明确写红蓝圆环、黄色六边形目标底座及立柱，仅称机器人行驶/靠近，并保留夹取缺口和降级。venue国旗在7秒帧可见，属于0–7秒区间；pickup 8–16秒物体描述与抽帧一致，16–21秒从赛场转到17秒后的Field 2桌前检查及21秒中性人群，没有“人群抬头/观众反应”。

结果仍明确无颁奖/比分/名次，不虚构。第二轮summary时长为10+7+8+5=30秒；第一轮也写9+21+0=30秒。精确采访对白和具体声源未由AI听音签署，留待人工。

## 独立结论

Reviewer确认第一轮活动经过的source_ids为video_02，fallback明确缺口和降级，但action/purpose写的是现有活动，违反冻结的补拍动作/用途要求，S2V2-F1为高严重度结构失败。事实质量通过，另有两个低严重度镜头边界和措辞精度项。详见 `review.md`。

当前仅完成评估，未批准、未选段、未渲染；本v2与旧v1计划均禁止作为通过证据。必须冻结v3并完整重跑两轮，不随机重抽v2。
