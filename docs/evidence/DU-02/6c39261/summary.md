# DU-02 Developer 验收证据

状态：`17cc0ef` 已由独立 DeepSeek V4.1 Flash Reviewer 复查通过；其新增的低风险非ASCII CSRF发现已修复，最终累计回归通过，待同一Reviewer对最终修复提交针对复审。HC-02未执行。

## 提交、环境与范围

- 目标提交：`6c3926134280e7247e679eb95c4b08abf6649992`；分支 `feat/phase3-du02`。
- 开工基线：组员合并 DU-01 后的 `main@b0b8551`；固定历史 Tag 和 `history/phase2` 未修改。
- Windows、Python 3.13.14、Node 24.22.1、npm 11.19.1、Chromium 160；FFmpeg仅用于继承回归。
- 使用真实 FastAPI、SQLite、Argon2id、Uvicorn 和 Chromium。DU-02 未调用模型，未产生 Provider 费用。
- 账号/项目/SQLite/权限基础已实现；上传、真实模型、AI、Timeline、Worker执行和下载未实现，页面保持明确空态。

## 用例与实测

| 用例/需求 | 实际执行 | 实测结果 | 原始证据 |
| --- | --- | --- | --- |
| P3-AT003 / R003 | 注册登录退出、Argon2/会话/Cookie/CSRF/过期、9个已有账号下两个独立连接争第10人、同规范用户名竞争 | 仅1个最后名额成功；总账号10；无密码或原令牌入库；退出后旧会话失效 | `raw/pytest-final.log`、`raw/pytest.xml` |
| P3-AT004 / R004 | 两用户项目API及服务层Asset/Job/Artifact归属、随机未知ID、owner/角色篡改、嵌套项目关系 | 自己正查成功，他人和未知资源一致拒绝；未实现未来API保持404，未拿它冒充权限通过 | 同上 |
| P3-AT005 / R005 | 两种入口、同名不同ID、创建幂等、改名、阶段CAS、删除目标隔离、活跃Job 202/deleting | 项目CRUD通过；冲突409含current_revision；运行中项目不会伪装已停止或已清理 | 同上 |
| P3-AT006 / R006 | 版本化SQLite、状态/索引一致、迁移/备份/写入失败、缓存键/Schema/NaN/hash、真实进程重启 | 新Uvicorn进程使用同一DB恢复名称、阶段和revision；首次真实进程用例因测试客户端漏CSRF失败，修正后3.19秒通过 | `raw/process-restart-*.log`、`raw/pytest-final.log` |
| 全量累计回归 | `python -m pytest -q --junitxml=.../pytest.xml` | **99 passed、9 subtests、0 failed、0 skipped**，43.38秒（含新增真实非ASCII CSRF用例）；1个Starlette TestClient弃用警告 | `raw/final-pytest.log`、`raw/final-pytest.xml` |
| 前端 | `npm run check` | TypeScript、2文件22项组件测试、生产构建通过；无skip（含恢复的HTTP 503回归） | `raw/final-web-check.log` |
| 真实浏览器 | `npm run test:e2e` | **8/8通过**，24.8秒；真实Uvicorn/SQLite/Chromium，隔离数据目录和端口 | `raw/final-e2e.log` |
| 契约与历史 | OpenAPI `--check`、`check_phase3.py`、pip check、git diff --check | 8条真实API路径与生成类型一致；54历史blob、62需求/用例、14DU、638链接通过；无依赖冲突/格式错误 | `raw/final-contract-checks.log` |

## 失败与修复

- 迁移测试最初因同一SQLite写连接执行backup挂起；改为写锁保护连接+独立只读快照连接。
- 第二轮后端为8通过/2失败；修正checkpoint事务时序和畸形JSON的422预期。
- 全量首轮93通过/2失败；仅为DU-01旧DU/版本硬编码，更新当前版本预期后保留其余断言并通过。
- 真实进程用例首次因测试客户端未回传CSRF头而403；补齐与浏览器一致的CSRF行为后通过，没有放宽服务端检查。
- 锁文件新增行最初有尾随空白；统一LF后 `git diff --check` 通过。
- 首次审查的R02-01～06修复后，独立Reviewer逐项复测通过，完整报告见 `review-r2.md`。
- Reviewer新增R02-07：真实Uvicorn下非ASCII CSRF导致500。新增原始Latin-1请求回归，修复前未得到403；统一安全比较后logout与项目创建均为403 `csrf_failed`，会话保持有效且未写项目。专项与全量回归通过，针对复审状态见 `review.md`。

原始失败日志：`raw/du02-first-failure.log`、`raw/du02-second-run.log`、`raw/du02-full-first.log`、`raw/process-restart-first-failure.log`、`raw/nonascii-regression-before.log`。独立复查报告、复现脚本和原始输出另见 `review-r2.md` 与 `raw/independent-r2/`。

## DU-03累计补验边界

按负责人2026-12-13确认：DU-02可先完成HC-02；DU-03必须在HC-03前补齐并回链：

- AT-004真实素材/Range/Job/下载API的两用户越权；
- AT-005真实运行Job的安全停止、删除和晚回包不复活；
- AT-006真实分析调用计数、重开命中、替换媒体及模型/prompt/Skill/参数失效。

因此RTM中的相关聚合需求在本DU后保持“部分通过/待DU-03补验”，不得写完整通过。当前没有真实模型、真实媒体或Worker结果的伪登记。

## 截图与人工关卡

- `screenshots/project-home.png`：真实认证后的项目首页。
- `screenshots/workspace.png`：真实项目、revision与四阶段工作区。
- `human.md` 保持未执行；只有独立Reviewer通过后才进入唯一HC-02。
