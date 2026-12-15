# DU-03 活跃不同新键竞态原子化修复

目标代码：`8eff7bc8b162aa2d00839bac106c61ee26b71ba0`。承接Reviewer R4-RACE-1；不改变prompt v2、模型、缓存material或外部API/Schema。

## 根因与修复

0c4aba7在独立读事务中查活跃Job，然后分别写conversation和创建Job。两个全新幂等键的首次同时请求可都查不到活跃Job，后一个因revision冲突得到409。Job唯一性未失守，但用户体验和对话原子性不足。

现改为：

1. `JobService.create` 新增仅内部使用的 `before_create` 回调；同一 `BEGIN IMMEDIATE` 内先完成原幂等键/活跃input去重，再执行回调和CAS/state。
2. assessment回调调用 `PlanService.record_conversation(..., connection=...)`；对话与Job/state在同一事务提交或回滚。
3. PlanService保留原独立事务入口，其他调用方不变；已完成同输入仍不匹配活跃Job，因此缓存新建语义不变。
4. 不使用sleep、重试掩盖或事后修补revision。

## 修复前后证据

- 新回归在两个旧调用写conversation前设置barrier，旧代码实际 `[201,409]`，见 `raw/fresh-key-race-before-atomic.txt`。
- 修复后另在两个 `JobService.create` 入口设置barrier，确保两个请求都尚未创建Job；SQLite串行化后预期 `[200,201]`、同Job ID、一份conversation文档/两条消息、0 Provider调用。
- 定向工作流4/4通过；竞态用例连续3轮均通过，见raw。
- 全量后端 **159 passed +9 subtests，0 skipped**，160.46秒；前端类型检查、28/28和build通过。

同一Reviewer已关闭R4-RACE-1且无新增具体缺陷，详见 `review.md`。v2真实S2尚未执行，HC-03未签。
