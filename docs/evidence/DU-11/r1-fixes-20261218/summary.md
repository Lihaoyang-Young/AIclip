# DU11 R1 修复暂停记录

状态：**Reviewer R1 的 5 项发现已完成 Developer 修复和定向复测；独立 R2 未执行，不能签通过。** 当前按用户要求保存并暂停。

## 原审查

- 固定原目标：`c71f46c4e312006ce648e78a50b97250aa168361`。
- Reviewer 原证据：`4e7bb95d5b7fe9c4c117fa3e2110e250257a1c10`；普通 cherry-pick 整合为 `52eca60c83bb2d2fb173d44cc63a14b397330af3`。
- 原结论 FAIL：3 High + 2 Medium。原报告与红色日志保持在 `../main-review-20261218/`，不改写。

## 当前修复

| ID | Developer修复 | 当前复测 |
| --- | --- | --- |
| R1-01 | action/adopt收据保存前使用最新request，消除旧sqlite.Row回写；增加fresh GET及舍弃后采用409 | 原探针通过 |
| R1-02 | 只有首次付费submit检查当前开关/用途；reconcile允许关闭后查询原task | 关闭并清空用途后恢复原候选通过 |
| R1-03 | Worker所有最终cancelled出口执行生成补偿；已提交/发布候选统一reconcile_required，保留task/candidate | 事件控制query中取消探针通过 |
| R1-04 | project+request派生稳定Asset ID；文件/DB恢复核对hash/request/task并复用，不重复project refs | Asset提交后崩溃探针通过，Asset=1、submit=1 |
| R1-05 | AssetPanel消费Workspace最新Asset快照并保护list/upload竞态；官方E2E检查实时数量、来源、采用状态 | 原片选择旧回归及DU11浏览器通过 |

## 实际结果

- 官方DU11后端14项＋Reviewer原始探针：**合计25 passed / 0 failed / 0 skipped**，49.68s，见`backend-and-original-probes.log`。
- Web：23 files / 137 tests，typecheck/build通过，见`web-check.log`。
- DU11 Chromium：1 passed，17.9s，见`e2e-du11.log`；素材库1、AI待评估/已采用、无重试按钮、正式导出均实际断言。
- 媒体为非隐私loopback/FFmpeg样例，见`media-manifest.json`；真实Provider未调用。

## 暂停边界

- 上述结果不属于独立R2；Reviewer需固定新修复提交后重新运行原红项和受影响回归。
- 原c71f46c全仓775 passed/3 skipped/0 failed只属于修复前目标；当前修复提交尚未重跑全仓。
- 真实Provider/账单、图生/首尾帧、AT048、HC10遗留和HC11均未完成。
- 未push、建PR、merge、部署或调用付费服务。
