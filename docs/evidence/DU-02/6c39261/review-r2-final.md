# DU-02 最终修复提交针对复审（R02-07）结论

- 审查身份：同一独立 Reviewer（独立上下文，未参与实现/修复/提交），模型 DeepSeek V4.1 Flash Free。
- 工作目录：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du02`
- 计划基线：`b0b855147d97ed91a43ec04d5f7f244f0d148335`
- 上一轮已通过目标：`17cc0efe704f92686ad5b60e2bcabeaeacf1cdce`
- 本次最终复审目标/当前 HEAD：`a5b01f076a023c4fde5c8a0fd96be4f59ec39006`
- 复审范围：`af12947..a5b01f0` 完整 diff；R02-07 修复；R02-01～06 回归是否被破坏；最终累计命令。
- 本轮未修改仓库文件、未提交、未 push；所有新原始日志和脚本均写在仓库外 `C:\Users\lpp\AppData\Local\Temp\opencode\du02-independent-r2-final\`。

## 1. Diff 与范围核对

- `af12947..a5b01f0` 共 36 个文件：仅 `server/app.py`、`tests/p3/test_du02_process.py` 两个代码/测试文件，其余为 docs/evidence/tasks。
- `git diff --stat af12947 a5b01f0 -- web/` 为空，前端本轮未改，符合说明。
- `git diff --stat af12947 a5b01f0 -- history/` 为空；`phase2-final-20261208`、`phase2-engineering-close-20261211`、`du-01-ai-reviewed`、`du-02-review-paused-20261214` Tag 指向未变。
- 新增代码只做 CSRF 比较封装，没有新增路由：OpenAPI 仍为 8 条真实路径，无上传/Job/Artifact/下载等 DU-03 假实现。
- 新增行未发现密钥/Token/私有数据；仅测试密码与证据日志。全部 36 个变更文件均为合法 UTF-8、无 U+FFFD 替换字符。
- 开工与收尾 `git status --porcelain` 均为空，分支 `feat/phase3-du02`，无 upstream（未 push）。

## 2. R02-07 修复位置与机制

| 位置 | 变更 |
| --- | --- |
| `server/app.py:136-144` | 新增 `_csrf_values_match(cookie_value, header_value)`：空值返回 False；`hmac.compare_digest` 抛 `TypeError/UnicodeEncodeError` 时返回 False。 |
| `server/app.py:230-237` | 普通 `require_csrf` 改用 `_csrf_values_match`，缺失/不匹配/非 ASCII 统一 403 `csrf_failed`。 |
| `server/app.py:246-252` | `require_logout_csrf` 同样改用该 helper。 |
| `tests/p3/test_du02_process.py:79-143` | 新增真实 Uvicorn + 原始 Latin-1 请求回归：logout 与已登录 `POST /api/projects` 均须 403 `csrf_failed`；随后会话仍有效、项目列表为空。 |

机制核对：helper 只放宽了“非 ASCII 抛异常”这一异常路径，缺失值和不匹配仍为 False；ASCII 正常令牌仍走原 `compare_digest`，未削弱 CSRF。`require_csrf` 后续的 `token_hash`/hash 比对未改。

## 3. 亲自重跑与实测

| 检查 | 命令/脚本 | 实测 |
| --- | --- | --- |
| 新增真实 Uvicorn 非 ASCII 回归 | `pytest tests/p3/test_du02_process.py::test_real_uvicorn_rejects_nonascii_csrf_without_500 -q` | **1 passed in 1.69s**；logout 与项目创建均 403，会话仍有效、项目未写入 |
| 上一轮 Reviewer 原始复现脚本 | `nonascii_csrf.py`（真实 Uvicorn + Latin-1） | 旧 500 已消失：**403 `application/json`、`code=csrf_failed`** |
| 正常 CSRF / 重复 logout / 旧会话 | `final_csrf_matrix.py`（真实 Uvicorn） | **18/18 PASS**：正常创建 201；首次/重复 logout 均 204 且各 2 条清 Cookie；旧会话 me/projects/create 均 401；非 ASCII 创建/logout/PATCH/DELETE 均 403；拒绝后会话 200、项目列表为空、PATCH/DELETE 未改数据 |
| 全量后端 | `.venv\Scripts\python.exe -m pytest -q --junitxml=...\pytest.xml` | **99 passed, 9 subtests passed, 0 failed, 0 skipped**，1 warning，36.10s；XML 108 testcase、0 failure/error/skip，含新增 non-ASCII 用例 |
| 真实浏览器 E2E | `$env:PATH="$PWD\.venv\Scripts;$env:PATH"; npm --prefix web run test:e2e` | **8 passed (21.1s)**；真实 Uvicorn:18002 + Vite:15173 + Chromium，隔离临时数据目录；端口开工前空闲，未遇 Vite 锁，未用 `--bypass-lock` |
| OpenAPI | `.venv\Scripts\python.exe scripts\export_openapi.py --check` | `CHECK OK ... (paths=8)`，exit 0 |
| 文档/历史 | `.venv\Scripts\python.exe scripts\check_phase3.py` | 54 历史 blob、62 需求/验收映射、14 DU、638 活动链接，exit 0 |
| 依赖 | `.venv\Scripts\python.exe -m pip check` | `No broken requirements found.`，exit 0 |
| 格式 | `git diff --check b0b8551..a5b01f0`（另 `17cc0ef..a5b01f0`、`af12947..a5b01f0`） | 均 exit 0 |
| 前端日志核对 | `docs/evidence/DU-02/6c39261/raw/final-web-check.log` | 记录 `22 passed (22)` + typecheck/build 通过；因 `web/` 无 diff，按指示未重复 npm check，接受该日志 |
| 证据清单 | 逐文件 size + SHA-256 | `6c39261/artifacts.json` **57/57** 一致；`b0b8551/artifacts.json` **8/8** 一致 |

E2E 覆盖的 du02 用例（注册、退出/登录、双项目生命周期、刷新、二用户隔离、小屏注册/退出/创建）全部通过，说明共享 CSRF helper 未破坏真实浏览器路径。

## 4. 新发现（本轮新增，均不阻断 HC-02）

### R02-08 低 / 证据可移植性：新清单条目使用 Windows 专用路径

- 位置：`docs/evidence/DU-02/6c39261/artifacts.json`。
- 复现：57 条中 **54 条** 形如 `.\\docs\\evidence\\DU-02\\6c39261\\raw\\...`（反斜杠 + `.\\` 前缀），仅 `contracts/openapi.json`、`requirements-lock.txt`、`web/package-lock.json` 3 条仍为正斜杠相对路径；上一轮 `17cc0ef` 的 32 条全部是 `docs/...` 正斜杠格式。
- 影响：Windows 上 size/SHA-256 校验仍 57/57 通过；但在 POSIX 或按仓库相对路径消费清单的脚本中，`.\docs\...` 不能直接定位，证据清单不能在非 Windows 环境复现。不涉及产品代码、测试或验收结论，属低风险证据格式问题。
- 建议：把 54 条统一改为 `/` 相对路径后重新生成哈希；不改变文件字节。

### R02-09 中 / 潜在，DU-03 补验前置：缓存命中校验对非 ASCII 文本静默失效

- 位置：`server/cache.py:275`（`input_json` 比较）、`:284`、`:286`（result 比较）、`:295`（捕获 `TypeError` 后按 miss 返回）。
- 复现：独立脚本 `cache_nonascii_probe.py` 使用同一 cache 服务、同一 material：
  - `{"reason":"ok"}` → **HIT**；
  - `{"reason":"画面过暗，建议提亮"}` → **MISS**；
  - material 的 target 中出现中文（`{"language":"zh-CN","note":"中文目标"}`）→ **MISS**。
- 原因：`_json_dumps` 使用 `ensure_ascii=False`，持久化 JSON 保留中文；`hmac.compare_digest(str, str)` 对非 ASCII 抛 `TypeError`，被 `lookup_ready` 的 `except TypeError` 当作“损坏缓存”返回 miss。不是 500，也没有伪造命中，但真实中文分析结果/中文目标参数将永远无法命中缓存。
- 影响：DU-02 未暴露分析 API，HC-02 的 UI/生命周期不受影响；但 DU-03 真实分析接入后，中文结果会导致每次重新调用模型，直接违反 AT006“复开相同项目不新增分析API调用”，并带来费用风险。该问题在 `17cc0ef` 已存在，不是本轮 R02-07 修复引入。
- 建议：比较前统一编码（如 `a.encode("utf-8")` 后 `compare_digest`），或对 SHA-256 十六进制摘要比较；补一条中文 result/material 命中用例。该修复与复测应在 DU-03 真实分析缓存验收前完成。

## 5. 信息项（不构成发现）

- `docs/evidence/DU-02/6c39261/review.md` 中 R02-07 的“修复commit”列仍写“工作区修复，待提交”，但 `a5b01f0` 已包含该修复；属文档措辞滞后，建议复审后更新为 `a5b01f0`。当前“最终候选待针对复审、HC-02未执行”的表述与事实一致，无提前通过。
- `raw/nonascii-regression-before.log` 显示修复前测试以读取响应超时失败，而非直接断言 500；修复前的真实 500 已由上一轮 `raw/independent-r2/nonascii-csrf.log` 记录，证据链仍成立。
- 开工时本工作区已有 Uvicorn PID 7624 监听 8000（遗留进程），未参与本次 E2E（专用 18002/15173），未终止、未作为证据。
- 本轮未重跑 `npm --prefix web run check`：`web/` 在 `af12947..a5b01f0` 无任何 diff，上一轮本人已亲自得到 22/22 + build 通过，Developer 的 `final-web-check.log` 计数一致。

## 6. 未运行/未覆盖

- HC-02 人类验收未执行；DU-03 未开始。
- 真实素材上传/Range/Job/下载 API、真实 Worker 安全停止与晚回包、真实模型/Provider 调用与真实分析缓存计数：按正式安排由 DU-03 补验，本 DU 未实现、未提前通过。
- 公网部署、远端 CI/PR、push/Tag 变更：未授权、未执行。
- 浏览器矩阵仅 Chromium（DU-01 既有边界），Firefox/WebKit 未验证。

## 7. 最终结论

R02-07 已按说明修复并经真实 Uvicorn 原始 Latin-1 请求独立复现：logout 与已登录项目创建均为 **403 `csrf_failed`**，无 500；拒绝后会话仍有效、项目未写入。正常 CSRF、重复 logout、旧会话拒绝均未被破坏；全量 pytest **99 passed + 9 subtests**、真实 E2E **8 passed**、OpenAPI/文档/依赖/格式检查全部通过；工作区干净、history 与 Tag 未改。

新发现的 R02-08（证据路径可移植性）与 R02-09（非 ASCII 缓存命中失效）均不影响本轮 R02-07 结论；R02-09 是 DU-03 真实分析缓存验收前必须修复的前置风险，R02-08 建议随证据整理修正。

**最终提交AI复核通过，可进入HC-02。**

HC-02 仍未执行，DU-03 不得开始；R02-09 必须在 DU-03 的 R006/AT006 真实分析缓存补验前修复并复测。
