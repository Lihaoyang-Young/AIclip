# DU-05 Developer 实现与本地验证证据（2026-12-16）

状态：Developer D1契约、D2真实纵向切片与D3边界/累计回归的本地实现证据；**R-05独立复核未执行（不得由Developer自签），HC-05未执行，HC-04仍延期/未执行/未通过，DU-05未完成、未验收、未push/建PR/合并/部署**。产品/测试/文档实现提交：`6e3ce798428e98f940290dae17788734533440c4`（`feat: implement DU-05 human-AI edit transactions and protection`）；随后仅追加本证据SHA记录提交，不改变代码/测试；最终HEAD以`git log -2`为准。

## 1. 基线与范围

- 工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du05`，分支`feat/phase3-du05`，进入HEAD `b136614e26bdeb34cef17e5ba4b14fe5a8ea45a4`（产品基线DU-04 `ad24d2f`）。未改DU-04受审工作区、DU-09、history、Tag、用户项目/媒体；未push/建PR/合并/公网部署。
- 人类进入顺序例外见[HC-04延期记录](../../HC04_DEFERRED_DU05_CONDITIONAL_20261216.md)；进入环境/累计基线记录见[主会话b136614摘要](../b136614/summary.md)，其中首轮全量213 passed/1 failed（`provider_timeout`）与定向复跑3/3通过均原样保留，不写成基线全绿。
- D1实际契约、有效/无效Schema、数据流、权限、回滚边界与未决项：[contract.md](contract.md)。OpenAPI机器契约`contracts/openapi.json`（26 paths）与前端`web/src/api/generated.ts`已同步；版本/元信息更新为`3.0.0-du05`/`DU-05`，精确同步了`test_du01.py`、`test_du02.py`、前端测试fixtures、`e2e/du01.spec.ts`、`web/package.json`/lock/playwright build_commit。
- 架构/UI/路线图/RTM/README/决策记录同步见`docs/ARCHITECTURE.md`、`docs/RTM.md`、`docs/ROADMAP.md`、`README.md`、`docs/DECISIONS.md`与`tasks/DU-05.md`；HC-04/HC-05/R-05状态保持未通过/未执行。

## 2. 已实现内容（代码定位）

- **统一命令服务/R020**：`server/timeline.py`的`TimelineService._prepare_candidate`/`_commit_candidate`/`execute`为GUI与Agent共用候选执行、全量`Timeline.model_validate`+`validate`校验、CAS、快照与收据写入；`server/timeline_models.py`新增`undo`/`redo`命令、`AgentContext`、`Authorization`相关严格Schema、可选`history`响应；请求`extra=forbid`拒绝客户端`actor`/`owner_id`，服务端派生`user:{id}`/`agent:job:{id}`。Agent只接受8种编辑命令的严格提案模型，未知工具/代码/文件/FFmpeg字段被拒绝。
- **Agent持久任务事务/R021**：`server/agent.py`（`AgentService`）与`server/app.py`新增`POST /api/projects/{id}/agent-tasks`、`GET /timeline/history`、`POST/GET /authorizations`。模型调用在Worker中通过既有Settings Qwen兼容HTTP（生产DashScope HTTPS或显式loopback）执行于SQLite写事务之外；一次任务整批候选执行，任一命令失败整批不写；成功批次一次提交且undo栈只占一步；模型失败/超时/缺Key明确失败并计一次调用，不吞错不无限重试。
- **undo/redo与自动保存/R022**：每次撤销/重做/手动/Agent提交都写新revision快照与收据，undo/redo栈持久化于项目`state_json`并随SQLite重启恢复；`/timeline`、`/commands`响应与`/timeline/history`返回持久历史；新编辑清空redo栈保留可查历史。前端`TimelineEditor`撤销/重做按钮、保存中/已保存/保存失败草稿保留状态、409/网络失败草稿保留、外部revision推进不覆盖本地未保存属性草稿并刷新历史（`TimelineEditor.tsx`及新增测试）。
- **CAS/幂等/冲突/R023**：所有命令带`expected_revision`，陈旧请求409返回`current_revision`；收据幂等重放同响应、同键不同体409；并发两页面只增加一个revision；Agent提交事务内复核Job lease/取消位与base revision，迟到/陈旧Agent结果冲突失败不覆盖。前端`WorkspacePage`与`TimelineEditor`对陈旧workspace轮询/预览显示做revision fencing（测试覆盖）。
- **属性保护与逐字段授权/R024**：手动差异仅保护实际改变属性（普通裁切源区间保护`source_in/source_out`，不重复保护派生`duration_us`；循环音乐尾部单独改输出长度保护`duration_us`）；Agent修改/删除受保护属性先进入`waiting_approval`并列出逐字段旧/新值、摘要与候选指纹；`POST /authorizations`绑定owner、project、timeline、base revision、job、clip、property、old/new digest、candidate fingerprint，与冲突集合精确匹配后在同一事务写`authorization`授权与`authorization_consumption`单次消费事件、整批提交并更新Job成功；幂等重放不二次消费；任何revision推进（手动/Agent/undo/redo/旧字幕恢复）使旧待批准提案失效，旧revision授权不可用。
- **可控上下文/R025**：`AgentContext`包含项目、服务端校验的真实阶段、Timeline revision、playhead、选中clip/track、可选区间与显式引用；陈旧revision/阶段/已删除对象拒绝为409 `context_stale`，错误项目422；Provider prompt只包含未移除芯片对应的对象详情（不暗中附带未选/已移除Clip ID）。前端`AgentAssistant.tsx`显示项目/阶段/Timeline revision/选中片段/轨道/播放位置芯片及移除按钮，移除后不再进入请求并提示，提供恢复入口；Agent运行期间不冻结TimelineEditor；受保护冲突逐字段勾选+“允许本次覆盖”；取消/重试/失败/陈旧失效状态可见。
- **保留回归**：未改共享SQLite schema（仍v2）；DU-03三协作模式/旧计划迁移/字幕恢复/真实FFmpeg渲染与DU-04全部手动命令、代理、旧成片、权限回归通过最终累计测试（见下）。真实FFmpeg合成媒体与信号验证在`tests/p3/test_du05.py`与`web/e2e/du05.spec.ts`。

## 3. 实际命令、原始日志与结果

所有原始日志保存在`docs/evidence/DU-05/implementation/raw/`；首失败与修复过程另见[first-failures.md](raw/first-failures.md)。本文件中的“通过”仅指对应命令在所列提交/环境下的实际结果，不是验收签字。

| 检查 | 实际命令（DU05 `.venv`/`web/node_modules`） | 实际结果 | 原始日志 |
| --- | --- | --- | --- |
| DU-05新增后端测试（核心+边界+契约） | `.venv\Scripts\python.exe -m pytest tests/p3/test_du05.py tests/p3/test_du05_boundaries.py tests/p3/test_du05_contract.py -q --tb=short` | **14 passed, 1 warning in 37.71s**，EXIT=0 | `raw/du05-targeted-1.txt` |
| 完整累计后端回归（根目录全部pytest） | `.venv\Scripts\python.exe -m pytest -q --tb=short` | **228 passed, 1 warning, 9 subtests passed in 439.33s (7:19)**，EXIT=0（含DU-01～04既有与DU-05新增14项；基线首轮失败的cache用例本次实际通过；不以此改写b136614首失败记录） | `raw/du05-full-backend-final.txt` |
| 前端类型/单元/构建 | `npm --prefix web run check` | **10个测试文件76 tests passed；typecheck通过；vite build通过**，EXIT=0 | `raw/du05-web-check.txt` |
| OpenAPI/生成TS一致 | `.venv\Scripts\python.exe scripts\export_openapi.py --check` | **CHECK OK，paths=26**，EXIT=0 | `raw/du05-openapi-check.txt` |
| 文档链接/ID检查 | `.venv\Scripts\python.exe scripts\check_phase3.py` | 54历史blob、62映射、14 DU、**869活动相对链接通过**，EXIT=0 | `raw/du05-docs-check.txt` |
| 全量Playwright E2E累计 | `$env:Path="$PWD\.venv\Scripts;$env:Path"; npm --prefix web run test:e2e` | **19 passed (2.5m)**，EXIT=0：du01 6项、du02 2项、du03 4项、du04/du04-playback 6项、du05 1项（测试体13.5s，含真实FFmpeg导出/解码/抽帧/信号断言） | `raw/du05-e2e-full.txt` |
| DU-05 E2E首次失败 | `npm --prefix web run test:e2e -- e2e/du05.spec.ts` | 首轮失败（UI时序，见first-failures.md）；修正后测试体12.7s/12.6s通过；最终全量中du05再次13.5s通过 | `raw/first-failures.md`、`raw/du05-e2e-full.txt` |

补充说明：
- 第一次Developer全量尝试误用`pytest tests/p3`（154项，未含tests根下既有P2回归）并在最终修复前出现`test_reorder_compacts_linked_groups_but_keeps_music_and_detached_subtitle`失败：原因为手动差异对手动新增字幕的`protected_properties`未变化也重排序，破坏既有快照等价。修复为仅在确有新增保护字段时更新并排序，未放宽测试；该失败、控制台摘录与修复记录保留在[first-failures.md](raw/first-failures.md)及[首失败控制台摘录](raw/du05-full-backend-p3-first-failed-console.txt)（原日志路径随后被最终正确根命令运行覆盖，此处如实说明），随后以正确根命令`pytest -q`在最终代码上得到228 passed/9 subtests passed。
- 源码/日志/媒体实测细节见[media-evidence.md](media-evidence.md)；未把任何skip或失败写成通过。

## 4. 真实FFmpeg/信号与媒体验证

`tests/p3/test_du05.py::test_du05_vertical_manual_volume_agent_trim_undo_redo_and_real_export`使用真实FFmpeg生成2s带1kHz音轨素材，经真实上传、SQLite/API手动调音量0.4、loopback Agent HTTP任务裁切到0.5s、撤销/重做后由持久Worker真实FFmpeg导出两个版本：
- Agent裁切+before保护音量rev10导出：FFprobe H.264/yuv420p/1280×720、30fps、15帧（0.5s）、AAC 48000Hz双声道；`ffmpeg -xerror -f null`完整解码通过；0.1s抽取帧红色通道均值>180、蓝色<20；1kHz信号幅度非静音（>300）。
- 撤销Agent+撤销手动音量后rev12导出：60帧（2s），完整解码；同频1kHz幅度与rev10比值在0.32–0.48（实测断言约0.4），证明受保护音量在Agent裁切后保留且撤销恢复真实音频变化。
- 下载文件sha256与Artifact `content_hash`一致；输出媒体位于pytest临时目录（合成测试媒体，不入库）；E2E `e2e/du05.spec.ts`对最终混合revision导出真实成片再次FFprobe/完整解码/抽帧/音频幅度检查（45帧、红帧、信号非静音）。
- 说明：以上为真实FFmpeg/FFprobe与真实HTTP loopback Provider工程验证；**没有任何新的付费Qwen/ASR调用**，未读取旧`.env`/Key，不把loopback当正式真实模型验收。

## 5. 测试覆盖映射（R020–R025 / AT020–025 / G01–08）

- AT020 同命令等价IR/禁止任意工具：`test_du05_gui_and_agent_same_command_equivalent_ir`、`test_du05_agent_batch_third_command_failure_rolls_back_everything`（非法工具/额外字段拒绝+未执行）、契约Schema。
- AT021 整批原子/第三命令失败回滚/一次撤销：`test_du05_agent_batch_third_command_failure_rolls_back_everything`（Agent与GUI各一条第三命令失败，零新快照/收据）、`test_du05_vertical...`（Agent整批一次undo）、`test_du05_agent_write_lock_manual_conflict_cancel_retry_and_restart`（不持写锁、冲突不覆盖、取消/重试/重启）。
- AT022 混合undo/redo/新revision/刷新恢复/保存失败草稿：`test_du05_mixed_undo_redo_persists_across_restart_and_new_edit_clears_redo`、`TimelineEditor.du05.test.tsx`、`WorkspacePage.du05.test.tsx`、E2E reload后撤销。
- AT023 409并发/陈旧Agent/预览不回滚：`test_du05_concurrent_cas_two_sessions_and_idempotency`（双会话真实SQLite并发仅一个200）、`test_du05_agent_write_lock...`、`WorkspacePage.du05.test.tsx`陈旧轮询不回滚。
- AT024 手改保护/Agent裁切可用不能无批准改音量/授权字段绑定/单次消费/失效：`test_du05_property_protection_authorization_scope_single_use_and_invalidation`、`test_du05_property_level_protection_and_single_field_grant`、`test_du05_context_removal_stale_validation_scope_and_stale_proposals`（undo使旧提案失效）、`AgentAssistant.test.tsx`、E2E逐字段批准/单次消费/撤销。
- AT025 上下文含项目/真实stage/revision/selected clip/track/playhead；移除不暗传；Agent期间手动编辑：`test_du05_context_removal_stale_validation_scope_and_stale_proposals`、`AgentAssistant.test.tsx`、`WorkspacePage.du05.test.tsx`、`test_du05_agent_write_lock...`、E2E provider `/requests`载荷核对与延迟期间手动裁切冲突。
- G01–G08：Schema有效/无效样例（`test_du05_contract.py`）、真实前后端/Worker/浏览器E2E、真实FFmpeg、两用户/CSRF/越权/幂等/限额沿用与新增测试、累计回归见原始日志；R-05/HC-05与正式真实Provider阻塞见下。无测试删除/断言放宽。

## 6. 未测、阻塞、已知限制与下一步

- **正式真实Qwen/ASR验收阻塞**：本次无新付费Qwen/ASR Key或预算授权，未读取旧`.env`/Key。产品模型Settings保持既有`qwen3.8-omni-flash`（未替换成DeepSeek）；缺Provider配置时`agent_edit` Job明确失败`provider_not_configured`（已测，不伪成功、不无限重试）；真实HTTP/任务/失败/超时/调用计数由隔离loopback Provider验证，不冒充正式真实模型验收。需授权人员在环境中提供正式Provider后再执行真实模型用例并登记。
- **R-05独立复核未执行**：Developer不能自签；需主会话另派独立上下文Reviewer审阅正式需求、diff、原始日志并复测，发现回修后对同一提交复查。
- **HC-05未执行、HC-04仍延期未通过**：DU-05不宣称完成；不能以本证据替代人类关卡或启动DU-06；PR/push/合并/公网部署未授权且未执行。
- **基线首失败**：主会话b136614全量首轮1项`provider_timeout`失败与定向3/3通过均保留，根因未定；Developer最终累计回归结果以`raw/du05-full-backend-final.txt`为准，不把基线失败写成通过或flaky。
- **升级兼容限制**：DU-05之前DU-04产生的收据/快照可查不可变但不回填undo栈；DU-05新提交起可撤销/重做。
- **后续DU范围**：效果/关键帧/多层/变速/生成逐次授权/锁定/版本分支/显式引用组合/区域框选未实现；`explicit_references`仅做上下文归属/存在性校验与透传，不宣称R053/R054完成。
- **下一步**：主会话检查本提交→派独立Reviewer执行R-05→Developer按发现修复并复测→全部AI检查通过后才准备HC-05体验材料；正式Provider授权后补真实模型验收并对受影响项重跑累计回归。
