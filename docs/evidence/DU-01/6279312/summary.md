# DU-01 Developer 验收证据

状态：Developer、独立 Reviewer 与 HC-01 均通过；正在修复审核方指出的远端 CI 本地 Tag 依赖，成功检查前不宣称本DU全部收口。

## 版本、环境与范围

- 计划基线：`7bdbd350568eac7f90bbe74253e5bc8818bc9aea`；本地注释 Tag：`phase2-final-20261208`。
- 文档包导入提交：`031b9db`；本 Developer 目标提交：`6279312`；分支：`feat/phase3`。
- 开工时第二阶段检出为干净的 `fix/phase2-edit-continuity@95ce98e`；第三阶段使用独立工作区，没有覆盖该检出。远端 `main` 于 2026-12-11 再核对仍为固定 SHA；本机旧 `main@79b3396` 未误作计划基线。
- Windows、Python 3.13.14、Node.js 24.22.1、npm 11.19.1、Playwright Chromium 160。FFmpeg 仅用于继承的第二阶段媒体回归；DU-01 不调用模型、不生成视频。
- 原始包 95 个 SHA-256 与 54 个历史 Git blob 全部一致；活动文档后续改动以 Git 为准。
- 无账号、上传、AI、Timeline 编辑或真实导出；这些属于后续 DU。本用例无需模型费用，未产生 Provider 请求或费用。

## 需求与用例

| 用例/需求 | 实际执行 | 实测结果 | 结论 | 原始证据 |
| --- | --- | --- | --- | --- |
| P3-AT001 / P3-R001 | `python scripts/check_phase3.py`；原始包独立校验脚本 | Tag 指向固定 SHA；54 个历史 blob 与 Git 一致；62 条需求、62 个用例、14 个 DU 完整；620 条活动相对链接有效 | Developer 通过，待独立复核 | `raw/docs-check.log`、`raw/package-validation.log` |
| P3-AT002 / P3-R002 后端 | `python -m pytest -q --junitxml=.../pytest.xml` | 85 项及 9 个子测试通过，其中 DU-01 后端 13 项；覆盖健康、元信息、build 注入、静态深链、API 404、未构建和错误脱敏 | Developer 通过，待独立复核 | `raw/pytest-final.log`、`raw/pytest.xml` |
| P3-AT002 / P3-R002 前端 | `npm run check` | TypeScript 严格类型检查、7 项组件测试、Vite 生产构建通过；无 skip | Developer 通过，待独立复核 | `raw/web-check.log` |
| P3-AT002 / P3-R002 浏览器 | `npm run test:e2e` | 6 项通过：真实 API、两种入口、四阶段与刷新、断连重试、1024px、FastAPI 静态深链、截图 | Developer 通过，待独立复核 | `raw/e2e.log`、`screenshots/` |
| G-01 范围与契约 | 基线到目标 diff；OpenAPI `--check` | 机器契约仅两个 API；无后续 DU 空壳业务；未改 Core 行为或历史 blob | Developer 通过，待独立复核 | `contracts/openapi.json`、`raw/docs-check.log` |
| G-02 启动与失败 | 真实 Uvicorn + Vite + Chromium；浏览器拦截一次 `/api/meta` 网络失败 | 页面保留可用布局，显示可理解错误，解除故障后重试恢复 | Developer 通过，待独立复核 | `raw/e2e.log` |
| G-03 真实纵向切片 | 从项目首页进入真实工作区，API 元信息来自 FastAPI | 可运行真实骨架；DU-01 无编辑/效果，故无 FFmpeg 新成片验收项 | Developer 通过，待独立复核 | `screenshots/home.png`、`screenshots/workspace.png` |
| G-04 本DU边界 | 非法静态路径、未知 API、畸形元信息、503 与断连 | 不泄露磁盘文件或绝对路径；不显示陈旧元信息 | Developer 通过，待独立复核 | pytest 与组件测试日志 |
| G-05 累计回归 | 活动 `tests/` 全量 | 第二阶段 72 项继承回归与 DU-01 13 项合计 85 项，另 9 子测试通过 | Developer 通过，待独立复核 | `raw/pytest-final.log` |

## 失败与修复保留

1. `npm install` 首次发现 TypeScript 7 与 `openapi-typescript@7.13.0` 的 peer 约束冲突；改用 TypeScript 5.9.3 后正常安装，审计 0 漏洞。
2. 首次类型检查显式引入 Jest 类型失败；改为由 `@testing-library/jest-dom/vitest` 正确扩展 Vitest。
3. 首轮 Vitest 误收集 Playwright 文件且 DOM 未清理；限定 `src/**/*.test.*` 并注册 `afterEach(cleanup)` 后 7 项通过。原始输出为 `raw/initial-web-test-setup-failure.log`。
4. 首轮全量 pytest 收集只读 `history/phase2/tests` 造成同名模块冲突；通过 `pytest.ini` 只收集活动 `tests/`，没有删除历史测试。原始输出为 `raw/initial-history-test-collection-failure.log`。
5. 后端未构建提示最初包含绝对 `web_dist`；已移除并新增脱敏断言，累计回归通过。

## 当前限制与下一步

- 当前 CI 未运行新提交：按协议未 push、未建 PR；远端历史 72 项通过不能代替本提交验证。
- 浏览器自动矩阵目前只有 Chromium 的 1280×800 与 1024×768；其他浏览器及实际视觉、字号、密度和新手指引仍待 HC-01。
- `human.md` 为未执行；只有独立 Reviewer 通过后进入 HC-01，HC-01 明确通过后才可开始 DU-02。
