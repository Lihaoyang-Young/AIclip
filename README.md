# AIclip · 校园 Vlog 智能剪辑

上传 MP4、应用校园 Vlog 工作流并导出粗剪成片。第二阶段将加入素材评估、创作计划确认和更完整的成片能力。版本目标和发布条件见[第二阶段路线图](docs/ROADMAP.md)和[验收标准](docs/ACCEPTANCE.md)。2026-12-11 的软件运行收尾见[工程收尾记录](docs/evidence/Phase2EngineeringClose.md)。

## 本地启动

使用 Python 3.13、Git，以及能通过 `ffmpeg -version` 和 `ffprobe -version` 检查的 FFmpeg。导出对白字幕需要 FFmpeg 提供 `subtitles` 滤镜（libass），可用 `ffmpeg -filters` 检查。

```bash
python -m venv .venv
```

Windows PowerShell 激活虚拟环境用 `.\.venv\Scripts\Activate.ps1`，WSL 或 macOS 用 `source .venv/bin/activate`。激活后运行：

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
python -m streamlit run app.py --server.address 127.0.0.1
```

接入千问时复制 `.env.example` 为 `.env`，再填入 `DASHSCOPE_API_KEY`。真实素材放在 `samples/`，成片和响应保存在 `outputs/`。

默认的创作工作区先评估素材，显示可用画面、缺口和补拍建议。协作模式依次确认创作计划和开剪，精细控制模式会额外确认策略偏差，全自动模式按预授权继续执行。上传补拍素材或在对话框补充目标后重新评估即可。上次成片仍可查看。选择「快速粗剪」可使用一步生成的入口。

在配置好模型的环境中，可用以下命令从页面复现协作流程。将两个路径换成实际原片，流程会发起至少两次选段相关的模型调用。启用字幕后，有声选段也会调用语音识别。

```powershell
python -m scripts.check_workspace samples/intro.mp4 samples/action.mp4 --target 12 --subtitles
```

### 复现第二阶段开工基线

将第一阶段复现包中的 `15276696_1920_1080_24fps.mp4` 放入 `samples/`。这个样例使用 Pexels 的公开视频，也可从[素材来源](https://www.pexels.com/video/15276696/)获取。配置千问密钥后，在仓库根目录运行：

```powershell
python -m scripts.check_baseline samples/15276696_1920_1080_24fps.mp4
```

命令使用页面默认的真实剪辑管线，会发起一次模型调用。在独立任务目录中保存校验后的方案和成片，并完整解码音视频轨。样例指纹、预期结果和实测记录见 [V0.0 基线](docs/evidence/V0.0.md)。

### 用固定方案联调

从仓库根目录启动。在 Windows PowerShell 设置方案文件，再启动页面。

```powershell
$env:AICLIP_PLAN_FILE = 'tests/fixtures/edit_plan.json'
python -m streamlit run app.py --server.address 127.0.0.1
```

示例方案需要按顺序上传两条 MP4，原片时长分别至少为 7.8 秒和 5.6 秒。也可以将变量指向适合你所用素材的方案 JSON。页面会探测实际时长、校验方案并从上传的原片生成可下载的 MP4。

页面有三种模式，优先级从高到低：

1. **固定方案联调**：设 `AICLIP_PLAN_FILE`，跳过分析器，按固定方案走真实 FFprobe 与 FFmpeg 渲染。
2. **模拟模式**：设 `AICLIP_USE_MOCK=1`，用固定样例结果，不调用模型；页面会标明结果不代表真实分析。
3. **真实管线**（默认）：复制 `.env.example` 为 `.env`，再填入 `DASHSCOPE_API_KEY`。`.env` 已被 git 忽略，`.env.example` 受版本控制，**不要往里写真实密钥**。

切模式时注意：前两个变量都会覆盖默认行为，回到真实管线要把它们都清掉。真实模型调用较慢（46 秒素材实测单次约 2.5 分钟），纯界面调试建议用模拟模式。

在原任务中再次点击「生成粗剪」，会沿用已保存的原片。重试失败时仍可预览和下载上次成功的成片。要单独剪另一组素材，点击「新建任务」。真实管线和固定方案模式会显示每份素材的编号、时长和原声音轨状态。

真实管线可填写成片目标时长，模型按内容组织镜头。展开「字幕、声音和转场」可启用对白字幕、静音原声、淡黑转场，或上传可用于成片的 MP3、WAV、M4A 配乐。配乐会循环，并以较低音量与原声混合。启用字幕且识别到对白时，字幕直接写入画面，预览和下载后播放均无需另行开启。有声选段的对白识别使用同一个千问 API 密钥，服务地址默认沿用千问的域名，可用 `AICLIP_ASR_API_URL` 单独配置。识别失败或配乐不可用时，页面会提示并继续导出。

## 第一阶段代码入口

| 工作包 | 主要文件 | 独立调试方式 | 分支 |
| --- | --- | --- | --- |
| 成员 1 · 视频理解 | `core/analyzer.py`、`core/prompts/` | 真实原片、代理视频及模型响应 | `feat/analyzer` |
| 成员 2 · 剪辑引擎 | `core/editor.py` | 读取 `tests/fixtures/edit_plan.json`，把其素材 ID 映射到本地原片 | `feat/editor` |
| 成员 3 · Web 界面 | `app.py` | 从 `job_result.json` 取得模拟结果元数据，用本地 MP4 验证预览与下载 | `feat/ui` |
| 成员 4 · 架构、集成和测试 | `core/schemas.py`、`core/workflow.py`、`core/pipeline.py`、`workflows/`、`tests/fixtures/`、`.github/` | 替身分析器和编辑器，随后切换真实模块 | `feat/integration` |

## 公共接口

1. 界面按上传顺序生成 `video_01`、`video_02` 等 ID，并把任务内的保存路径装入 `Upload`。
2. `run_pipeline(uploads, workflow_id, job_dir)` 负责 FFprobe 探测并生成 `Source`，再用 `load_workflow(workflow_id)` 加载 `campus_vlog_v1`。
3. `analyze(sources, workflow, job_dir)` 使用 `qwen3.8-omni-flash`，返回待校验的 JSON 正文。代理视频沿用各原片的相对时间基准。
4. `validate_plan(raw, sources, workflow_id)` 校验素材 ID、秒数范围和顺序，返回 `EditPlan`。剪辑 JSON 见 `tests/fixtures/edit_plan.json`。
5. `render(plan, sources, job_dir)` 按 `clips` 顺序从原片裁切、拼接并返回 MP4 路径。管线成功时返回 `JobResult(status="success", output_path=..., plan=...)`，失败时返回 `JobResult(status="error", error=...)`。

## 提交与合并

每人从 `main` 创建自己的工作分支。PR 写明需求 ID、测试用例 ID、运行命令及验收证据。接口变更先由成员 4 同步契约、样例与说明，再让受影响分支更新。成员 4 在离线测试和冒烟检查通过后合并。
