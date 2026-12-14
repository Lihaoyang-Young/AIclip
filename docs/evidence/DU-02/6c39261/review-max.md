# DU-02 最终候选 `e5a4940` Flash max 针对复审结论

- 审查身份：同一独立 Reviewer（独立上下文，未参与实现、修复或提交），模型 `opencode/deepseek-v4.1-flash-free`，本轮按用户要求使用 max 思考强度。
- 工作目录：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du02`
- 计划基线：`b0b855147d97ed91a43ec04d5f7f244f0d148335`
- 上一轮明确通过目标：`a5b01f076a023c4fde5c8a0fd96be4f59ec39006`
- 本轮最终复审目标 / HEAD：`e5a49406592aaf83ef0d15613555eb0a5d49f98f`
- 复审范围：`a5b01f0..e5a4940` 完整 diff；R02-08、R02-09 修复；R02-07 与既有回归是否被破坏；累计发布证据。
- 本轮未修改仓库文件、未提交、未 push；新日志写在 `C:\Users\lpp\AppData\Local\Temp\opencode\du02-independent-max\`。

## 1. Diff 与范围核对

- `a5b01f0..e5a4940` 共 32 个变更文件，代码/测试仅 `server/cache.py`（+9/-4）与 `tests/p3/test_du02.py`（+53），其余为 docs/evidence/tasks。
- `server/app.py` 未改动；R02-07 的 CSRF 修复保持 `a5b01f0` 原样。
- `git diff --stat a5b01f0 e5a4940 -- web/ history/` 均为空；前端 `web/` 未改，历史目录未改。
- Tag 保持四项不变：`du-01-ai-reviewed`、`du-02-review-paused-20261214`、`phase2-engineering-close-20261211`、`phase2-final-20261208`。
- 分支 `feat/phase3-du02`，无 upstream；开工与收尾 `git status --porcelain` 均为空。
- 新增代码/测试行未发现密钥、Token、Provider 凭据或网络客户端；本轮测试全部本地运行，没有真实模型/Provider 调用，也没有计费。
- `release-pytest.xml` 为 109 testcase、0 failure/error/skip；旧的 `final-pytest.xml`（108，a5b01f0 历史产物）仍保留，commands.log 已按批次区分，不冒充本轮 100+9 结果。

## 2. R02-08 证据清单逐项实测（通过）

独立脚本 `verify_manifests.py` 逐条校验路径、存在性、Git 跟踪状态、bytes 与 SHA-256：

| 检查 | 实测 |
| --- | --- |
| `6c39261/artifacts.json` 条目 | **79** |
| 含反斜杠路径 | **0** |
| 以 `./`、`/`、盘符开头的路径 | **0** |
| 重复路径 | **0** |
| 文件存在 | **79/79** |
| 被 Git 跟踪 | **79/79** |
| bytes + SHA-256 一致 | **79/79** |
| DU-02 目录内文件覆盖 | 76 条 + `artifacts.json` 自身 = 77 个跟踪文件；无漏列 |
| `b0b8551/artifacts.json` 基线清单 | **8/8** 路径干净、存在、bytes/SHA-256 一致 |

路径已全部统一为仓库相对 POSIX `/` 形式，例如 `docs/evidence/DU-02/6c39261/raw/...`；3 条仓库级条目（`contracts/openapi.json`、`requirements-lock.txt`、`web/package-lock.json`）也保持正斜杠。Windows 与 POSIX 均可直接消费。R02-08 关闭。

## 3. R02-09 中文缓存逐项实测（通过）

修复位置（完整 diff 仅此 13 行）：

| 位置 | 变更 |
| --- | --- |
| `server/cache.py:49-51` | 新增 `_constant_time_text_equal(left, right)`，对两侧 UTF-8 bytes 执行 `hmac.compare_digest` |
| `server/cache.py:167` | asset `content_hash` 比较改用该 helper |
| `server/cache.py:280` | `input_json` 与 canonical material 比较改用该 helper |
| `server/cache.py:289` | `result_json` 与重新序列化结果比较改用该 helper |
| `server/cache.py:291` | `result_hash` 比较改用该 helper |

缓存键构造、`_json_dumps`/`ensure_ascii=False`、Schema 校验、隔离与失效逻辑均未改动；没有放宽为“跳过比较”。

独立实测：

| 检查 | 结果 |
| --- | --- |
| 新中文缓存测试 | **1 passed**（与既有完整缓存测试合计 **2 passed in 1.82s**） |
| 修复前证据 `cache-nonascii-before.log` | **1 failed**，连续命中得到 `None`，与 R02-09 描述一致 |
| 原 `cache_nonascii_probe.py` | **3/3 HIT**：ASCII result、中文 result、中文 material target |
| 独立缓存矩阵 `cache_matrix.py` | **13/13 PASS** |
| 数据库持久化内容 | `input_json` 含可读“中文目标”，`result_json` 含“画面过暗”；未被转义或破坏 |
| 中文 material + 中文 Schema 属性 + 中文 result | 连续 **2 次命中**，cache_key 与结果一致 |
| 另一项目隔离 | 相同内容 hash 得到相同键；B 项目存储前 **MISS**；A/B 各自存储后仅命中各自结果 |
| 参数变化 | key 改变且 **MISS** |
| 内容 hash 变化 | 原 material **MISS**，新内容 key 改变 |
| 既有完整缓存测试 | 命中、隔离、Schema、失效断言全部保持通过 |

说明：独立矩阵直接使用真实 `AnalysisCacheService` + SQLite；中文 target 同时覆盖输入 JSON，中文 Schema 属性与中文结果覆盖结果 JSON 和 result hash 路径。R02-09 关闭；真实模型调用计数仍按累计安排留给 DU-03，本 DU 未声称。

## 4. R02-07 与 CSRF 回归（未破坏）

| 检查 | 实测 |
| --- | --- |
| `tests/p3/test_du02_process.py`（真实 Uvicorn 进程） | **2 passed in 4.58s**，含非 ASCII CSRF 与重启恢复 |
| 上一轮 `nonascii_csrf.py` 原始复现 | **403**、`application/json`、`code=csrf_failed`，无 500 |
| 独立 CSRF 矩阵（真实 Uvicorn） | **18/18 PASS** |
| 正常 CSRF 创建 | 201 |
| 首次/重复 logout | 均 204，各 2 条清 Cookie |
| 旧会话 me/projects/create | 均 401 |
| 非 ASCII CSRF 创建/logout/PATCH/DELETE | 均 403 `csrf_failed` |
| 拒绝后状态 | 会话仍 200；项目列表为空；PATCH/DELETE 数据未变 |

## 5. 全量与发布检查

| 检查 | 命令 | 实测 |
| --- | --- | --- |
| 全量后端 | `.venv\Scripts\python.exe -m pytest -q --junitxml=...` | **100 passed, 9 subtests passed, 0 failed, 0 skipped**，1 warning，37.22s；XML **109 testcase、0 failure/error/skip**，含新中文缓存用例与真实非 ASCII CSRF 用例 |
| DU-02 专项 | `pytest tests/p3/test_du02.py tests/p3/test_du02_process.py -q` | **15 passed in 15.34s** |
| 真实浏览器 E2E | `npm --prefix web run test:e2e` | **8 passed (21.1s)**；真实 Uvicorn:18002 + Vite:15173 + Chromium；未用 `--bypass-lock` |
| OpenAPI | `scripts/export_openapi.py --check` | **paths=8**，exit 0 |
| 文档/历史 | `scripts/check_phase3.py` | 54 历史 blob、62 需求/验收映射、14 DU、638 活动链接，exit 0 |
| 依赖 | `python -m pip check` | `No broken requirements found.` |
| 格式 | `git diff --check b0b8551..e5a4940` | exit 0（另 `a5b01f0..e5a4940` 也 exit 0） |
| 前端历史日志 | `raw/final-web-check.log` | 22/22 + typecheck + build 通过；本轮 `web/` 无 diff，未重复运行 npm check |

Developer release 证据交叉核对：`release-pytest.log` 为 100 passed + 9 subtests、0 skipped，`release-pytest.xml` 109/0/0/0；`release-focused.log` 15 passed；`release-e2e.log` 8 passed；`release-contract-checks.log` 与独立结果一致。复制进证据的 `raw/independent-r2-final/` 14 个文件与上轮 Reviewer 原件 SHA-256 全部一致，`review-r2-final.md` 与上轮 `review-final.md` 也一致，未被改写。

## 6. 新发现 / 信息项

本轮未发现阻断项，也未发现代码、测试或证据完整性回归。

- **信息项（低，文档滞后，不阻断）**：`docs/evidence/DU-02/6c39261/review.md` 的 R02-08/09 行“修复commit”列仍写“工作区修复，待提交”，但 `e5a4940` 已包含两项修复。其状态行“最终候选待 Flash max 针对复审”在本轮复审前是准确的；建议在本报告发布后把两行修复列更新为 `e5a4940` 并回填本轮结论。
- **信息项（证据命名）**：`final-pytest.xml`（108，a5b01f0）作为历史证据保留，当前发布结果以 `release-pytest.xml`（109）和 `release-pytest.log` 为准；commands.log 已分节，不构成计数矛盾。
- **信息项（环境）**：工作区存在遗留开发 Uvicorn（8000 端口），未参与本次 E2E（专用 18002/15173），未终止、未作为证据。

## 7. 未运行 / 未覆盖

- HC-02 人类验收未执行；DU-03 未开始。
- 真实素材上传/Range/Job/下载、真实 Worker 停止与晚回包、真实分析 Provider 调用与 AT006 真实调用计数：按正式安排由 DU-03 补验，本 DU 未实现、未提前通过。
- 前端 `npm run check` 本轮未重复运行；依据 `web/` 无 diff、前轮独立 22/22 + build 及 Developer 保留日志接受。
- 浏览器矩阵仅 Chromium；Firefox/WebKit 未验证。
- 公网部署、远端 CI/PR、push/Tag 变更未授权、未执行。

## 8. 最终结论

R02-08 已实测关闭：79/79 条清单均为正斜杠仓库相对路径，文件存在、Git 跟踪、bytes/SHA-256 全部一致，基线 8/8 一致。
R02-09 已实测关闭：UTF-8 bytes 常量时间比较覆盖 asset hash、input_json、result_json、result_hash；ASCII/中文 material 与 result 均命中，中文结果连续两次命中，数据库保留可读中文，跨项目隔离、参数/内容变化失效均未被放宽或破坏。
R02-07 修复和正常 CSRF、重复退出、旧会话拒绝未回归；全量 **100 passed + 9 subtests、0 skipped**，真实 E2E **8 passed**，OpenAPI/文档/依赖/格式检查全部通过；工作区干净，`history/`、`web/` 与 Tag 未改，无秘密、无真实 Provider 调用。

**最终提交AI复核通过，可进入HC-02。**

HC-02 仍未执行，DU-03 不得开始；真实分析调用计数仍按累计安排由 DU-03 补验。建议 Developer 在启动 HC-02 前回填 `review.md` 的两行修复 commit 与本轮结论。
