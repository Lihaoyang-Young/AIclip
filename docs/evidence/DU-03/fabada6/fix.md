# DU-03 prompt v3 修复记录

目标产品：`fabada632118f307f397fa35af488212cad5e12b`。仅 `server/analysis.py` 默认prompt常量和工作流断言变化；原子事务、来源标签、模型/Skill/Schema/API不变。

- S2V2-F1：明确纯缺口和混合节点的action只写补拍动作、purpose只写补拍用途、fallback写现有素材降级；现有动作/用途不得占用补拍字段。
- S2V2-F2：证据区间按真实镜头切换收紧，不跨相邻不支持镜头。
- S2V2-F3：形状不确定时用中性物体名，不猜盘/锥；排队区不推断赛前/后，身份只用直接证据。

新增断言在v2代码实际失败于缺少“混合节点”，见 `raw/prompt-v3-before.txt`。v3后默认/自定义/缓存/原子竞态定向4项通过；全量后端159项+9子测试、0 skip，161.06秒；前端28项/typecheck/build通过。当前E2E见raw。

prompt约束不是输出质量保证。独立预审已通过，见 `review.md`；真实v3尚未运行，须重启API/Worker后再完整重跑两轮。
