# DU-03 R2 新发现修复记录（Developer）

日期：2026-12-15。原独立R2 `review-r2.md` 未签通过；本文件不代替修复后的独立结论。

## R2-N1：旧waiting assessment与A→B→A

- 修复：新assessment实际创建时，同事务supersede旧 `assessment/selection/render` waiting Job；完全相同输入的活跃去重和原幂等键重放仍在创建前处理，不重复付费。
- 回归：A执行到waiting→B执行到waiting→新key回到A。旧A/B均cancelled/superseded，新A是新当前Job，利用既有缓存provider_calls=0；当前plan/goal均为A、revision=3，对话用户目标为A/B/A，总Provider调用2。
- 修复前原始输出：`raw/r2-new-findings-before-fix.txt` 中A回切返回旧Job/200，断言失败。

## R2-N2：替代评估pending窗口的旧批准

- 修复：existing approval除当前plan revision/hash外，还检查workflow generation；`workflow_stage=assess`表示替代评估尚未完成，直接409 stale_plan，不进入Job队列。
- 回归：同一用例分别覆盖replacement不执行（仍queued）和执行完成（新plan发布），两者都stale_plan且整个workspace前后完全一致。
- 修复前pending分支在上述日志返回idempotency_conflict；已发布分支通过，证明新增断言没有削弱原F7覆盖。

## 修复后实测

- 全量后端：**153 passed + 9 subtests，0 skipped**，135.89秒，`raw/pytest-after-r2-fixes.txt`。
- 完整真实E2E：**12 passed**，`raw/e2e-after-r2-fixes.txt`。
- 仍需同一Reviewer针对新修复提交复核R2-N1/N2及累计回归；真实Qwen/ASR和HC-03继续阻塞。
