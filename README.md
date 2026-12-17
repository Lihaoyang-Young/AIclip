# AIclip · 新手视频创作工作台

第三阶段使用 **React + TypeScript + FastAPI + SQLite**。DU-01 的真实骨架、DU-02 的账号/权限/持久项目及 DU-03 的真实粗剪与持久任务均已通过各自 Human Checkpoint；DU-03 PR #20 已按用户授权合并。当前开发线只负责并持续推进DU-04；DU-09由其他组员负责，进度以组员确认为准。两者均尚未通过功能验收。

DU-03 已接通流式视频/音频上传、FFprobe、稳定 Asset、持久 Job/Worker、三模式批准、FFmpeg 粗剪、字幕/配乐/淡黑、失败保留和 Range 下载。真实 S1/S2、模型计数、累计回归和独立 AI Review 已完成；HC-03 已记录用户实际听看通过，同时保留首次参数纠正及切换/收尾略突兀的反馈。完整范围见[产品需求](docs/PRD.md)，实际进度见[路线图](docs/ROADMAP.md)，文档来源与归档边界见[文档索引](docs/README.md)，第二阶段原文保存在[历史快照](history/phase2/README.md)。

## 环境准备

- Python 3.13
- Node.js 24 与 npm
- DU-03 媒体上传、分析与导出需要 FFmpeg/FFprobe；DU-02 的账号和项目路径本身不发起媒体处理

在仓库根目录创建隔离环境并安装锁定依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
npm ci --prefix web
```

首次运行浏览器测试前安装 Chromium：

```powershell
npm --prefix web exec -- playwright install chromium
```

## 启动 DU-03 本地开发

在仓库根目录分别打开三个 PowerShell 窗口。API 与 Worker 必须使用相同的 `AICLIP_DATA_DIR` 和显式 Provider 环境；不要把一个窗口设置的变量当成另一个窗口已继承。

**窗口 1：API 服务**

```powershell
$env:AICLIP_DATA_DIR = "$PWD\runtime\du03"
$env:AICLIP_SECURE_COOKIES = '0'
# 真实评估所需的新 DASHSCOPE_API_KEY 由授权人员在环境中提供，不写入文档或旧.env。
.\.venv\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 8000
```

**窗口 2：持久 Worker**

```powershell
$env:AICLIP_DATA_DIR = "$PWD\runtime\du03"
$env:AICLIP_SECURE_COOKIES = '0'
# 在同一授权环境中提供新的 Provider 配置；Worker 不读取仓库旧.env。
.\.venv\Scripts\python.exe -m server.worker
```

缺少新配置时，上传/项目功能可用，但模型任务会明确失败并可重试，不会静默换模型。Playwright 的本地 Provider 只属于隔离测试，不是正式运行配置。

**窗口 3：React 页面**

```powershell
npm --prefix web run dev
```

打开 <http://127.0.0.1:5173>，注册一个本机测试账号。随后可新建、打开、重命名和删除真实项目，或进入项目级深链：

```text
/projects/{project_id}/workspace/planning|assets|editing|delivery
```

`AICLIP_DATA_DIR` 指向需要持久保存的 SQLite 和项目数据根，重启同一命令即可恢复。DU-03 上传默认单文件上限512MiB，可用 `AICLIP_MAX_UPLOAD_BYTES` 设置正整数字节数；raw multipart请求和实际文件内容分别受限。`AICLIP_SECURE_COOKIES=0` **仅用于本机 HTTP 开发**；生产部署必须使用安全 HTTPS 和 Secure Cookie，详见[部署契约](docs/DEPLOYMENT.md)。

Vite 将 `/api` 同源代理到 FastAPI，不需要也不应配置宽松 CORS。健康与版本接口为：

- `GET http://127.0.0.1:8000/api/health`
- `GET http://127.0.0.1:8000/api/meta`

会话 Cookie 为 HttpOnly；修改请求使用会话绑定的 CSRF 双提交 Cookie。数据库不保存明文密码、原始会话或原始 CSRF 令牌。

## 验证

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\export_openapi.py --check
.\.venv\Scripts\python.exe scripts\check_phase3.py
npm --prefix web run check
$env:PATH = "$PWD\.venv\Scripts;$env:PATH"
npm --prefix web run test:e2e
```

测试包括真实进程重启、不同及同规范用户名并发注册、CSRF、会话撤销、项目 CAS/幂等、两用户隔离、迁移失败回滚和缓存键失效。Playwright 使用独立端口和每次唯一的隔离数据目录，不污染正式账号和项目。

`scripts/check_phase3.py` 核对第二阶段本地 Tag、54 个历史 Git blob、62 条需求及验收映射、14 个 DU 和活动文档链接。`CHECKSUMS.md` 是原始文档包的导入清单；活动文档后续变化以 Git 为准，历史文件不得改写。

`.gitattributes` 对 `history/**` 明确设置 `-text`，即使 Windows 使用 `core.autocrlf=true` 也不得转换历史快照的原始字节。旧工作树若已发生CRLF转换，请使用新的干净检出；不要逐个改写历史文件或放宽blob断言。

修改 API 响应模型后，同步机器可读契约和前端类型：

```powershell
.\.venv\Scripts\python.exe scripts\export_openapi.py
npm --prefix web run generate:api
```

## 静态构建与项目深链

```powershell
npm --prefix web run build
$env:AICLIP_SECURE_COOKIES = '0'
.\.venv\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 8000
```

FastAPI 会为非 API 的 React 路径返回入口。登录并创建项目后，可直接刷新 `/projects/<项目ID>/workspace/editing`，不会空白或隐式选择其他项目。

正式公网部署和 Timeline 手动编辑尚未交付；本地 Provider 的 FFmpeg 成片只作工程证据，真实 Qwen/ASR 技术结果也不替代人工音画与创作质量验收。本 DU 不作为生产发布完成证明。AT-004～006 的真实资源 API、运行任务删除、分析缓存、真实模型调用计数与 S1/S2 已完成技术补验，HC-03 已通过；审核机重建样例的字节差异和新版媒体未完整解码等限制保留在[人类验收记录](docs/evidence/DU-03/ddb0034/human.md)。详见[验收契约](docs/ACCEPTANCE.md#du-02--du-03-累计补验安排)和[RTM](docs/RTM.md)。

## 开发治理

DU09 拍摄规划已在独立本地分支实现；正式前端构建/37项测试、DU09浏览器2项及真实模型闭环已通过，并经独立技术复核，等待[HC-09](docs/evidence/DU-09/formal-verified-20261215/human.md)。详见[正式验证](docs/evidence/DU-09/formal-verified-20261215/summary.md)。依赖安装与前端构建完成后，从“创意项目”进入“拍摄规划”，可生成/编辑脚本、分镜、拍摄清单和进度；也可直接进入素材阶段。

配置密钥时将 `.env.example` 复制为被 Git 忽略的 `.env`，只在私有文件中填写配置。使用本地HTTP时保留既有 `AICLIP_SECURE_COOKIES=0` 与工作区内 `AICLIP_DATA_DIR` 设置，并显式加载配置启动：

```powershell
.\.venv\Scripts\python.exe -m uvicorn server.app:app --env-file .env --host 127.0.0.1 --port 8000
```

真实规划 API 验证脚本：`python scripts/du09_real_acceptance.py --env-file .env --output outputs/du09-real`。该脚本不使用替身；失败会保留原计划并给出阻塞结果，不能以此跳过真实浏览器和 HC-09。

按[路线图](docs/ROADMAP.md)的声明前置推进。自2026-12-15起，DU-04多轨时间轴与DU-09拍摄规划并行，但当前开发线只负责DU-04，DU-09由其他组员负责。两线分别使用隔离分支、独立Reviewer及各自Human Checkpoint；DU-11在两线汇流前不得开始。每个DU仍必须经过真实运行和累计回归。DU-01～03已通过各自人类验收；AT-004～006的真实路径子项已在DU-03累计补验。

第二阶段计划基线为 `7bdbd350568eac7f90bbe74253e5bc8818bc9aea`，本地注释 Tag 为 `phase2-final-20261208`。恢复代码时使用隔离检出，不覆盖当前工作；Tag 不等于数据库或媒体备份。

### DU10分镜素材匹配

素材准备阶段新增候选/区间/依据、手工修正、缺口和补拍更新，并可确认匹配后经Worker真实导出。当前为本地开发，三场景实片验收等待原片与人工标注，尚未开放HC-10。输入格式、恢复方式与真实复测命令见[DU10交接](docs/DU10_HANDOFF.md)。

DU10当前匹配已升级为独立原片观察、完整事件文字配对及统一分配。旧匹配将标过期；保留人工选择和缺口。当前离线及浏览器回归通过，新管线真实验收仍待Provider可连接环境，命令及限制见[交接](docs/DU10_HANDOFF.md)。
