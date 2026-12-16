# DU-05 R2 中断原始证据（不是最终 R2 报告）

本目录是主恢复会话从修复工作区 `AIclip-phase3-du05-fixes/docs/evidence/DU-05/review-r2/` 原样复制的独立 R2 原始输出，保留当时时间点；被审固定候选为 `fix/phase3-du05-r1@5fbdd26774ea6bf8f42df3e1059464762c1ad30e`。原 R2 Reviewer 会话 `ses_d8542c979ffe2GppB8eotcC6dc` 在完成部分实验后遇到协作模型配额错误，未形成最终 R2 报告，不能把本目录当作 R2 签核或通过结论。

## 已实际保存的 Reviewer 输出

- `findings-early.md`：明确记录的阻断发现 `DU05-R2-F01 / High`，R1-E6 未关闭：`rebase_history_for_recovery` 将当前恢复字幕原样复制到每个历史快照，未按历史视频实例/源区间/时间/Asset 映射。六个变体实际执行、真实 FFmpeg 导出可解码，结果在 `rebase-variants.json` / `rebase-run-1.txt`。
- `repro_rebase.py`、`repro_boundaries.py`、`media_audit.py`：Reviewer 自有复现脚本（未改产品）。
- `boundaries-run-1.txt`、`boundary-results.json`：E1/E5（manual/undo/redo/cancel/lease）/E8-bound/E2-original/E6-original/E8-original/E3/E4 记录；其中 Reviewer 的 E7 脚本在 `assert fresh[key] == normalized[key]` 的 `render_options` 处抛断言，尚无完成结论（可能是脚本将原始 service dict 与 Pydantic 序列化响应直接比较，需后续独立复核，不能先断言产品无问题）。
- `e2e-full-1.txt`：修复候选上官方全量 Playwright **19 passed (2.4m)**；运行前端口检查通过，结果属于 Reviewer 实际运行，不是最终 R2 结论。
- `root-pytest-1.txt`：第一次根全量输出（需结合完整原日志/Reviewer 后续处理，不能单独当通过）。
- `root-pytest-2.txt`：第二次根全量实际结果 **43 failed, 198 passed, 1 warning, 9 subtests passed in 345.63s**；43 项失败均在 `tests/p3/test_du03.py`/`test_du03_workflow.py` 的素材上传断言，服务端返回 500 `internal_error`（多发生在与 E2E 并发运行窗口）。首失败与原始输出保留，尚未定位根因，不能把此轮写成绿色，也不能在未验证前断言是产品回归或纯环境干扰。
- `web-check-1.txt`、`openapi-1.txt`、`generated-1.txt`、`docs-1.txt`：Reviewer 对修复候选的运行记录（以原始文件为准）。

## 后续状态

- 独立 Reviewer 未签 R2；原 R1 不通过结论继续有效。
- 主会话已在隔离分支 `fix/phase3-du05-r2`（工作区 `AIclip-phase3-du05-r2fix`）安排 DU05-R2-F01 的 E6 语义修复与新增回归；修复后必须由新的独立 Reviewer 对新固定 SHA 完整复核，包括根全量、真实导出/字幕/像素、并发/回滚等。
- 所有失败/中断记录保留，不覆盖、不将未完成写成通过。
