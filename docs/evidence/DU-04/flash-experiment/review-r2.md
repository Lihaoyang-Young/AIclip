# DU-04 独立 Reviewer R-04 R2 最终复审记录

- 角色与独立性：独立 Reviewer R-04（同一独立上下文延续 R1），未参与 Developer 实现；本文件是对固定候选的后端/契约/媒体/前端最终技术复审，**不替代 HC-04，不代签人类听音/创作质量**。
- 固定候选 SHA：`ad24d2f6a7229a8e7b8a13cf393015c8c3c65fa7`（`feat/phase3-du04`，父提交 `5fd7fa664e3395e6b20f4957d8a1774cb9e6e818` 修前端导航初始化竞态）。
- 产品原始基线：`269241e45f9a72c0ae2b0efde15709988bc158b8`；计划同步 main：`1e1d601d34239d46c474841e0ca5d256bbdfec10`。
- 审查窗口：`2026-12-15 22:24:54 +08:00` 开始读取固定候选与证据；`2026-12-15 22:44 +08:00` 结束（独立全量 pytest 于 22:43:32 完成）。
- 工作区/产品洁净核对：审查全程 `git rev-parse HEAD = ad24d2f...`；`git diff --name-only ad24d2f -- server tests contracts web` 为空；期间工作区只有主代理在整合的 `README.md`、`docs/*`、`tasks/DU-04.md` 与既有 `docs/evidence/DU-04/flash-experiment/` 未跟踪证据（不属于产品代码）。R1 报告、探针、日志全部保留，未被本 Reviewer 修改或覆盖；本轮只新建 `reviewer-r2-*` 与 `review-r2.md`。
- 环境：Windows；Python 3.13.14；pytest 9.2.0；FFmpeg/FFprobe `2026-10-22-git-bf0e831606-full_build-www.gyan.dev`；Node 24.22.1；Chromium Playwright 1.66.0。无付费 Provider 调用、无私有媒体/Key、未触碰 DU-09、未启动子代理、未 commit/push。

## 最终技术结论

**独立技术复审通过（无 High/Medium 阻断；R1 F01～F06 全部关闭）。** 候选 `ad24d2f6a7229a8e7b8a13cf393015c8c3c65fa7` 的后端/契约/代理/恢复/前端修复与累计回归经本 Reviewer 独立复测成立，可进入唯一 Human Checkpoint HC-04；**HC-04 与人类听音/创作质量尚未执行，不能宣布 DU-04 已完成。**

保留 1 项 **Low 非阻断残余**（R04-R2-F01：项目删除恰逢代理发布窗口时派生缓存短暂复活，下一次 `worker.recover()`/清理即回收；无 API 暴露/跨用户访问/原片泄漏），建议后续修复并在此记录；不影响本 DU 技术验收判定，但不得把它描述成“完全没有竞态”。未运行/未证项见末节，不伪称全部验证。

## R1 六项发现关闭核对

| R1 ID | 状态 | 独立复核证据 |
| --- | --- | --- |
| R04-R1-F01 旧 pending 字幕冲突/取消死路（High） | **已关闭** | 新 `POST /subtitle-recovery-jobs` + `LegacySubtitleRestorer.request_recovery`；R2 探针真实 API/SQLite/Worker/本地 loopback ASR：手改冲突后原任务 failed `timeline_conflict`、手改保留、旧导出仍 409、原批准重放幂等不建任务；显式恢复返回 202 冻结当前 rev2，旧手改字幕保留，ASR 1 次，commit rev3 pending=false，自动续作 render rev3 成功并完整解码；旧 failed job 重试后 `stale_job` 不覆盖新状态；请求重放/并发去重、旧批准幂等、未批准/CSRF/匿名/他人/陈旧 revision/同键异修订拒绝均实测（`reviewer-r2-probes-3.log`）。运行中 ASR 取消：取消请求后任务 cancelled、Timeline 仍 rev1/无字幕/pending=true、ASR 1 次，显式恢复新任务 ASR 第2次、restored rev2、render 成功、旧 cancelled 保留。真实 Chromium UI 探针通过（见下）：未批准 409 保留草稿→确认开剪→ASR 期间真实裁切造成冲突→恢复按钮→轮询自动清除 pending→真实导出 15 帧。提交事务内 lease/cancel 位校验已阅读代码（`server/timeline_subtitles.py:191-203`）。 |
| R04-R1-F02 旧 raw captions 未校验/无视开关（Medium） | **已关闭** | `_LegacyRawCaptions` + `validate_captions` + `_legacy_caption_sources`；R1 原探针对照重跑：null/empty/300字文本均 200、pending=true、0 字幕、无 `"None"`/500；`subtitles=false` 导入 0 条、导出 VTT=null；R2 混合探针：1 有效 + 6 非法（null/空/300字/NUL/未知源/非dict）→仅 `"Valid cue"`（归一化/时间 100k–400k），warning `已跳过 6 条无效字幕。`，pending=false；全非法→pending=true 0 条 warning 2；disabled→导出 succeeded VTT=null（`reviewer-r2-r1-probes.log`、`reviewer-r2-probes-3.log`）；Developer 测试另做真实导出 0.4s 帧白色像素=0 与 invalid-only 走真实 loopback ASR 恢复，均在全量 214 测试通过。 |
| R04-R1-F03 loop 改源丢失输出长度（Medium） | **已关闭** | `_trim` 对 `loop` 保留 `duration_us`；R1/R2 探针对照：3s loop → source 250k..500k 后 duration 仍 3,000,000，显式 `timeline_end_us=2s` 可缩为 2s，非 loop 裁源仍变 250ms；独立真实媒体 `reviewer-r2-loop-media.py`：3s/90帧/H.264 720p30/AAC 48k立体声、完整解码，12 个 0.25s 窗口全部 800Hz 主导（>其他音调 ≥10 倍），音乐源 hash 不变（`reviewer-r2-loop-media.log`）。 |
| R04-R1-F04 代理缓存损坏（Low） | **已关闭** | sidecar schema/hash/size 校验+每 cache 锁+受控重建+FFmpeg 完整解码；R1 原探针对照：非零损坏→200 恢复为正常 13,080 字节、hash 与健康代理一致；0字节→200 恢复、目标不再为0。R2 探针：同尺寸篡改、0字节、坏 sidecar、缺失 sidecar 均 200 且与健康 hash 一致；4 并发冷缓存与 4 并发损坏缓存全部 200、单一 hash、staging 空；原片 hash 不变、他人仍 404（`reviewer-r2-probes-3.log`、`reviewer-r2-r1-probes.log`）。 |
| R04-R1-F05 staging 残留不回收（Low） | **已关闭** | 项目作用域 `work/proxies/{project_id}` staging + `reconcile_files` 宽限清理 + fresh lock/活跃集合保护 + 删除清理；R1 原探针：flat 旧残留 `recover()` 清除计数1，删除后 staging 不存在；R2 探针：旧 flat/旧项目 staging 清理、fresh locked/plain 保留、无关文件保留、删除仅移除目标项目 cache/staging，另一项目 cache 字节不变（`reviewer-r2-probes-3.log`）。新发现删除与进行中代理发布的窄竞态另列 R04-R2-F01（Low 非阻断）。 |
| R04-R1-F06 OpenAPI 错误契约不一致（Low） | **已关闭** | `TimelineErrorResponse`（current_revision 可选）用于 timeline/commands/export/subtitle-recovery 409，四路由声明 413；OpenAPI paths=23，`export_openapi.py --check` OK；`openapi-typescript` 重新生成到临时文件与 `web/src/api/generated.ts` SHA-256 完全一致（`DEA4246F...0F343`）。R1/R2 探针：commands 幂等409无 current_revision、export 陈旧409带 current_revision、commands 超限413 均能通过声明模型验证；OpenAPI 4路由 409=`TimelineErrorResponse`、413=`ErrorResponse`（`reviewer-r2-r1-probes.log`、`reviewer-r2-probes-3.log`、`reviewer-r2-openapi-check.log`）。 |

## R2 新发现

### R04-R2-F01（Low，非阻断残余）项目删除恰逢进行中代理发布窗口，派生缓存/空 staging 目录在上报 204 后被短暂复活

- 位置：`server/assets.py:626-640`（`proxy_path` 在锁内 unlink 目标后调用 `proxy_store.publish`/写 sidecar，发布前未复核项目仍 active）；`server/services.py:658-694`（删除清理为一次性；`ProjectService.reconcile_deleting` 之后才调用 `cleanup_deleted_files`）。
- 最小复现（`reviewer-r2-probes-3.log`，`probe_proxy_delete_during_generation`，reviewer 自建脚本用门控阻塞 `AtomicFileStore.publish` 模拟发布窗口，不修改产品）：真实项目上传视频发起 `?proxy=1`，在代理已生成、目标 unlink 后、`publish` 前暂停；此时 `DELETE /projects/{id}` 返回 **204**，`proxy_root/{pid}` 不存在，但 `work/proxies/{pid}` 仍在；放行后该进行中请求返回 200（13,961 字节），随后 `proxy_root/{pid}` 被重新创建并留下 `*.mp4` + `*.mp4.json`，`work/proxies/{pid}` 留下空目录。再次 `Worker.recover()` 后（`reconcile_deleting` 无条件调用 `cleanup_deleted_files`）这些残留被清除；若服务长期不重启/不触发下一次删除，残留会留在磁盘。项目 tombstone 仍阻止任何 API 读取，未发现跨用户访问或原片内容泄漏。
- 影响：极窄竞态下的派生缓存/空目录延迟回收；不影响当前 API 权限、成片、原片（本次复现中原片已被删除）或其他项目。与 R1 F05 的正常路径清理已修复相区分。
- 建议关闭标准（后续非本轮阻断）：代理发布前在持有项目/资源检查或删除协调下复核项目 active（或删除标记先 fence 在途派生发布），并补“删除与代理发布并发”回归；确认 204 后目标项目派生缓存/ staging 不复活，且其他项目/原片/成片不受影响。

### 非阻断观察（无新 Medium/High）

- `server/timeline_render.py:142-146`：手动 Timeline 导出字幕已实际烧入且 VTT 正确，但 `result.effects` 未列字幕效果（仅旧 `subtitles_requested=true` 时追加）；不影响成片/字幕，属结果说明一致性，可后续整理。
- `server/database.py:25` 仍为 `APP_BUILD = "3.0.0-du03"`（schema 未变，checksum 校验不受影响）；属构建追踪小项，不影响本 DU 功能/契约测试。
- 旧时间帧 fuzz 的 1 帧总量偏差限制与 R1 相同（数学上不可同时满足的 1us 边界，metadata 记录实际变化），非新回归。

## 独立复测命令与原始结果

所有新日志/脚本均为 `docs/evidence/DU-04/flash-experiment/reviewer-r2-*`（R1 原文件未改）：

1. **全量后端**（本 Reviewer 独立运行，非采信主代理）：`.venv\Scripts\python.exe -m pytest -q` → `reviewer-r2-full-pytest.log`：**214 passed, 1 warning, 9 subtests passed in 431.07s (0:07:11)**（覆盖 DU-01～04 全部测试，含新增 recovery/timeline/proxy 15 项；warning 仅既有 StarletteDeprecationWarning，无 skip）。
2. **R1 探针对照重跑**：`.venv\Scripts\python.exe docs/.../reviewer-r1-probes.py` → `reviewer-r2-r1-probes.log`（未改 R1 脚本/日志；F02–F06 全部转为修复后结果，F01 旧路径按设计仍阻断，改由显式恢复入口完成，见 R2 探针）。
3. **R2 后端探针**（真实 FastAPI+SQLite+Worker+FFmpeg+本地 loopback ASR 延迟/门控，无付费）：`reviewer-r2-probes.py` → 最终 `reviewer-r2-probes-3.log`（保留 -1/-2 迭代日志；-1/-2 的异常是探针自身匿名 client CSRF helper/计时取值问题，非产品，已修正并保留）。
   - `f01_recovery_after_edit_and_old_retry`：旧 job `failed/timeline_conflict`；导出409 pending；批准重放不建任务；陈旧恢复409 `revision_conflict` rev2；恢复202 created true；同键200同job、另一活动键200同job；恢复 job succeeded、rev3 pending=false、字幕 `["Restored line","Keep manual edit"]`；自动 render succeeded rev3 VTT 含两字幕、下载/完整解码通过；旧 job 重试→failed `stale_job`、Timeline 不变、ASR 仍1；同键异修订409 `idempotency_conflict`；完成后重放200同job。
   - `f01_recovery_after_running_cancel`：ASR 门控中取消→HTTP200；job cancelled/error cancelled；Timeline rev1 初始不变/pending=true/0字幕；ASR 调用1；导出409；批准重放200不建任务；显式恢复202，ASR 第2次；restored rev2 pending=false 字幕 `Restored line`；render succeeded rev2、下载/完整解码通过；旧 cancelled 保留。
   - `f01_guards_and_concurrency`：未批准409 `approval_required` 不建 job；无CSRF 403 `csrf_failed`；他人404 `project_not_found`；匿名401；错误 timeline_id 409 `revision_conflict` current_revision=1；取消原任务后 3 并发恢复→1个202 created true + 2个200 created false 同一 job_id，仅1个新 queued job；同键异 timeline_id 409 `idempotency_conflict`。
   - `f02_f03`：混合/全非法/disabled/loop 对照结果见上表。
   - `f04_f05_proxy`：健康/损坏修复/4并发冷+损坏/staging安全/项目删除隔离结果见上表；sidecar 字段 `schema_version=1, asset_id, cache_id, source_content_hash, content_hash, size_bytes` 正确。
   - `f06_openapi`：paths=23、recovery path 存在、4 路由错误 schema、实际 409/413 模型验证均通过。
   - `proxy_delete_during_generation`：R04-R2-F01 复现见上。
4. **独立真实媒体核验**：
   - `reviewer-r2-media.py` → `reviewer-r2-media.log`、`reviewer-r2-media-report.json`、`reviewer-r2-media/frame-*.png`：与 R1 同一多轨场景（同 Asset 两实例、gaps、loop music 1.5s、中文/转义字幕、原声/音乐音量），真实 FFmpeg Job succeeded；artifact current/hash 匹配（`63a59e...89f1`, 85,490 bytes）；H.264 yuv420p 1280x720 30/1、90帧、3.000s；AAC 48k立体声 3.000s；完整解码 OK；实际查看抽帧 0.60s 蓝底字幕（中文）、2.30s 红底 `SECOND <&>`、1.30s 绿底无字幕、黑色 gap/tail；PCM 窗：0.05–0.25 静音、0.50–0.90 1000Hz、1.30–1.45 1500Hz、1.85–2.05 300Hz、2.18–2.55 500+300Hz、2.75–2.95 300Hz；10ms RMS 起音 0.300s/2.100s，连续段 min RMS 0.03104，峰值 0.066071；源/音乐 hash 不变。
   - `reviewer-r2-loop-media.py` → `reviewer-r2-loop-media.log`、`reviewer-r2-loop-output.mp4`：F03 真实导出 90帧/3s/720p30/AAC48k，12/12 季度 800Hz 主导（最小幅度比 >83,000），decode OK，music hash 不变。
5. **前端/契约独立运行**：
   - `npm --prefix web run typecheck` → `reviewer-r2-typecheck.log` 通过（exit 0）。
   - `npm --prefix web run test` → `reviewer-r2-vitest.log`：**6 files / 65 tests passed**（无 skip）。
   - `npm --prefix web run build` → `reviewer-r2-build.log`：`tsc --noEmit && vite build` 成功（2231 modules，dist 生成）。
   - `.venv\Scripts\python.exe scripts/export_openapi.py --check` → `reviewer-r2-openapi-check.log`：CHECK OK paths=23；`openapi-typescript` 临时重建结果与 `web/src/api/generated.ts` 完全一致；`.venv\Scripts\python.exe scripts/check_phase3.py` → `reviewer-r2-doc-check.log` exit 0（54 历史 blob、62 映射、14 DU、817 活动链接，主代理整合中文档状态）。
   - **官方完整 E2E 独立运行**（端口 18002/15173/19091 经主代理释放后）：`npm --prefix web run test:e2e`（官方 `web/playwright.config.ts`，PATH 前置 `.venv\Scripts`）→ `reviewer-r2-e2e.log`：**18 passed (2.4m)**，无失败。含 DU01 6项、DU02 2项、DU03 4项、DU04 手动逐项 10次真实 FFmpeg 导出+像素/音频断言、真实 Chromium 播放跨裁切/gap/下一片段/循环尾不倒退、真实409草稿+载入最新重提、真实 WebAudio RMS 比约 **14.998**（lowRms 0.008837, highRms 0.132531）及导航清理、无 AudioContext 近似预览标记、真实代理回退无导出Job。
   - **四阶段深链导航 repeat5 独立复跑**：`npm --prefix web run test:e2e -- e2e/du01.spec.ts -g "four-stage navigation and project deep-link refresh stay usable" --repeat-each=5 --reporter=list` → `reviewer-r2-nav-repeat5-correct.log`：**5 passed (41.3s)**。注：首次 reviewer 误用 `npm --prefix web exec` 从仓库根启动未加载 web 配置导致 5 条 `invalid URL`（`reviewer-r2-nav-repeat5.log`，属 Reviewer 命令调用错误，非产品失败；根目录临时 `test-results/` 已清理），修正为官方脚本命令后 5/5 通过。
   - **独立真实 UI 探针（旧字幕恢复）**：`reviewer-r2-ui-probe.mjs`（自有 provider `reviewer-r2-ui-provider.mjs` ASR 延迟1.8s、seeder `reviewer-r2-ui-seed.py`；自建端口18006/19092、临时数据目录，自建 FastAPI+Worker+Chromium，不操作主浏览器）→ `reviewer-r2-ui-probe.log`、`reviewer-r2-ui-report.json`、`reviewer-r2-ui-conflict.png`、`reviewer-r2-ui-final.png`、`reviewer-r2-ui-output.mp4`：
     - 旧项目深链进入智能剪辑：recovery region 可见，导出按钮 disabled 带 title；无保存/工作流错误（阶段同步+Timeline 初始化无竞态）。
     - 未批准点恢复：显示 409 文案 `请先在素材准备确认开剪...` + `现有手改和草稿仍保留`，裁切草稿 `0.5` 保留，region/导出禁用不变。
     - 点“确认开剪”（真实创建 queued 任务并触发延迟 ASR）后立即“保存裁切”提交 rev2（source_out=500000）→ 原字幕 job `failed/timeline_conflict`，rev2/pending=true/0字幕，手改保留，region 仍在、导出禁用、恢复按钮可用。
     - 点“恢复旧计划字幕” → 202 排队提示 → UI 轮询自动转为 rev3 pending=false，region 消失，字幕 `UI recovered dialogue` 0–500ms 出现，裁切 0.5s 保留，导出按钮启用，阶段导航可用，无 `.save-error/.workflow-error/pageerror`。
     - 点导出当前 Timeline → 新 job succeeded rev3，artifact current、下载200；`ffprobe -count_frames`: H.264/yuv420p 1280x720 30/1 **15帧/0.500s**、AAC 48k stereo 0.500s、完整解码通过、VTT 含 `UI recovered dialogue`。

## 正式需求/验收覆盖核对（AT016～019、G01～08）

- **P3-R016 / AT016 统一 Timeline IR**：严格整数微秒/半开区间/有理帧率/帧量化/版本化 Schema/稳定 ID/源 hash 引用/同一 Asset 多实例独立编辑+往返序列化；旧 EditPlan 一次转换并保留 `legacy_frame_allocation`/`legacy_time_changes`；前端预览、GET timeline、冻结导出均读同一 revision IR；模型/前端/后端版本 `3.0.0-du04` 一致，OpenAPI 23 paths 与生成 TS 同步。Agent 直接编辑（P3-R020 及后续事务/授权）按任务分工属 DU-05，本 DU 不实现、不冒充通过；AT016 中 Agent 部分留待 DU-05 真实验收，本 DU 技术范围以命令/预览/渲染同源 IR 证据通过。
- **P3-R017 / AT017 基础多轨编辑**：GUI 逐项增/裁/移动/重排/替换/删除/字幕/音乐/原声全部通过官方 E2E 真实 FFmpeg 导出（10 次手动导出均验证帧数、帧色/黑 gap、AAC 属性、音频音调与改前/改后差异）；独立后端边界覆盖重叠/越界/未知资产/锁定/整批原子回滚；当前候选无失败/跳过。
- **P3-R018 / AT018 字幕与音频**：手改字幕文本/时间、裁切后字幕求交映射、只改字保持联动、改时解除联动、旧 raw captions 校验、旧计划 loopback ASR 恢复、UI 恢复、音调/音量/循环/绝对样本延迟、真实抽帧与 PCM 信号检查均通过；付费真实模型 ASR 未调用（按下文限制，不冒充新付费模型验收）。
- **P3-R019 / AT019 基础即时预览**：Chromium 实测裁切/定位/字幕覆盖/音量/循环播放不倒退；WebAudio 真实 PCM 增益 >1 比值约15 且导航清理；无 AudioContext 明确近似标记；代理回退真实640×360可解码、Range/HEAD/权限/缓存修复与并发一致；拖动/字幕修改不触发导出 Job（E2E 断言导出请求数）；UI 显示当前 Timeline revision。
- **G-01**：未删除失败测试/未放宽断言；前轮先红后修与原失败日志保留；新 Schema/契约有效/无效样例与调用链测试；唯一残余为 R04-R2-F01 Low 非阻断（见上）。
- **G-02**：独立运行后端全量、前端 typecheck/65 unit/build、官方完整 E2E 18、重复导航 E2E 5、自建 Chromium UI 探针，全部通过；无必要 skip；E2E/构建未并行抢 Vite 锁。
- **G-03**：所有编辑/导出用真实 FFmpeg/FFprobe+完整解码；实际抽帧查看与 PCM/频域分析；模型/ASR/分析使用本地 loopback 桩仅用于确定性边界，不替代真实模型质量；未进行虚假付费调用。
- **G-04**：双用户404/匿名401/CSRF403/Origin、CAS409、幂等重放/冲突、批回滚、取消/租约、资源413、代理并发/缓存完整性、删除隔离与旧成片保留均已复测；R04-R2-F01 非阻断竞态已登记。
- **G-05**：累计后端 214 测试覆盖 DU-01～04；官方 E2E 18 覆盖 DU-01～04 真实路径；DU-04 修改未破坏旧版本契约（前端/后端/OpenAPI 3.0.0-du04 一致）；新增恢复路由已加入精确路由集合与契约。
- **G-06**：独立上下文 Reviewer 读正式需求/验收/任务、diff、实际代码与断言、原始失败/成功日志，独立复测并保留自身原始日志；R1 原件保留；本 R2 指向固定 SHA ad24d2f。
- **G-07**：提交 SHA、环境、样例、命令、预期/实测值、hash、截图/媒体/日志均登记；失败/命令误用/未测逐条注明，不伪造通过。
- **G-08**：AI 技术检查通过后停在唯一常规 HC-04；人类 UI/听音/创作质量与通过与否未执行，本 Reviewer 不代签；R-04 最终人类结论保持未通过/待 HC，待 HC 记录。

## 未运行 / 限制（不得当作通过）

- 未调用真实付费 Qwen/ASR/视频 Provider（本 DU 无付费模型验收授权）；真实 Qwen/ASR 输出质量、实际新模型计费/时延未复验，旧 ASR 升级仅按任务在本地 loopback 边界验证，不冒充新付费模型验收；真实生产 S1/S2 模型内容质量依赖 DU-03 历史证据。
- 未执行真实旧生产 SQLite 备份文件的升级演练（旧计划按真实基线 schema/服务形状构造并走真实 API/DB/Worker）；未验证真实历史成片文件在本次升级后的实际播放（旧成片保护由真实 Artifact 回归、运行中旧导出测试与权限/下载测试覆盖）。
- 未在目标公网服务器/HTTPS/Secure Cookie 部署环境复现，未做 512MiB 大文件/高并发性能、OS 强制杀进程/多机多进程竞态压测（R04-R2-F01 即并发删除窄窗口低风险残留，已登记）；未运行前端 Agent 上下文/事务/undo（属 DU-05 及后续单元）。
- **HC-04 未执行**：人类需亲自按任务书体验时间轴编辑、预览、下载与听看音画/字幕/音乐质量并记录通过/不通过；本报告仅为独立技术复审，不宣布 DU-04 阶段或第三阶段完成。
- 主代理在候选 SHA 之外整合的 `README/docs/tasks` 未跟踪/未提交改动不属于本产品候选技术验证范围；本报告对产品代码准确性以 `ad24d2f6a7229a8e7b8a13cf393015c8c3c65fa7` 为准。
