# prompt v3 真实重跑前独立 Reviewer 结论

**发现：无。v3语义、冻结完整性、S1自定义不变和范围不变均通过。API/Worker加载fabada6后可执行完整真实S2 v3；不提前签输出、DU或HC。**

Reviewer `ses_d8aa6a497ffeFZPK39XnzctKXO`；产品 `fabada632118f307f397fa35af488212cad5e12b`，冻结HEAD `d9c8ea0de9ec9b660c59e0acd188355470aecdd5`。未编辑/push、未读Key、未调用真实Provider。

- 独立重建prompt与 `raw/prompt-v3-frozen.json` 完全一致；完整SHA-256 `9787f3f0e4bb62412605da486232314d9a7e8e43758c1926bea85b0624590679`，Core前缀 `9787f3f0e4bb6241`。v3恰为v2原文加登记段落，冻结时无v3真实输出。
- F1关闭：纯缺口和混合节点均要求action只写补拍动作、purpose只写补拍用途、fallback写现有素材降级，source_ids/evidence可描述可用素材；禁止现有动作/用途占用补拍字段。
- F2/F3已处理：按实际镜头切换收紧；形状不确定用中性词，排队区不猜赛前/后，身份只用直接证据。v2全部事实/时长/结果约束原样保留。
- 仅默认prompt和一项断言变化；模型、Skill、Schema、API、cache和原子行为不变。S1自定义hash仍为 `548a494a1a996766a5a1647efbffce1daf93cd26e858fca04d4a12f4f7cc32f7`。
- Reviewer亲自用本地Provider运行4项目标测试：4 passed，16.84秒。Developer旧失败、定向4、全量159+9、前端28/build、E2E12/12原始日志均已读，未冒称亲自全量重跑。

后续须新项目/目录、两轮完整运行，核对每轮preset/hash、真实用量、稳定ID、miss/supersede、补拍绑定及结构/事实。旧v1/v2继续禁止批准/渲染。
