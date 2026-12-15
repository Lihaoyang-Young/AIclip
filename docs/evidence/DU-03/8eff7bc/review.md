# R4-RACE-1 关闭与同计划对照独立 Reviewer 结论

**R4-RACE-1：关闭。新具体发现：无。真实S2 v2可在API和Worker加载8eff7bc后执行。诊断性同计划对照：技术通过。DU/HC及未来S2事实质量未签。**

Reviewer `ses_d8aa6a497ffeFZPK39XnzctKXO` 读取0c4aba7→8eff7bc diff、实现、测试和原始媒体，无编辑/push、无Key或真实Provider。

## 原子事务复核

- callback确实在同一 `BEGIN IMMEDIATE` 内，位于幂等键、活跃input和项目active检查之后，CAS/state/Job insert之前。
- PlanService外部connection走同事务；独立调用仍自行开启事务。callback异常、陈旧revision、删除或唯一性失败会整体回滚conversation、revision和Job。
- Reviewer亲自运行新竞态1项：1 passed，1.91秒；相关原子/同键/cache/selection/retry/fencing共10项：10 passed，23.34秒。
- 独立脚本验证standalone conversation：首写1→2、同键重放不增长、stale expected=409、下一新键到3。
- prompt v2文本和完整SHA-256 `31b911a0a847fc18c57367fa0ce36b9105709b83583bcbc8adf2e02c07715637` 在8eff7bc保持不变。
- Developer全量159+9、前端28/build、E2E 12/12原始日志已读；Reviewer未冒称亲自重跑这些全量项目。

## 同计划对照独立实测

Reviewer对现有ignored输出独立执行FFprobe、完整解码、FFT和灰度检查：

- 获准EditPlan revision 2/hash及三段区间与DB payload_hash一致；原片和正式S1 baseline hash不变。DB仍只有原Artifact和4个Job，对照未新增Artifact/Job。
- music-fade：hash/大小/38.033333秒/1141帧/流规格/完整解码通过；320Hz为baseline的23.92倍，且为邻频最大值的10.49倍；两处接缝均黑帧，前后帧可见。
- missing-music：hash/大小/时长/帧数/完整解码通过，warning如实，effects为空。
- 对照明确subtitles=false、0模型/ASR/DB写入；不是浏览器或Artifact发布，不替代人工音画评价。missing+fade组合及损坏音乐组合仍归离线测试，不冒称真实对照。

## 下一步唯一技术条件

在原授权环境重启API和Worker到8eff7bc，使用新项目和运行目录执行完整S2 v2两轮；旧S2 revision 2继续禁止批准/渲染。新输出仍须逐帧事实审查，通过后才可进入HC准备。
