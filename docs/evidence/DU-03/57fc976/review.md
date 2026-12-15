# DU-03 CI/验收工具修复独立 Reviewer 结论

Reviewer：`ses_d86f12cd8ffeYhNhmXkYxYqJ6y`（deepseek/deepseek-flash#max）。基线 `d97b7e306bf71e528476fefae319aa259b92e12d`，目标 `57fc97665a2cb9698f6692e035fc25cc7b826dc9`。

## 结论

- **本地代码/工具修复：通过。无阻断或非阻断代码/工具缺陷。**
- **远端CI：通过。** 同一Reviewer针对 `ci-after.json`、完整 `ci-after.log` 并独立查询GitHub复核，run 49509107587 在57fc976为completed/success，所有步骤无skip；PR反馈阻塞关闭。
- 未签DU-03/HC-03，未授权DU-04。

## 核查与独立复测

Reviewer读取AGENTS、DU-03任务、PR审核侧原回复、baseline..target实际diff、工作流/脚本/测试及runtime全部原始产物。差异仅CI、验收脚本和对应测试；产品应用、前端、契约、冻结真实请求未变。

- `npm ci --prefix web` 已位于pytest之前；OpenAPI、文档、API生成一致性、web check及Chromium E2E步骤保留。
- Playwright动态导入位于mode/path/local-URL校验之后、目录创建之前；原非法路径断言保留，并新增无 `ERR_MODULE_NOT_FOUND`、无 `web/` 的隔离断言，没有放宽。
- Reviewer亲自运行验收工具测试：**2 passed（1.11秒）**；另建无 `web/` 最小副本，非法目标得到预期路径错误、无模块错误、目录未创建。
- Reviewer另验非本地 `https://example.com` 在有效runtime目标下仍于模块加载前被local-HTTP约束拒绝且不创建目录；非法mode `s3` 同样先得到usage错误；`node --check`通过。
- 测试在浏览器启动或API调用前失败；未读凭据、未调用真实Provider。

## Developer原始产物（Reviewer读取，未冒称亲自全量重跑）

- 原CI 49501631115：158 passed/1 failed，后续步骤跳过。
- 修复后全量 **159 passed**、1个第三方deprecation warning、252.35秒；定向2/2。
- 前端28/28、typecheck/build；OpenAPI 19 paths和文档检查通过。
- 固定目标detached worktree的隔离Chromium E2E **12/12（59.1秒）**。
- before/after JSON符合模块缺失→预期路径拒绝的变化。
- Reviewer未独立重跑本地159项、前端全套或E2E；这些归属明确。远端完整日志由Reviewer逐步复核并独立查询run状态，不冒称本地重跑。

## 信息与证据边界

- OBS-1（信息）：审查时runtime外的持久证据包尚在编制，两次本地E2E环境未启动只有Developer记录、无原始尝试日志；最终隔离E2E有完整日志。本次已补 `docs/evidence/DU-03/57fc976/`，不因此改代码或冒称原始尝试日志存在。
- 既有真实S1/S2证据可沿用，但必须注明：**生成于产品 `651b6ba4f8a8f04924322c9beb72cf7f5806e66a`，产品代码及冻结请求在57fc976保持未变**。本轮没有重新生成真实媒体。
- 两次E2E环境未启动（全局Python缺jsonschema、正式5173 Vite锁）未被隐藏；未停正式页面、未bypass，最终独立worktree结果不冒称真实模型。

## R2远端关闭复核

- run 49509107587：`headSha=57fc97665a2cb9698f6692e035fc25cc7b826dc9`，completed/success，更新于 `2026-12-15T09:39:18Z`；job tests成功。GitHub日志checkout为标准PR merge ref（57fc976合入f500f2d的临时merge），不与headSha混淆。
- `npm ci` 先于pytest成功；pytest **159 passed、131.58秒**；OpenAPI 19 paths、文档、生成一致性、前端28/28/build、Chromium安装与E2E **12 passed、52.8秒**全部成功，无后续skip。
- 仅有GitHub Actions Node 20弃用并强制Node 24，以及Starlette/httpx等第三方弃用提示，均非阻断；无 findings、无所需修复。
- **结论：原CI反馈阻断关闭，可在固定候选上重新安排同一HC-03。** 仍不签人类HC-03或DU-03，不启动DU-04。
