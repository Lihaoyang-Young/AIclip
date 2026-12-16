# DU-05 独立 R1 续审：退回修复

**结论：R-05-1 不通过。固定产品 `6e3ce798428e98f940290dae17788734533440c4` 有 2 项 High、4 项 Medium 未关闭。** E3/E4 是负向通过，不计缺陷；旧全量日志通过不抵消新发现。正式 Qwen/ASR 验收仍阻塞；HC-04～HC-08 延期不等于通过。本报告不评价修复目录中的半成品，不作 R2 签核。

## 身份、固定范围和来源

- 续审者：新独立 Reviewer 会话，使用本会话默认 GPT-6.1 Sol；未指定/调用 DeepSeek，未派子代理，不是 Developer 自审。
- 时间：2026-12-16，Asia/Shanghai。工具原始 UTC 时间可落在 2026-12-15。
- 唯一检出：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du05`，`feat/phase3-du05`。
- 基线：`b136614e26bdeb34cef17e5ba4b14fe5a8ea45a4`；目标产品：`6e3ce798428e98f940290dae17788734533440c4`。
- 进入 HEAD：`9f4c1f95c8996d3285d3fb8b065046d1c3c476fd`。审查期间主会话另追加证据/文档提交，观察到 `49fe71a1b20686722af25f484a5e6abc09c2ca5e`，最后核对 HEAD 为 `5b65ea48cf43a7b3a1fda51c501d0bdfff4a77ca`；`git diff 6e3ce79 -- server tests contracts web` 始终为空。因此本结论仍精确针对产品 `6e3ce79`，不是修复 SHA。
- 写入限于本目录与 `runtime/du05-review-resumed/` 的隔离运行产物；未修改产品/测试/共享文档，未提交、push、合并或公网部署，未进入 DU-06/修复/DU-09 工作区。其他会话新增的 DU-07/08 未跟踪文件不处理。
- 本人实际读取：`AGENTS.md`、`docs/PROJECT_PLAN.md`、`docs/ROADMAP.md`、`tasks/DU-05.md`、`docs/PRD.md` R020～025、`docs/ACCEPTANCE.md` AT020～025 与 G01～08、`docs/ARCHITECTURE.md` C04～C08/DU05 实施契约、`docs/RTM.md`、`docs/UI_DESIGN.md`、无人值守授权、Reviewer 模板。
- 实际核对基线→目标 diff：完整新增 `server/agent.py`，`server/timeline.py` 命令/保护/授权/历史改动，模型、路由、worker、字幕恢复与小型公共改动，前端 API/AgentAssistant/TimelineEditor/WorkspacePage/Preview diff；读取 DU05 后端测试/Schema断言、关键 UI 与 E2E 断言。既有测试改动为版本常量/路由集合更新，未发现删除失败测试或削弱旧断言来伪通过。
- 原始证据而非只读摘要：前任 `../review-r1/commands.log`、两份 findings JSON、失败/成功实验日志、根 pytest、web check、E2E、HTTP/process、CAS、UI、媒体原始记录；Developer 实现契约、原始失败记录和最终结果。前任的全部运行均明确归前任，不冒称本人执行。

## 亲自复测与可复现材料

本目录的 `repro_findings.py` 是在实际读取前任 `runtime/du05-review-r1/repro_findings.py`、`repro_findings2.py` 后，**复制实验逻辑并精简移植**的可分享脚本（非逐字副本）。E1～E8 的必要复现均保留下来，无任何对旧 ignored runtime 脚本的依赖；只复用固定 SHA 的测试 setup/loopback/合成媒体辅助函数，不复用被测行为的替身。`repro_workspace_ui.mjs` 与 `audit_media.py` 为续审新增。源脚本通过 patch 写入本证据目录，供后续 Git 存档，不依赖会话记忆。

从仓库根运行，Python 使用本检出 `.venv`；命令细节见 [commands.log](commands.log)：

```powershell
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
$env:PYTHONDONTWRITEBYTECODE='1'
.\.venv\Scripts\python.exe docs/evidence/DU-05/review-r1-resumed/repro_findings.py
```

可在末尾附 `E1` / `E2` / `E3` / `E4` / `E5` / `E6` / `E7` / `E8` 单独运行。**脚本 exit 0 只表示实验成功执行；`reproduces:true` 表示缺陷复现，绝不是产品通过。** 原始结果：[repro-run-3.txt](repro-run-3.txt)、[findings.json](findings.json)。

| 本人执行 | 实际结果 | 原始材料 |
| --- | --- | --- |
| 六项疑似缺陷重建并重跑，含真实 loopback HTTP/FastAPI/SQLite/Worker/合成媒体 | E1/E2/E5/E6/E7/E8 全部复现；新增 E6 undo 后导出 409 证据 | `repro-run-2.txt`、`repro-run-3.txt`、`findings.json` |
| E3 第三条命令越界，分别走 Agent 与 GUI；E4 审批事务插入后注入提交故障 | E3 Agent `failed/source_out_of_range`、GUI422，Timeline/文档/项目版本不变；E4 全部回滚，重试201、只消费1次 | `repro-run-3.txt` E3/E4 |
| DU05 后端核心/边界/契约3文件 | **14 passed，1 warning，37.59s**；无 skip | `pytest-targeted-1.txt` |
| Chromium + 真实 FastAPI/独立 worker/SQLite/loopback Provider，针对 E7 注入一次混合响应形状 | 页面再读一次即恢复 revision3；无 pageerror；不能宣称永久陈旧UI | `e7-ui-run-1.txt`、`e7-ui.json`、`e7-ui.png` |
| 本人 pytest 实际导出的两份 MP4，再做 FFprobe/完整解码/抽帧/PCM幅度复查 | 15帧/0.5s、60帧/2s；H.264/yuv420p/720p30、AAC48k双声道；增益比0.3999348913 | `media-run-1.txt`、`media.json`、两张 PNG |

环境：Windows、Python 3.13.14、Node v24.22.1、npm 11.19.1；使用已存在依赖，无安装。隔离 Provider 仅 dummy key/127.0.0.1，产品模型仍 `qwen3.8-omni-flash`。未读取 `.env`/旧 Key/私有视频，未发起新付费 Qwen/ASR。

首失败保留：[repro-run-1.txt](repro-run-1.txt) 中本人移植脚本误把上传响应当成 `{"asset":...}`，5项在 setup 抛 `KeyError: 'asset'`；这是 Reviewer 脚本错误，不是产品错误。E6 在该轮已复现。仅修正本目录 setup 解包后重跑，第二轮六项复现，第三轮加跑 E3/E4。旧 Reviewer 与 Developer 首失败原样保留，本人未覆盖。

## 确定发现

严重度：High＝未经授权覆盖用户决定/已提交编辑内容被无关撤销丢失并阻断导出；Medium＝实际违反 P0 的版本、提案生命周期、API一致性或合法规模功能契约，仍须修复，不因未造成越权写入而当作通过。

| ID（保留原实验ID） | 严重度 | 固定产品位置 | 需求/验收影响 | 状态 |
| --- | --- | --- | --- | --- |
| DU05-R1-E2 | High | `server/timeline.py:1275–1285` | R024/AT024；R018累计保护，G04 | 未修复、R2未执行，阻断 |
| DU05-R1-E6 | High | `server/timeline_subtitles.py:204–223`；`server/timeline.py:1598–1604` | R022/AT022；R018/AT018、旧字幕恢复累计回归，G05 | 未修复、R2未执行，阻断 |
| DU05-R1-E1 | Medium | `server/agent.py:275–299`；请求定义 `server/models.py:530–534` | R023/AT023，C05、DU05请求契约，G04 | 未修复、R2未执行，阻断 |
| DU05-R1-E5 | Medium | `server/agent.py:415–427`；`server/worker.py:121–129`；`server/jobs.py:521–540,554–562`；`server/timeline.py:1172–1175` | R023/R024、AT024状态变更使旧批准失效，UI过期状态 | 未修复、R2未执行，阻断 |
| DU05-R1-E7 | Medium | `server/app.py:639–647`；消费端 `web/src/pages/WorkspacePage.tsx:171,173–202,222–245` | R023/AT023、R016/AT016同revision视图、R014，G04/G05 | 未修复、R2未执行，阻断；不主张永久陈旧UI |
| DU05-R1-E8 | Medium | `server/models.py:564`；`server/agent.py:67,590–609` | R021/R024、AT021/024、资源上限调用链，G01/G04 | 未修复、R2未执行，阻断 |

### E2：循环音乐同时手改源区间和输出长度，长度未保护

- **复现命令**：上述 `repro_findings.py E2`。
- **步骤**：上传2秒合成音乐→新增 loop 音乐Clip→同一手动 trim 将源区间改为 `[100000,1500000)`，同时指定 `timeline_end_us=2500000`→Agent只改 `timeline_end_us=3500000`。
- **实际**：手改后只保护 `source_in,source_out`，缺 `duration_us`；Agent `succeeded`，时长2500000→3500000；授权与消费文档均为0。
- **预期**：loop 的输出时长不由源区间派生；用户显式改动的 `duration_us` 必须自动保护。Agent应等待授权，不能直接提交。
- **根因/影响**：1281行只看到源区间变动就跳过 duration，未区分普通Clip派生值与loop独立输出长度。静默覆盖用户手动音乐长度，违反保护硬约束。
- **修复验证要求**：同命令和同批多命令两种组合都保护独立时长；未授权保持旧值/零Timeline提交，精确duration授权后只提交一次、可单步undo、不可重放消费；普通非loop裁切仍不能重复要求冗余派生时长授权。

### E6：恢复旧字幕后，撤销音量会连带丢失已恢复字幕

- **复现命令**：`repro_findings.py E6`。
- **步骤**：旧DU03带字幕意图的项目迁移r1/pending→批准开剪→手改音量0.5得r2→旧恢复Job因冲突失败→显式基于r2恢复字幕得r3→点一次undo。
- **实际**：r3已有1条字幕、pending=false；历史栈仍只有 `manual` 音量项。undo生成r4时将音量恢复1.0，同时字幕1→0、pending=true；本人补测导出直接 `409 legacy_subtitles_pending`。
- **预期**：撤销所显示的音量事务不得暗中撤销另一项已提交字幕恢复。恢复提交须和历史语义一致（可正确纳入事务历史，或有明确且安全的历史rebase/边界策略），不能留下能跨越恢复提交并意外还原整份旧快照的栈。
- **根因/影响**：字幕恢复直接 `_store`/改active ref，未协调undo/redo栈；undo直接加载旧entry.before_ref整份快照。恢复内容从当前编辑状态消失，导出再次阻塞；历史原快照尚在，不主张原片或历史被删除。
- **修复验证要求**：恢复与manual/Agent混合历史、undo/redo、新编辑清redo、重启/刷新、旧恢复Job重试均一致；字幕不能因无关undo丢失或再触发不必要ASR；恢复后实际导出保留字幕，旧成功Artifact不受影响。不要仅删除所有历史来掩盖可撤销要求。

### E1：Agent任务请求的项目 expected_revision 被忽略

- **复现命令**：`repro_findings.py E1`。
- **步骤/实际**：读取project r4后重命名到r5，Timeline仍r1；分别发送 `expected_revision=4` 和 `999999`、当前合法context，均202创建Job。
- **预期**：新幂等键请求应验证客户端项目revision；陈旧/未来值均409并报告当前项目revision，不新增Job/Provider调用。原请求幂等重放仍可返回原Job。
- **根因/影响**：create_task读当前project_revision后把该服务端值交给 `jobs.create`，完全未比较 `payload.expected_revision`。请求字段只做类型校验，无CAS意义。Timeline context/base CAS仍有效，**本实验没有证明陈旧Timeline覆盖**，不扩大成该结论。
- **修复验证要求**：旧/未来/并发项目变更拒绝，当前值成功，幂等重放不因后续revision改变失效；区分project与Timeline revision并同步OpenAPI/UI错误契约。

### E5：dry-run结束与 waiting_approval 落库之间的编辑竞态

- **复现命令**：`repro_findings.py E5`。门闩只暂停真实handler返回后到真实worker写待批准状态前，不替换被测结果。
- **步骤/实际**：r3受保护音量0.4，Agent提案改0.2；dry-run返回后暂停，此时Job仍running；手改音量0.5提交r4，再释放worker。Job最终仍 `waiting_approval/approval_required/base_revision=3`，无失效错误。
- **预期**：待批准状态的持久化须和当前Timeline版本复核在同一原子边界；r3提案不得在r4之后新变成有效待批准，应有清楚的 stale/conflict 终态与事件。
- **根因/影响**：手改只取消当时已waiting的Job，后来的通用 `_finish` 只复核lease/cancel/project状态而不复核base revision。UI会保留必定无法采用的过期批准卡。
- **安全边界仍有效**：实际旧批准409 `revision_conflict`，授权0；**未发生覆盖或陈旧授权消费**。缺陷是生命周期和冲突显示，不是已绕过批准CAS。
- **修复验证要求**：dry-run前后、返回后/落库前、落库后各交错；manual/undo/redo/字幕恢复推进revision都不能留下过期待批准；取消/lease fencing、授权事务回滚保持有效。

### E7：Workspace多次独立读取拼成不属于同一提交快照的响应

- **复现命令**：`repro_findings.py E7`。在真实 `timelines.current` 读取结束后暂停，让真实worker提交，再继续路由其余读取。
- **实际**：同一200响应为 Timeline/ref r2、project r6、Job succeeded/result.new_revision=3；数据库Timeline已r3。返回source_out仍2000000而非500000。
- **预期**：Workspace中项目/Timeline/任务等关联字段来自一致的读快照，或显式版本校验后重读，不把提交前Timeline和提交后成功状态拼成一份“当前”视图。
- **影响范围校正**：本人确认后端不一致，但**撤回前任实验标题中“UI停止轮询并一直停在旧Timeline”的确定性表述**。那是对 `shouldPoll` 单一表达式的推断，未覆盖project revision依赖。
- **亲自UI反证**：`node docs/evidence/DU-05/review-r1-resumed/repro_workspace_ui.mjs`，真实Chromium/后端/worker执行Agent，只在传输层注入一次相同混合响应；随后另一次workspace请求自动恢复，预览/Editor/AI上下文均r3、0.5s，无pageerror。证据 `e7-ui.json`、`e7-ui.png`；这是响应故障注入，不冒充自然发生的UI竞态。前任无注入HTTP自然撞见的混合响应仍见 `../review-r1/raw/review-natural-workspace-race.txt`，不抹去该失败。
- **修复验证要求**：明确SQLite读事务而非仅共享connection；并发时响应可全旧或全新，不得混合。复验前端较新revision fencing、自动恢复、终态Job对应Timeline与未保存草稿；不要以弱化“成功”的含义或靠页面偶然补读代替服务端一致性。

### E8：合法21冲突提案无法通过任何合法授权请求

- **复现命令**：`repro_findings.py E8`。
- **步骤/实际**：同Asset创建21个视频Clip，各手改source_out=1500000；Agent一次21条命令改为1200000。Job waiting_approval列出21项冲突。全21项grants返回422 `validation_failed`；只交20项返回409 `authorization_scope_mismatch`；授权0。
- **预期**：在允许的Agent批次/对象规模内，完整精确授权必须可表达；或提案在产生前以明确、契约一致的资源限制拒绝，不能进入无解待批准。不得拆分提交破坏整批原子性。
- **根因/影响**：AgentProposal最多50命令、Timeline最多1000Clip；grants却最多20，后端又正确要求精确全集。一个Clip还可能触发多个属性/联动冲突，所以不能只把上限粗略对齐命令数。
- **修复验证要求**：20/21/多属性/联动字段边界，最大受支持提案全集可批准且一次undo；真正超限有明确资源错误；少列/多列/重复/错对象/错revision仍拒绝，不能放松exact-scope检查。同步Schema、OpenAPI、生成TS、前端和文档。

## 需求与门槛结论

| 范围 | 本次结论 |
| --- | --- |
| R020/AT020 | 共用引擎/允许命令/等价IR工程路径本人定向复测通过；不将loopback当正式模型最终验收 |
| R021/AT021 | 第三命令失败原子回滚、正常成功批次一次undo、模型等待不占写锁本人复测通过；E8规模授权闭环仍有缺口 |
| R022/AT022 | 正常混合历史/重启工程测试通过，但E6累计场景失败，需求不能通过 |
| R023/AT023 | 普通双会话CAS、旧Agent提交拒绝本人定向通过；E1请求CAS与E7关联快照失败 |
| R024/AT024 | 常规音量保护/精确授权/单次消费/注入故障回滚通过；E2/E5/E8失败，需求不能通过 |
| R025/AT025 | 选中ID/revision/32秒、移除不暗传、越权/陈旧context、运行期间手改本人定向通过；正式模型与人类体验仍未验收 |
| G01 | 未见删除旧断言；E8揭示Schema与调用链边界不一致，未全通过 |
| G02 | 前任全量前后端/浏览器原始证据已核读；本人14项+实际UI路径通过，未本人重跑全量check/E2E |
| G03 | 本人真实FFmpeg导出/解码/信号通过；正式Qwen/ASR无授权/配置，仍阻塞 |
| G04/G05 | 权限/CSRF/普通CAS/回滚正向证据存在；本报告确定边界/累计回归失败，未通过 |
| G06/G07 | 独立复测和固定SHA/失败/命令/产物已记录；阻断未关闭，不能签通过 |
| G08 | 按无人值守授权允许后续隔离工程并延期HC，但各HC不算通过；本报告不宣告DU完成 |

## 前任证据与本人未运行项

- 前任独立Reviewer执行而非本人：根 pytest **228 passed + 9 subtests**；前端 typecheck/76单元/build；全量19 Playwright E2E；独立真实进程HTTP39项、CAS与UI9项。本人读过其原始日志/JSON与失败记录；它们是前任的有效运行历史，不是本会话新增全量通过。
- 本人没有机械重跑根全量、完整前端check、全部19 E2E、前任39项脚本的全部进程中断/恢复场景；这是本人基于固定产品未变、已核读前任原始全量证据，自主优先独立重现全部疑似缺陷与关键正负向的Reviewer取舍，不是用户对本轮免重跑全量的特殊许可。R2须对新修复SHA执行受影响及累计回归，不能沿用旧绿结果。
- 媒体：本人读取两张实际导出抽帧，均为预期红卡；读取实际浏览器截图，r3/0.5s、AI成功与撤销入口可见。PCM比例为测量，不是人类试听；未宣称无接缝听觉缺陷、ASR文本质量或创作质量获人审通过。
- 正式Qwen/ASR、目标服务器部署/性能、非Chromium浏览器、新手/人类体验均未运行/未验收。产品正式模型未改，不新增付费Provider，外部阻塞仍需单列，不能因Developer或Reviewer余额恢复就自动算产品模型已验收。

## 下一步与 R2 边界

Developer在隔离修复分支提交红测试→修复→同一固定修复SHA的原始运行证据，逐项回链 E1/E2/E5/E6/E7/E8，不覆盖本轮失败。优先修 E2保护绕过与E6恢复/历史一致性，随后完成其余契约缺陷；按每项验证要求重测，包含权限、精确授权、单次消费、回滚、CAS和真实字幕/FFmpeg累计回归。将修复SHA正式交独立Reviewer R2后再复查。

**本轮最终状态：退回修复 / R1不通过；全部发现尚未在固定产品上关闭。** 不能据本报告进入“技术全部通过”或代签HC；无人值守DU05～08工作权限与人类延期记录继续保持，但不得合并/公网部署/操作DU09或冒称第三阶段完成。
