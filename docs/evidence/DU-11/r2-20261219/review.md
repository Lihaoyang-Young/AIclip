# DU11 独立复查与修复记录 · 2026-12-19

原目标 `13ec242dbf8eb176aeb75ec965920934dde3fad4` 未通过 R-11-2。以下结果针对包含本文的修复版本，未以旧 CI 代替新 CI。

| 发现 | 原行为 | 修复与独立复测 |
| --- | --- | --- |
| R2-01 · AT044/049 | Worker 读策略后关开关返回 200，仍提交一次 | 提交前在写事务内复查授权任务和开关。关闭先完成则 0 提交，提交先占用则策略保存返回 409，可在任务 ID 保存后再修改。网络调用不持有数据库写锁 |
| R2-02 · AT046/049 | 查询、对账均超时，舍弃后通用重试返回 201 并恢复候选 | 通用重试返回 409。专用对账读写检查任务归属与状态，保持 discarded |
| R2-03 · AT046/047 | 采用前并发编辑导致 409，候选已采用但无片段，重试和舍弃均失败 | 版本检查后在时间轴事务内记录采用意图与资产审核状态。冲突保留候选，刷新后重试 200 或舍弃；已有命令回执可安全重放 |
| R2-04 · AT049 | 提交后未持久化远端 ID 就取消并崩溃，恢复误报已取消 | 无法确认时标记 reconcile_required，提示人工核对账单，不自动重提，无 ID 的自动对账返回 409 |

原三个独立探针在旧版本全部失败。第四项在修复前三项后另行发现并复现。独立复测四项通过，仅覆盖上述问题，使用 FakeProvider。本轮没有调用付费服务。复现用例见 tests/p3/test_du11.py。

- python -m pytest -q tests/p3/test_du11.py tests/p3/test_du03_jobs.py tests/p3/test_du04_review_timeline.py 共 47 passed，1 条 TestClient 弃用警告。
- web 目录 npm run test:e2e -- du11.spec.ts 共 1 passed，模拟 Provider 和真实 FFmpeg。
- python scripts/export_openapi.py --check 通过，46 个路径。

[审核机记录](https://github.com/Lihaoyang-Young/AIclip/pull/30#issuecomment-7858952148) 来自旧提交。真实空镜、转场和片头片尾有采用记录，解释性画面仍未真实采用。图转视频和首尾帧受限。账单、用量条刷新、完整 R-11-2 和 HC-11 未签。新版本必须独立核对 CI 及受影响路径后再做最终结论。
