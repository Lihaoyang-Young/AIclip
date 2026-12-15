# DU-03 R1 修复记录（Developer）

日期：2026-12-15。原始独立审查为 `review.md`，结论退回修复。本文件是Developer修复说明，不冒充R2。

| 发现 | 修复 | 新增强制回归 |
| --- | --- | --- |
| F1 custom prompt未发送 | `Workspace.assess`/`AnalysisService.assess`共享显式prompt_override；cache material与实际Analyzer使用同一字符串 | 缓存语义用例除miss计数外，直接断言custom中文进入Provider payload；默认payload仍含逐项评估 |
| F2 selection过度失效 | CreationPlan序列化移除revision；selection target使用语义plan SHA-256而非plan ref；`Workspace.prepare_edit`实际prompt与cache material共用该语义内容 | 相同输入、仅fade、仅mode三组均完成第二次selection，cached=true、provider_calls=0，总Provider计数保持2 |
| F3批准删除残留 | 最终删除事务增加plan_approvals | 新测试先完成creation/cut两项批准和真实Artifact，再删除；所有关联表及media/artifact文件均清理 |
| F4旧waiting Job | 新assessment事务仅在实际创建新Job时取消旧selection/render waiting，写superseded事件；queued fencing和running历史保护仍保留 | 三组均断言旧selection cancelled/superseded，只有新selection waiting |
| F5上传孤儿 | AssetService增加过期媒体/上传暂存对账，Worker.recover调用；宽限期避免误删活跃上传或刚发布未提交文件 | 旧媒体/暂存删除，已提交Asset与近期文件保留，原片和下载不变 |
| F6取消误报 | Job终态为cancelled时统一error_code=cancelled、message=任务已取消，不传播底层internal_error | 服务层模拟FFmpeg底层错误仍得到明确取消；已有真实render取消无半成品结论保持 |
| F7旧批准碰撞 | existing approval先核对当前plan revision/hash；变化则409 stale_plan，不进入队列 | 新测试重放已批准旧creation，明确stale_plan且整个workspace前后相同 |

## 失败保留

- `raw/semantic-selection-before-f4.txt`：F2已修后三组selection缓存均命中，但旧Job仍waiting，准确隔离F4。
- `raw/stale-approval-before-fix.txt`：修复前复现Reviewer的idempotency_conflict，修复后stale_plan。
- F1/F2/F3/F5/F6另有Reviewer独立脚本复现，原文见 `review.md`；没有把测试删除或改宽。

## 修复后Developer实测

- 全量后端：**151 passed + 9 subtests，0 skipped**，131.85秒，见 `raw/pytest-after-r1-fixes.txt`。
- 完整真实E2E：**12 passed**，见 `raw/e2e-after-r1-fixes.txt`。
- R2须由同一独立Reviewer针对修复提交重新读取diff并复测，未运行/未通过前不得进入HC-03。
- 真实Qwen/ASR配置仍缺失；所有真实模型和创作质量验收继续阻塞。
