# DU-04 独立 Reviewer R-04 后端/契约/媒体 R1 复核记录

- 角色与独立性：独立 Reviewer R-04，新上下文，未参与 Developer 实现；本文件只做后端/契约/Timeline IR/命令/媒体 R1 独立复核，**不是完整 DU-04 R-04 通过，也不替代后续最终不可变候选 SHA 的同一 R-04 复审**。前端导航竞态由 Developer 另修，本轮不签前端/E2E/HC。
- 工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du04`
- 目标/被测候选 SHA：`4f767a3de8f16b2f1aa1a0495c24e94dfa1980ea`（`feat/phase3-du04`）
- 产品原始基线：`269241e45f9a72c0ae2b0efde15709988bc158b8`；同步文档 main：`1e1d601d34239d46c474841e0ca5d256bbdfec10`；后端最近修复提交：`b7be9bd571f236d37f4913fbeda707fba42c5570`
- 审查窗口：开始约 `2026-12-15 21:47 +08:00`（只读检查；首个 Reviewer 持久化文件创建于 `21:54:23 +08:00`，首个探针日志 `13:54:28Z`）；本轮结束 `2026-12-15 22:03 +08:00`。
- 工作区状态说明：复核期间 Developer 并行修改了 `web/` 与 `docs/`、`tasks/DU-04.md`（不属本 Reviewer 文件）；相对 `4f767a3` 的 `server/`、`tests/`、`contracts/` 无未提交变更（`git diff --name-only 4f767a3 -- server tests contracts` 为空），本报告所有后端复现针对该 SHA 的实现；未提交、未 push、未启动子代理、未操作 DU-09、未读取 Key/私有媒体、未调用付费 Provider、未启动 18002/15173 服务器、未跑前端/E2E/浏览器。
- 环境：Windows；Python 3.13.14；pytest 9.2.0；FFmpeg/FFprobe `2026-10-22-git-bf0e831606-full_build-www.gyan.dev`（PATH，真实二进制）；全部媒体由本地 lavfi 合成或由真实 FFmpeg 渲染，无私有数据/长 Base64。

## 结论

**本轮后端/契约/媒体 R1 不通过，存在 1 项 High（阻断）与 2 项 Medium 功能/契约缺陷，另有 3 项 Low；当前候选不能作为完整 R-04 通过候选签署。** 核心手动 Timeline、CAS/幂等、权限、基本真实导出与旧成片保护经独立复测大体成立；但 F-01 会让升级旧项目在自然手改或取消后永久无法导出/恢复，F-02/F-03 分别触及假字幕/迁移 500 与循环音乐长度静默丢失，F-04～F-06 为代理缓存与 OpenAPI 契约低风险缺口。Developer 自述的最终 E2E `17 passed / 1 failed`（DU-01 四阶段导航 `拍摄规划` heading 竞态）仍存在，本 Reviewer 按指示未运行/未修复前端，也未将其计入后端通过。

## 发现（发现 ID、严重度、位置、最小复现、影响、关闭标准）

### R04-R1-F01（High，阻断）旧项目待恢复字幕在开剪后手改或取消任务会永久卡死，当前版本无法继续导出或恢复

- 位置：
  - `server/plans.py:514-575`（cut 的 `_queue_next`；`_existing_queued_job` 位于 `149-158`，只按 type/幂等键判断存在，**不区分 failed/cancelled**，存在即直接 `return project`）
  - `server/timeline_subtitles.py:25-59, 120-149`（`timeline_subtitles` 冻结旧 `timeline_ref`；手改后 CAS 拒绝 `timeline_conflict`；取消发生在 ASR/提交前时不会清 pending）
  - `server/timeline.py:943-1034, 1070-1074`（手动命令保留 metadata `legacy_subtitles_pending=True`；`create_export` 对 pending 返回 409）
  - `server/jobs.py:271-274, 323-330`（cancelled 任务不可 retry）
- 最小复现（真实 FastAPI TestClient + SQLite + Worker；见 `reviewer-r1-probes-5.log`，脚本 `reviewer-r1-probes.py`）：
  1. 构造真实 DU-03 形状旧 `edit_plan`（`export_settings.subtitles=true`，旧 `raw_plan` 无 captions，`workflow_stage=cut_review`），`GET /timeline` 返回 `legacy_subtitles_pending=true`、revision 1。
  2. `POST /plan-approvals` 批准 cut：返回 200，生成 queued `timeline_subtitles` 任务。
  3. 在 Worker 运行前用真实 `POST /commands` 添加手工字幕：“My manual cue” → 200，Timeline revision 2，`legacy_subtitles_pending` 仍为 true。
  4. 运行 Worker：`timeline_subtitles` 任务 `failed / error_code=timeline_conflict`，手工字幕保留（旧结果未覆盖，符合预期）。
  5. 此时 `POST /export-jobs`（当前 revision 2）→ **409 `legacy_subtitles_pending`**；`POST /jobs/{failed}/retry` → 201 创建新 attempt，Worker 运行后仍 `failed/timeline_conflict`（冻结点仍是旧 rev1）；再次 `POST /plan-approvals` cut 重放 → **200 `approved=false`，不新建任务**（仍只有两条 failed `timeline_subtitles`）。手工字幕仍在 rev2，但没有任何 API 路径可清 pending 或重新入队。
  6. 取消路径单独复现：旧项目 pending 批准 cut 后对 queued `timeline_subtitles` 调真实 `POST /jobs/{id}/cancel` → 200 `cancelled`；随后 `POST /export-jobs` → 409 `legacy_subtitles_pending`；cut 批准重放 → 200 无新任务；`POST /jobs/{cancelled}/retry` → 409 `job_not_retryable`。运行中取消按代码同样走 `jobs._finish` 置 `cancelled` 且恢复器在提交前不改 pending（该 running-cancel 变体本轮未单独运行，仅阅读路径）。
- 影响：升级后的旧项目只要用户在开剪确认后手改 Timeline（包括在 ASR 识别期间编辑字幕/片段）或取消一次待恢复任务，项目就被永久卡在“pending=true + 旧任务已终态 + 重放不建新任务”状态；用户不能导出新编辑，也不能恢复字幕，只能发起全新评估/选段（丢失当前手动路径）。违反“恢复期间手改拒绝旧结果但不覆盖手改”的可用性预期与 AT018/旧字幕恢复异步续作/重试边界。
- 关闭标准：
  - 修复并新增真实 API/Worker 回归，至少覆盖：(a) pending 旧项目批准 cut → 手改 → 恢复任务冲突失败后，当前手改 revision 可通过手动 `export-jobs` 导出（或可在不丢手改前提下重新入队恢复并继续 render），旧 ASR 结果绝不覆盖手改；(b) pending 旧项目批准 cut → 取消 queued/running 恢复任务后，项目仍可恢复字幕或手动导出，不出现永久 409；(c) 保留现有“恢复前手动导出 409、提交后中断重试 0 新增 ASR、恢复完成后自动 render 冻结新 IR、新编辑拒绝旧结果”的回归。
  - 复测同一修复提交；未关闭前本项阻断 R1 结论。

### R04-R1-F02（Medium，须修）旧 `raw_plan` 字幕迁移绕过 `validate_captions` 与 `subtitles` 开关：null 变假字幕 `"None"`、空串 500、停用字幕仍烧入

- 位置：`server/timeline.py:298, 303-306, 337-346, 498-530`；`server/timeline_models.py:81-82`；`server/app.py:907-914`（未捕获校验错误→500）。
  - `_raw_legacy_captions` 只挑 dict 行，不校验文本/类型/长度/源与时间；`_convert_legacy` 用 `" ".join(str(text).split())` 直接构造 `TimelineClip`，且无论 `export_settings.subtitles` 是否为 true 都导入；只要导入到任意字幕 clip，`get_or_create` 就把 `legacy_subtitles_pending` 置 false，从而跳过 ASR 恢复。
- 最小复现（`reviewer-r1-probes-5.log`，`probe_legacy_caption_validation` / `probe_legacy_captions_disabled`）：
  - 旧 `edit_plan.raw_plan.captions` 含 `{"source_id":"video_01","start":0.1,"end":0.8,"text":null}`，`export_settings.subtitles=true`：`GET /api/projects/{id}/timeline` → **200**，`legacy_subtitles_pending=false`，字幕 clip `text="None"`；不会被 ASR 替换，后续导出会把 `"None"` 写入 VTT 并烧入画面。
  - 同一行 `text=""` → `GET /timeline` → **500 `internal_error`**，不创建 Timeline。
  - `text="x"*300` → **200** 接受 300 字字幕（旧 `validate_captions` 上限 250，应丢弃）。
  - `export_settings.subtitles=false` 且 raw 有合法 caption → 仍导入 1 条字幕；真实导出 202 后 Job `succeeded`，`result.subtitles_vtt` 含 `Captions were disabled` 并烧入，违反用户关闭字幕。
- 影响：旧计划/模型失控输出里的非法字幕行可伪造字幕、使迁移 500、绕过 250 字限制；或在用户关闭字幕时仍显示字幕；且因为 pending=false 这些坏字幕阻止正常 ASR 恢复。与 F-03 同类但位于旧计划迁移另一个入口，属 P0 内容真实性与失败恢复边界。
- 关闭标准：
  - 旧 `raw_plan` 字幕统一经 `validate_captions`（使用绑定 Asset 的 `Source` 范围/音轨与 250 字规则）清洗，并累计 warning；`null`/空串/超长/NUL/越界/未知 source 等被丢弃而非变成 `"None"` 或 500。
  - 当 `subtitles=false` 时不得把 raw captions 迁成会被渲染的字幕（或至少不自动烧入；由契约明确并测试）；当 `subtitles=true` 且没有有效持久化字幕时保持 `legacy_subtitles_pending=true` 走真实 ASR 恢复。
  - 新增对应正负向测试并复测同一提交。

### R04-R1-F03（Medium，须修）循环音乐修改源区间会静默把显式循环输出长度重置为源区间长度

- 位置：`server/timeline.py:667-699`（`_trim` 对所有非字幕 clip 无条件 `duration_us = source_duration_to_timeline_us(source_in, source_out, ...)`；只有显式 `timeline_end_us` 分支保留循环输出长度）；对照 `docs/ARCHITECTURE.md:87`（普通 Clip 用公式，`loop` 用于明确循环音乐输出长度）与 `server/timeline.py:801`（`_replace` 对 loop clip 明确保留 `duration_us`）。前端 `web/src/components/TimelineEditor.tsx` 对选中的音乐 clip 同时展示源区裁切和“循环片段结束”控件，用户可直接触发。
- 最小复现（`reviewer-r1-probes-5.log`，`probe_loop_source_trim_behavior`）：
  1. 上传 1s 视频 + 1s 音乐；加入视频及 `loop=true` 音乐（source 0..1s, duration 1s）。
  2. `trim_clip(music, timeline_end_us=3_000_000)` → 200，`duration_us=3_000_000, source_in/out=0/1_000_000, loop=true`。
  3. 再 `trim_clip(music, source_in=250_000, source_out=500_000)`（未传 timeline_end）→ 200，结果 `duration_us=250_000`、`source_in/out=250_000/500_000`、`loop=true`；change summary 仅“已裁切当前片段”，无提示，3s 循环输出静默丢失为 0.25s，后续导出音乐覆盖与成片时长随之改变。
- 影响：用户改循环音乐的取样区间（保持循环输出 3s）时，音乐长度/成片尾部音频被静默缩短，预览与导出随之变化；违反循环输出长度独立性及 R018 音乐长度/位置编辑一致性。
- 关闭标准：
  - 对 `loop=true` 音乐裁切 `source_in/source_out` 时保留原 `duration_us`（与 `_replace` 一致；如产品要“裁源即重算输出”，须显式契约变更/UI 提示并加确认，不可静默），并补 API 与真实导出回归验证“延长到3s→改选源区间→仍3s循环且重复新源区间”；普通非循环片段仍按源区间公式变化。

### R04-R1-F04（Low）代理缓存损坏无完整性校验：非零损坏缓存返回 200 坏字节，零字节缓存重生成时命中已有目标变永久 500

- 位置：`server/assets.py:477-479`（命中只要 `is_file()` 且 `size>0` 就直接返回，不校验 hash/可解码性）；`server/assets.py:510-519`（`publish` 遇到已存在目标内容不一致抛 `OSError`，`proxy_path` 只捕获 `RuntimeError`，最终 FastAPI 500）。
- 最小复现（`reviewer-r1-probes-5.log`，`probe_proxy_concurrency.corrupt_cache`）：
  - 先生成真实 `?proxy=1`，缓存文件正常 hash `29758e…bbb1`；将其替换为 32 字节非 MP4 文本后请求 `?proxy=1` → **200** 返回这 32 字节损坏内容（hash `9d2e64…c35`），不报 410/不重生成。
  - 将缓存清为 0 字节后请求 `?proxy=1` → size 检查触发重新 FFmpeg 生成，但原子发布发现目标已存在且 hash 不符，抛未处理 `OSError` → **500 `internal_error`**；缓存仍为 0 字节，之后每次请求重复 500，直到手动删除缓存。
- 影响：磁盘损坏/中断残留/误写产生的代理缓存可让浏览器回退播放拿到坏媒体或持续 500；代理为可重建派生文件，应可校验后重生成，不应让单资产永久失效。正常并发（4 请求×3 冷缓存轮次）复测均 200 且同 hash，原片未变，问题集中在缓存校验/恢复路径。
- 关闭标准：缓存命中前校验可解码/内容 hash（或至少检测损坏并安全替换/清理后原子重发布，不覆盖原片）；零字节/损坏缓存请求恢复 200 正确代理；补并发+损坏缓存回归。

### R04-R1-F05（Low）代理生成 staging 崩溃残留无回收路径，`recover()` 与项目删除后仍永久保留

- 位置：`server/assets.py:485-519`（`work_root/proxies/{uuid}.mp4` 只在 `finally` 普通路径删除）；`server/assets.py:521-560`（`reconcile_files` 只清 media orphans 与 upload staging）；`server/services.py:658-700`（删除清理处理 media/artifact/proxy_root 与 job work 目录，不处理 `work_root/proxies`）。
- 最小复现（`reviewer-r1-probes-5.log`，`probe_proxy_staging_lifecycle`）：在真实 data 目录创建 `work/proxies/deadbeef-crash-leftover.mp4` 并设旧 mtime；运行真实 `Worker.recover()` 后文件仍存在；真实 `DELETE /projects/{id}` → 204 后文件仍存在（项目 `proxies/{project_id}` 缓存目录已删）。
- 影响：若代理生成进程被强杀/崩溃，可能残留完整代理体积的临时 MP4；重启恢复与项目删除都无法回收，长期运行会泄漏磁盘（与 upload staging 的回收策略不一致）。
- 关闭标准：在 `reconcile_files`/Worker recovery 中按 mtime 宽限清理 `work/proxies` 陈旧 staging（并处理删除/恢复清理），补崩溃残留回归；不影响正在生成/刚写文件。

### R04-R1-F06（Low）OpenAPI 声明的 409/413 错误与实际响应不一致

- 位置：`server/app.py:643-675`（`/commands` 409 声明 `ConflictResponse`，422/409 等；`/export-jobs` 409 仅 `ErrorResponse`）；`server/timeline.py:952-975, 1063-1074`（运行期 409 有的无 `current_revision`，有的有）；`server/models.py:239-249`（`ErrorResponse` `extra="forbid"`，`ConflictResponse` 要求 `current_revision`）；`contracts/openapi.json` 对应路径；`_ERROR_RESPONSES` 未声明 413。
- 最小复现（`reviewer-r1-probes-5.log`，`probe_openapi_error_contract`；OpenAPI 快照与 `app.openapi()` 一致性检查见 `reviewer-r1-openapi-check.log`）：`/commands` 幂等冲突（同 key 不同请求）实际 409 body keys=`code,message,retryable,trace_id`（无 `current_revision`），但声明 `ConflictResponse.required=[code,message,retryable,trace_id,current_revision]`；`/export-jobs` 旧 revision 实际 409 含 `current_revision`，但声明 `ErrorResponse` 且 `additionalProperties=false`；`/commands` 越 2h 实际 413 `timeline_limit`，OpenAPI 声明状态只有 `{200,401,403,404,409,422,429}`（无 413）。
- 影响：由 OpenAPI 生成的客户端/校验器会对合法错误响应缺字段或报额外字段/未声明 413；OpenAPI 仅与当前（不完整）声明自洽，不是完整运行时契约，影响 G-01/契约同步与前端错误泛化。
- 关闭标准：统一 `/commands`、`/export-jobs` 的 409 响应模型与运行期字段（冲突类带 `current_revision` 或拆出非冲突 409；导出 409 用正确模型/联合），声明 413 `timeline_limit` 与其他实际状态；重生成 `contracts/openapi.json`/前端类型（按前端流程）并增加用实际错误体对照 JSON Schema 的回归测试。

## 独立实测记录（原始产物均在 `docs/evidence/DU-04/flash-experiment/reviewer-r1-*`）

### 全量后端与契约检查

- 全量后端：`.venv\Scripts\python.exe -m pytest -q` → 原始日志 `reviewer-r1-full-pytest.log`：**199 passed, 1 warning, 9 subtests passed in 394.35s (0:06:34)**；仅 1 条既有 `StarletteDeprecationWarning`，无 skip。该运行覆盖仓库原有测试与 DU-04 新增测试（IR/命令/边界/契约修复/selection/legacy_subtitles/DU-01～03 累计）；由本 Reviewer 独立重跑，不仅采信 Developer 总结。DU-04 新增测试断言与实现已逐文件阅读，未发现删除失败测试/放宽断言；注意测试中的 `Provider` 均为本地 loopback HTTP 桩，非付费真实模型。
- OpenAPI 快照：`.venv\Scripts\python.exe scripts/export_openapi.py --check` → `CHECK OK: ... contracts/openapi.json 与 app.openapi() 一致 (paths=22)`（`reviewer-r1-openapi-check.log`）；虽然快照一致，运行时错误体仍与声明不符（F-06）。

### 独立后端探针（非 Developer 测试文件）

- 脚本：`reviewer-r1-probes.py`（仅新建/自有文件，真实 FastAPI + SQLite + Worker + 临时 OS 目录，真实 FFmpeg 生成 1s 媒体）；最终日志 `reviewer-r1-probes-5.log`（保留 1～4 轮日志为阈值/探针迭代，第 5 轮含零字节缓存复测）。
- 结果摘要：
  - 旧 pending 字幕冲突手改死路：revision 2、pending=true；`/export-jobs` 409 `legacy_subtitles_pending`；failed job retry 后仍 `timeline_conflict`；cut 批准重放 200 `approved=false` 不建新任务；手工字幕保留（F-01）。
  - 旧 pending 字幕 queued 取消死路：取消 200 `cancelled`；导出 409 pending；重放 200 无新任务；retry 409 `job_not_retryable`（F-01）。
  - 旧 raw captions：null→`"None"` 且 pending=false；empty→500 `internal_error`；300 字→200；`subtitles=false`→仍导入并真实导出生成 VTT/烧入（F-02）。
  - 循环音乐裁源：3s loop 改源区间后 duration 变 250ms，无提示（F-03）。
  - 代理并发（4 并发 × 3 冷缓存轮次）：全部 200，同字节 hash `29758e…bbb1`，源 hash 不变；损坏/零字节缓存见 F-04；崩溃 staging 残留见 F-05（`worker.recover()` 与项目 DELETE 204 均保留）。
  - OpenAPI 错误契约：见 F-06。
  - 时间帧 fuzz（300 组随机微秒区间，前 5 个差异后停止）：未发现帧重叠或 `legacy_timing_invalid`；有 5 组迁移总帧比旧累计多 1 帧（例如 `[10000,2630000,4270000]` 旧总 207→迁移 208），根因是旧 Renderer 累计 float 取整+每段至少 1 帧与整数微秒不重叠约束存在数学上 1us 不可同时满足的边界（已手工验算案例），`legacy_frame_allocation` 与实际变更在 `legacy_time_changes` 记录，按现有契约“记录实际变化”属可接受限制，非缺陷；但旧计划若要求逐帧完全一致需产品/契约明确。

### 真实媒体独立渲染/抽帧/信号核验（`reviewer-r1-media.py` + `reviewer-r1-media-report.json` + `reviewer-r1-media/`）

- 流程：上传 3s 红/蓝/绿且音调 500/1000/1500Hz 变化的真实 MP4（FFmpeg 合成）与 1s 300Hz WAV（44.1k）→ 真实 API 建 Timeline（两个视频 clip 同 Asset 不同源区间，独立 gap，循环音乐源 0–1s 延长到 3s、音量 0.25，原声 0.5，两条手工字幕含中文与 `<&>`）→ 冻结 IR revision 4 → Worker 真实 FFmpeg 导出 → 下载 artifact → 完整解码/FFprobe/抽帧/PCM 分析。
- 结果：
  - IR：video clips `(start 300k, dur 1.5s, src 1.1–2.6s)` 与 `(2.1s, 0.6s, 0.2–0.8s)`；music `(start 1.5s, dur 1.5s, src 0–1s, vol 0.25, loop=true, 结束于 3.0s)`；字幕 `0.5–1.2s "REVIEW 中文 SUBTITLE"`、`2.2–2.6s "SECOND <&>"`；duration 3.0s。
  - Artifact：`succeeded`，`current=true`，下载字节 SHA-256 与 `content_hash` 一致（`63a59e…89f1`，85,490 bytes）；source/music hash 未变。
  - FFprobe/解码：H.264 `yuv420p` `1280x720` `30/1`、`nb_read_frames=90`、video/audio/format duration 均 3.000000s；AAC 48kHz 立体声；`ffmpeg -xerror -f null -` 完整解码返回 0。
  - 抽帧（PNG 已实际查看，尤其 `frame-0.60_blue_sub.png`、`frame-2.30_red_sub2.png`）：0.10s 黑 gap；0.60/1.00s 蓝底+白色字幕（中文正常显示）；1.30s 绿底无字幕；1.90s 黑 gap；2.30s 红底+“SECOND <&>”（实体正确显示非字面 HTML）；2.80s 尾部黑。`bottom_bright_pixels`：0.10=0，0.60=2814，1.00=2814，1.30=0，1.90=0，2.30=1562，2.80=0；颜色 top RGB 与预期一致。
  - PCM（48k mono，144000 samples=3.0s）：0.05–0.25 静音 RMS 0；0.50–0.90 仅 1000Hz（幅度 0.044169）；1.30–1.45 仅 1500Hz（0.044126）；1.85–2.05 仅 300Hz（0.022071）；2.18–2.55 500+300Hz（0.044131/0.022057）；2.75–2.95 仅 300Hz；10ms RMS 显示第一个原声/画面在 **0.300s** 准时起音（0.29s=0.000016，0.30s=0.031189），第二个原声/画面在 **2.100s** 准时起音（2.09=0.015607，2.10=0.034872）；0.33–1.76 连续段最小 RMS 0.03104 无意外静音；峰值 0.066071 无削波。
  - VTT：`00:00:00.500 --> 00:00:01.200` 与 `00:00:02.200 --> 00:00:02.600`，文本/转义正确；`effects` 仅含“已加入背景配乐”（见非阻断观察）。
- 结论：手动多轨编辑后真实导出、颜色/时间/字幕烧入/中文与转义、音频音调/音量/循环/绝对样本延迟与源不可变在本次样例上通过；不替代 HC-04 人类音频听感/创作质量。

### 旧字幕恢复正向与续作（独立 loopback ASR）

- 脚本 `reviewer-r1-legacy-restore.py`，日志 `reviewer-r1-legacy-restore.log`（本地 loopback ASR HTTP 桩，无付费调用）：旧 pending 计划含同 Asset 两个相邻 0.5s clip；批准 cut 重放 200 且任务列表不变；Worker 首次恢复 commit revision 2，`pending=false`，生成两条 linked 字幕（0–0.5s、0.5–0.9s，源/联动组正确），ASR 调用恰 1 次；随后自动排队 `render`，Worker 渲染 succeeded（revision 2），VTT 含两条 `Restored line`，下载 hash 匹配、完整解码通过、源文件不变、ASR 总调用仍 1。该正向路径成立（但手改/取消冲突路径见 F-01）。

## 未运行与限制（不得当作通过）

- 按任务要求**未运行**前端类型检查/Vitest/生产构建、Playwright E2E、真实浏览器/WebAudio 实听、18002/15173 服务器启动与主会话浏览器操作；已知 Developer 最终 E2E 为 `17 passed / 1 failed`（DU-01 导航竞态 `拍摄计划` heading 超时），未由本 Reviewer 复跑或修复，不签前端/E2E/HC。
- 未调用真实 Qwen/ASR 产品付费 Provider、未读取 Key/私有媒体、未触碰 DU-09；ASR/分析正例使用本地 loopback 确定性桩，不能替代真实模型计数/输出质量验收。
- 未使用升级前真实旧 SQLite 备份文件/真实旧成片；旧项目迁移按基线/当前真实数据库文档结构与真实服务 API 构造（与 Developer 测试同形状），旧成片保护通过现有真实 Artifact 回归与运行中旧导出测试加本 Reviewer 检查确认，未执行真实历史生产数据库升级演练。
- 未测试真实 512MiB 大文件/高并发性能与磁盘配额、进程被 OS 强杀后的代理/任务恢复、跨进程多 Worker 竞争、部署/HTTPS/Secure Cookie 服务器环境；并发仅覆盖本机 TestClient 多线程 + SQLite 真实事务、4 并发代理与 legacy 恢复单 Worker。
- 时间帧 fuzz 300 组只说明 1 帧偏差边界并记录，未全面替代真实旧 Renderer 与迁移后 Renderer 对任意长计划的逐帧二进制作差（DU-03 累计测试与 F05 固定样例另覆盖）。
- **后续必须对最终不可变候选 SHA（含前端修复后提交）由同一 R-04 复审全部累计路径并完成前端/E2E/UI 与最终 HC 前置；本轮不能签完整 R-04 通过。**

## 非阻断观察（建议同批核查）

- `server/timeline_render.py:142-146`：`effects` 中“字幕已写入画面”仅在旧 metadata `subtitles_requested=true` 时追加；纯手动 Timeline（metadata origin=user）虽写出 VTT 并烧入字幕，结果 `effects` 仅显示“已加入背景配乐”，未列出字幕效果；不影响成片但结果说明不一致。
- `server/database.py:25`：`APP_BUILD` 仍为 `"3.0.0-du03"`，新建 DU-04 数据库迁移记录写入 du03 构建标识；不影响迁移校验/功能，但构建追踪可能与 `/api/meta` `3.0.0-du04` 混淆。
- `server/plans.py`/`server/timeline_subtitles.py` 正向/冲突测试覆盖可继续补足自动恢复（例如 render 任务失败重试、`_queue_next` 在 commit 后并发修改时仅失败旧任务不丢新状态），本轮已有基础回归通过但新冲突路径见 F-01。
