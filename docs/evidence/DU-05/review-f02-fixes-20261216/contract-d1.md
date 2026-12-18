# DU05-R2-F02 · D1 增量契约

基线 `4180285ed15f71de72684827aa22ce0e1317ad76`（产品`b8a51fd`）。
完整新独立R2不通过原件见`review-original.md`，F02原件见`finding-F02-original.md`。
原脚本仅改自身runtime根目录，`original-first-red.log`实跑exit1，raw首红已保留；
`pytest-first-red.log`保留7项新增强回归第一次输出，包括测试自身陈旧revision导出409。
不覆盖旧证据，不把原F01六例通过解释为E6整体关闭。

## 规范化关系（不新增字段/API/DDL）

- 当源字幕投影**实际创建一个新cue**，父视频`linked_group_id=null`时，在候选副本中给
  该视频和该新cue分配非空的专有联动组。ID由视频实例ID和Asset确定性派生，并避让
  该快照中所有已使用组，避免意外吸纳独立旧音频/字幕。不是把所有null当一组，也不按Asset/源区间推父。
- 原有非空组不改。null视频没有新cue（成功静音、无覆盖、已显式删除/手改的既有cue）则不改其组。
  其他所有Clip逐字段不变，特别是current-only替换主动保留的旧Asset独立音频、独立字幕、其他视频实例。
- 这只确立**新恢复字幕与其当前父实例**的关系，不撤销用户对旧源音频的解绑，不绑回旧组。
  后续显式linked move/trim/delete/reorder走已有命令引擎，作用域只含父视频及该组的字幕；
  current-only编辑仍不联动其他Clip，字幕手动改时仍按旧契约解除源联动。
- undo/redo历史投影共用同一路径，逐历史副本规范化；源/位置映射、缺覆盖pending及显式再恢复、
  缓存去重、手改/删除与undo、不可变快照/收据、CAS、授权失效、原子回滚、旧成片规则不变。

## 兼容与迁移

复用现有严格typed `TimelineClip.linked_group_id`（ObjectId|null），不往dict暗加关系字段，
公开Schema/OpenAPI/生成TS/数据库DDL不变，所有调用方继续消费同一字段。
恢复会写新的Timeline revision/历史副本；不批量重写已有不可变快照或已完成恢复的旧快照。
本候选不冒称修复先前已经产生孤儿字幕的持久数据；该旧数据需保持历史可查，不能猜测归属。
新恢复路径及其所有新历史回放由本次回归覆盖。跨版本回滚仍可解析现有Schema。
下游DU06（用户给定候选`c4460`及更新候选）必须显式整合本产品提交并累计回归，
不能只修DU05分支；本轮不写其他DU现场，由主会话协调同步与独立Review。

## 预先冻结验证

真实API：current-only替换形成null→恢复→linked move/trim/delete→undo/redo；
三null视频（重复同源同区间/不同Asset）、独立手写字幕、旧独立音频逐字段不变；
缺历史覆盖/再次恢复后手改字/改时/删除语义与撤销。
真FFmpeg完整解码、时长≤2帧、VTT≤1帧；移动字幕只能在1～1.9s，0.2s整帧应黑（max<5）、
1.2s蓝色；删除后无孤儿字幕，原音频0.1～0.8s PCM RMSE<0.0002且RMS>0.05。
全部原F01/DU05/旧恢复、根默认短独立目录、web check/OpenAPI/generated/docs/官方累计E2E。
长根141红仍未关闭；不抢其他storage/database/proxy修复。R2及HC/正式付费模型未通过。
