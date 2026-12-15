# 真实 S2 prompt v5：第一轮 invalid_assessment

状态：**失败，未进入第二轮，未批准/渲染。** 项目 `ff407e32-6707-4137-b366-a6524cf98ece`，Job `4d6d5f6cbf3d436480d15b493b0cab78`。

真实Qwen一次，17022 total tokens，136.751秒；meta为preset/v5短hash `6d1da0965096de37`。实际费用未知。

原始JSON可解析且包含正确的30秒算式、0–9采访、混合节点补拍字段及无锥体误称；但结果节点 `source_ids=[]` 同时把“素材中无颁奖/比分...”写入非空evidence。`core/creation.py::parse_creation` 明确拒绝空引用携带证据，抛出“缺失素材不得虚构已拍画面或对白证据”，服务映射为invalid_assessment。

不修改解析器放行或改写模型响应。v6只明确纯缺口evidence必须为空，缺口说明仅放action/purpose/fallback；完整重跑两轮。原始响应/meta/事件/截图保存在raw。
