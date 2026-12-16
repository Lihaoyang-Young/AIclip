# DU05 既有修复集成

## 固定范围

- F02父提交：bfa5df14779224e3b2d897118943b1c982935745（产品6812971）。
- Storage父提交：3f6494e521915cc5d7d3f8988b8a555f6d24d83e（产品f40b7c6）。
- 集成产品：8aa820590d133274ed028ef796a6d2929dbbf1bd。
- 隔离分支：feat/phase3-du05-integrated-20261216。

两分支自动三方合并，无冲突。实际git diff核对：timeline/timeline_recovery/timeline_subtitles、两份F01/F02正式测试及全部web与F02父提交完全相同；core与Storage/database/assets/artifacts/timeline_render及三份storage正式测试与Storage父提交完全相同。未新增产品代码或功能，未修改原分支或独立Reviewer固定目标。

Storage独立证据提交d5f40a18be8f2b0408117d986c15e0c8c9cd4e31：原SR-STOR-01/02及LP01～04在Windows产品范围关闭，新增Low SR-CALLER-01（prefixed cwd下relative metadata临时路径）保留，未擅自签关闭。F02新独立复审在另一隔离分支执行，尚待结论。

远端main 2d94641包含DU04/DU09新合并与workspace快照修复，已核对但此集成未采用；后续正式整合main必须保留这些变化并回归，不修改DU09现场、不把PR合并视为HC通过。

## 验证状态

单次集成累计根回归已完成：**337 passed / 3 skipped / 9 subtests passed，1 warning，pytest 696.47s，wall 698.124s，exit0**。当前系统默认TEMP/TMP均为`C:\Users\lpp\AppData\Local\Temp`，不缩短root、不修改断言。实际命令/环境/HEAD、退出码、耗时和JUnit见`root-default-01.{log,json,xml}`。JUnit 349 = 340 case nodes + 9 subtests，0 errors/0 failures，不能误算为349独立case。

三个skip为Windows directory symlink权限WinError1314两项、POSIX host一项；未绕过权限或改成通过。warning为现有Starlette TestClient弃用警告，不新增依赖修复无关事项。结束后git diff核对core/server/tests/web/contracts与8aa8205仍完全一致，未在测试中改源码。

下一步仅独立集成差异/交叉路径定向复核，不重复全量矩阵。前端产品及web正式测试与F02父提交字节一致，既有Developer web check81/full E2E20与独立F02最小GUI1项作为有来源的父候选证据，不冒称本集成重新执行。

本轮不重复三根矩阵、不增加功能/依赖、不修范围外Low、不调用真实付费Qwen/ASR。正式模型、GUI、人类HC及未运行平台条件不由本次集成通过代替。
