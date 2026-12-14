# DU-02 修复后独立复查结论（R-02-2）

- 审查身份：独立 Reviewer 子代理（独立上下文；未参与实现与修复），模型 DeepSeek V4.1 Flash Free。
- 工作目录：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du02`。
- 基线：`b0b855147d97ed91a43ec04d5f7f244f0d148335`
- 代码/修复目标：`17cc0efe704f92686ad5b60e2bcabeaeacf1cdce`
- 当前 HEAD：`af12947b499c8b44cca06800aa1a55e5b9e8a9fd`；与目标仅差 10 个 docs/evidence/tasks 文档，无 server/web/tests 代码差异。
- 首次 Reviewer 中断，不能算通过；本次为新的独立复查。

## 逐项复查

| ID | 严重度 | 位置 | 复现与实测 | 影响/结论 |
| --- | --- | --- | --- | --- |
| R02-01 | 高/阻断 | `server/services.py:549-610`（清理在 602-610）；`tests/p3/test_du02.py:553-706` | 独立脚本注册同一用户两个项目，各写入 Asset/Job/Artifact/project_documents/analysis_cache；目标项目无活跃 Job，DELETE 返回 204；五个表目标行全部为 0，tombstone `status=deleted` 且 `state_json` 同步；另一项目五表各 1 行且可读。注入 `BEFORE DELETE project_documents` 触发器后删除抛错，项目恢复 `active`，五表各 1 行全部回滚。另测 running Job：删除返回 202/deleting，资源保留，`cancel_requested=1`；置 cancelled 后按 revision 2 删除 204 并清理。 | 通过，阻断解除。 |
| R02-02 | 中/阻断 | `server/app.py:448-470`；`tests/p3/test_du02.py:1084-1104` | 未构建/已构建 dist 两种 app：`/api`、`/api/`、`/api/definitely-unknown` 的 GET/POST 均为 404 `application/json`，`code=api_not_found`，无 HTML 或 `web_not_built`；另启动真实 Uvicorn（built `web/dist`）重复 GET/POST，全部 404 JSON。 | 通过，阻断解除。 |
| R02-03 | 中/阻断 | `web/src/App.test.tsx:319-339`；`useAppMeta.ts:13-24` | `npx vitest run -t "HTTP 503"`：1 passed（其余 21 条被过滤跳过）。测试在认证后的 `/projects/p1/workspace/planning` 上下文让 `/api/meta` 返回 503，断言 alert 含 HTTP 503、旧版本不显示、工作区 h1 仍存在；解除故障点击“重新连接”后 alert 消失并显示版本。实现中 meta 错误态 `data=null`，不会保留陈旧数据。 | 通过，阻断解除。503 为组件测试 mock；真实浏览器断连+重试由 E2E `du01.spec.ts:40-51` 覆盖，仓库无强制真实 503 的端点。 |
| R02-04 | 低 | `server/app.py:237-249,344-357`；`server/services.py:294-303`；`tests/p3/test_du02.py:313-327` | 真实 HTTP：首次 logout 204 且两条 Set-Cookie 清 Cookie；恢复旧 session/CSRF Cookie 后重复 logout 仍 204 且再次两条清 Cookie；旧 session 访问 `/api/auth/me`、`/api/projects`、创建项目均 401。TestClient 同结果。 | 通过。 |
| R02-05 | 低/文档 | `docs/RTM.md:10-12`；`docs/ACCEPTANCE.md:40-48`；`tasks/DU-02.md:37`；`summary.md:36-44` | R004～006 明确为“部分通过/待DU-03补验”；真实素材/Range/Job/下载 API、真实 Worker 停止与晚回包、真实分析调用计数与参数失效均注明 DU-03 补验；OpenAPI 仅 8 条真实路由，未来接口 404，无假实现。 | 通过。 |
| R02-06 | 低/证据 | `.gitattributes:1-16`；`docs/evidence/DU-02/*/artifacts.json` | `git diff --check b0b8551..17cc0ef`、`7e41782..17cc0ef`、`6c39261..17cc0ef` 均 exit 0；`git ls-files --eol` 显示源码/可编辑文档 LF，raw `pytest-final.log` 为 CRLF、`e2e.log` 为 mixed、`lighthouse.html/json`/`pytest.xml` 为 `-text`，未被格式检查改写；逐文件核对 6c39261 清单 32 项、b0b8551 清单 8 项，bytes/sha256 全部一致。 | 通过。 |

## 亲自执行的全量命令与计数

| 命令 | 实测 |
| --- | --- |
| `git status --porcelain=v1 -b` | 开工与收尾均干净，`## feat/phase3-du02` |
| `.venv\Scripts\python.exe -m pytest -q --junitxml=...\pytest.xml` | **98 passed, 9 subtests passed, 0 failed, 0 skipped**, 1 warning, 34.15s；XML 107 testcase、0 failure/error/skip |
| `npm --prefix web run check` | typecheck 通过；**22/22** 测试通过；生产构建通过 |
| `$env:PATH="$PWD\.venv\Scripts;$env:PATH"; npm --prefix web run test:e2e` | **8 passed**（20.7s），真实 Uvicorn:18002 + Vite:15173 + Chromium，隔离临时数据目录；未遇 Vite 锁，未用 `--bypass-lock` |
| `.venv\Scripts\python.exe scripts\export_openapi.py --check` | `CHECK OK ... (paths=8)`，exit 0 |
| `.venv\Scripts\python.exe scripts\check_phase3.py` | 54 历史 blob、62 需求/用例、14 DU、638 活动链接，exit 0（目标提交时为 634，af12947 新增文档链接） |
| `.venv\Scripts\python.exe -m pip check` | `No broken requirements found.` |
| `git diff --check b0b8551..17cc0ef` | exit 0（基线..HEAD 亦 0） |
| 独立脚本 `independent_r02.py` | R02-01/02/04 共 **28/28 PASS** |
| 独立脚本 `real_http_r02.py` | 真实 Uvicorn 下 R02-02/04 共 **10/10 PASS** |
| 独立 active-job 场景 | 202/deleting、资源保留、cancelled 后 204 清理，3/3 PASS |
| artifacts 清单核对 | 6c39261：32/32；b0b8551：8/8；0 mismatch |
| 截图 | PNG 有效，1280×953、1280×800 |

## 新增发现（不阻断）

- **低 / 非阻断**：非 ASCII CSRF Cookie/Header（如 latin-1 `\xe9`）会使 `hmac.compare_digest` 抛 `TypeError`，`/api/auth/logout` 返回 500 `internal_error` 而非 403。位置 `server/app.py:242`。真实 Uvicorn + 原始 latin-1 请求复现见 `nonascii-csrf.log`。无越权、无数据损坏、无秘密泄露，响应为通用 JSON 错误；且该写法在 6c39261 的 `require_csrf` 已存在，属复制到新 `require_logout_csrf` 的既有健壮性缺陷。建议在比较前拒绝非 ASCII 或捕获 `TypeError/UnicodeEncodeError` 返回 403。
- 信息：`AuthService.logout` 已无调用方（保留的死代码），不影响行为。
- 环境：开工时发现本工作区遗留 Uvicorn PID 24440 监听 8000，未参与本次 E2E（专用 18002/15173），未终止、未作为证据。

## 未运行/未覆盖

- HC-02 人类验收未执行；DU-03 未开始。
- 真实素材上传/Range/Job/下载 API、真实运行 Worker 安全停止与晚回包、真实分析调用计数/参数失效：按正式安排由 DU-03 补验，本次未实现、未提前通过。
- 真实模型/Provider 调用、公网部署、远端 CI/PR：本 DU 不涉及或未获授权。
- 浏览器矩阵仅 Chromium（DU-01 既有边界），Firefox/WebKit 未验证。

## 最终结论

R02-01～06 全部逐项复现并确认修复；要求的全量 pytest、前端 check、真实 Playwright E2E、OpenAPI/文档/依赖/格式检查均通过；历史、Tag、权限边界、无秘密、无新模型、无 DU-03 假实现均核对通过。唯一新增为上述低风险非阻断健壮性缺陷。

**AI复核通过，可进入HC-02。** HC-02 仍未执行，DU-03 不得开始；上述低风险项建议在 HC-02 前或后续提交顺手修复，不改变本次复核结论。
