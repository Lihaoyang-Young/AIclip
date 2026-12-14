# DU-02 Developer 验收证据

状态：**DU-02已通过HC-02（2026-12-14）**。Developer、独立Reviewer、用户人工体验、审核机复验及通过时HEAD的远端CI均通过；R02-01～09关闭。验收反馈的H02-01历史文件CRLF问题已用 `history/** -text` 修复并验证。允许进入DU-03，PR合并需另行授权。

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
| P3-AT006 / R006 | 版本化SQLite、状态/索引一致、迁移/备份/写入失败、缓存键/Schema/NaN/hash、中文material/result连续命中、真实进程重启 | 新Uvicorn进程使用同一DB恢复名称、阶段和revision；中文缓存修复前稳定miss，改UTF-8字节比较后连续命中且既有隔离/失效不变；未声称真实模型调用计数 | `raw/release-pytest.log`、`raw/cache-nonascii-*.log` |
| 全量累计回归 | `python -m pytest -q --junitxml=.../pytest.xml` | **100 passed、9 subtests、0 failed、0 skipped**，42.24秒（含真实非ASCII CSRF及中文缓存用例）；1个Starlette TestClient弃用警告 | `raw/release-pytest.log`、`raw/release-pytest.xml` |
| 前端 | `npm run check` | TypeScript、2文件22项组件测试、生产构建通过；无skip（含恢复的HTTP 503回归） | `raw/final-web-check.log` |
| 真实浏览器 | `npm run test:e2e` | **8/8通过**，25.4秒；真实Uvicorn/SQLite/Chromium，隔离数据目录和端口 | `raw/release-e2e.log` |
| 契约与历史 | OpenAPI `--check`、`check_phase3.py`、pip check、git diff --check | 8条真实API路径与生成类型一致；54历史blob、62需求/用例、14DU、638链接通过；无依赖冲突/格式错误 | `raw/release-contract-checks.log` |

## 失败与修复

- 迁移测试最初因同一SQLite写连接执行backup挂起；改为写锁保护连接+独立只读快照连接。
- 第二轮后端为8通过/2失败；修正checkpoint事务时序和畸形JSON的422预期。
- 全量首轮93通过/2失败；仅为DU-01旧DU/版本硬编码，更新当前版本预期后保留其余断言并通过。
- 真实进程用例首次因测试客户端未回传CSRF头而403；补齐与浏览器一致的CSRF行为后通过，没有放宽服务端检查。
- 锁文件新增行最初有尾随空白；统一LF后 `git diff --check` 通过。
- 首次审查的R02-01～06修复后，独立Reviewer逐项复测通过，完整报告见 `review-r2.md`。
- Reviewer新增R02-07：真实Uvicorn下非ASCII CSRF导致500。新增原始Latin-1请求回归，修复前未得到403；统一安全比较后logout与项目创建均为403 `csrf_failed`，会话保持有效且未写项目。`a5b01f0` 针对复审通过，见 `review-r2-final.md`。
- R02-08：证据清单中的Windows路径统一为仓库相对 `/`，文件内容字节不变，重新计算并逐项验证清单。
- R02-09：中文target/result在修复前稳定miss；缓存文本比较改为UTF-8字节后连续两次命中，既有缓存键、隔离、Schema与失效回归不变。没有调用真实模型或伪造分析调用计数。

原始失败日志：`raw/du02-first-failure.log`、`raw/du02-second-run.log`、`raw/du02-full-first.log`、`raw/process-restart-first-failure.log`、`raw/nonascii-regression-before.log`、`raw/cache-nonascii-before.log`。独立复查报告、复现脚本和原始输出另见 `review-r2.md`、`review-r2-final.md`、`review-max.md` 与对应 `raw/independent-*/`。

## 独立Reviewer最终结论

同一独立Reviewer先用Flash high复查R02-01～07，再以Flash max复核最终 `e5a4940`：R02-01～09全部关闭。Reviewer实测全量100项+9子测试（37.22秒）、真实E2E 8项、缓存矩阵13/13、CSRF矩阵18/18、最终清单79/79及基线清单8/8；OpenAPI、历史、文档、依赖和格式检查通过。明确结论为“最终提交AI复核通过，可进入HC-02”，详见 `review.md` 和 `review-max.md`。

## HC-02人类验收结论

组员 `yi-1127` 已在[PR #19](https://github.com/Lihaoyang-Young/AIclip/pull/19#issuecomment-7689665095)明确登记 **HC-02通过**。用户实际完成注册/退出登录、双项目、改名/阶段/刷新、真实API重启恢复和删除隔离，反馈“正常，没有困惑”。审核机独立得到100项+9子测试、前端22项、E2E 8项及同HEAD CI通过。原始回复、时间、链接和边界完整保存在 `human.md` 与 `raw/hc02-comment.json`。

验收发现的H02-01 Windows历史文件换行问题未被隐去：修复前7个CRLF文件且检查退出1，`history/** -text` 后CRLF为0且全部检查通过；见 `raw/hc02-autocrlf-before.log`、`raw/hc02-autocrlf-after.log`。该修复不改变产品行为，不重开HC。

## DU-03累计补验边界

按负责人2026-12-13确认：DU-02可先完成HC-02；DU-03必须在HC-03前补齐并回链：

- AT-004真实素材/Range/Job/下载API的两用户越权；
- AT-005真实运行Job的安全停止、删除和晚回包不复活；
- AT-006真实分析调用计数、重开命中、替换媒体及模型/prompt/Skill/参数失效。

因此RTM中的相关聚合需求在本DU后保持“部分通过/待DU-03补验”，不得写完整通过。当前没有真实模型、真实媒体或Worker结果的伪登记。

## 截图与人工关卡

- `screenshots/project-home.png`：真实认证后的项目首页。
- `screenshots/workspace.png`：真实项目、revision与四阶段工作区。
- `human.md` 已登记HC-02通过及可追溯原文；DU-03可进入，但必须继续完成累计补验，PR合并仍需另行授权。
