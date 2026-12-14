# DU-03 独立 Reviewer R1 记录

状态：**退回修复；离线 R1 未通过**。R2、真实模型验收和 HC-03 均未通过/未执行。

- 独立上下文：官方 `deepseek/deepseek-flash#max`，会话 `ses_d8aa6a497ffeFZPK39XnzctKXO`。
- 基线/目标：`dc2358d79506c831b2f81ef4aa9c48450ee8fb6f` → `bc7ca84c40c612651ae60b1da8377e414ca59e66`。
- Reviewer 阅读正式 PRD/ACCEPTANCE/ARCHITECTURE、任务书、基线到目标 diff、测试断言、DU-03 四个既有证据目录与 DU-02 HC 边界；未只读 Developer 总结。
- 未改仓库文件、未读 `.env`/Key、未 push、未调用真实 Qwen/ASR。目标提交工作区保持干净。

## 亲自复测

| 项目 | Reviewer 实测 | 原始输出 |
| --- | --- | --- |
| 全量 Python | **145 passed + 9 subtests，0 skipped**，167.44 秒 | `raw/pytest.txt` |
| 前端 | 类型检查、**28/28**、生产构建通过 | `raw/web-check.txt` |
| 真实 E2E | **12 passed**，Chromium + FastAPI + 独立产品 Worker + FFmpeg + 本地 Provider | `raw/e2e.txt` |
| 文档/依赖/契约 | 54历史blob、62需求/用例、14DU、657链接通过；pip check无冲突；OpenAPI及生成TS精确一致 | Reviewer 终端记录 |

实际媒体抽查不是只看 JSON：

- 字幕输出1秒，H.264/yuv420p 720p30、AAC 48k立体声；0.25/0.50秒各约1986个近白像素，0.05/0.20/0.75/0.80秒为0；VTT为 `00:00:00.250 --> 00:00:00.750\nMapped dialogue`。
- 配乐输出2秒，330Hz/1000Hz FFT约27.79M/122.79M，比例0.2263；原声保留。
- 0.25秒短配乐循环且关原声：320Hz第一/第二秒约13.890M/13.899M，1000Hz残留87，证明循环和静音。
- 淡黑接缝帧23～36中心值从253对称降至0再升至253；总时长仍2秒。

以上均为合成媒体+离线Provider，不替代真实模型或创作质量验收。

## 发现与阻断

| ID | 严重度 | 位置/实际复现 | 影响 | 修复/复查 |
| --- | --- | --- | --- | --- |
| R03-F1 | 高 | `AnalysisService.assess`/`Workspace.assess`：custom prompt只进入cache material；Reviewer在实际Provider payload检查 `CUSTOM_MARKER_98765=False`，模型仍收到默认prompt | P3-R008/AT008；不同prompt可付费却输入相同 | 待修复 |
| R03-F2 | 高 | 相同评估命中后creation revision 1→2，后续selection仍 `cached=False`，Provider 2→3；selection键包含revision和plan ref | P3-R006/AT006；无谓模型调用 | 待修复 |
| R03-F3 | 高 | 完整项目有2条批准后删除返回204，其它资源为0但 `plan_approvals=2`；既有删除测试没有先产生批准 | P3-R005/AT005；删除残留 | 待修复 |
| R03-F4 | 中 | 新评估后旧selection仍为waiting_approval；新selection完成后存在两个waiting | P3-R012；旧工作流未主动失效、活跃计数污染 | 待修复 |
| R03-F5 | 中 | `Worker.recover()` 后模拟的 `media/<project>/deadbeef.mp4` 和 `work/uploads/deadbeef.upload` 均仍存在 | 上传崩溃孤儿不可恢复、磁盘泄漏 | 待修复 |
| R03-F6 | 低 | 真实render取消最终status=cancelled但error_code=internal_error、message为“执行失败”；无半成品发布是正确的 | AT015；用户取消被误导为内部失败 | 待修复 |
| R03-F7 | 低 | 已存在旧批准在新计划后重放，返回下游 `idempotency_conflict`；existing-approval分支未先校验当前stage/ref/CAS | AT012；陈旧批准语义依赖偶然碰撞 | 待修复 |

## 已通过但未覆盖为真实验收的范围

Reviewer确认离线S2缺口/补拍、虚构证据拒绝、稳定Asset/hash/storage、video_03绑定和UI入口存在；未运行专门Chromium S2。自定义prompt因F1不算真实可用。真实Qwen/ASR新配置仍缺失，AT006真实计数、AT008真实S1、AT009真实ASR、AT010人工音画、AT012/013真实结果均阻塞。

## 结论

**R1不通过，Developer回本DU修复。** 需要保留上述复现，补相应正向/负向测试并针对修复后的同一提交复审。R2未签，HC-03不得进入；本记录不允许宣称DU-03或第三阶段完成。
