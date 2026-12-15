# DU-03 D-03-1 实施契约

日期：2026-12-14。基线：`dc2358d79506c831b2f81ef4aa9c48450ee8fb6f`。本文件是实施与复审依据，不代表功能已经实现或通过。

## 1. 需求拆解与真实调用链

DU-03覆盖P3-R007～015及AT007～015，并在HC-03前补齐DU-02 AT004～006真实子项。必须实现：

1. 多MP4上传、内容hash、稳定Asset ID、同名隔离、追加不重编号、流选择与可剪范围。
2. 服务端持久化素材评估、CreationPlan缺口/补拍、三种模式、版本绑定批准和事件轨迹。
3. Qwen选段、完整prompt覆盖、Validator程序修复/一次模型重提、裁切理由。
4. ASR、源时间到成片字幕、原声、配乐循环/回退、淡黑和短末帧。
5. 独立Worker、持久Job、幂等、并发、取消、重试、租约/心跳、崩溃interrupted。
6. 从原片FFmpeg渲染、完整解码、不可变Artifact、Range预览/下载、旧成功保留。
7. React真实页面恢复状态、修改目标后新版本、失败提示与上一成片可下载。

现有真实可复用入口：

| 职责 | 复用 | 必须替换/修正 |
| --- | --- | --- |
| 探测 | `core.pipeline._probe_source` 的流/起点/终点语义，提取公开适配 | `duration_s`是可剪终点非容器时长；保存所选流；拒绝坏媒体 |
| 分析 | `core.analyzer` 的代理、payload、SSE、超时和密钥脱敏 | 不在HTTP请求中执行；不自动读旧 `.env`；生产Provider host白名单 |
| 评估 | `core.creation.parse_creation`、`ASSESSMENT_CONTRACT` | 无效结果不写缓存/计划；素材ID映射到服务端Asset |
| 计划 | `core.validator.review_plan`、0.05秒边界修复 | 一次有界模型重提；非法计划不得渲染；完整prompt/hash入键 |
| 模式 | `core.workspace` 的阶段/工具白名单/Must/Should/May语义 | 内存RLock、 `_approved`、Streamlit session全部改为SQLite服务 |
| ASR | `core.transcription` 的区间、分块、失败warning | 使用 `audio_stream_index` 而非硬编码 `0:a:0`；持久记录调用 |
| 渲染 | `core.editor.render_with_options` 的帧/采样、PCM、字幕烧录、配乐和淡黑 | 每attempt独立目录；完整解码；不可变Artifact；可取消子进程 |
| 存储 | `AtomicFileStore`、严格JSON、`ResourceService`归属查询 | 上传流式限额；DB/文件对账；真实Range/下载权限 |

旧 `Workspace`、Streamlit入口和EditPlan不会成为长期第二真源。DU-03仅把EditPlan作为过渡计划文档；DU-04才实现统一Timeline IR、多轨和手动编辑。

## 2. 样例与有效/无效契约

样例来源、完整hash、时长、目标和容差在 `samples.md` 与 `raw/sample-inventory.json` 已运行前冻结。S1/S2公开素材在本机既有目录可用，不是缺失；CI或小样E2E使用FFmpeg现场生成的可共享媒体，并明确与真实S1区分。

### 有效Asset响应样例（示意值）

```json
{
  "asset_id": "9e3ac0c0f2d548b3a2b55ef8e3a5d101",
  "project_id": "0c6e6b426a224d4c944d4147fb0ad201",
  "media_type": "video",
  "origin": "upload",
  "display_name": "01-context.mp4",
  "content_hash": "5dbdd8150105196c22ea3e646de1c40673ce56044bd8554fdf30db34e38fa687",
  "size_bytes": 11276953,
  "probe": {
    "video_start_us": 0,
    "video_end_us": 24000000,
    "has_audio": true,
    "video_stream_index": 0,
    "audio_stream_index": 1
  },
  "source_range": {"start_us": 0, "end_us": 24000000},
  "created_at": "2026-12-14T08:00:00Z"
}
```

以上为结构有效样例，不是实际运行证据；hash字段必须始终为完整64位十六进制。API与持久化新时间字段采用整数微秒、半开 `[start,end)`；仅在Core适配边界转换为有限float秒。禁止bool、NaN、Inf、负数和 `start>=end`。

### 有效任务与批准样例

```json
{
  "expected_revision": 3,
  "asset_ids": ["9e3ac0c0f2d548b3a2b55ef8e3a5d101"],
  "goal": "38秒交代场地、比赛和结果",
  "target_duration_us": 38000000,
  "prompt": null,
  "skill_id": "campus",
  "idempotency_key": "browser-generated-unique-key"
}
```

```json
{
  "expected_revision": 5,
  "milestone": "creation",
  "plan_revision": 1,
  "plan_hash": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
}
```

模式来自服务端项目状态 `auto|collaborative|fine`；`automatic`只能由服务端auto策略写入，客户端不能提交owner、角色、storage_key、绝对路径或automatic=true。

无效样例必须覆盖：未知/他人asset_id、空文件、坏MP4、超限、非有限时间、计划未知ID/越界/缺reason、陈旧plan_hash/revision、阶段外工具、自动批准伪造、同幂等键不同请求。失败不得创建ready缓存、计划批准、Artifact或成功下载。

## 3. SQLite v2 迁移与备份

保留 `_V1_STATEMENTS` 和其checksum原样。新增顺序v2，不改写历史迁移：

- `assets` 增加 `size_bytes`、`mime_type`、`idempotency_key`、`request_hash`，并以项目/owner/幂等键唯一约束保证并发上传幂等；真实新上传在服务端要求大小/MIME非空，旧种子/迁移行可空并明确边界。v2仍属未发布DU内迭代，不修改已发布v1。
- `jobs` 增加 `idempotency_key`、`request_hash`、`input_json`、`result_json`、`error_message`、`retry_of_job_id`、`finished_at`、`lease_generation`。
- 新唯一约束：同项目/owner/type/idempotency_key唯一；同项目/type/input_hash仅允许一个queued/running/waiting_approval活跃Job。已有重复数据使迁移可读失败并保留备份，不静默去重。
- `artifacts` 增加 `mime_type`、`metadata_json`；同Job同kind唯一，允许一个渲染Job分别登记MP4和必要字幕文档。
- 新增 `plan_approvals`：approval_id、项目/owner、milestone、plan_revision、plan_hash、mode、automatic、created_at。
- 新增 `job_events`：job_id、递增seq、stage/action/status、严格payload_json、created_at。
- `project_documents` 继续承载版本化creation_plan、edit_plan和conversation；文档payload_hash必存。

迁移框架接受从空库依次执行1→2，以及已有v1执行2；逐条校验 `[1..current]` 和每个checksum。按版本检查对应表集，不能要求v1在迁移前已有v2表。已有v1在v2 DDL前自动创建WAL-aware一致性备份；注入任一DDL/备份失败须全回滚，原库和已有数据可用。未来版本、断链、checksum篡改继续拒绝。v1 Asset缺探测/大小/MIME时保留数据但返回409 `asset_metadata_incomplete`，要求重新上传，不自动编造元数据。

`SCHEMA_VERSION=2`、`APP_BUILD=3.0.0-du03` 与API/web版本在实际代码切片同步更新。迁移不改变项目/计划既有revision含义。

## 4. ProjectState、文档、revision与批准

- `project_revision`只作项目状态CAS和审计编号；上传、模式/目标变化、计划发布、批准、当前Artifact指针变化均在短事务递增。
- creation/edit文档分别有单调revision和payload hash；`state_json`只存受控引用，不接受客户端任意JSON覆盖。
- Job `input_revision`记录创建时项目revision；`input_hash`冻结语义输入（Asset内容/流/区间、计划hash、模型/prompt/Skill/options/Schema）。
- 项目改名和阶段导航可增project_revision，但**不改变**分析缓存键、批准或渲染语义input_hash。
- 计划/媒体/prompt/Skill/options/模式变化使相应旧批准失效；旧记录保留为历史，不可恢复为当前批准。
- 当前Artifact发布是否更新 `last_success_artifact_id` 由当前计划hash+语义input_hash决定，不仅比较project_revision。旧revision成功可保留历史，但不覆盖新当前预览。
- conversation持久化用户目标修改；重新评估产生新creation/edit引用并使旧批准失效，last_success不动。

三模式服务端状态机：

- auto：仅服务端自动批准creation/cut并推进；Must不放宽。
- collaborative：creation确认→selection→cut确认→render。
- fine：存在策略偏好时，creation确认→selection→preference确认→cut确认→render。
- 阶段外工具、旧修订渲染、自动批准伪造均拒绝并写job/event轨迹。

## 5. API与权限边界

实际路由均以 `/api` 为前缀并注册在SPA catch-all之前：

| 方法 | 路径 | 语义 |
| --- | --- | --- |
| POST | `/projects/{project}/assets` | 单文件multipart流式上传；UI多文件逐个提交；201/幂等200 |
| GET | `/projects/{project}/assets` | 稳定创建顺序列表 |
| GET | `/projects/{project}/assets/{asset}/media` | 原片inline/attachment、Range、HEAD |
| GET | `/projects/{project}/workspace` | 项目受控state、Asset、当前计划、Job、Artifact和待批准里程碑 |
| POST | `/projects/{project}/assessment-jobs` | 冻结评估输入，持久Job；新建201/幂等或活跃去重200 |
| — | selection/render入队 | 不另开公开路由；creation/cut批准通过后由下面的plan-approvals自动入队，fine先需preference |
| GET | `/projects/{project}/jobs`；`/jobs/{job}` | 项目内状态/进度/结果/错误 |
| POST | `/projects/{project}/jobs/{job}/cancel` | 协作取消；重复取消幂等 |
| POST | `/projects/{project}/jobs/{job}/retry` | failed/interrupted创建新Job/attempt，原历史不改写 |
| POST | `/projects/{project}/plan-approvals` | CAS+当前plan hash+模式+阶段验证 |
| GET | `/projects/{project}/artifacts` | ready/历史元数据，不暴露storage_key |
| GET | `/projects/{project}/artifacts/{artifact}/download` | attachment或受控inline、Range、HEAD |

所有嵌套资源同时校验project+owner+资源关系。未登录401；他人、未知、错误项目统一404。修改请求复用会话绑定CSRF和同源检查，包括上传/批准/取消/重试。deleting/deleted项目禁止新上传、Job和批准；晚回包不得复活资源。

上传在认证/CSRF后才解析表单；使用 `UploadFile` 分块复制而非整文件内存。服务端生成asset_id/storage_key，限制实际字节和文件数，默认单文件上限512MiB（配置化，实测记录）。坏文件/超限/DB失败无ready行、无可用媒体，staging和孤儿可恢复清理。

`python-multipart` 已在lock中但漏在 `requirements.txt`，实现时同步直接依赖声明和锁，不另行猜测版本。

## 6. Job、Worker与恢复

状态：`queued → running → waiting_approval/succeeded/failed/cancelled/interrupted`。waiting_approval释放lease但可由批准事务推进；retry只从failed/interrupted创建新Job，attempt递增且retry_of指向旧Job。

- `POST`创建使用 `BEGIN IMMEDIATE`、幂等request_hash和活跃input_hash去重；前端disabled不是服务端替代。
- 独立进程 `python -m server.worker` 与API共享 `AICLIP_DATA_DIR`；原子claim、lease_owner、递增lease_generation/fencing、心跳和进度。
- 模型/FFmpeg不持SQLite写事务。默认render并发1；分析和总并发配置化，实测不超限。
- 取消先写cancel_requested；Worker在代理、模型返回、ASR和渲染检查点停止。FFmpeg改用可终止Popen/进程组包装，取消/崩溃清理attempt staging，不发布半成品。
- 启动对账：过期running→interrupted；queued+cancel→cancelled；waiting_approval保留；pending Artifact不得冒充ready；孤儿pending文件清理，已ready文件不删。
- 旧lease或取消/删除项目的晚回包写Job/Artifact必须fencing失败。Worker结束后协调项目deleting；无活跃Job时允许同事务最终删除，文件回收只影响目标项目。
- API错误只给脱敏code/message/trace_id；FFmpeg stderr和Provider响应不得泄露绝对路径、prompt、密钥或长Base64。

## 7. 分析、缓存与真实计数

- 评估和选段经Analyzer适配层；默认模型仍为 `qwen3.8-omni-flash`，ASR仍为 `qwen-audio-3.1-asr-flash`。不得因子代理授权替换产品模型。
- 新Worker只读显式服务端配置；缺少新配置时在调用前失败为 `provider_not_configured`，不得回退读取仓库旧 `.env`。
- 生产默认仅批准DashScope域名；回环HTTP Provider只用于显式测试配置并标离线替身。
- 缓存material包含有序Asset ID/hash、所选流、源区间、模型ID/revision、完整prompt hash、Skill ID/version/完整快照hash、相关参数/target、Analyzer版本和结果Schema。cache prompt与实际Analyzer调用共用；selection的CreationPlan target去除revision/ref，改用语义内容SHA-256。字幕/原声/淡黑/配乐、协作模式和项目改名/导航不改变Analyzer语义，仍冻结在Job输入但不造成额外分析调用；target时长保留在键内。
- 先查ready缓存；命中不调用Provider，Job记录cached/cache_key。只有Schema/parse/review成功的结果才能store_ready。
- 同项目同输入并发由活跃Job唯一约束单飞；后创建任务等待/复用结果。缓存键去掉asset_id但完整input_json仍绑定ID，保持当前安全miss语义，不共享串ID结果。
- 中文material/result连续命中回归保留。SQLite操作错误必须使Job失败并可重试，不能当作cache miss触发额外付费调用；损坏JSON/hash才按安全miss处理。
- 调用计数来自Provider适配层实际请求事件和响应元数据。本地HTTP替身计数只证明离线逻辑，AT006真实调用计数仍需新Qwen配置。

## 8. Artifact渲染、发布与下载

1. Render Job冻结EditPlan hash、Asset hash/流/区间、Skill、RenderOptions和ASR配置摘要。
2. 每attempt使用独立安全ASCII工作目录；字幕只从选中源区间ASR，无音轨不虚构，对白失败warning可继续。
3. 从原片而非代理渲染；保留1280×720/30fps、H.264/yuv420p、AAC 48k立体声、原声/静音、配乐20%循环、淡黑不改变总时长和短末帧行为。
4. FFprobe验证轨道/时长后，执行完整FFmpeg解码；再计算完整SHA-256/size。
5. 先写pending元数据/独立staging，使用AtomicFileStore不可变发布唯一key；不覆盖任何旧Artifact。
6. 最后短事务复核项目active、未取消、lease_generation仍匹配、计划/语义input仍有效，登记Artifact ready+Job succeeded。仅在语义输入仍当前时更新last_success。
7. 文件成功但DB/fencing失败时清理未登记孤儿；失败/取消/interrupted不发布ready，不改变上一成功Artifact。

下载必须同时满足owner/project、Artifact ready、Job succeeded和文件size/hash校验。未完成/缺失/损坏均机器可读失败，不返回空成功。Range授权在读取前完成；200完整、206合法单段、416越界均为API契约，不是SPA HTML。

## 9. React最小真实闭环

- assets：多文件逐个上传、逐文件进度/失败重试、稳定名称/hash/可剪区间/流和已分析状态；创建评估Job并轮询。
- editing：CreationPlan证据/缺口/action/purpose/fallback、三模式、批准、EditPlan片段起止/reason、偏好确认、取消/重试；可输入目标修改并重新评估，旧批准失效。
- delivery：正式Artifact预览/Range、下载、revision、Job失败/interrupted提示；上一成功成片始终可用，未完成文件无入口。
- 刷新/重启通过workspace和Job API恢复；轮询终端停止，旧响应不得覆盖新状态。按钮disabled+幂等键与服务端约束同时存在。
- 保持DU-01/02路由、面板、认证、项目CAS和E2E；新增API后扩展mock而非删除旧断言。
- 不做拖拽多轨、Effect/Transition、撤销事务、生成Provider或部署；这些属于后续DU。

## 10. 实施顺序与验证门槛

1. v2迁移/备份/版本+测试。
2. Asset上传/探测/列表/Range和两用户权限。
3. Job v2服务、真实Worker claim/lease/cancel/retry/restart。
4. 本地受控Provider下assessment→approval→selection→approval→render→Artifact最短纵向；明确标离线工程验证。
5. React闭环与Playwright真实FFmpeg小样、双击/失败/旧成片/权限。
6. S3异常、字幕/配乐/淡黑采样、删除/晚回包/缓存故障及全量累计回归。
7. 新Qwen/ASR配置可用后执行冻结S1/S2真实路径、调用计数、完整解码和证据；不可用则相关验收保持阻塞。
8. 独立Reviewer读取diff/原始媒体并复测后，才进入唯一HC-03。

任何阶段结束当前React/FastAPI入口必须可运行；不得删除失败测试、放宽断言、用404冒充权限、用可解码冒充创作质量或用离线替身宣布DU-03完成。

## 11. 盘点与Provider证据

只读探索由两个独立会话完成：`ses_d8cb66354ffeGTsygq9aaxVTYW`（P2真实管线）、`ses_d8cb6634fffexhMbfMy1Ap3ifb`（DU-02扩展点），均使用负责人授权的 `deepseek/deepseek-flash#max`。首次OpenCode free调用失败记录于 `raw/subagent-free-limit.log`。探索未修改代码、未读Key、未调用产品模型；本文件综合其实际文件/函数盘点，并纠正当前工作树外公开S1/S2素材已通过 `samples.md` 找到的事实。
