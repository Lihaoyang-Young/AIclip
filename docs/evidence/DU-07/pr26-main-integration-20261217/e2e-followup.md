# 远端 CI 首轮后续：DU06 视觉关键帧文案兼容

状态：产品修复`0aad467f397cfa354056f5de8e1d8b761f4d94bb`完成本地定向验证，待原Reviewer R2与新一轮远端完整CI；HC07仍未通过。

## 原始远端结果

Run：<https://github.com/Lihaoyang-Young/AIclip/actions/runs/49950953652>，Head`156374e`。

- 后端pytest、OpenAPI、文档、TS生成一致、前端check均成功。
- Chromium **29 passed / 1 failed**。DU07 R031、DU07 audio及DU09全部通过。
- 唯一失败`web/e2e/du06.spec.ts:96`：原断言要求`近似预览（关键帧）`，实际为`近似预览（关键帧/音频淡化）`。原日志、error-context和截图见raw；截图已实际打开检查。完整浏览器artifact：`browser-failure-49950953652-1`（GitHub run附件）。

## 最小修复

不改E2E、不删除旧文案要求。拆分`visualApproximate`与`audioApproximate`，让纯视觉关键帧继续精确显示`近似预览（关键帧）`；真实音频路径仍显示音频淡化/渲染预览。该3行逻辑移植自后续已审DU08 `46646c2`的同一兼容修复，但不带入DU08功能、Registry或第二路径。

## 本地复测

- DU06官方E2E（含原失败用例）：**2 passed/35.5s**。
- DU07 R031＋DU07 audio官方E2E：**2 passed/32.5s**。
- Web：**21 files/124 tests passed**，typecheck/build通过。
- 原始日志：`du06-label-fix-e2e-01.log`、`du07-label-fix-e2e-01.log`、`label-fix-web-check-01.log`。

本地通过不代替原Reviewer修复复查或新远端CI。
