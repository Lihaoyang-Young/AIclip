# AIclip · 新手视频创作工作台

第三阶段使用 **React + TypeScript + FastAPI + SQLite**。DU-01～03已通过各自人类关卡；当前为 **DU-04：统一Timeline IR与基础手动编辑**（Developer验证/独立Review待完成），并与隔离工作区中的DU-09并行。

DU-04在DU-03真实上传、持久Job/Worker和发布保护上新增：版本化多轨Timeline、旧EditPlan一次转换、稳定Clip/source hash、裁切/移动/排序/删除/替换、字幕与原声/音乐编辑、原片/代理即时预览、expected_revision CAS与整批幂等写入，以及从冻结IR执行的真实FFmpeg导出。删除保留黑色/静音空隙，排序只紧密重排联动组；正式成片经FFprobe和完整解码。独立R-04和HC-04尚未执行，本页不是验收通过声明。完整范围见[产品需求](docs/PRD.md)，实际进度见[路线图](docs/ROADMAP.md)，第二阶段原文保存在[历史快照](history/phase2/README.md)。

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

## 启动 DU-04 本地开发

在仓库根目录分别打开三个 PowerShell 窗口。API 与 Worker 必须使用相同的 `AICLIP_DATA_DIR` 和显式 Provider 环境；不要把一个窗口设置的变量当成另一个窗口已继承。

**窗口 1：API 服务**

```powershell
$env:AICLIP_DATA_DIR = "$PWD\runtime\du04"
$env:AICLIP_SECURE_COOKIES = '0'
# 真实评估所需的新 DASHSCOPE_API_KEY 由授权人员在环境中提供，不写入文档或旧.env。
.\.venv\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 8000
```

**窗口 2：持久 Worker**

```powershell
$env:AICLIP_DATA_DIR = "$PWD\runtime\du04"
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

DU-04可在不上模型的情况下体验手动路径：上传视频/音频 → 进入“智能剪辑” → 在“选择素材”中重复加入同一Asset或选择配乐 → 点击轨道Clip后裁切、移动、排序、替换或删除 → 添加/修改字幕并调整原声/音乐 → 用中央“即时预览”定位播放 → “导出当前 Timeline”。也可沿用素材评估、计划确认和开剪；新选段会一次转换为同一正式Timeline。冲突时草稿保留，使用“载入最新”后明确重提。

`AICLIP_DATA_DIR` 指向需要持久保存的 SQLite 和项目数据根，重启同一命令即可恢复。上传默认单文件上限512MiB，可用 `AICLIP_MAX_UPLOAD_BYTES` 设置正整数字节数；raw multipart请求和实际文件内容分别受限。`AICLIP_SECURE_COOKIES=0` **仅用于本机 HTTP 开发**；生产部署必须使用安全 HTTPS 和 Secure Cookie，详见[部署契约](docs/DEPLOYMENT.md)。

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

正式公网部署和DU-04独立Review/HC仍未完成；本地 Provider 的 FFmpeg 成片只作工程证据。本 DU 不作为生产发布完成证明。DU-03历史真实模型证据保持原提交来源；DU-04验证不发起真实付费Provider调用，自动分析与ASR使用隔离本地Provider。详见[验收契约](docs/ACCEPTANCE.md)和[RTM](docs/RTM.md)。

## 开发治理

按 `tasks/DU-01.md` 至 `tasks/DU-14.md` 顺序推进。每个 DU 必须经过真实运行、累计回归和独立 Reviewer，最后停在唯一 Human Checkpoint。DU-02 已通过 Developer、独立 Reviewer 和 HC-02 人类验收；AT-004～006 的真实路径子项仍按正式安排由 DU-03 累计补验。

第二阶段计划基线为 `7bdbd350568eac7f90bbe74253e5bc8818bc9aea`，本地注释 Tag 为 `phase2-final-20261208`。恢复代码时使用隔离检出，不覆盖当前工作；Tag 不等于数据库或媒体备份。
