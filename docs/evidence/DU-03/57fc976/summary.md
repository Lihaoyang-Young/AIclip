# DU-03 CI/验收工具时序修复

- 基线：`d97b7e306bf71e528476fefae319aa259b92e12d`；修复：`57fc97665a2cb9698f6692e035fc25cc7b826dc9`。
- 来源：[PR #20 审核侧回复](https://github.com/Lihaoyang-Young/AIclip/pull/20#issuecomment-7729910826) 与失败CI [49501631115](https://github.com/Lihaoyang-Young/AIclip/actions/runs/49501631115)：158 passed、1 failed，Playwright静态导入先于非法路径断言。
- 修复仅涉及 `.github/workflows/tests.yml`、`scripts/du03_real_acceptance.mjs` 和其回归测试：CI先 `npm ci` 再pytest；浏览器依赖延迟到参数、输出路径和本地URL校验之后；测试在真实无 `web/node_modules` 的隔离副本中保留并加强原断言。
- 修改前隔离复现为 `ERR_MODULE_NOT_FOUND`、无预期路径错误；修改后同环境得到预期路径错误、无模块错误、目标目录未创建。
- 本地全量后端 **159 passed、0 skip**（252.35秒）；定向2/2；前端28/28、typecheck/build；OpenAPI与文档检查通过。
- 固定提交独立detached worktree `AIclip-du03-e2e-57fc976` 内重新 `npm ci`，Chromium E2E **12/12**（59.1秒）。没有停止正式5173页面或使用 `--bypass-lock`。
- 两次先前本地E2E未进入测试：第一次全局Python缺 `jsonschema`，第二次正式5173 Vite命令锁；均如实保留，不计产品通过或失败，最终使用项目venv和独立worktree完成。
- 产品应用代码、模型、冻结请求、真实媒体及HC-03五步流程未改变；既有真实S1/S2证据仍属于产品 `651b6ba4f8a8f04924322c9beb72cf7f5806e66a`，未被本轮冒称重新生成。
- 独立Reviewer本地代码/工具修复结论：**通过，无代码缺陷**；亲自复测2/2及无依赖的非法路径、非本地URL和非法mode，详见 `review.md`。
- 远端修复CI [49509107587](https://github.com/Lihaoyang-Young/AIclip/actions/runs/49509107587) 在57fc976 **完整成功（4分50秒）**：159 passed（131.58秒）、前端28/28/build、E2E 12/12（52.8秒），npm ci先于pytest，后续所有步骤均成功、无skip。同一独立Reviewer远端关闭复核通过，原PR反馈阻断关闭，无新增发现。
- HC-03仍未执行，DU-03未完成，不启动DU-04。
