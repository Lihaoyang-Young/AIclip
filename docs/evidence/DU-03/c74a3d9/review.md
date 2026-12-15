# DU-03 真实 S2 独立 Reviewer 结论

**结构验证：通过。事实质量/未虚构证据：不通过（P3-AT013阻断）。当前S2 revision 2不得批准、渲染或作为通过证据；不得进入HC-03。**

Reviewer为同一独立会话 `ses_d8aa6a497ffeFZPK39XnzctKXO`，官方Flash max。目标 `c74a3d92adc9a5f4b3a6b42775e0f050c70e73f2`，读取保存的JSON/meta/raw/Provider事件/UI截图和原片帧，并对公开03-pickup在2/4/8/10/12/14/15/18/19/21/22秒追加本地抽帧。未编辑/push、未读Key、未调用真实Provider。

## S2-F1 高：虚构“黄色环与锥体”作为补拍覆盖证据

位置：after-analysis-response、s2-after-pickup及s2-summary的 `steps[1].evidence`，UI `02-s2-after-pickup.png`。

原文称机器人“接触、搬运黄色环与锥体”。原片多个时间点实际为红/蓝空心圆环、黄色六边形mobile-goal底座及黄色立柱/箭头柱，机器人行驶并围绕这些目标/圆环活动；没有黄色环或锥体。实际操作近景存在，但用于证明缺口已覆盖的具体物体/动作证据发生事实幻觉，直接违反S2/P3-AT013“不能把未拍内容写成真实素材证据”。

因此本轮是**事实质量失败尝试**，不是通过。不得只看source_ids绑定或结构性“video_03已覆盖”签通过。

## S2-F2 低：其他术语/过度具体描述

- 第一轮把红蓝空心圆环称为圆盘，颜色/物体存在正确但术语不精确。
- 第二轮收尾“随后人群抬头望向场馆”未被抽帧清楚支持；Field 2 Queuing和桌前机器人检查可见。
- 精确采访对白和电机/碰撞声未在本轮纯产物审查中听音或ASR核实；不宣称这些未核项通过，也不无依据判伪造。

注意：这是Reviewer编号的S2-F2；Developer另登记的默认 `prompt_source=custom` 元数据问题仍是单独低风险项。

## 结构通过详情

- 两轮30秒、prompt=null、campus、collaborative、RenderOptions一致，模型/prompt hash一致，仅新增video_03。
- interview/venue的Asset ID、完整hash、大小和storage key保持不变；pickup为新ID/hash/key，source_range 33367–23023000us。
- 两个真实Provider调用及usage完整；第一轮16238、第二轮15671 total tokens；changed-media cached=false；旧Job superseded，仅新Job waiting；revision 1→2。
- 第一轮清楚表达操作特写缺口及action/purpose/fallback，也没有虚构颁奖/比分；第二轮绑定video_03并改变覆盖，结果仍诚实降级为queuing/check，不虚构获胜者/分数。

## 后续必须执行

1. 保留本轮失败，不批准/渲染当前S2 revision 2。
2. Worker可用后按相同冻结素材、goal、null prompt、campus、30秒、collaborative和RenderOptions重跑；新证据须准确描述红蓝圆环、黄色目标底座/立柱和机器人动作，并保持无结果镜头的事实。
3. 若为改善grounding修改prompt/Skill/参数，必须先登记新的冻结版本和diff，再完整重跑两轮；不得静默调参后归功于补拍。
4. 修正后的证据须对照原片人工/AI核查，再考虑批准/导出。真实ASR、S1成片、修正后的S2和HC-03均未完成。
