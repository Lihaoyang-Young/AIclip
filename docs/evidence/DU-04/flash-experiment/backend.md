# DU-04 Developer 子任务A · 后端 Timeline 边界与安全/状态测试

- 角色：Developer协作者（非独立Reviewer；不签R-04-1/R-04-2）
- 工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du04`
- 共享 HEAD：`44cdbbb7f37b6986851651b91fa081d00fb9bfa6`
- 产品原始基线：`269241e45f9a72c0ae2b0efde15709988bc158b8`
- 开始时间：2026-12-15T21:01:23+08:00
- 测试执行结束时间：2026-12-15T21:08:53+08:00
- 结论：新增边界测试最终 **12 passed**（真实 FastAPI TestClient + SQLite + FFmpeg/FFprobe，本地离线）。未修改任何 `server/` 文件，未发现所覆盖范围内的产品缺陷；未运行独立Reviewer流程。

## 改动与证据文件

- 新增：`tests/p3/test_du04_boundaries.py`（最终 SHA-256 `075F1B46F4A92B5FB47B4472E134A3D6EFD5C9602F30F0FB24BE082795A9E582`）
- 原始日志（同目录）：
  - `backend-run1.log`：首次失败日志（测试自身快照断言错误，1 failed / 9 passed）
  - `backend-run2.log`：修正后首次全绿（10 passed，当时尚未追加最后2项）
  - `backend-run3.log`：追加2项后的失败日志（测试自身移动前旧快照比较错误，1 failed / 11 passed）
  - `backend-run4.log`：最终全绿（12 passed）
- 未commit、未push、未启动子代理；未触碰其他前端/文档/server文件，未触碰DU-09。主代理同期在共享工作区修改了 `server/timeline_render.py`、`tests/p3/test_du04.py`、`tests/p3/test_du02.py`、web文件与文档；`git status` 中这些修改不是本子任务产生的。

## 实际命令与环境

环境：Windows / Python 3.13.14 / pytest 9.2.0；FFmpeg 与 FFprobe 为 PATH 中的真实可执行文件。所有测试媒体由 FFmpeg lavfi 本地合成（红/蓝/无音轨绿视频、44.1kHz WAV 音乐），没有调用付费Provider、没有读取Key或私有媒体。

实际执行命令（工作区根目录）：

```powershell
.venv\Scripts\python.exe -m pytest -q tests/p3/test_du04_boundaries.py 2>&1 | Tee-Object -FilePath docs/evidence/DU-04/flash-experiment/backend-run1.log
.venv\Scripts\python.exe -m pytest -q tests/p3/test_du04_boundaries.py 2>&1 | Tee-Object -FilePath docs/evidence/DU-04/flash-experiment/backend-run2.log
.venv\Scripts\python.exe -m pytest -q tests/p3/test_du04_boundaries.py 2>&1 | Tee-Object -FilePath docs/evidence/DU-04/flash-experiment/backend-run3.log
.venv\Scripts\python.exe -m pytest -q tests/p3/test_du04_boundaries.py 2>&1 | Tee-Object -FilePath docs/evidence/DU-04/flash-experiment/backend-run4.log
```

| 运行 | 结果 | 耗时 | 说明 |
| --- | --- | --- | --- |
| run1 | 1 failed, 9 passed | 23.35s | 测试断言错误：导出任务使 `TimelineEnvelope.project_revision` 前进，却拿包含 `project_revision` 的旧envelope与之后GET结果比较；改为比较 `timeline` IR内容后通过。非产品缺陷。 |
| run2 | 10 passed, 1 warning | 23.86s | 全部通过；warnings 为依赖 `StarletteDeprecationWarning`（httpx/starlette testclient）。 |
| run3 | 1 failed, 11 passed | 30.04s | 测试断言错误：把移动前的原声clip快照与移动后同组原声比较（`timeline_start` 2s vs 3s）；改为保存移动后的快照再比较。非产品缺陷。 |
| run4 | **12 passed**, 1 warning | 28.68s | 最终全绿；warning 同上，与业务断言无关。 |

备注：最初一次用 PowerShell `*>` 重定向产生的0字节日志已删除，不作为测试结果；`backend-run1.log` 为首次实际测试失败日志。

## 覆盖范围（12项新增测试）

1. `test_export_queued_then_edit_never_publishes_stale_revision`
   - 空Timeline拒绝导出422 `empty_timeline` 且不产生Job。
   - 基线真实导出成功并保留Artifact A1；编辑后排队旧revision导出；同revision不同幂等键的活动导出返回200且不新建Job、不推进project_revision。
   - 排队后再手改Timeine，旧导出worker执行时失败 `stale_job`、不发布Artifact；用旧revision/错误timeline_id请求导出分别409 `revision_conflict`/`timeline_changed`。
   - 最新revision导出真实FFmpeg成功、FFprobe/完整解码、校验45帧（1s黑场+0.5s片段）；A1仍可下载字节不变但 `current=false`。
   - 失败旧导出重试后仍失败 `stale_job`，不覆盖当前Timeline、不新增Artifact。
2. `test_two_user_permissions_media_ranges_and_idempotency_scope`
   - 所有者原片 GET/Range 206/attachment/HEAD、真实代理640×360并完整解码。
   - 第二用户对项目、timeline、workspace、assets、jobs、job、artifacts、下载、commands、export-jobs、cancel/retry、原片/代理/Range/HEAD均404；所有者Timeline与Job不变化。
   - 同幂等键在不同用户/项目独立生效且transaction_id不同；跨项目引用所有者Asset的add/replace被422 `asset_not_usable`拒绝。
   - 未登录对读接口和commands/export/media/proxy/Range均401。
3. `test_csrf_and_origin_guards_reject_timeline_and_export_mutations`
   - commands/export-jobs缺少CSRF头、错误CSRF头、跨源Origin、`Sec-Fetch-Site: cross-site/same-site`、他人CSRF与本人会话混用均403，不改变Timeline、project_revision、jobs、project_documents。
   - 同源+匹配会话CSRF的合法命令仍成功。
4. `test_batch_failure_rolls_back_candidate_documents_revision_and_key`
   - 批内前两条合法、末条导致视频重叠：422 `clip_overlap`，Timeline/revision/project_revision/文档计数/Job全部不变；重复同请求仍失败（未写收据）。
   - 批内先合法add再业务错误 `invalid_track_command` 同样整体回滚。
   - 失败批次不消耗幂等键且不泄漏候选修改；复用同键提交合法命令只+1 revision、文档/项目revision对应+1，重放返回原响应且不重复写。
5. `test_asset_missing_corrupt_changed_export_failure_and_legacy_rejection`
   - 直接改Asset content_hash后命令422 `asset_changed`，Timeline/文档不变。
   - 篡改存储媒体文件：媒体/代理410 `media_corrupt`，新导出失败 `media_corrupt`，不发布新Artifact，上次成功A1仍可下载且字节一致。
   - 删除存储媒体文件：媒体/代理410 `media_missing`，新导出失败 `media_missing`，A1仍保留。
   - 旧计划转换中Asset hash变化/Asset不存在/配乐Asset不存在均422 `invalid_legacy_plan`，不生成Timeline快照、不推进project_revision、不残留文档。
6. `test_subtitle_source_mapping_linked_move_trim_and_current_isolation`
   - 从真实Asset的旧EditPlan转换ASR字幕（含源区间内、跨开头、跨结尾、完全在剪辑外四种cue）。
   - 联动move移动视频/原声/源字幕、不动独立字幕与音乐；再移回。
   - 联动trim求交并重映射字幕源区间与成片起点，裁掉完全越界cue；视频/原声同步。
   - `link_mode=current`裁切仅改选中视频，原声与所有字幕clip完全不变且联动组保留。
7. `test_reorder_compacts_linked_groups_but_keeps_music_and_detached_subtitle`
   - 同一Asset两次实例构成两个独立联动组，各带原声与源字幕；先移动制造空隙，再reorder从0紧密重排。
   - 两个视频及其原声、源字幕随各自组移动且字幕相对源/起点正确；独立循环音乐与已解绑字幕保持原位与原字段；最终duration正确。
8. `test_replace_linked_clears_old_source_audio_and_subtitles_current_keeps_them`
   - 联动replace仅移除旧源原声/源字幕，为新源重建原声，保留Clip ID/联动组，不静默沿用旧字幕；独立音乐不动。
   - `link_mode=current`替换为无音轨视频时只改视频，原联动原声与音乐保留。
   - 非法replace（视频换音频、音乐换视频、直接替换原声clip、源区间越界）均422对应错误码且Timeline不变。
9. `test_delete_link_modes_loop_music_trim_and_validation_edges`
   - 循环音乐用 `timeline_end_us` 延长（源区间不变）、独立移动不影响其他轨；结束<=起点422 `invalid_time_range`。
   - 覆盖trim空命令/非循环timeline_end/字幕trim、set_audio目标/取值、add素材/轨道不匹配/只读轨/未知轨/未知Asset、reorder非视频轨、字幕空白/缺结束/部分改时/超长、空commands/未知命令等422拒绝，全部保持Timeline快照不变。
   - `delete link_mode=current`只删当前视频保留原声/独立轨；再添加后默认联动delete连同新组原声删除，旧独立轨仍保留。
10. `test_legacy_selection_publish_rejects_stale_base_and_accepts_matching_base`
    - 真实写事务调用 `TimelineService.import_legacy`：手改后旧 `base_timeline_ref` 发布409 `timeline_conflict`，当前revision回显正确，Timeline与文档数不变。
    - 匹配当前ref的发布在同一事务成功写入新revision，旧计划视频/原声/手改前字幕映射与新计划一致。
11. `test_same_asset_instances_keep_independent_ranges_links_and_lifecycle`
    - 同一视频Asset两次加入各有独立Clip ID/联动组及原声ID；trim一个联动实例不改另一个；move第二个联动组不影响第一个。
    - replace第一个联动实例仅重建其原声，第二个实例仍引用原素材、原声快照不变。
    - 同一音乐Asset两次实例分别为循环/非循环；延长/替换其中一个不影响另一个。
    - delete第二个视频联动实例保留第一个实例及其重建原声与两段音乐。
12. `test_edit_during_running_export_keeps_artifact_historical_and_old_success_safe`
    - 用事件门控包装真实 `TimelineRenderer._render`，在旧revision真实渲染过程中手改Timeline。
    - 旧导出任务仍succeeded并为旧revision登记历史Artifact（`current=false`），不替换 `last_success_artifact_id`；上次成功A1仍可下载字节不变；历史成片可完整解码；当前Timeline保持新revision。

真实FFmpeg验证点：测试会话用FFmpeg合成4个本地媒体；基线/最新/运行中导出均执行真实FFmpeg渲染流程（`TimelineRenderer` + ArtifactService的FFprobe/完整解码校验）；失败导出路径在媒体校验阶段真实失败；代理生成真实640×360 H.264并由FFprobe/FFmpeg解码；历史成片与最新成片均被测试解码；字幕/VTT相关命令通过真实服务校验，未以JSON-only代替媒体导出断言（导出帧数与可解码性实际检查）。

## 缺陷记录

- 本子任务覆盖范围内未发现需主代理修复的产品缺陷；无可提交的最小产品复现。
- run1/run3 两次失败均为新增测试自身对动态状态快照写法错误，已在测试内修正；原始日志保留。
- 未改 `server/`；若主代理后续修复/改动Timeline逻辑，建议在最终提交上重跑本文件与原有 `tests/p3/test_du04.py` 累计回归。

## 未测 / 限制

- 未运行全量后端（DU-01～03）、前端类型检查/Vitest/E2E、OpenAPI快照或真实服务器部署；这些由主代理与其他子任务负责。
- 未调用任何真实/付费Provider、ASR或私有媒体；旧计划数据通过真实DB文档注入模拟已存EditPlan，字幕来源为本地构造的ASR式caption数据而非真实ASR服务。
- 运行中导出测试是同进程真实Worker线程+真实SQLite+真实FFmpeg，`_render`入口用事件门控；不是独立OS进程并发测试。
- 未覆盖锁定片段（DU-04 API未提供lock命令）、MAX_CLIPS/两小时上限边界、undo/redo、转场/特效/关键帧（后续DU）、浏览器代理回退前端行为与人类创作质量。
- 没有独立Reviewer复核；本报告仅为Developer自测，不构成R-04或HC-04通过。
