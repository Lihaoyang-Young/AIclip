# AIclip 第三阶段架构与核心契约

状态：设计契约，尚未实现。源码现状与迁移映射见 [仓库审查](REPOSITORY_REVIEW.md)，产品范围见 [PRD](PRD.md)。DU可调整非关键实现细节；任何契约调整必须同步Schema、调用方、测试和本文件。下列接口名称是契约设计，不代表基线已有API。

## 运行结构

React + TypeScript → 同源HTTPS API → FastAPI模块化单体 → 领域服务/统一命令 → SQLite与项目文件。
持久Job由同服务器单独worker进程领取，调用现有Analyzer、ASR、Agent、Validator和FFmpeg。重任务不占HTTP请求、不在SQLite写事务中等待模型。可用轮询获取Job/进度；SSE为可选实现，不能依赖连接存活维持任务。

| 边界 | 负责 | 不越过的边界 |
| --- | --- | --- |
| Web | 页面、选择、播放、草稿、近似预览 | 不掌握服务端密钥、不直接决定权限或发布成片 |
| API/身份 | 用户会话、归属、速率、输入限额、OpenAPI | 不信任客户端owner_id或磁盘路径 |
| Project Repository | 账号、项目、JSON快照、revision、事务、迁移 | 不将大视频存数据库，不跨用户共享可访问路径 |
| Command Service | GUI/Agent同一编辑命令、版本检查、保护、撤销 | 不允许Agent直接改JSON、数据库或任意FFmpeg |
| Agent/工作流 | 全局规划、阶段里程碑、按需工具与上下文 | 不因auto模式绕过硬约束或生成逐次授权 |
| Skill | 版本知识、策略、允许覆盖字段和规则引用 | Markdown知识不能解除服务端硬约束 |
| Validator/Registry | 类型、范围、归属、时间、效果能力、修复边界 | 不静默接受未知效果和不支持的关键帧 |
| Worker/Renderer | 冻结revision、资源配额、确定性编译、探测发布 | 不覆盖原片，不将临时或陈旧结果标当前成功 |

## DU-01 实际入口

本节的实现位置已建立，实际验证状态以 [RTM](RTM.md) 和 DU-01 证据为准：

- `server/app.py` 的 `create_app()` 提供 `GET /api/health` 与 `GET /api/meta`。元信息含 `app_name`、`version=3.0.0-du01`、`du`、`release_stage=skeleton`、固定 `baseline_commit`、`build_commit` 和四阶段列表。构建提交只从 `AICLIP_BUILD_COMMIT` 注入，缺省为不代表提交的 `local`。
- `server/models.py` 是响应 Pydantic 模型真源。`scripts/export_openapi.py` 生成 `contracts/openapi.json`，前端 `web/src/api/generated.ts` 由该文件生成；运行时仍校验响应，畸形数据不会冒充成功。
- `web/` 使用 Vite + React + TypeScript。项目首页 `/` 提供从创意或素材进入的入口；`/workspace/planning`、`assets`、`editing`、`delivery` 为可刷新深链。开发服务器仅代理 `/api` 到本机 FastAPI，不启用宽松 CORS。
- FastAPI 可同源托管 `web/dist`：真实静态文件优先，非 API 深链回退 `index.html`，未知 `/api` 路径保持 JSON 404；未构建时页面路径明确返回 `web_not_built`，API 不受影响。
- 当前没有账号、持久项目、上传、AI 调用、Timeline 或渲染 API。页面中的素材、AI 与轨道均为标明边界的空态，不是业务成功证据。第二阶段 `app.py` 仅在 DU-01 保留作累计回归入口，不作为第三阶段长期双架构维护。

## DU-02 实施契约（独立复核）

以下为本DU的实际实现目标，状态与证据以 RTM 为准，不代表已完成：

- SQLite 使用短事务和唯一约束管理 `users`、`sessions`、`projects`、`project_documents`、`assets`、`analysis_cache`、`jobs`、`artifacts` 与迁移记录。`Workspace` 对象锁不再承担跨进程持久化；项目索引和版本化 JSON 状态在同一事务更新。
- 新增 `/api/auth/register|login|logout|me` 与 `/api/projects` 项目生命周期接口。密码采用成熟 Argon2id 哈希；数据库只存会话和 CSRF 令牌的 SHA-256 哈希，浏览器使用 HttpOnly 会话 Cookie 与 CSRF 双提交 Cookie。生产 Secure 与本地开发模式明确区分。缺失、不匹配或非 ASCII 的 CSRF 值统一返回403，不能形成500或业务写入。退出允许安全重试并重复清 Cookie，但不能用旧会话访问其他 API。
- 注册不设固定人数上限；规范化用户名检查与插入在同一写事务内，并由唯一索引兜底。项目 owner 来自会话，修改采用 expected_revision CAS；删除通过状态机和 Job 协调，不能先删目录或让晚回包复活项目。无活跃 Job 的最终删除在同一事务清理 Artifact、缓存、文档、Asset 和已结束 Job，仅保留项目 tombstone；任一步失败全部回滚。
- 项目、Asset、Job、Artifact 的仓储查询同时校验 project_id 和 owner_id；嵌套路由还须校验 ID 关系。未登录401，登录后他人和未知资源统一404。DU-03 的真实资源 API 出现时按累计补验安排复测，不能用不存在的路由冒充权限通过。
- 缓存键包含完整有序媒体清单/hash/所选流/区间、模型、完整 prompt hash、Skill 快照、相关参数、分析器与结果 Schema；权威 JSON 存 SQLite。缓存输入和结果的常量时间文本比较使用UTF-8字节，中文target/result必须能重复命中，不能因非ASCII异常静默miss。外部大结果若落文件，必须临时写入、完整校验、不可变原子发布后才登记 ready。
- 新前端使用项目级深链 `/projects/{id}/workspace/{stage}`，认证、项目和阶段全部来自真实 API；旧无项目 ID 的深链不得隐式选择或新建项目。DU-01 的四阶段、面板和断连断言迁移到真实项目上下文。
- 应用导入和 OpenAPI 导出不得写入默认生产数据库；迁移由显式启动/lifespan 执行。测试使用隔离数据目录，不污染正式账号和项目。

## C-01 ProjectState

字段最少包括 schema_version、project_id、owner_id、name、active_stage、project_revision、scene_skill_snapshot、shooting_plan_ref、creation_plan_ref、asset_refs、active_timeline_id、conversation_ref、export_settings、generation_policy、last_success_artifact_id、timestamps。
owner_id来自会话；阶段是可切换导航状态而非强制流水线。数据库是已提交状态权威，浏览器保留未提交草稿并显示“正在保存/已保存/保存失败”。重新打开恢复计划、匹配、对话、已提交编辑与任务状态。项目内“计划版本”和“Timeline版本”分别编号，并通过依赖引用关联。

SQLite建议最少实体：users、sessions、projects、assets、timeline_revisions、edit_transactions、jobs、artifacts、authorizations、events；大结构存版本化JSON。表名可变，唯一约束、外键归属和事务语义不可省略。启用foreign_keys、busy_timeout；WAL可用，但备份必须使用一致性快照。单写者/短事务，不能靠Python对象锁保障跨进程安全。

## C-02 Asset与分析缓存

Asset包含稳定asset_id、project_id、media_type(video/audio/image)、origin(upload/generated)、display_name、内部storage_key、content_hash、probe_metadata、source_time_range、analysis_refs、provenance。
路径只在服务端解析；API提供需鉴权的媒体地址，不返回任意可读绝对路径。
同一Asset可供多个Clip引用。原片只读；替换Clip不改原始Asset。生成来源含Provider/model/request_id、prompt摘要或受保护原文、参考Asset、用途、时间、用量与许可信息（未知必须标未知）。

分析缓存键至少含媒体哈希、所选流、分析模型、提示词/Skill版本和相关参数。重复开项目复用已有结果；素材或相关参数变更才失效。不能用“文件同名”判断相同媒体。旧Source.duration_s实际是可剪终点，迁移时取video_start_s与终点差值，不能当作从零开始的时长。

## DU-03 当前真实粗剪入口

- SQLite schema v2在保留v1 checksum前提下增加Asset上传幂等/hash大小、Job输入与fencing、计划批准和Job事件；已有v1升级前自动创建一致性备份。v1遗留Asset若缺探测、大小或MIME仍保留原行，但列表显式返回409 `asset_metadata_incomplete`，要求重新上传，不伪造可读元数据。
- `POST /api/projects/{project_id}/assets` 在认证/CSRF后解析单文件multipart，路由级raw body限额在解析前生效，服务再分块校验实际文件大小、SHA-256、FFprobe和不可变发布；同键同内容200、不同内容409，新上传受项目CAS约束。`media_type=video|audio`明确区分分析与配乐输入。
- `GET /api/projects/{project_id}/assets` 返回稳定Asset及整数微秒可剪区间，不返回owner/storage_key/绝对路径。`GET|HEAD .../media` 同时校验项目/owner/Asset和文件hash/size，支持200/206/416及inline/attachment。
- `POST /assessment-jobs` 冻结目标、custom prompt、Skill、模型与选项并创建持久Job；`POST /plan-approvals` 在creation/cut批准后分别入队selection/render，没有独立的公开selection/render路由。新评估立即失效旧后代输入，retry更新当前Job指针。
- 独立 `python -m server.worker` 使用SQLite原子租约和信号量限制资源；删除项目先取消，非运行任务可直接完成，最后的running生产者退出后finalize并回收目标文件。晚回包和旧租约不得复活资源。
- Workspace公开CreationPlan/EditPlan的受控 `source_id→asset_id/content_hash`绑定，不暴露内部路径。缺口不得携带虚构已拍证据；补拍后的素材关联可由UI和API核对。
- Renderer从原片执行真实FFmpeg，保存warnings、effects和映射后的WebVTT到Job结果；Artifact经规格校验、完整解码、不可变发布后才可下载。ready文件与pending/孤儿对账分离。
- 分析缓存包含语义媒体/模型/prompt/Skill/target；selection使用去除revision/ref簿记的CreationPlan语义摘要，且cache material与实际Analyzer prompt一致。纯RenderOptions、协作模式和项目元信息仍冻结在Job输入，但不造成无谓的Provider重分析。上传孤儿只对超过宽限期的未引用文件对账，避免误删活跃上传。真实Qwen/ASR调用计数、S1/S2技术审查和HC-03已通过；S2低严重度精度残留、用户收尾节奏反馈及审核机新版媒体边界见RTM与HC-03记录，不因架构实现而自动消失。

## C-03 ShootingPlan与CreationPlan

ShootingPlan具有version、goal、script、storyboard_shots、checklist和progress。Shot有稳定ID、叙事用途、台词/动作、景别/机位/运镜、必拍标记、状态、参考图及其版本。引用一致性由服务端检查。
CreationPlan复用当前叙事节点结构，扩充shot_id→asset/interval的匹配依据、缺口、补拍动作、用途、fallback、人工修正来源。拍摄计划只是参考；未匹配镜头不能阻断已有素材开剪。
局部再生成必须指明目标集合和expected_revision，按编辑事务应用，未选产物与用户保护属性不被覆盖。

2026-12-15起DU-09与DU-04并行：ShootingPlan使用自身version作为规划命令的expected_revision，在规划域提供同一写入口、独立候选快照、短数据库事务CAS、原子提交、属性保护和审计，不依赖尚未落地的Timeline IR或DU-05 undo/redo。规划revision与Timeline revision不得混用；后续统一命令服务通过明确适配收敛写路径，并回归R037，不能把规划保存退回last-write-wins。

### DU09 已实现规划边界（2026-12-15）

实现位置：`server/shooting_models.py`、`server/shooting.py` 和 `web/src/components/PlanningPanel.tsx`。`GET /api/projects/{id}/plans` 返回当前 ShootingPlan、其独立版本、进度与提示；`POST /api/projects/{id}/plan-commands` 仅接受 generate/edit/regenerate/protect。会话、归属和CSRF复用现有边界，命令体上限128KiB。

不新增数据库迁移：使用既有 project_documents 存放 shooting_plan 快照、shooting_command 审计和 shooting_request_* 模型幂等预占。快照/审计/项目引用在同一 BEGIN IMMEDIATE 事务保存。模型调用在事务外运行，提交前重验当前规划 version、归属与项目状态；陈旧候选409，不发布。重复在途请求被持久预占拒绝；中断请求保留记录，不自动重放付费调用。

脚本有稳定ID和shot_ids；分镜有叙事用途、动作/对白、景别/机位/运镜、必拍及状态；清单有稳定ID、shot_id、文字/备注和完成状态。引用必须存在，每镜须有脚本和清单。手工字段自动保护，AI局部命令仅能写明确选中对象的可写属性，不能修改ID、引用、进度或保护元数据。进度由手工分镜/清单动作联动，矛盾批次整体拒绝。

规划版本独立于 project_revision。规划保存只更新 shooting_plan_ref，保留现有 CreationPlan、粗剪与成片状态；没有规划不阻断素材工作流。跨阶段未提交草稿存在当前浏览器 sessionStorage，409/失败保留；载入最新计划不自动覆盖草稿。分析缓存的 jsonschema 校验移到实际使用处导入，原校验规则保持。

实际通过范围和阻塞见 [DU09证据](evidence/DU-09/local-20261215/summary.md)，此实现说明不代表正式验收通过。DU05/DU10未来适配仍须重跑其范围内回归。

## C-04 Timeline IR v1

Project → Timeline → Track → Clip → Effect/Transition → Keyframe。Asset为独立媒体资源。每个对象有稳定ID。Timeline含schema_version、revision、timebase、fps(有理数)、canvas(width/height)、audio_sample_rate、tracks、transitions、duration、metadata。
设计默认时间单位为**整数微秒**，timebase=1000000；所有区间半开[start,end)，禁止NaN、Inf、布尔值代替数字。API与持久化不混用秒/毫秒/帧。旧秒数仅在输入适配边界转换。渲染时统一量化至目标帧，音频采样至48kHz；避免每段独立取整的累计误差。可替换为等价整数tick方案，但须迁移全部契约测试。

Clip字段：id、asset_id、track_id、source_in/source_out、timeline_start、playback_rate(有理数)、effects、linked_group_id、protected_properties、locked、reason/source。
source_*使用原片时间轴；timeline_start使用成片时间轴。恒定正速度r下：duration=(source_out-source_in)/r；输出t映射source_in+(t-timeline_start)*r。
轨道type为video/audio/subtitle，视频层按显式z_order合成，音频相加，字幕有显式内容与显示时间。无视频区间按画布背景呈现，无音频区间为静音，不能隐式延长素材可剪范围。
基本视频轨非转场重叠拒绝；多层合成需放不同视频轨。音频、字幕允许显式重叠且按混音/层级处理。音画联动组提供“保持联动/仅编辑当前轨”语义，裁切默认保持联动；移动采用显式ripple_group，不能暗中推动其他独立轨。

DU-04实际实现补充（不改变上述契约）：固定轨ID为 `video-v1`、`audio-original`、`audio-music`、`subtitle-s1`，原声与音乐分属不同role；Clip另存派生 `duration_us`、素材hash/source引用、文字、音量、静音和显式loop。普通Clip满足 `duration_us=round((source_out-source_in)/playback_rate)`，loop仅用于明确循环的音乐输出长度。目标帧起点/终点分别由绝对Timeline微秒计算，禁止逐段float累计；音频以48kHz绝对样本边界裁切。相同Asset的每次使用具有不同Clip ID和独立候选对象。

DU-04命令使用既有 `project_documents` 保存不可变Timeline快照及 `timeline_command` 收据，在同一个 `BEGIN IMMEDIATE` 中完成候选执行、全量校验、Timeline/收据写入、项目active ref和project_revision CAS；因此无需改动共享SQLite schema。409返回当前Timeline revision；幂等收据包含owner、原请求hash和服务端actor，重放返回原响应。删除明确保留空隙（输出黑色/静音），不暗中ripple；reorder从0紧密重排视频及其联动组，独立音乐/改时字幕不动。replace在保持联动时移除旧源原声/源字幕并为新源重建可用原声，不把旧文字悄然映射到新素材。ASR字幕保留源Asset/hash与源区间，trim求交并映射；只改文字继续联动，手改字幕时间则解除该cue联动。锁、越界、未知Asset/hash变化、同视频轨微秒或量化后重叠均拒绝，整批失败不写任何新revision。

旧EditPlan只作为不可变迁移输入。新selection发布时在同一事务转换并设置active Timeline；其输入记录base Timeline ref，运行期间手改会使旧selection失败而不覆盖。旧render输入仍可由原适配器恢复；所有新批准render和手动export读取冻结Timeline IR。自动字幕在selection完成时生成并转换为正式字幕Clip，不在正式渲染时偷偷改变IR。新编辑使旧Artifact不再是current，但保留上一成功下载；新任务失败不删除它。

DU-03旧计划若请求字幕却未持久化字幕，GET迁移只标记`legacy_subtitles_pending`并显示待恢复状态；不在读取时调用Provider，也不把空字幕当作迁移完成。原有开剪批准先创建持久`timeline_subtitles`任务，ASR在事务外运行并校验无效行，再以冻结Timeline ref做CAS新增带字幕的正式revision，随后从该IR创建render。恢复期间手改则拒绝旧结果；若字幕已提交而后续任务入队前中断，显式重试复用已提交结果，不重复ASR。恢复前手动导出明确409，旧成片仍可下载。该流程只用于旧计划升级，不新增分析模型或剪辑真源。

恢复任务因编辑冲突失败或被取消后，原批准重放仍返回原任务；用户可通过`POST /api/projects/{id}/subtitle-recovery-jobs`显式基于当前Timeline revision重新排队。服务端仍要求已有开剪批准、归属与CSRF，并以新幂等键冻结当前IR；恢复时保留手改字幕。字幕提交事务还校验Job lease/fencing、取消位和当前任务指针，不让旧attempt复活。409响应的`current_revision`仅在已知相关版本时提供，Timeline错误契约将它声明为可选；资源413在OpenAPI明确列出。

短片段迁移按旧Renderer的整数累计帧分配确定必要起点位移，保留源区间/hash和联动音频/字幕映射，在`legacy_frame_allocation`与`legacy_time_changes`记录实际变化；手动编辑仍拒绝重叠。非音乐loop拒绝；重排校验所有实际移动的锁定联动对象；仅当前视频替换会解除其旧源联动，后续裁切不改写旧素材原声。

实际入口为 `GET /api/projects/{id}/timeline`、`POST /api/projects/{id}/commands`、`POST /api/projects/{id}/export-jobs`（新任务202，幂等重放200）。React在本地IR上即时定位/播放、字幕覆盖和音频同步，不创建全片Job；原片 `GET .../assets/{id}/media` 在 `?proxy=1` 时显式生成并完整解码校验缓存的640×360 H.264代理。代理按Asset ID+完整内容hash派生的有界文件名原子发布，原片不变。正式导出始终为FFmpeg H.264/yuv420p/AAC、720p30/48k立体声，并经FFprobe和完整解码后发布。

音乐循环只重复已选源区间，先提取受控PCM再循环，不循环整个Asset。音频起点和终点按绝对48kHz样本位置计算，延迟采用整数样本。浏览器用WebAudio增益支持0～4音量；能力不可用时明确显示音量受限的近似预览。字幕纯改文字不重写时间，未编辑的微秒端点保留原值。409草稿在显式载入最新后仍保留供核对重提。

Transition具有id、from_clip_id、to_clip_id、type、duration、parameters。cross_dissolve使用相邻Clip的显式重叠区，两个端点必须属于同一顺序链；5s+6s重叠1s输出10s。数据中已重叠时，Renderer不能再扣一次duration。设置转场的命令负责移动下游联动组，并在提交前展示时间变化。淡黑采用各片段内部淡出/淡入，默认保持总时长，延续P2行为。其他转场必须声明重叠/内部处理语义，禁止复用错误时长公式。

Effect具有registry_id、version、params和keyframes。Registry定义参数范围、默认值、可动画属性、前端预览能力、后端实现和测试引用。
Keyframe的时间是**Clip局部播放时间**，非源时间；裁切/变速时必须通过命令裁剪或重映射并展示变化。关键帧递增、时间范围合法，同一属性同一时间只能一值。v1定义linear、hold以及明确函数的smoothstep；禁止把“平滑”交给两端各自解释。
初期动态属性为scale、position、opacity、volume；其他属性只在Registry明确支持时开放。未支持的动态属性不能退成静态参数而不提示。

## DU-05 实际实现入口（R-05/HC-05 未执行）

DU-05在DU-04同一`TimelineService`上扩展而非另建写路径；SQLite schema仍为v2，不新增DDL（DU-05 R1修复只新增`timeline_history`文档kind，不新增表/列）。`POST /api/projects/{id}/commands`的`commands`新增`undo`/`redo`（必须单独成批），请求可选`context`与`authorization_refs`且不包含客户端`actor`/`owner_id`；服务端按会话派生`user:{user_id}`或按Job派生`agent:job:{job_id}`。手动命令对候选前后同ID Clip做字段差异，仅将实际改变字段（`asset_id|source_in|source_out|timeline_start|duration_us|volume|muted|text`；普通非loop Clip裁切源区间时不重复保护派生`duration_us`；**循环音乐Clip的`duration_us`是独立输出长度，只要改变（包括同命令或同批同时修改source区间与`timeline_end_us`）就必须自动保护**）写入`protected_properties`；新增Clip默认不整体受保护，手动新增字幕保留既有默认保护；Agent创建的新对象不受保护，Agent提交不增加保护。每次提交（manual/agent/undo/redo）在一个短`BEGIN IMMEDIATE`中写不可变Timeline快照、扩展的`timeline_command`收据、项目`active_timeline_ref`与`project_revision`CAS，并在项目`state_json`维护`timeline_undo_stack`/`timeline_redo_stack`（保存快照引用，新编辑清空redo栈）。undo/redo加载历史快照内容后以`current_revision+1`写新快照与收据，不覆盖/删除旧revision；`GET /api/projects/{id}/timeline/history`及`/timeline`、`/commands`响应的可选`history`返回派生历史。新revision提交（含手动/Agent/undo/redo/旧字幕恢复）同事务使旧`waiting_approval` Agent提案变为`cancelled/proposal_stale`并清空其结果，不留下过期待批准。

`POST /api/projects/{id}/agent-tasks`先按`(project,owner,type=agent_edit,idempotency_key)`检查幂等：同键同`request_payload`重放直接返回原Job（200 created=false，不因后续project revision变化失效），同键不同体409 `idempotency_conflict`；新请求强制`expected_revision == 当前project_revision`（陈旧/未来值409 `revision_conflict`并返回当前项目revision），`jobs.create`在同一写事务按该expected_revision再次CAS，不把项目revision与Timeline revision混用。随后校验归属与上下文（项目、真实`active_stage`、`timeline_revision`、`playhead_us`、选中Clip/轨道、显式引用存在性；陈旧/已删除引用409 `context_stale`，不猜测替换）创建持久`agent_edit` Job，冻结指令、上下文、base Timeline ref/revision与Settings模型信息，202返回。Worker领取后在任何写事务之外通过既有Qwen兼容HTTP Settings（仅生产DashScope HTTPS或显式loopback）调用模型一次；失败/超时记录Job事件并以`provider_not_configured`/`provider_error`/`provider_timeout`失败，不吞错、不自动无限重试、不写Timeline。模型响应必须通过严格`{"summary","commands"}` Schema（extra forbid、仅8种编辑命令、禁止undo/redo/任意工具/代码/FFmpeg/文件字段）；上下文含`selected_clip_ids`时显式目标Clip必须在选中集合内，越界422 `outside_selected_scope`。候选在同一命令引擎的只读dry-run中整批执行与全量校验；任一命令失败整批不写。若改动/删除受保护属性且冲突数不超过`MAX_AUTHORIZATION_GRANTS`，`run_task`在单个`BEGIN IMMEDIATE`中原子复核Job running/lease_owner/lease_generation、`cancel_requested==0`、active Timeline ref/id/base_revision与项目active后写`waiting_approval`结果（含`candidate_fingerprint`与逐字段`conflicts`）及事件；若dry-run后Timeline已被推进，同事务把Job标记`cancelled/proposal_stale`并清空结果，不新产生过期提案。取消/lease丢失时旧Worker不能写待批准状态。冲突数理论受Timeline上限约束（`MAX_CLIPS × 受保护属性全集`）；若超过上限则在进入待批前明确413 `authorization_limit`。无受保护冲突时同样在单个`BEGIN IMMEDIATE`中复核lease/取消位与base revision CAS后整批提交、写Job成功结果与事件。手动编辑与Agent模型调用并发时不持有写锁；若期间发生手动编辑，迟到提交返回409 `revision_conflict`并记录失败事件，不覆盖新状态。

`POST /api/projects/{id}/authorizations`（会话+CSRF）接收`{timeline_id, expected_revision, job_id, grants:[{clip_id, property}], idempotency_key}`：`grants`数量上界`MAX_AUTHORIZATION_GRANTS = MAX_CLIPS(1000) × len(PROTECTED_PROPERTIES)(60) = 60000`（DU05原8属性/8000，DU06为41/41000，DU07 R031为48/48000，DU08新增速度/层序/扩展效果与等效策略后为60/60000；该上限只是capacity上界，单全局冲突仅占1条grant），覆盖受支持Agent提案（最多50命令、Timeline最多1000 Clip）可能产生的全部逐字段冲突全集；超过60000的请求由Schema `maxItems=60000`校验失败并由`/authorizations`端点映射为413 `authorization_limit`（`details.max_grants=60000`，不执行授权）。同一事务校验Job仍`waiting_approval`、提案base revision/候选指纹与当前Timeline一致、`grants`与重算冲突字段集合精确匹配（多列/少列/错对象/错属性/重复均拒绝409 `authorization_scope_mismatch`或422、错revision409）；随后写入`authorization`不可变授权文档（绑定owner_id、project_id、timeline_id、base_revision、job_id、clip_id、property、old_digest、new_digest、candidate_fingerprint），调用同一Agent提交路径核验并在同一事务写`authorization_consumption`消费事件（单次消费）、提交新revision与undo栈、更新Job succeeded并写`authorization_command`幂等收据；任一步失败整事务回滚，不留下授权或半提交。幂等重放返回原响应（200 `created=false`）；新幂等键或旧revision/被撤销提案返回409。`GET /api/projects/{id}/authorizations`由授权文档与消费事件派生consumed/invalidated/active状态。任何revision推进（含undo/redo、手动、Agent提交、旧字幕恢复）使旧提案失效，绑定旧revision的授权永久不可消费。

旧字幕恢复在DU-05运行期采用**系统基线事务+历史rebase**：恢复Job提交新revision时同事务写`timeline_command`收据（kind=`recovery`），不把恢复本身加入undo栈，把保留的undo/redo栈中每个历史快照副本合并恢复字幕Clip与恢复元数据后存为不可变`timeline_history`快照（`_load_ref`支持该kind），替换栈引用；恢复事务在history.transactions可查，新编辑照常清空redo，旧成功Artifact不变。DU-04历史receipt不回填；DU-05运行期的恢复写必须入历史。**已知High DU05-R2-F01仍开放**：当前实现仅volume-only无关编辑用例通过，尚未按每个历史parent/source/range/position映射恢复字幕；move/trim/replace/delete/redo可能错位或缺失，不能声称任意undo/redo均保留正确字幕或pending=false始终正确。主会话另分支修复后须整合固定SHA并实测媒体/VTT，本DU不抢修或假关闭。

`GET /api/projects/{id}/workspace`由`server/workspace.py`在`Database.read_snapshot()`的**单个SQLite显式`BEGIN DEFERRED`读事务**内读取项目/state/Timeline/资产/Job/Artifact/规划文档，返回完整旧快照或完整新快照，不能把旧Timeline revision与新succeeded Job/project revision混搭。前端AI栏显示项目名、服务端真实阶段、Timeline revision、选中Clip/轨道/播放位置芯片；选中Clip、轨道、播放位置可移除，移除后不进入请求`AgentContext`与Provider提示（项目/阶段/Timeline revision为服务端重读的必需基线字段），并提供恢复已移除上下文入口。Agent任务运行期间不冻结TimelineEditor；待批准提案逐字段勾选后“允许本次覆盖”；时间轴显示保存中/已保存/保存失败草稿保留与撤销/重做按钮，外部Agent提交revision推进时同步较新Timeline并刷新历史且不覆盖仍在编辑的未保存属性草稿，陈旧workspace轮询回包不回滚较新revision。WorkspacePage若收到Agent终态`result.new_revision`大于响应`timeline.revision`或`timeline_ref`不一致的快照，拒绝应用并立即显示可见错误、触发有界即时重同步（不静默等待轮询掩盖）；App提交Agent任务使用WorkspacePage最新`project.project_revision`并在409后刷新工作区。后续DU的effect/transition/keyframe/multi-layer/generation/锁定/版本分支/显式组合引用/区域能力仍不在本DU范围。

## C-05 统一编辑事务

### DU-06 实际扩展（独立 R06 待审，HC06 延期未通过）

2026-12-16恢复整合：`WorkspaceReader`继续使用显式`Database.read_snapshot()`，
同事务返回独立`preview_artifacts`（ready preview，current=false，不混入正式
artifacts/last_success）以及完整`effect_registry`。GUI属性面板优先使用工作区Registry；
预览仍独立轮询并按project/id/revision拦截旧响应。真实预览发布穿插读事务的新增回归
要求queued/无预览与succeeded/有预览不能混搭。恢复过程、首红与限制见
[恢复证据](evidence/DU-06/recovery-20261216/plan.md)。

基线 `9f4c1f9`，API/build `3.0.0-du06`，IR仍为v1、SQLite仍为v2。
无效果/转场的旧快照按兼容缺省值读取，不改写旧payload/hash。
`server/effects.py`为Registry真源（DU06历史为`du06.1`，DU07 R031为`du07.1`，DU08起为`du08.1`，见下节）；`GET /api/effects`鉴权返回
各参数严格JSON Schema、默认/范围/单位/动态属性/两端能力/测试引用。
transform注册scale、position_x/y（画布比例）、opacity、crop四边；
volume注册gain（0～4）；fade_in/out注册Clip局部start_us/duration_us。
每Clip同Registry ID至多一实例、最多4种效果；每属性最多100点、
Timeline总计最多4096点，未知效果/version/参数/动态属性不静默忽略。

`set_effect`补丁式更新显式静态字段，空keyframes不抹现有曲线；
`set_keyframes`按属性替换数组（空数组明确清除）；
`remove_effect`明确移除；`set_transition`支持hard_cut/fade_in/fade_out/
fade_black/cross_dissolve。GUI、AgentProposal、逐字段授权沿用同一
严格判别联合与TimelineService候选/CAS/幂等/原子提交/undo/redo。
新增保护路径覆盖每参数、每属性曲线、outgoing transition。静态参数
与同属性曲线相互覆盖使用`effective.transform.<property>`投影；
volume/muted与gain/曲线/视频关联音频渐变的间接覆盖使用
`audio_gain_policy`，opacity/fade/transition跨表示使用
`visual_opacity_policy`。只在跨表示物理影响时派生冲突，旧八字段
直接修改仍保留原授权字段；所有投影在同一授权枚举内，消费绑定不变。
同批新建对象上明确手改的效果/曲线也受保护。

`POST /api/projects/{id}/command-previews`要求会话/CSRF/Timeline CAS，
只读返回候选、总长、每对象位移和效果旧/新值，不写revision/历史/授权。
转场GUI先预检再显式应用；带效果的裁切/替换提交前展示重映射。
cross_dissolve只接受相邻同轨Clip，命令建立显式重叠并移动目标及下游；
5s+6s/1s => start2=4s/end=10s，Renderer不再扣长。
修改重叠按新旧差值移动一次；hard_cut=0；fade_black在片内淡出/入
不改总长。`ripple_mode=linked`只移动下游视频/联动原声/源字幕，
`all_downstream`额外移动旧接缝后开始的独立音频/字幕。
非邻接、间隙、非零硬切、少于一帧、转场入/出总长≥Clip长度拒绝；
后续编辑若破坏已声明转场整体拒绝，不悄悄删转场。

插值作用于左点→右点：linear、hold、smoothstep=`u*u*(3-2*u)`；
端点外保持，Clip末端允许边界点但播放仍半开。裁切偏移按源差/rate
转局部播放时间，求交插入边界采样；`curve_start/end`保存smoothstep
子域，不重新拉伸原曲线。部分fade相交裁切明确拒绝，要求同批先调整/
移除fade，不能静默改变坡度。循环音乐曲线始终按整个输出Clip局部时间，
换循环源不重启曲线。音量正式实现为`Clip.volume * volume.gain(t)`，
通过逐样本aeval独立保留左右声道；mono明确复制左右，避免默认矩阵
意外-3dB；DU07须复用这一个gain域，不重复乘第二套曲线。

基础fade即时、transform/volume曲线近似且标明；画布拟合后CSS预览
使用同一标量函数，FFmpeg权威按目标帧采样缩放/位置/opacity/crop，
复杂转场使用`POST /api/projects/{id}/preview-jobs`创建持久
`timeline_preview` Job，独立轮询/取消。缓存键含Timeline ref/revision、
所有Asset hash、Registry版本、640×360/30fps/48k配置；活跃任务去重，
成功缓存命中前重新校验媒体hash，损坏缓存新请求重建。
Artifact kind=preview与render隔离；预览完整FFprobe/解码和租约fencing
后发布，不进入正式成片列表，不改last_success/render_input_hash/
workflow_stage。旧预览只留历史，React按project/id/revision隔离并拒绝
旧创建/轮询回包；正式成片仍1280×720 H264/yuv420p/AAC48k立体声。
实际数据、失败与未测边界见[DU06证据](evidence/DU-06/implementation/summary.md)。

## DU-07 R031 实际接入（PR #29已合并；HC-07通过）

基线：R030修复固定产品`efe004b`/证据`4683d90`；D1与补充见
[R031 D1](evidence/DU-07/r031-20261216/contract-d1.md)、
[D1补充01](evidence/DU-07/r031-20261216/d1-addendum-01.md)及
[实现证据](evidence/DU-07/r031-20261216/implementation/summary.md)。原R031固定产品/测试`c09a311`、证据`8e1c059`经独立R2 `091067a`通过；PR #29最终验收版本`b9a3361`已通过HC-07及完整远端CI，合并为main `f0ca94b`。
DSP两产品模块保持已审`163a503`字节；4份正式DSP tests只做跨平台故障注入/资源采样适配，Windows原断言保留。不新增SQLite DDL/关系表/第二Timeline/调度器。

- **旧快照/旧冻结Job兼容**：`TimelineService._timeline_payload/_timeline_serialized/_ref`
  是单一canonical边界；`Timeline`末尾新增`audio_master`、`protected_properties`
  仅当默认(off/空)时从canonical JSON省略，旧raw payload/旧ref/旧历史hash保持不变；
  `_load_ref`严格校验raw字节hash、payload_hash、typed Schema(`extra=forbid`/ObjectId/范围)
  和canonical hash，未知字段或篡改500 `timeline_invalid`。`_store`、history/rebase、
  字幕恢复、export/preview/subtitle Job冻结、renderer `_frozen_timeline`、
  registry/preview input_digest/授权scope共用同一边界；旧行字节从不改写。
- **Registry du07.1**：新增music-only `ducking@1`，严格参数`enabled(boolean)`、
  `threshold_db[-60,-6]`、`ratio(1,20]`、`attack_ms[1,500]`、`release_ms[20,2000]`、
  `amount_db[1,24]`，无动态属性/关键帧，轨道仅`audio-music`；单位显式。Registry
  同时暴露只读normalization preset/目标/容差/6轮上限描述。每Clip最多4效果上限保持。
- **自动避让**：ducking音乐在其自身volume/关键帧/fade/crossfade之后，对处理后原声轨
  stem对齐求和得到的侧链应用FFmpeg `sidechaincompress`；无原声/静音/muted原声侧链为
  零不duck。`amount_db`用WET/DRY `mix=1-10^(-amount/20)`精确封顶；main与sidechain
  双方加1s保护尾再trim回精确48k样本（探测首红证明无保护尾会出现尾部静音，latency0
  239样本延迟不可用）。侧链仅作能量检测，不做语义识别。手动显式关闭保留effect记录并
  保护`effects.ducking.*`；Agent改参数/删除/改受保护原声侧链/以volume/gain/fade等效
  绕过须按`audio_gain_policy`或逐字段精确授权。
- **全局归一化**：Timeline `audio_master.normalization: off|normalize`
  (默认off，48k限制)，`set_audio_master`走统一命令/AgentCommand/undo/redo/CAS；
  手工改变保护Timeline级`audio_master_policy`。Agent在手工保护master或任意受保护音频
  Clip存在时改master仅生成单个全局冲突`{clip_id: timeline.id, property: "audio_master_policy"}`，
  old/new摘要包含当前audio_master与受影响受保护Clip策略，一条精确grant消费一次，
  不伪造每Clip grants。渲染在完整最终混音精确PCM(`audio-mix.wav`)之后调用已审
  `normalize_audio`；`NormalizationConfig.allow_dynamic`只作内部能力门，不是用户授权。
  默认仅线性；线性不可行返回0动态并失败`normalization_dynamic_authorization_required`；
  静音显式`silence_or_below_gate`/target_met=false warning；目标未达/资源/超时/取消失败
  不发布、不改旧current/旧Artifact。成功使用DSP不可变`(pcm_output,aac_output,pair_manifest)`
  的已测AAC以`-c:a copy`封装进最终MP4，不重建hint路径/不重编码AAC；发布前校验最终容器
  默认解码全样本、包数/首priming/PTS连续/末discard exact，以及最终解码PCM hash与DSP
  AAC解码hash逐位一致；最终MP4并在测试中独立loudnorm复测。
- **FFmpeg精确尾部裁剪能力**：PR #26评论指向的Linux失败在原`8e1c059`上复现。Ubuntu FFmpeg 8.0.1与8.1把末AAC framepadding留给默认解码，无法产生精确discard；同一原始自定义mux和原生mux探针在Linux `n9.1-53-gc00b149001`均恢复精确样本、首skip/末discard。CI因此固定该构建并校验SHA256，DSP/PCM/AAC断言不变；部署文档同步工具链门槛，不能把8.x失败伪记为产品通过。
- **渲染级单次授权/同意/发布fence**：`POST /normalization-scope-previews`只读返回当前
  revision的精确保护对象/属性列表、audio_master、preset/algorithm、expected_samples、
  `scope_digest`；`POST /normalization-authorizations`必须携带`ack_scope_digest`，
  服务端同事务重算匹配才写不可变文档，否则409 `normalization_scope_mismatch`；需要
  动态或覆盖受保护音频时分别按preview/export purpose创建，UI先显示范围和动态风险
  再由用户确认。授权消费与Job enqueue在`jobs.create(before_create=...)`同一`BEGIN IMMEDIATE`
  内完成；普通幂等重放/缓存命中和并发活跃去重不重复消费、不回显未采用的新授权id。
  `jobs.retry`/`plans._queue_next`/worker路径不复制动态/覆盖权限；新执行必须新授权。
  仅normalized preview/export在Artifact ready+成功receipt同一事务内复核active timeline ref/
  revision/取消/租约/授权消费/最终输出hash；期间手改推进revision则Job失败`stale_job`、
  pending文件清理、无ready归一化产物/无success receipt、旧Artifact/current/下载hash保留；
  普通off路径保持DU03-06既有历史发布语义。成功发布同事务写不可变
  `normalization_render_receipt`绑定revision/ref/candidate/authorization_id/输入输出hash/
  artifact content_hash/测量/模式。
- **受保护覆盖与侧链**：保护属性集扩至48（6个ducking字段+`audio_master_policy`），
  `MAX_AUTHORIZATION_GRANTS=48000`仅为容量上界；全局scope合法目标仅`timeline.id`+
  `audio_master_policy`，真实Clip冲突不得用timeline.id替代，未知Clip目标拒绝。
  自动避让侧链使用processed original；Agent改受保护ducking所依赖原声clip的volume/
  muted/gain/fade/source/timeline等变化通过music `audio_gain_policy`投影暴露，不建
  通用依赖图；手工自身编辑保留既有保护语义。
- **最小UI/预览/密钥/资源**：TimelineEditor新增music ducking开关/5参数输入、归一化
  开关/提示、`NormalizationConsent`角色对话框（显示保护范围/摘要/动态风险）；ducking或
  normalize开启时明确“渲染预览”，低清preview与正式export共用renderer、Registry du07.1、
  normalization preset/algorithm且preview config纳入缓存键；旧du06.1预览缓存/在制任务
  stale。正常取消/失败清理job临时目录并保留旧Artifact/current/IR历史/原片；DSP本次
  不可变pair置于短系统临时工作区(避免审计DSP普通Windows路径超260限制)并无论成败清理；
  normalize任务在创建任何stems/mix/视频临时文件或调用FFmpeg前，按冻结Timeline保守估算有效
  stems/loop源上界/mix f32/DSP不可变pair/视频暂存，并以Job入队时冻结的配额上限及磁盘预留
  预检，不足直接失败且零媒体写入；实际mix后保留精确复核与DSP逐写保护。验证仅限本机Windows临时目录、合成
  媒体、真实FFmpeg/loudnorm/模块；真实Qwen/ASR/听感、2h全规模/真实盘满、POSIX/UNC/
  跨账号服务器和全播放器未验；独立R2证据091067a已签固定R031工程范围，PR #29最终`b9a3361`已通过HC-07并合并，保留环境边界不因此扩展。

## DU-08 实际接入（独立R2、main整合复核及HC-08均已通过）

本地D1/实现证据见[DU08契约](evidence/DU-08/local-20261216/contract-d1.md)、[补充](evidence/DU-08/local-20261216/d1-addendum-01.md)与[实现汇总](evidence/DU-08/local-20261216/implementation/summary.md)。复用同一Timeline命令、CAS、授权、undo/redo、preview/export和冻结IR，无新增DDL/第二真源。

- **Registry du08.1与转场**：新增`fade_white/slide_left/wipe_left/zoom_in/blur`，固定映射`fadewhite/slideleft/wipeleft/zoomin/hblur`，均为同轨相邻Clip显式重叠；命令只扣一次时长并移动既定下游，renderer使用对应xfade，不再只支持fade。非法时长/短片/重叠/未知参数整批拒绝。
- **速度与时间映射**：`set_playback_rate`支持0.25～4，GUI给0.5/1/2。source区间不变，`duration=round(source_span/rate)`；linked视频/原声/源引用字幕同批映射，独立音乐/字幕不动。`source_offset_to_timeline_us`允许零偏移，`source_duration_to_timeline_us`保证非空时长，二者分离避免零偏移+1us。各对象效果曲线和fade按自身`old_rate/new_rate`重定时，插值/domain保留；碰撞/锁/超2h/保护冲突失败保旧。音视频沿用setpts/atempo，VTT使用新输出时间。
- **扩展效果**：`rotate.angle_deg[-180,180]`与`color.brightness[-1,1]`使用既有linear/hold/smoothstep曲线；color另有contrast/saturation[0,2]及custom/vivid/mono/soft固定基值，blur.sigma[0,40]。只编译受控数值/枚举到rotate/eq/gblur，效果顺序固定，最多4效果/4096总关键帧不变。
- **有限多层**：手动`add_video_track`最多4条视频轨，插入现有视频轨后；Track z_order唯一0～100，`set_track_layer(clip_id,z_order)`只解释目标Clip所属视频轨。最低z populated轨为基础顺序层，其余用qtrle/RGBA透明中间文件按z叠加；叠加轨支持transform scale/position/opacity和rotate/color/blur，crop/fade/transition明确`unsupported_overlay_*`，不静默忽略。
- **原声选择**：`add_clip.audio_mode=linked|muted|none`默认linked保持旧行为；muted创建但静音联动原声，none不创建，后续仍走同一`set_audio`和最终mix/ducking/normalization。浏览器多层/扩展效果标渲染预览，真实低清与正式输出共用renderer。
- **保护/兼容**：DU08保护全集60、授权容量60000，新增playback_rate/z_order、6静态效果、2动态曲线和2等效策略；每条仍精确Clip/property/digest，非 blanket grant。静态rotate/color与曲线互改由effective策略拦截。未新增Timeline默认字段，旧raw/hash/canonical边界不变；旧二进制前向读新效果/命令不在回滚承诺。
- **实测边界**：原候选独立Review发现current→linked分歧重定时、playback_rate冲突JSON序列化两Medium和精确有理数边界Low；R2按每个对象自身旧速率重定时、playback_rate字典冲突/精确授权、整数比较修复。原Reviewer `8e930cd`已对固定产品`12f8ddd`/证据`a047fbd`独立关闭三项并无新阻断；main整合Reviewer `ef00153` PASS，最终`49b7a75`的完整CI `50129718074`及HC08均通过，PR27合并main `067ed58`后CI `50200711449`通过。未做真实2h/盘满/POSIX/UNC/服务器/全播放器的限制仍保留，不由HC08扩大。

### DU05-R2-F01：恢复历史字幕契约修正

本恢复分支已整合固定4180285（产品b8a51fd）候选并保留整个DU06扩展；
上节“旧5fb版本仍开放”的描述是整合前诊断，不再描述当前候选算法。
当时独立R2尚无结论；后续F02/Storage/e2d3c65修复已独立收敛于其实际范围，
当前DU06集成仍须累计与独立复核。早期整合过程与累计实际值见
[整合记录](evidence/DU-06/recovery-20261216/integration-4180285.md)。

**F02增量：**新独立R2对`4180285`不通过。合法current-only替换可使视频的
`linked_group_id=null`；`project_recovery`现在仅在实际创建新源cue时，在候选副本为该
父视频实例及新cue分配专有非空组（由video ID/Asset确定性派生，避让已有组）。
不合并null组、不按Asset/源区间猜父，不绑回旧源组；其他独立音频、手写/改时字幕、
同源其他实例逐字段不变。复用已有严格typed组字段，无Schema/DDL/生成类型变化。
同一路径用于每个历史副本，恢复仍非undo步，已保存原件不可变。
不猜测修复先前版本已完成恢复的持久孤儿cue；兼容边界与迁移详见
[F02 D1](evidence/DU-05/review-f02-fixes-20261216/contract-d1.md)。

上节R1时期“合并恢复字幕Clip并始终pending=false”的描述已被R2额外实验否定。
本轮以[恢复D1](evidence/DU-05/review-r2-fixes/contract-d1.md)为准：
`server/timeline_recovery.py`从实际源坐标transcript/成功chunk覆盖，按每个历史视频实例、
Asset、源区间、位置/速率、linked group独立投影，不复制当前输出坐标字幕。
metadata的`legacy_subtitle_recovery` v1保存源字幕、覆盖及已发cue ID；历史缺覆盖显式写入
`legacy_subtitle_recovery_gaps`并保持`legacy_subtitles_pending=true`，导出仍409，
由用户恢复到该历史后用既有显式恢复入口补齐，不在undo/redo/GET后台调用ASR、不补造文本。
成功空识别算覆盖，识别失败不算；再次恢复合并缓存，保留独立手写、显式改字/改时/删除及undo语义。
恢复不是undo步，原快照/收据不改写，新历史副本/栈引用/授权失效/项目CAS同事务，
旧成片不变；volume等覆盖不变场景仍无额外ASR。不改公开Schema或SQLite DDL，待独立复审。

请求包含project_id、timeline_id、expected_revision、idempotency_key、actor、context、commands、authorization_refs。命令集合包含add/trim/move/reorder/delete/replace_clip、subtitle、set_effect、set_transition、set_keyframes、undo/redo等；参数必须Schema验证，不能接受任意执行代码。

1. 验身份、项目/资产归属、阶段、最新revision、用途开关和授权范围。
2. 在独立候选快照执行全部命令，校验引用、能力、时间和保护字段。
3. 事务内CAS检查revision未变，写新快照、inverse或旧快照、审计和revision+1；全部成功才提交。
4. 事务失败不写部分编辑。Agent一次完整任务只产生一个可撤销提交。模型工作在事务外完成，提交仍须复核。
5. 用户手改按对象+属性路径保护；Agent修改其他字段可行。覆盖批准绑定目标属性、旧/新值摘要和revision，任何相关变更使其过期。
6. undo/redo和恢复历史都生成新revision，不复用旧数字；不得使陈旧批准重新有效。新编辑清理当前分支redo栈，保留可查历史。分支快照各有独立head，比较不修改任一方案。

409返回current_revision和冲突摘要；客户端保留草稿并选择重读/重提，不无提示last-write-wins。非法参数422、未登录401、无权限403或统一404（策略一致），资源限额413/429，任务接受202。错误包含code、可理解message、retryable、trace_id，不泄露密钥或其他用户路径。

## C-06 AgentContext与授权

AgentContext含project_id、active_stage、timeline_revision、playhead、selected_clip_ids、selected_track_id、selected_time_range、explicit_references和可选region(frame_time、x/y/w/h归一化坐标)。上下文芯片对用户可见、可移除，区域选取不意味着蒙版或生成算法已经实现。服务端按权限与revision重读，删除的对象拒绝而非猜测。先传摘要，详细素材通过工具按需读取，避免重复上传全部视频。

保留P2三协作模式：auto按预授权推进，collaborative确认创作计划与开剪，fine额外确认策略偏离。Must永不可放宽，Should的改变依模式确认，May可自主决定。
视频生成使用独立的单次授权链，与上述模式正交。总开关、用途、Provider能力、生成请求指纹、参考媒体hash、当前revision、批准用户、expiry、consumed_at均在服务端验证。批准与Job创建/消费原子化，同一幂等键只创建一份任务。重生成是新请求；修改prompt、参考或用途须重新确认。排队到发请求前再次查开关；已发出的请求尝试取消，未知计费先对账，不盲目重试。

## C-07 Job/Artifact状态机与发布

queued → running → succeeded/failed/cancelled/interrupted；可包含waiting_approval，生成成功的候选媒体另有waiting_review → adopted/discarded。重试创建关联的新attempt，不改写原始失败记录。
Job有user/project、type、input_revision、input_hash、provider_job_id、lease/heartbeat、progress、error_code、cost/usage、attempt、cancel_requested等。领取用数据库原子操作；重启发现租约过期则标interrupted，不假装仍在运行。每项目相同type+revision+输入指纹避免重复。
Renderer冻结IR、Skill与媒体引用，写独立工作目录pending，成功后FFprobe+完整解码，先原子发布唯一文件，再事务登记Artifact；失败保留上次成功。文件发布与数据库不能形成单一ACID事务，因此使用staging记录与启动对账清理孤儿；只有数据库succeeded且文件校验存在才可下载。
旧revision渲染完成可登记为历史Artifact，不自动替换新revision当前预览。项目删除先取消/隔离运行Job，再标记删除与回收文件，避免worker晚回包复活资源。

## C-08 Preview/Render能力

前端直接播放原片/代理；裁切、定位、排序、字幕、音量、基础渐变即时更新，常用关键帧近似合成。复杂转场、多层合成走低清FFmpeg预览；局部渲染缓存不在本阶段承诺。
预览缓存键至少含timeline revision、asset hash、Registry版本、分辨率和渲染配置。对同一输入去重，旧响应不覆盖新画面。界面显示“即时预览/近似预览/渲染预览”和对应保存状态；正式成片始终以FFmpeg为准。
前后端共享时间函数与Registry元数据；用测试矢量在固定时间采样比对，尤其变速、交叉溶解、字幕与J/L Cut。正式输出基线保留H.264/yuv420p/AAC、720p30/48k立体声，扩展画布与帧率必须逐项验证，不能自行宣传4K或任意fps已支持。

## C-09 Generation Provider

接口语义：capabilities、estimate(允许unknown)、submit、query、cancel(可不支持)、fetch_result。每种能力声明必需输入、时长/尺寸限制、支持参考帧和异步行为。产品用途白名单与模型能力是两个维度；不把“转场用途”误当“任意模型都支持首尾帧”。
流程：建议→单次用户批准→生成Job→结果下载与合法媒体探测→候选预览→人工采用/重生成/舍弃→Asset→普通编辑工具插Clip。只有采用才插入，合法性不等于创作质量。AI不做自动质量研究。参考图使用图像Provider；是否与视频生成总开关共用需见未决项，不可隐藏费用。
外部URL仅允许服务端配置Provider域名/签名下载，限制大小、超时、重定向与内网地址；不能把任意模型给出的URL当可信路径。

## C-10 直接重构与回归

P2的schemas/EditPlan仅作迁移输入和回归fixtures；正式状态收敛Timeline。旧对象不作为长期第二真源。Analyzer、CreationPlan、SceneSkill、授权规则、媒体探测、ASR和发布保护按职责复用；Renderer保留有价值的归一化、流选择、音频衔接与发布代码，再扩展为Timeline编译器。
允许DU内短暂不运行；DU结束当前真实入口必须可运行，并验证到目前已交付的累计能力。尚未开发的未来功能可明确标未提供，不能拿空壳按钮冒充完成。P2整体回归在DU-03和最终关卡执行，涉及接口的后续DU执行相关回归。历史程序不必在第三阶段持续运行，但其行为断言必须迁到新API/页面/IR。


## 最小API语义与契约样例

以下路径是待实现设计，可在DU内调整命名；安全/版本/事务语义保持一致，OpenAPI应成为实际请求响应的机器可读契约。客户端类型由同一Schema生成或验证，避免另手写一套失配类型。

| 入口语义 | 建议路径 | 关键约束 |
| --- | --- | --- |
| 账号 | POST /auth/register、/login、/logout；GET /auth/me | 不同用户并发注册、同规范用户名竞争、会话撤销、不接受客户端角色 |
| 项目 | GET/POST /projects；GET/PATCH/DELETE /projects/{id} | 所有权、project_revision、删除与运行任务协调 |
| 素材 | POST /projects/{id}/assets；GET /assets/{id}/media | 流式限额、稳定ID、同名隔离、Range权限 |
| 规划 | GET /projects/{id}/plans；POST /projects/{id}/plan-commands | 目标对象/expected_revision、局部编辑、引用完整 |
| Timeline | GET /projects/{id}/timeline；POST /projects/{id}/commands | CAS、幂等、整批原子提交、保护属性与撤销 |
| Agent | POST /projects/{id}/agent-tasks | Context摘要、获准阶段、候选事务、提交时复验 |
| 批准 | POST /projects/{id}/authorizations | 绑定revision/模式/对象，生成批准单次消费 |
| 预览/导出 | POST /projects/{id}/preview-jobs、/export-jobs | 冻结输入，202返回持久job_id，不阻塞HTTP |
| 任务 | GET /jobs/{id}；POST /jobs/{id}/cancel、/retry | 归属、幂等、取消/重试记录和计费未知处理 |
| 生成 | GET /generation/capabilities；POST /projects/{id}/generation-jobs | 总开关、用途、能力与单次批准同时满足 |
| 候选采用 | POST /generation-results/{id}/adopt 或 /discard | 先媒体校验，再人工采用；插入走同一事务 |
| 项目便携 | POST /projects/{id}/export-package；POST /project-imports | 资源清单、hash、schema、路径与展开配额 |

Timeline时间矢量（为说明时间，省略其他必需元数据，不能直接当完整Schema样例）：
~~~json
{
  "schema_version": 1,
  "revision": 12,
  "timebase": 1000000,
  "fps": {"num": 30, "den": 1},
  "clips": [
    {"id": "c1", "source_in": 0, "source_out": 5000000, "timeline_start": 0},
    {"id": "c2", "source_in": 0, "source_out": 6000000, "timeline_start": 4000000}
  ],
  "transition": {"from_clip_id": "c1", "to_clip_id": "c2", "type": "cross_dissolve", "duration": 1000000},
  "expected_end": 10000000
}
~~~
实际clips位于各Track内并带asset_id等字段；该测试矢量仅用于验证5+6-1=10秒，不允许渲染器再次扣除重叠。

编辑请求语义样例：
~~~json
{
  "project_id": "p1",
  "timeline_id": "tl1",
  "expected_revision": 12,
  "idempotency_key": "edit-request-unique-001",
  "commands": [
    {"type": "trim_clip", "clip_id": "c1", "source_in": 1000000, "source_out": 5000000},
    {"type": "set_effect", "clip_id": "c2", "registry_id": "transform", "params": {"scale": 1.1}}
  ]
}
~~~
两个命令要么一起写新revision13，要么全部失败并保留12；actor和owner从会话生成，不能由请求决定。成功响应给transaction_id/new_revision/changes；冲突409给current_revision，不重放陈旧命令。DU实施时补齐完整JSON Schema、有效/无效样例和OpenAPI快照，不以本节省略字段样例作为已实现证据。

## DU10分镜素材匹配（2026-12-16）

当前管线为 `complete-events-v1`：先对每Asset独立观察，不发送当前分镜或剪辑目标；再用纯文字把分镜映射到已观察event_id。配对不能自由提供时间，后端从事件取完整区间；不完整/不确定观察不能由文字模型提升置信度。事件依赖可由更早分镜的实际播放覆盖；若只选后句，可提供包含前置上下文的完整候选。清除歧义方案后重新核对依赖，导出再次检查，防止漏上下文。

视频观察缓存以资产ID/hash/范围、Skill快照、模型/endpoint和管线版本命名；配对缓存另含分镜语义及相同观察输入契约。观察一经验证即保存，后续配对失败仍可复用。旧schema=2缓存保留但不复用，输入指纹包含新管线版本，使旧匹配过期。人工区间与明确保留的缺口不被自动覆盖。

全局分配在50,000搜索节点预算内精确优化必拍覆盖数，再优化总覆盖数；自动区间互斥，人工区间预先占用，等价最优选择不同的分镜留待人工选择。超过预算不把部分搜索当最优，自动区间保留缺口并解释原因。

MatchResponse新增video_provider_calls/video_cache_hits/pair_provider_calls/pair_cache_hits；provider_calls为实际视频+文字调用总数，cache_hits继续表示配对缓存命中。video_cache_hits只计配对未命中时实际查询观察缓存的命中次数，纯配对命中不重复计观察命中。MatchCandidate新增dependencies，表示播放前必须覆盖的完整源区间。API快照及生成类型已同步，无数据库表迁移；下面原有事务/渲染边界保持。

GET /shot-matches、POST /match-commands、POST /match-render位于当前项目鉴权边界，使用同一CSRF和归属校验。MatchCommand区分refresh/manual，expected_revision和expected_plan_version防止陈旧写入；项目级持久claim跨进程互斥付费请求，CAS提交失败不破坏旧结果。匹配是project_documents内shot_matches独立版本，不借用DU05未来Timeline事务。

缓存键包含分镜语义（排除拍摄勾选）、Asset hash与可剪区间、Skill完整Markdown快照、模型版本/endpoint及schema版本。缓存仅保存验证通过候选与原始响应/usage元数据引用。补拍不重跑未变pair。人工匹配保留；语义/Skill变化后needs_review阻止导出直至明确重新确认。

match-render冻结匹配快照，经现有JobService创建render任务，Worker使用原Asset区间真实FFmpeg拼接。ArtifactService最终事务重新核对输入hash与匹配版本，避免渲染期间变动发布陈旧结果；上次成片不被失败覆盖。无数据库迁移，不更改DU04–08契约。

## DU11受控辅助生成实际接入（开发中，未签HC11）

实现位于`server/generation_models.py`、`generation_provider.py`、`generation.py`和`web/src/components/GenerationPanel.tsx`，以真实OpenAPI导出和生成TS为准。版本元信息更新为`3.0.0-du11`，不改变Timeline IR或SQLite表结构。

- **Provider**：默认DashScope `wan2.6-t2v`声明文生视频、2～15整秒、受控尺寸、异步submit/query；生产Endpoint限HTTPS DashScope/业务空间域名，结果下载限阿里云HTTPS域名，只有显式测试配置允许loopback。submit超时、缺少task_id或查询未知均进入对账语义，绝不自动重试。cancel当前声明不支持/未验证，本地取消不冒充远端停止。图生/首尾帧保留严格mode和参考数量契约，但本地Asset的安全参考传输未配置时提交前拒绝；这不代表AT048已完成。
- **策略与建议**：项目`generation_policy`沿用现有状态字段，默认关闭；保存采用项目CAS和幂等收据。AI建议为独立`generation_suggestion`持久Job，经既有Qwen兼容文本调用产生严格JSON建议，Worker执行时复核总开关/用途；该任务不会调用视频submit。auto/collaborative/fine均不形成视频生成授权。
- **请求与单次授权**：先持久化`awaiting_approval`请求和完整指纹，再经`POST .../authorize`绑定owner/project、prompt/负向提示、用途/mode、时长/尺寸、参考Asset+hash、Timeline ID/revision、插入位置、Provider/model和regeneration_of。授权消费文档、请求状态和持久Job在同一事务创建；幂等重放返回原Job。通用Job retry对generation明确拒绝，重生成必须是新请求和新授权。
- **候选与来源**：Worker在submit前重读策略和授权，持久化provider task id；成功URL只在服务端下载并限额，候选经hash、FFprobe、尺寸/时长匹配和FFmpeg完整解码后以`origin=generated`发布。Asset公开provenance包含Provider/model/request/task、prompt摘要、参考hash、用途、usage、许可未知和candidate/adopted/discarded状态。候选本身不进入Timeline。
- **采用/舍弃**：舍弃只改变审核状态，不删除历史媒体或既有作品。只有provenance为adopted的生成Asset才能add/replace进Timeline。采用使用冻结的派生Timeline幂等键、Timeline CAS和项目CAS；HTTP重试复用原命令，避免丢失响应造成重复插入，之后可普通撤销、编辑和正式导出。用量按真实Asset和当前视频Clip时长计算，不设未表决的固定比例门槛。
- **恢复/取消**：Worker中断或取消已提交请求只进入`reconcile_required`；显式reconcile只查询原provider_task_id，不重新submit，不消耗新视频授权。通用Job cancel对generation明确409并引导到请求级取消，避免Job与请求状态分叉。没有task id的提交未知状态要求先查Provider账单/控制台，界面不提供盲目重试。

实际API为`GET /api/generation/providers`、项目级`GET /generation`、`POST /generation/policy`、`/generation/suggestion-jobs`、`/generation/requests`及请求级`authorize/reconcile/cancel/discard/adopt`，替代下方早期建议路径。当前证据只含离线/loopback编排、真实FFmpeg和浏览器路径；真实Provider、预算、实际账单、图生/首尾帧采用、独立Review与HC11仍未完成。
