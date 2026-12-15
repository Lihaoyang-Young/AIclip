# DU-05 R1 修复证据（Developer，待独立 R2；2026-12-16）

状态：**Developer已完成 DU05-R1-E1/E2/E5/E6/E7/E8 隔离修复与本地验证，待独立 R-05-2（R2）复核；不是 DU-05 通过或完成，不自签。** 原固定产品`6e3ce798428e98f940290dae17788734533440c4`的[正式R1报告](../review-r1-resumed/review.md)保持“不通过（2 High＋4 Medium）”原样不改；HC-04～08按无人值守授权延期但不等于通过，HC-05仍未执行/未通过；正式真实Qwen/ASR验收仍缺授权Provider配置而阻塞；未push/PR/merge/公网部署/旧Key读取/新付费调用/操作DU-09。

## 1. 隔离、提交与来源

- 修复工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du05-fixes`，分支`fix/phase3-du05-r1`；从`9f4c1f95c8996d3285d3fb8b065046d1c3c476fd`建立，`npm ci`安装134 packages/0 vulnerabilities；Python使用原DU05 `.venv`（Python3.13.14）不重装。原DU05目录全程只读，未修改其产品/测试/正式R1证据。
- 已`git merge --ff-only e5ee1da40fa6fe049108692dc81b403782129dda`整合主会话正式R1及证据文档（自包含`review-r1-resumed/`、`review-r1/`）；未改其报告内容。
- 本修复产品/测试/契约改动提交SHA与最终证据提交SHA见文末“提交记录”；正式R1问题逐项ID：`DU05-R1-E1/E2/E5/E6/E7/E8`（E3/E4原为负向通过，本次继续保留回归）。
- 契约增量：[contract-delta.md](contract-delta.md)；修复计划：[plan.md](plan.md)；原始日志/失败在[raw/](raw/)与[commands.log](commands.log)。
- 提交记录：产品/测试/契约/文档/证据实现提交 **`0720dedbf69507f9446304110e933e8556658e2d`**（`fix: close DU-05 R1 findings E1 E2 E5 E6 E7 E8`，基于`e5ee1da`）；随后仅追加本SHA记录与移除空的失败重试日志文件，不改变代码/测试。R2固定审查SHA以 `git rev-parse HEAD` 记录的最终HEAD为准，产品树相对实现提交不变。

## 2. 逐项修复与验证（红→修复→复测）

| 正式ID | 选定契约/修复 | 红测（保留） | 修复后验证 |
| --- | --- | --- | --- |
| **DU05-R1-E1** Medium | `POST /agent-tasks`幂等重放优先（同键同体200 `created=false`，即使项目revision已推进；同键异体409 `idempotency_conflict`）；新请求强制`expected_revision==当前project_revision`（陈旧/未来/并发409 `revision_conflict`+`current_revision`），`jobs.create`写事务再次CAS；前端AgentAssistant使用WorkspacePage最新`projectRevision`并在409刷新。 | `raw/red-backend-3.txt` stale/future均202（E1失败）；`raw/red-frontend-1.txt`前端发送旧revision 4而非最新7 | `test_review_e1_agent_task_project_expected_revision_cas_and_idempotency`（旧/未来409不建Job、当前202、改名后旧键重放200原Job、异体409、Provider调用0）；`AgentAssistant.review.test.tsx` E1（expected_revision=7、409后刷新） |
| **DU05-R1-E2** High | 非loop Clip派生`duration_us`不重复保护；loop音乐`duration_us`独立输出长度任何改变都保护（单命令同时改源区间+`timeline_end_us`与同批两命令均覆盖）。Agent未授权改loop输出时长进入`waiting_approval`；精确`duration_us`授权一次提交、单步undo、不可重放二次消费；非loop裁切仍不需冗余时长授权。 | `raw/red-backend-3.txt` E2手改后仅`["source_in","source_out"]`缺`duration_us` | `test_review_e2_loop_music_duration_protection_and_agent_approval`（同命令；非loop不含duration；未授权等待/零提交；精确授权一次）；`test_review_e2_loop_multicommand_batch_protection_undo_and_single_use`（同批两命令、保护三字段、单步undo、同键重放200不二次消费、新键409）；正式Reviewer脚本E2 `reproduces:false`、manual_protection=[duration_us,source_in,source_out]、final_duration不变、waiting_approval/授权0 |
| **DU05-R1-E5** Medium | 受保护冲突提案在`AgentService.run_task`内单个`BEGIN IMMEDIATE`复核Job running/lease_owner/lease_generation、`cancel_requested==0`、项目active、active Timeline ref/id/base_revision后原子写`waiting_approval`结果与事件；dry-run后Timeline若已推进则同事务置`cancelled/proposal_stale`并清空`result_json`；取消/lease丢失不写待批准；所有后续revision推进（manual/undo/redo/字幕恢复）使既有`waiting_approval`失效并清空结果。 | `raw/red-backend-3.txt` E5竞态后Job仍`waiting_approval`且base_revision=3 | `test_review_e5_atomic_waiting_approval_rechecks_revision_after_dry_run`（dry-run后手改→cancelled/proposal_stale/result None/旧批准409且授权0；undo/redo也分别使新等待提案失效）；`..._checks_cancel_during_dry_run`；`..._fences_lost_lease`；`test_review_e6_recovery...`中字幕恢复推进revision使等待提案cancelled/proposal_stale；`test_review_e4_authorization_commit_fault_rolls_back_and_remains_retryable`授权注入故障全回滚重试201消费1；正式Reviewer脚本E5 `reproduces:false`（cancelled、approve409） |
| **DU05-R1-E6** High | 采用**历史rebase**策略：旧字幕恢复写`timeline_command`收据`kind="recovery"`供审计，不加入undo栈；同一事务将保留的undo/redo栈每个快照副本合并恢复字幕Clip与恢复元数据（pending=false等），存为不可变`timeline_history`快照并替换栈引用（`_load_ref`支持`timeline_history`）。恢复后undo/redo无关manual/Agent编辑始终保留字幕与pending=false、不再409；新编辑照常清redo；不重复ASR；旧成功Artifact保留；旧恢复Job重试既有幂等/fencing回归保持。 | `raw/red-backend-3.txt` E6恢复后history undo仅`["manual"]` | `test_review_e6_legacy_subtitle_recovery_rebases_history_and_preserves_subtitles`（恢复r3 pending=false/字幕1/收据recovery/历史快照已rebase；undo音量r4保留字幕、pending=false、export 202；redo/再undo/新编辑清redo均保字幕；ASR仅1次）；`test_review_e6_recovery_mixed_history_restart_export_and_old_artifact`（manual+Agent+等待提案+恢复失效提案；undo/redo各步保字幕；重启后历史/redo/真实FFmpeg导出含字幕并完整解码；旧Artifact仍下载且hash不变；ASR仅1次）；正式Reviewer脚本E6 `reproduces:false`：undo_kinds=["manual"], undo_cues=1, undo_pending=false, export_status=202（旧409证据不再出现）；既有`test_du04_legacy_subtitles.py`恢复/重试/取消/ASR回归通过 |
| **DU05-R1-E7** Medium | 新增`Database.read_snapshot()`（独立连接显式`BEGIN DEFERRED`SQLite读事务，WAL快照在首个SELECT固定）与`server/workspace.py::WorkspaceReader`，`GET /workspace`在同一事务/连接一次读取project/state/timeline/assets/jobs/artifacts/plan文档；响应全旧（旧timeline/ref+旧project_revision+queued/running Job）或全新（新timeline/ref+新project_revision+succeeded Job且result.new_revision吻合）；前端`workspaceTimelineMismatch`拒绝终态revision>timeline.revision或ref不一致的响应，显示可见错误并立即有界重同步（自动最多3次+重试按钮），保留较新revision fencing与草稿保护。 | `raw/red-backend-3.txt` E7返回旧timeline r2+succeeded Job new_revision3混搭；`raw/red-frontend-1.txt` E7不一致快照无拒绝/无即时重同步 | `test_review_e7_workspace_snapshot_consistent_under_concurrent_agent_commit`（通过`server.workspace._after_timeline_read`暂停，断言`connection.in_transaction is True`显式读事务；并发真实Worker提交时响应只可是全旧或全新，project_revision/timeline_ref/Job/源像素一致；下个请求见r3+succeeded）；`WorkspacePage.review.test.tsx` E7（拒绝不一致快照、显示错误、无1s等待立即第二次请求、恢复r3/0.5s后清错；未应用旧r2）；既有`WorkspacePage.du05.test.tsx`陈旧轮询不回滚、`TimelineEditor.du05.test.tsx`外部revision保留未保存草稿0.75等通过；正式Reviewer脚本E7使用旧`timelines.current`暂停钩子，在单快照reader下不再调用该钩子而报entered.wait AssertionError（`raw/reviewer-repro-on-fix-1.txt`），不当作缺陷复现，新的显式事务测试替代验证 |
| **DU05-R1-E8** Medium | `MAX_AUTHORIZATION_GRANTS = MAX_CLIPS(1000) × len(PROTECTED_PROPERTIES)(8) = 8000`；`AuthorizationCreateRequest.grants max_length=8000`（OpenAPI maxItems=8000）；Agent冲突超限在进入`waiting_approval`前防御性413 `authorization_limit`；exact-scope逐字段/摘要/单次消费不变；Agent commands上限50不削减。 | `raw/red-backend-3.txt` E8 21合法grants返回422 validation_failed；MAX_AUTHORIZATION_GRANTS缺失；`raw/red-frontend-1.txt` E8前端守护当时通过 | `test_review_e8_twenty_one_conflicts_can_be_fully_approved_exact_scope`（21冲突全批准201/授权与消费21/真实Timeline全部变1.2s；少1字段409 scope mismatch；重复grant422；多列/错对象409；错revision409；单步undo/redo全21）；`test_review_e8_multi_property_linked_conflicts_approve_and_single_undo`（音量+静音+源区间与联动兄弟Clip共5冲突全批准/单步undo）；`test_review_e8_authorization_grant_schema_bound_matches_ir_ceiling`（8000有效、8001 ValidationError、schema maxItems=8000）与端点8001 grants返回413 `authorization_limit`（details.max_grants=8000）；`AgentAssistant.review.test.tsx` E8（21勾选全提交无前端cap）；正式Reviewer脚本E8 `reproduces:false` approve21=201/authorization_docs=21、approve20=409 |

## 3. 实际最终命令与结果

原始日志均在[raw/](raw/)；通过仅指所列命令在该修复SHA与隔离环境的实际结果。

- 定向修复+受影响回归（`tests/p3/test_du05*.py` 8文件 + `test_du04_legacy_subtitles.py`/`test_du04_review_recovery.py`/`test_du04_boundaries.py`）：`raw/postfix-targeted-3.txt` **47 passed, 1 warning in 119.94s**，EXIT=0（含端点>8000 grants 413 `authorization_limit`断言；此前postfix-targeted-2同样47 passed in 117.66s）。
- 前端：`npm --prefix web run check` → `raw/final-web-check.txt`（与`postfix-web-check-4.txt`一致）**typecheck通过；13 test files / 81 tests passed；vite build通过**，EXIT=0。
- OpenAPI/生成TS：`export_openapi.py` paths=26；`generate:api`生成`web/src/api/generated.ts`；`export_openapi.py --check` → `raw/final-openapi-check.txt` **CHECK OK paths=26，EXIT=0**。
- 完整累计后端：`pytest -q --tb=short`（根目录全部测试）→ `raw/final-root-pytest.txt` **239 passed, 1 warning, 9 subtests passed in 458.94s (0:07:38)**，EXIT=0（含DU-01～04既有累计、DU-05初版14项及本轮新增回归；正式模型未调用）。
- 完整官方Playwright E2E：按`web/e2e/server.ts`实读端口Web `127.0.0.1:15173`、API `127.0.0.1:18002`、Provider `127.0.0.1:19091`；运行前检查三个官方端口均无监听（用户`127.0.0.1:18004`进程未触碰/未杀）；`raw/final-e2e-full.txt` **19 passed (2.4m)，EXIT=0**：du01 6、du02 2、du03 4、du04/du04-playback 6、du05 1（测试体14.4s，含真实FFmpeg导出/解码/帧/音频断言）；结束后复查15173/18002/19091均无监听（已由Playwright清理），仅用户18004端口保留。
- 文档检查：`check_phase3.py` → `raw/final-docs-check.txt` 54历史blob、62映射、14 DU、**918活动相对链接通过**，EXIT=0；正式R1证据链接自包含（已整合`e5ee1da`，未改R1结论）。
- 正式Reviewer可分享复现脚本自检：只读复制到隔离`runtime/du05-fixes-selfcheck/`运行，未修改正式review证据；E1/E2/E3/E4/E5/E6/E8见`raw/reviewer-repro-on-fix-3.txt`（E1/E2/E5/E6/E8 `reproduces:false`，E3/E4 passed）；E7旧钩子说明见上。

## 4. 首失败与保留

- 本轮红测日志`raw/red-backend-1.txt`/`red-backend-2.txt`（夹杂测试脚本自身期望/调用错误，如E2借用1秒音频却用1.5秒源出点、E7/E8误把dict当Response）及`red-backend-3.txt`（清理测试脚本错误后真实产品缺陷：7 failed/1 passed）全部保留；前端首红`raw/red-frontend-1.txt`（2 failed/1 passed）保留；修复后日志`green-*`/`postfix-*`不覆盖首失败。
- E6 初版尝试“恢复作为独立可撤销事务”时正式Reviewer原脚本因undo后字幕消失/pending仍报`reproduces:true`（`raw/reviewer-repro-on-fix-1.txt`）；Developer据R1验证要求与“撤销无关音量不得丢字幕/不得409”改为历史rebase策略，保留该首轮失败日志并重测`reproduces:false`/export 202（`raw/reviewer-repro-on-fix-3.txt`）。
- 正式R1原件及原DU05 `implementation/`、`b136614/`、`review-r1/`、`review-r1-resumed/`历史证据均未改写；正式R1结论保持不通过历史记录。

## 5. 限制、阻塞与下一步

- **R2未执行**：本文件仅是Developer修复证据，不冒充独立审查；主会话需固定本修复提交SHA交独立Reviewer执行R2，逐项核验DU05-R1-E1/E2/E5/E6/E7/E8及累计回归（正式R1提出的E6实际导出、E7显式SQLite事务、E8多属性/联动/最大全集均已在回归与上表对应）。
- **正式真实Qwen/ASR验收阻塞**：无新付费Key/预算授权，未读取旧`.env`/Key；产品主模型仍是Settings `qwen3.8-omni-flash`；所有Agent/ASR测试用显式隔离loopback + dummy key，不冒充正式模型验收；缺Provider配置明确失败`provider_not_configured`，不无限重试。
- **HC-05延期未通过**；无人值守授权允许后续DU与GitHub存档（push由主会话处理），本修复分支未push、未PR、未合并、未公网部署、未操作DU-09；不得宣称DU-05完成或第三阶段完成。
- 后续DU效果/关键帧/多层/变速/生成逐次授权/锁定/版本分支/组合引用/区域未实现；共享SQLite schema仍v2，只新增DU05文档kind `timeline_history`与`recovery`历史kind/收据；未回填DU-04历史receipt。
- 下一步：主会话审阅本修复提交→派独立Reviewer固定SHA执行R2→发现回修至同一SHA复审→全部AI门槛通过后才准备HC-05（仍可延期）。
