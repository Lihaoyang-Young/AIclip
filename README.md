# AIclip · 新手视频创作工作台

第三阶段使用 **React + TypeScript + FastAPI + SQLite**。当前开发到 **DU-02：注册登录、10 人上限、两用户隔离和可持久恢复的真实项目**。DU-01 的首页、四阶段导航、真实服务元信息和工作区布局继续保留。

DU-03 正在交付真实粗剪。当前已新增流式MP4上传、内容hash、真实FFprobe、稳定Asset、项目CAS及带权限的Range/HEAD媒体读取；真实模型分析、持久Worker和实际导出仍在本DU后续切片，未开放的能力不会返回假成功。完整范围见[产品需求](docs/PRD.md)，实际进度见[路线图](docs/ROADMAP.md)，第二阶段原文保存在[历史快照](history/phase2/README.md)。

## 环境准备

- Python 3.13
- Node.js 24 与 npm
- 运行第二阶段媒体回归时需要 FFmpeg/FFprobe；DU-02 的账号和项目路径本身不发起媒体处理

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

## 启动 DU-02

在仓库根目录分别打开两个 PowerShell 窗口。

**窗口 1：API 服务**

```powershell
$env:AICLIP_DATA_DIR = "$PWD\runtime\du02"
$env:AICLIP_SECURE_COOKIES = '0'
.\.venv\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 8000
```

**窗口 2：React 页面**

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

测试包括真实进程重启、10 人注册竞争、CSRF、会话撤销、项目 CAS/幂等、两用户隔离、迁移失败回滚和缓存键失效。Playwright 使用独立端口和每次唯一的隔离数据目录，不消耗真实账号名额。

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

正式公网部署、真实上传/模型/Worker、Timeline 编辑和成片导出尚未交付；本 DU 不作为生产发布完成证明。AT-004～006 的真实资源 API、运行任务删除和真实分析调用计数按负责人确认的安排由 DU-03 累计补验，详见[验收契约](docs/ACCEPTANCE.md#du-02--du-03-累计补验安排)。

## 开发治理

按 `tasks/DU-01.md` 至 `tasks/DU-14.md` 顺序推进。每个 DU 必须经过真实运行、累计回归和独立 Reviewer，最后停在唯一 Human Checkpoint。DU-02 已通过 Developer、独立 Reviewer 和 HC-02 人类验收；AT-004～006 的真实路径子项仍按正式安排由 DU-03 累计补验。

第二阶段计划基线为 `7bdbd350568eac7f90bbe74253e5bc8818bc9aea`，本地注释 Tag 为 `phase2-final-20261208`。恢复代码时使用隔离检出，不覆盖当前工作；Tag 不等于数据库或媒体备份。
