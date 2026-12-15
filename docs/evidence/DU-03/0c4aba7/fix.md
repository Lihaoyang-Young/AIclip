# DU-03 prompt v2 与低风险修复

目标代码：`0c4aba7339dafe7d09367169be2a53963fc34ddb`。仅修改 `server/analysis.py`、`core/analyzer.py` 和工作流测试；无外部API/Schema、模型、Skill或RenderOptions变化。

## 修复映射

- S2-F1/S2-02-F1及Reviewer六类约束：只给默认评估prompt追加 `_ASSESSMENT_GROUNDING`，完整prompt进入既有cache material，旧默认结果自然miss；自定义prompt字节不变。
- 默认来源误报：Core `analyze` 新增可选内部 `prompt_source`；服务端按原始Job输入标 `custom/preset`，selection始终标服务端preset。不会改写模型响应，不借标签修复冒称S2通过。
- S1-F1：同幂等键旧Job检查之后、写conversation之前，增加活跃同输入Job查询；新幂等键重放不再增加revision/对话。已完成旧Job不匹配，仍可新建缓存Job。数据库原有并发Job唯一约束不变。

## 修复前后实测

新增测试先在旧代码执行：自定义来源1项通过；默认grounding/来源及活跃重放2项失败。初次重放复现还因测试沿用旧expected_revision得到409，修正为浏览器实际使用的最新revision后，旧代码准确复现200但project_revision 4→5。原始失败分别保存在 `regression-before-initial.txt` 和 `replay-before.txt`，未删除或放宽断言。

修复后定向3/3通过；全量后端158项+9子测试、0 skip，167.89秒；前端类型检查、28/28及build通过。元数据断言分别为：自定义assessment=`custom`；默认assessment=`preset`；服务端selection=`preset`。

## 边界

prompt约束不是事实质量保证，必须用v2重新执行两轮真实S2并逐帧审查。当前尚未重启真实Worker，尚未进行v2真实调用；HC-03未进入。
