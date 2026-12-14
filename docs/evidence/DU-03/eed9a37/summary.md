# DU-03 真实验收阶段证据汇总（进行中）

状态：**真实 Qwen 已验证可调用；首次 S1 评估因节点契约失败，产品修复及验收工具R3-F1～F4均获独立 Reviewer 关闭；等待Worker加载修复后真实复跑。DU-03/HC-03未完成。**

- 产品修复：`5fd55debedc3a743bc1a382db78e266649b01ea3`。
- 验收工具修复：`eed9a3789abd070bce601a58fe5d1ce207a5dc50`；最终路径脱敏：`bb046b67054936c14097c36c4067625e6d8a346f`。
- 真实执行：一次S1 Qwen评估，14909 total tokens、64.528秒；invalid_assessment，无缓存/计划/ASR/Artifact。请求ID和实际费用未知。
- 回归：修复后全量156项+9子测试，0 skip；Reviewer另跑7项相关测试和3项Analyzer prompt测试。
- 原始输入为六个公开DVIDS冻结样例中的S1三段，SHA-256与 `../dc2358d/samples.md` 一致；证据不保存Key、Cookie、本地账号密码、Base64或整段媒体。

详见 `real-failure.md`、`review-r3.md`、`fix-r3.md`、`review-r3-closure.md` 与raw。下一步是Worker加载修复后重新执行真实S1页面闭环、独立媒体校验和S2两轮评估；全部AI门槛通过前不得进入HC-03。
