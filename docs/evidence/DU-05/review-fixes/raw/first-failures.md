# DU-05 R1 修复首失败与原始日志索引（保留，不覆盖）

- `red-backend-1.txt`：首次运行新回归测试；7 failed/1 passed，其中部分为测试脚本本身期望/调用错误（E2借用1秒音频却写1.5秒源出点、E7/E8误把dict当Response等），以及真实缺陷信号。保留原样。
- `red-backend-2.txt`：修正部分测试脚本后仍 7 failed/1 passed；E2因测试源范围错误失败、E6因脚本过滤input_revision错误失败，其余E1/E5/E7/E8已指向产品缺陷。保留原样。
- `red-backend-3.txt`：清理测试脚本错误后的真实红测：**7 failed, 1 passed**（E1 stale/future 202；E2缺duration_us保护；E5竞态后仍waiting_approval；E6恢复不入历史/undo冲突；E7混合快照旧Timeline+new Job succeeded；E8 21 grants 422 validation_failed；E8 schema bound缺；E5取消子测试当时通过）。E6/E2/E5/E7/E8/E1缺陷以正式R1 ID保留。
- `red-frontend-1.txt`：前端红测 **2 failed, 1 passed**：E1 AgentAssistant发送旧workspace project revision 4而非父级最新7；E7不一致快照未被拒绝且无即时重同步（E8 21冲突前端原无硬cap作为守护通过）。
- `reviewer-repro-on-fix-1.txt`：修复过程中间版本（E6最初误选“恢复=独立可撤销事务”）运行正式Reviewer可分享脚本自检：E6仍`reproduces:true`（undo一次后字幕0/pending true/export 409），E7旧`timelines.current`暂停钩子不兼容新单快照reader而AssertionError（非产品缺陷复现）。据此改为历史rebase策略并保留初版失败日志。
- `reviewer-repro-on-fix-3.txt`：最终修复后正式Reviewer脚本自检：E1/E2/E5/E6/E8 `reproduces:false`，E3/E4 `passed:true`；E6 `undo_kinds:["manual"]`, `undo_cues:1`, `undo_pending:false`, `export_status:202`。
- `red-extra-1.txt` / `red-extra-2.txt`：最终补强回归时新增E2同批两命令+单步undo/单次消费测试与E5 dry-run中丢失租约fencing测试；首跑时新测试自身两处期望写错（未计入前置`add_clip`的manual栈项；误以为authorization响应内嵌history而应调用`/timeline/history`），修正测试后`green-backend-8.txt` **2 passed in 7.48s**；均未放宽产品断言。
- 修复后日志见`green-*.txt`、`postfix-*.txt`、`final-*.txt`、`final2-*.txt`；正式R1原件/原DU05 `review-r1/`、`review-r1-resumed/`、`implementation/`、`b136614/`均未改写。
