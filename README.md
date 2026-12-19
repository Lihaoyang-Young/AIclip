# AIclip · 新手视频创作工作台

**当前交付：**DU-01～08及DU-09均已有明确人类通过回执。DU08验收版本`49b7a75`的HC-08和完整远端CI均已通过，PR #27已合并为main `067ed58`；合并后CI `50200711449`通过。

DU10的PR #28已合并为main `e61e448`，校园S1、S2、篮球人工目检通过；但公开记录没有正式HC-10通过回执，口播正式验收、S2补拍证据和成片独立复核仍有缺口，不能将合并写成全量验收。当前用户明确允许在这一顺序例外下开始DU11；不删除DU10原要求，也不授权付费生成、合并或部署。[评论与范围核对](docs/evidence/PR27_PR28_HANDOFF_20261218.md)。

第三阶段使用 **React + TypeScript + FastAPI + SQLite**。既有实现含五转场、0.5x/2x、动态效果、4层透明PIP/原声选择/层序；真实Qwen/ASR、服务器/POSIX/UNC/2h及第三阶段整体验收不在本次通过范围。

DU11正在开发受控辅助生成：素材准备/智能剪辑页提供默认关闭的总开关、用途白名单、AI建议、逐次生成确认、候选预览、采用/舍弃/重生成和真实/AI用量。生成使用现有持久Worker，未采用候选不进入Timeline；真实Provider/实际费用、图生和首尾帧安全参考传输、独立复核与HC11仍未完成。详见[D1契约](docs/evidence/DU-11/baseline-20261218/contract.md)和[实际架构](docs/ARCHITECTURE.md#du11受控辅助生成实际接入开发中未签hc11)。

DU07实现music-only自动避让`ducking@1`、完整最终混音后的已审DSP响度归一化（线性默认/动态单次授权）、不可变AAC copy与最终容器严格样本/包/PCM复核、受保护覆盖范围确认与单次授权/发布fence，以及统一canonical旧快照hash兼容；未新增DDL/关系表/第二Timeline。证据见[R030修复](docs/evidence/DU-07/r030-review-fixes-20261216/summary.md)、[R031实现](docs/evidence/DU-07/r031-20261216/implementation/summary.md)及[HC07最终退修](docs/evidence/DU-07/hc07-layout-retry-20261217/summary.md)。HC07真实听感与失败保旧已由组员验收；真实Qwen/ASR（除HC05明确范围）、服务器/POSIX/UNC/2h及HC08仍未完成，这不是发布或第三阶段完成。

当前R031授权上限随保护全集为48属性×1000=48000（DU06历史为41×1000=41000，DU05历史为8×1000=8000），exact scope与单次消费不变；该上限只是capacity上界，全局`audio_master_policy`冲突只占1条grant。工作区单事务保留Registry与独立preview集合。旧恢复清单、失败与集成边界见[恢复证据](docs/evidence/DU-06/recovery-20261216/plan.md)，其中状态描述按历史时点理解。

DU-04在DU-03真实上传、持久Job/Worker和发布保护上新增：版本化多轨Timeline、旧EditPlan一次转换、稳定Clip/source hash、裁切/移动/排序/删除/替换、字幕与原声/音乐编辑、原片/代理即时预览、expected_revision CAS与整批幂等写入，以及从冻结IR执行的真实FFmpeg导出。删除保留黑色/静音空隙，排序只紧密重排联动组；正式成片经FFprobe和完整解码。[独立R2](docs/evidence/DU-04/flash-experiment/review-r2.md)保留原候选技术结论；最新[HC-04通过回执](https://github.com/Lihaoyang-Young/AIclip/pull/23#issuecomment-7760571543)对应后续审核机集成版，不要求重做已通过体验，保留非阻断建议。

DU-05在DU-04基础上收敛GUI与Agent写路径：`POST /api/projects/{id}/commands`统一接受手动/undo/redo与同一命令Schema；`POST /api/projects/{id}/agent-tasks`把模型规划放到持久`agent_edit` Job（模型HTTP调用不在SQLite写事务内），先做幂等重放再按请求`expected_revision`做项目revision CAS，一次任务整批候选执行后单次CAS提交，成功批次在undo栈只占一步；`GET /api/projects/{id}/timeline/history`返回持久undo/redo栈与事务轨迹；手动编辑按实际改变字段自动写入`protected_properties`（普通Clip不重复保护派生时长；循环音乐独立输出时长`duration_us`任何改变均保护，与源区间同改/同批也不遗漏），Agent修改受保护属性时在单事务复核lease/取消位/active Timeline revision后原子进入`waiting_approval`并给出逐字段旧/新值与摘要（dry-run后Timeline已变则直接`cancelled/proposal_stale`且清空结果），`POST /api/projects/{id}/authorizations`绑定owner、项目、Timeline revision、对象、属性、旧/新摘要、候选指纹与Job后在同一事务创建并消费授权、整批提交，逐字段grants上限为`MAX_CLIPS×受保护属性全集=8000`（不扩大为任意授权、不削减Agent 50命令上限；超限Schema拒绝）；`GET /api/projects/{id}/authorizations`提供消费/失效审计。`GET /api/projects/{id}/workspace`在单个SQLite显式读事务快照中组装项目/Timeline/Job/Asset/Artifact/规划数据；前端对终态Agent结果revision与Timeline不一致的响应拒绝应用并立即有界重同步。旧字幕恢复是系统基线事务，写入`recovery`历史收据并rebase保留的undo/redo快照，使无关手动/Agent撤销重做保留已恢复字幕且导出不再409。AI栏显示项目、真实阶段、Timeline revision、选中片段/轨道/播放位置芯片（选中对象/轨道/播放位置可移除，移除后不进入后续请求与Provider提示），Agent运行期间不冻结手动编辑，迟到或陈旧任务返回409冲突而不覆盖。完整范围见[产品需求](docs/PRD.md)，实际进度见[路线图](docs/ROADMAP.md)，契约见[架构](docs/ARCHITECTURE.md)与[R1修复契约增量](docs/evidence/DU-05/review-fixes/contract-delta.md)，文档来源与归档边界见[文档索引](docs/README.md)，第二阶段原文保存在[历史快照](history/phase2/README.md)。

## 环境准备

- Python 3.13
- Node.js 24 与 npm
- DU-03 媒体上传、分析与导出需要 FFmpeg/FFprobe；DU-02 的账号和项目路径本身不发起媒体处理。DU07精确AAC样本/priming/discard验收需要经实测支持尾部裁剪的FFmpeg：CI固定`n9.1-53-gc00b149001`并校验归档SHA256；Ubuntu 8.0.1/8.1探针不满足，不能靠跳过测试替代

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

## 启动 DU-06 本地开发

在仓库根目录分别打开三个 PowerShell 窗口。API 与 Worker 必须使用相同的 `AICLIP_DATA_DIR` 和显式 Provider 环境；不要把一个窗口设置的变量当成另一个窗口已继承。Agent任务使用Settings既有Qwen兼容接口（`AICLIP_MODEL`默认`qwen3.8-omni-flash`），需要授权人员在环境中提供新的`DASHSCOPE_API_KEY`；不要在文档、日志或旧`.env`中复用Key。

**窗口 1：API 服务**

```powershell
$env:AICLIP_DATA_DIR = "$PWD\runtime\du06"
$env:AICLIP_SECURE_COOKIES = '0'
# 真实评估/Agent所需的新 DASHSCOPE_API_KEY 由授权人员在环境中提供，不写入文档或旧.env。
.\.venv\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 8000
```

**窗口 2：持久 Worker**

```powershell
$env:AICLIP_DATA_DIR = "$PWD\runtime\du06"
$env:AICLIP_SECURE_COOKIES = '0'
# 在同一授权环境中提供新的 Provider 配置；Worker 不读取仓库旧.env。
.\.venv\Scripts\python.exe -m server.worker
```

缺少新配置时，上传/项目功能可用，但模型任务会明确失败并可重试，不会静默换模型。Playwright 的本地 Provider 只属于隔离测试，不是正式运行配置。

DU11视频生成复用当前授权环境提供的`DASHSCOPE_API_KEY`，默认模型`wan2.6-t2v`；可用`AICLIP_GENERATION_MODEL`、`AICLIP_GENERATION_API_URL`和`AICLIP_GENERATION_QUERY_BASE_URL`配置同地域Provider。模型、Endpoint和Key必须同地域；不要把Key写入文档或旧`.env`。界面每次实际视频生成都要求单独确认，提交/查询结果未知时先对账，不用重试碰运气。当前尚未完成真实Provider验收。

**窗口 3：React 页面**

```powershell
npm --prefix web run dev
```

打开 <http://127.0.0.1:5173>，注册一个本机测试账号。随后可新建、打开、重命名和删除真实项目，或进入项目级深链：

```text
/projects/{project_id}/workspace/planning|assets|editing|delivery
```

DU-04/05可在不上模型的情况下体验手动路径：上传视频/音频 → 进入“智能剪辑” → 在“选择素材”中重复加入同一Asset或选择配乐 → 点击轨道Clip后裁切、移动、排序、替换或删除 → 添加/修改字幕并调整原声/音乐 → 用中央“即时预览”定位播放 → “导出当前 Timeline”。也可沿用素材评估、计划确认和开剪；新选段会一次转换为同一正式Timeline。冲突时草稿保留，使用“载入最新”后明确重提；时间轴工具栏的“撤销/重做”每次生成新revision。

DU-05的人机路径（需要真实配置或隔离loopback Provider的Worker）：手动改一个音频Clip音量或循环音乐长度保护相应字段 → 选中视频Clip，在右侧AI栏核对可移除的上下文芯片并输入编辑请求 → Agent只裁切选中片段且保留已保护音量/长度 → 时间轴“撤销”一次回退整批Agent编辑，“重做”生成新revision → 要求Agent修改受保护字段时出现“受保护的手动属性需要确认”，逐字段勾选后点“允许本次覆盖”，授权只消费一次；项目或上下文陈旧时提交返回409并刷新版本；刷新或重开恢复已提交revision与历史；Agent规划期间继续手动编辑会使迟到结果以409冲突失败且不覆盖。缺少Provider配置时`agent_edit`任务明确失败为`provider_not_configured`，不会自动重试或伪成功。

DU06无付费调用手动体验（Worker必须运行）：

1. 上传5秒红片与6秒蓝片（可用FFmpeg色卡），依序加入时间轴；选中第一镜，展开“画面效果与关键帧”。
2. 选交叉溶解/1秒与明确下游规则，点“预检转场与时间变化”，看到11秒→10秒及每对象位移后再“应用已预检效果”。渐明/渐暗在片内；淡黑不扣时长。
3. 点击“三点缓慢推近”或“透明度淡入预设”，预检后应用；高级属性支持缩放/位置/裁切与linear/hold/smoothstep曲线。界面明确区分即时/近似预览，裁切带效果的片段会先显示曲线重映射。
4. 复杂转场点击“渲染低清预览（640×360）”，观察真实Job/取消/失败/缓存状态；低清不替换正式成片。修改revision后旧预览不再显示。
5. “导出当前 Timeline”得到真实720p FFmpeg成片；失败保留上次成功下载，撤销/重做生成新revision。
6. 有授权Provider或隔离测试Provider时，AI栏可“附加下一镜上下文”并核对/移除两镜芯片，让AI整批应用同一效果命令；一次撤销整批，受保护的效果/音量及跨表示覆盖仍须逐字段一次批准。

DU07 R031最小体验（Worker必须运行；仅本地处理，不调用付费Provider）：

1. 上传含对白的原声视频与配乐WAV/MP3，在“智能剪辑”加入视频与音乐轨；选中音乐Clip，勾选“自动避让开关”，可调整阈值/比率/起音/释放/最大衰减后“保存自动避让”。该效果仅影响音乐，基于处理后原声能量/间隙，不做语义识别，纯静音/无原声不降低音乐。
2. 工具栏“响度归一化开关”开启完整最终混音归一化（作用于混音后、AAC封装前；默认仅线性安全增益）；时间轴/预览明确显示“渲染预览”，低清预览与成片共用配置与算法。
3. 点击“渲染低清预览”或“导出当前 Timeline”时，若归一化会覆盖受保护音频片段或需要动态限幅，会先显示“归一化单次许可范围”对话框；preview/export分别按当前purpose/revision/candidate单次授权。
4. 线性不足不会偷偷动态；失败/取消/未达/资源不足不替换旧成功成片或当前revision历史。
5. 成功归一化复用已测DSP AAC并严格校验最终容器精确样本/包/priming/discard/解码PCM hash；旧Artifact仍保留。

旧DU-03项目会一次转换为Timeline。若原来请求字幕但旧计划未保存字幕，页面显示“待恢复”；确认开剪后，持久Worker先通过已配置ASR恢复字幕并保存新版本，再导出。读取项目不会调用Provider；恢复期间的手改不会被迟到结果覆盖。恢复作为系统基线事务写入`recovery`历史收据并rebase保留的手动/Agent历史快照：恢复后撤销/重做无关编辑仍保留字幕且不回到待恢复状态、不重复调用ASR；旧成功成片保持不变。未配置ASR时保留明确警告与上次成片，可继续手动编辑字幕。迁移前建议按部署文档备份SQLite与媒体。

若旧字幕恢复被取消或因手改冲突失败，在当前时间轴点击“恢复旧计划字幕”可按当前版本重新排队；已有手改会保留。此操作仍要求先确认开剪，旧失败记录不会被覆盖。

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

共享宿主并行开发时只覆盖测试端口，不改变产品默认端口/超时，也不复用已有服务：

```powershell
$env:AICLIP_E2E_API_PORT = '18602'
$env:AICLIP_E2E_WEB_PORT = '15673'
$env:AICLIP_E2E_PROVIDER_PORT = '18603'
npm --prefix web run test:e2e
```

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

正式公网部署与DU-05当前整合候选的R-05/HC-05仍未完成；独立技术Review与本地 Provider 的 FFmpeg/loopback 证据只作工程证据。本 DU 不作为生产发布完成证明。DU-03历史真实模型证据保持原提交来源；DU-04/05本地回归不发起真实付费Qwen/ASR调用，自动分析、ASR与Agent使用隔离本地Provider验证真实HTTP/任务/失败/调用计数，不冒充正式真实模型验收，正式Qwen验收仍待授权Provider环境。AT-004～006 的真实资源 API、运行任务删除、分析缓存、真实模型调用计数与 S1/S2 已完成技术补验，HC-03 已通过；审核机重建样例的字节差异和新版媒体未完整解码等限制保留在[人类验收记录](docs/evidence/DU-03/ddb0034/human.md)。详见[验收契约](docs/ACCEPTANCE.md)和[RTM](docs/RTM.md)。

## 开发治理

按[路线图](docs/ROADMAP.md)的声明前置推进。历史上DU-04与DU-09并行、DU-05～08有无人值守隔离开发例外；最新HC-04/09已通过，DU-05/06仍待整合复核与正式模型/人审，不因例外自动通过。独立Reviewer、各自Human Checkpoint、真实运行与累计回归不省略，DU-11仍须等待两线汇流。此次本地整合不授权远端推送、合并或发布。

DU-09 已通过[人工复验](https://github.com/Lihaoyang-Young/AIclip/pull/22#issuecomment-7758487055)。详见[正式验证](docs/evidence/DU-09/formal-verified-20261215/summary.md)。依赖安装与前端构建完成后，从“创意项目”进入“拍摄规划”，可生成/编辑脚本、分镜、拍摄清单和进度；也可直接进入素材阶段。

配置密钥时将 `.env.example` 复制为被 Git 忽略的 `.env`，只在私有文件中填写配置。使用本地HTTP时保留既有 `AICLIP_SECURE_COOKIES=0` 与工作区内 `AICLIP_DATA_DIR` 设置，并显式加载配置启动：

```powershell
.\.venv\Scripts\python.exe -m uvicorn server.app:app --env-file .env --host 127.0.0.1 --port 8000
```

真实规划 API 验证脚本：`python scripts/du09_real_acceptance.py --env-file .env --output outputs/du09-real`。该脚本不使用替身；失败会保留原计划并给出阻塞结果，不能以此跳过真实浏览器和 HC-09。

第二阶段计划基线为 `7bdbd350568eac7f90bbe74253e5bc8818bc9aea`，本地注释 Tag 为 `phase2-final-20261208`。恢复代码时使用隔离检出，不覆盖当前工作；Tag 不等于数据库或媒体备份。

### DU10分镜素材匹配

素材准备阶段新增候选/区间/依据、手工修正、缺口和补拍更新，并可确认匹配后经Worker真实导出。当前为本地开发，三场景实片验收等待原片与人工标注，尚未开放HC-10。输入格式、恢复方式与真实复测命令见[DU10交接](docs/DU10_HANDOFF.md)。

DU10当前匹配已升级为独立原片观察、完整事件文字配对及统一分配。旧匹配将标过期；保留人工选择和缺口。当前离线及浏览器回归通过，新管线真实验收仍待Provider可连接环境，命令及限制见[交接](docs/DU10_HANDOFF.md)。
