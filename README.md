# AIclip · 新手视频创作工作台

第三阶段正在把已有剪辑核心迁移为 **React + TypeScript + FastAPI**。当前交付到 **DU-01：项目首页、四阶段导航、真实服务元信息和可交互工作区骨架**。上传、账号、AI 对话和实际导出尚未接入新入口，页面会明确显示原型边界，不会返回假成功。

完整范围见[产品需求](docs/PRD.md)，实际进度见[路线图](docs/ROADMAP.md)，第二阶段原文保存在[历史快照](history/phase2/README.md)。

## 环境准备

- Python 3.13
- Node.js 24 与 npm
- 运行第二阶段媒体回归时需要 FFmpeg/FFprobe；DU-01 页面骨架本身不发起媒体处理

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

## 启动 DU-01

在仓库根目录分别打开两个 PowerShell 窗口。

**窗口 1：API 服务**

```powershell
.\.venv\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 8000
```

**窗口 2：React 页面**

```powershell
npm --prefix web run dev
```

打开 <http://127.0.0.1:5173>。Vite 将 `/api` 同源代理到 FastAPI；不需要也不应配置宽松 CORS。健康与版本接口为：

- `GET http://127.0.0.1:8000/api/health`
- `GET http://127.0.0.1:8000/api/meta`

页面可体验：两种创作入口、`/workspace/planning|assets|editing|delivery` 四阶段导航、深链刷新、素材栏和 AI 栏收起，以及服务失败后的可见错误和重试。项目保存、上传、AI 对话和导出属于后续 DU。

## 验证

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\export_openapi.py --check
.\.venv\Scripts\python.exe scripts\check_phase3.py
npm --prefix web run check
$env:PATH = "$PWD\.venv\Scripts;$env:PATH"
npm --prefix web run test:e2e
```

`scripts/check_phase3.py` 核对第二阶段本地 Tag、54 个历史 Git blob、62 条需求及验收映射、14 个 DU 和活动文档链接。`CHECKSUMS.md` 是 2026-12-11 原始文档包的导入清单；活动文档后续变化以 Git 为准，历史文件不得改写。

修改 API 响应模型后，同步机器可读契约和前端类型：

```powershell
.\.venv\Scripts\python.exe scripts\export_openapi.py
npm --prefix web run generate:api
```

## 静态构建与深链

```powershell
npm --prefix web run build
.\.venv\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 8000
```

构建后也可直接打开 `http://127.0.0.1:8000/workspace/editing`；FastAPI 会为非 API 路径返回 React 入口。正式部署、账号、数据库和 Worker 尚未交付，不能把本地骨架视为生产可用。

## 开发治理

按 `tasks/DU-01.md` 至 `tasks/DU-14.md` 顺序推进。每个 DU 必须经过真实运行、累计回归和独立 Reviewer，最后停在唯一 Human Checkpoint；未经前一关人类明确通过，不启动下一 DU。未经明确授权，不 push、建 PR、合并或部署到公网。

第二阶段计划基线为 `7bdbd350568eac7f90bbe74253e5bc8818bc9aea`，本地注释 Tag 为 `phase2-final-20261208`。恢复代码时使用隔离检出，不覆盖当前工作；Tag 不等于数据库或媒体备份。
