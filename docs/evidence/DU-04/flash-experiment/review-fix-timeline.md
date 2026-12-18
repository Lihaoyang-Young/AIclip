# Developer C3：R04-R1-F02/F03 修复记录（Timeline 边界）

- 性质：Developer 自测记录，供主代理/独立 Reviewer 复查；不是 R-04 通过结论，不签 HC。
- 任务范围：只负责独立 Reviewer R1 报告 `review-r1-backend.md` 中 **R04-R1-F02**（旧 raw captions 绕过 `validate_captions`/`subtitles` 开关）与 **R04-R1-F03**（循环音乐改源区间丢失显式输出时长）。
- 独占修改：
  - `server/timeline.py`
  - 新增 `tests/p3/test_du04_review_timeline.py`
  - 本文件 `docs/evidence/DU-04/flash-experiment/review-fix-timeline.md` 及 `review-fix-timeline-*.log`
- 未修改：现有测试、`server/analysis.py`、`server/plans.py`、`server/assets.py`、`server/timeline_subtitles.py`（新 restorer）、`server/app.py`、前端、OpenAPI/contracts、`server/timeline_models.py`（本次无需改动）、`review-r1-backend.md`、Reviewer 探针/日志、原 `contract-audit.md` 与既有首次日志；未 commit/push，未启动子代理，未触碰 DU-09/Key/私有媒体，未调用真实/付费 Provider。
- 时间与工作区：执行约 2026-12-15 22:05–22:15 +08:00；开始时 HEAD 为 `4f767a3de8f16b2f1aa1a0495c24e94dfa1980ea`，运行期间主代理提交前端修复 `5fd7fa664e3395e6b20f4957d8a1774cb9e6e818`；本任务修改保留在工作区未提交的 `server/timeline.py` 与新测试文件。并行代理同时修改了 `server/assets.py`、`server/services.py`、文档/web 与 `tests/p3/test_du04_proxy_recovery.py`（不属于本任务；见 `review-fix-timeline-recheck.log` 的 `git.status`）。下列测试均对当前工作区实际运行，结果以原始日志为准。

## 修复内容

### R04-R1-F02：旧 raw_plan 字幕统一校验、遵循字幕开关、无效时保持 pending

- 新增 `_LegacyRawCaptions(list)` 标记：`_raw_legacy_captions(payload)` 始终返回该标记列表（包括空/解析失败），以区分 DU-03 旧 `raw_plan` 原始字幕与 selection 传入的已清洗 `Caption`；`plans._ensure_timeline_for_selection` 与 `get_or_create` 调用同一入口，自动复用该逻辑。
- `json_loads_captions(raw)` 改为返回 `captions` 列表中的全部行（不再先过滤非 dict），使 `validate_captions` 能对非 dict/缺字段行计入 discarded 并给出准确数量 warning。
- 新增 `_legacy_caption_sources(edit_payload, assets)`：按 `asset_bindings.source_id -> asset_id/content_hash` 绑定，从 Asset probe 的 `video_start_us`/`video_end_us`/`has_audio`/流索引（缺失结束点时回退 Asset `source_range_json`）构造 `core.schemas.Source` 上下文（跳过缺失/类型不符/hash 不匹配的绑定），不读取新文件、不改 Asset。
- `_convert_legacy` 处理：
  - **旧 raw 标记**：仅当 `export_settings.subtitles` 为真才导入；通过 `core.schemas.validate_captions(caption_items, sources)` 校验文本/类型/250 字上限/NUL/未知 source/时间范围/250 上限；仅合法 `Caption` 进入字幕 Clip（不再 `str(None)`、不再因空串等 500）；`discarded > 0` 时向 `metadata["warnings"]` 追加与 selection 同一格式的 `已跳过 N 条无效字幕。`（去重）。`subtitles=false` 时不校验/不导入/不产生字幕 Clip，因此不会生成 VTT 或烧入画面。旧项目 `metadata["legacy_subtitles_pending"] = bool(subtitles=true 且无任何有效字幕 Clip)`；全部无效/无字幕时保持 pending，后续仍走已有 `timeline_subtitles` ASR 恢复；有合法持久字幕时 pending=false；`get_or_create` 原有覆盖计算一致，`plans._ensure_timeline_for_selection` 也能从本函数获得 pending 元数据。
  - **新 selection 传入的已清洗字幕 / 直接调用**：若 `options` 显式带 `subtitles` 字段且为假，抑制导入但保留调用方传入的 `warnings`；为真或旧测试 fixture 缺少该键时保留兼容导入。`Caption` 对象视为上游已清洗不重复校验（避免浮点边界二次丢弃）；直接传入的 dict 行仍经 `validate_captions` 防御并追加准确 discarded warning。新 selection 不设置 `legacy_subtitles_pending`，避免误触发旧项目 ASR 恢复。
  - `metadata["subtitles_requested"]` 仍为 `bool(options.get("subtitles", False))`；`asr_subtitles_imported` 仍按实际导入的字幕 Clip 是否存在计算。

### R04-R1-F03：循环音乐裁切源区间保留显式输出时长

- `_trim` 中对联动媒体 Clip 更新 `source_in/source_out` 时，仅当 `item.loop` 为假才重算 `duration_us = source_duration_to_timeline_us(...)`；`loop=true` 音乐保留原显式 `duration_us`。
- `timeline_end_us` 显式分支不变：循环音乐仍按 `timeline_end_us - timeline_start` 更新输出长度（也支持同一命令同时改源区间与输出结束）。
- 非循环视频/原声/音乐保持原有“裁源区间即按源范围公式重算 duration”的行为；`validate` 的只音乐 loop 防护、旧 `_replace` loop 保留 duration 语义不变。

## 先红后修日志

1. 写 `tests/p3/test_du04_review_timeline.py`（5 个测试）后在未修复代码上运行：**5 failed**（`review-fix-timeline-red.log`）：
   - F02 mixed raw：合法+无效 raw captions 使 `GET /timeline` 500 `internal_error`（空串/非字符串等触发 500）。
   - F02 all-invalid pending：同样 500，无法创建 Timeline。
   - F02 disabled raw：`subtitles=false` 仍导入 1 条 `Captions were disabled` 字幕 Clip。
   - F02 new selection import：`subtitles=false` 仍导入已清洗 Caption。
   - F03 loop music：3s 循环音乐 `trim_clip(source_in=250000,source_out=500000)` 后 `duration_us=250000`（应为 3_000_000）。
2. 修复后 GREEN：`review-fix-timeline-green.log` / 最终 `review-fix-timeline-final-own.log`：**5 passed, 1 warning in 12.33s**（仅既有 Starlette/httpx DeprecationWarning）。
3. 复跑 Reviewer R1 对应探针函数（只读导入 `reviewer-r1-probes.py`，输出至本任务新日志 `review-fix-timeline-recheck.log`；未改 Reviewer 文件/原日志）：
   - `legacy_captions_disabled`：`subtitles_requested=false, imported_subtitle_count=0, imported_texts=[], export_status=202, job_status=succeeded, subtitles_vtt=null, artifact_current=true`。
   - `legacy_caption_validation`：`null_text`、`empty_text`、`oversize_text_300` 均 `status=200, pending=true, subtitle_count=0, cue_texts=[], cue_text_lengths=[]`（无 `"None"`、无 500、无 300 字接受）。
   - `loop_source_trim_behavior`：`status=200, before loop=true duration_us=3000000 source 0..1000000`，`after loop=true source_in=250000 source_out=500000 duration_us=3000000 timeline_duration_after=3000000`。

## 新增测试覆盖（`tests/p3/test_du04_review_timeline.py`）

- `test_f02_legacy_raw_captions_validate_and_keep_only_valid_rows`：1 条合法 caption（`"  Valid   cue  "` → `"Valid cue"`）+ 12 条非法（`null`、空串、空白、300 字、NUL、未知 source、越 Asset 结束、负起点、非字符串文本、布尔时间、非 dict 行、缺字段）；断言 200、仅合法字幕导入且 source/time/组/source hash 正确、`legacy_subtitles_pending=false`、warning 精确为 `已跳过 12 条无效字幕。`，且全 Timeline JSON 不含 `"None"`。
- `test_f02_invalid_only_raw_captions_stay_pending_and_restore_via_asr`：6 条非法 raw captions（需真实 pending 恢复，使用本地 loopback ASR 桩，无付费）：GET `/timeline` 200、无字幕 `pending=true`、warning 精确 `已跳过 6 条无效字幕。`、GET 不调用 ASR；手动导出 409 `legacy_subtitles_pending`；批准 cut 后 Worker 执行 `timeline_subtitles` 恢复：ASR 调用 1 次、恢复字幕 `"Restored from real pending path"`、`pending=false`、原无效 warning 保留。
- `test_f02_disabled_raw_captions_are_not_imported_or_burned`：`subtitles=false` + 合法 raw caption：0 字幕 Clip；真实手动导出 Job succeeded、`subtitles_vtt=null`、下载完整解码；FFmpeg 抽 0.4s 帧，白色像素（RGB 全>180）计数 0（未烧入）。
- `test_f02_new_selection_import_honors_switch_and_keeps_warning`：直接 `import_legacy` 传入已清洗 `Caption` 与 `warnings=["ASR partial warning"]`：`subtitles=false` 无字幕 Clip、warning 保留、无 pending；`subtitles=true` 导入正确 source/time 的字幕、warning 原样保留、无 old pending。
- `test_f03_loop_music_source_trim_preserves_duration_and_repeats_new_range`：1s 四段频率 400/800/1200/1600Hz 音乐，`loop=true` 延长到 3s；`trim_clip(source 250..500ms)` 后 `loop=true, source 250..500ms, duration_us=3_000_000, timeline duration=3_000_000`；显式 `timeline_end_us=2s` 缩短为 2s、再显式回 3s；真实 FFmpeg 导出成功：H.264 1280x720/30fps、90 帧、3s、AAC 48k 立体声、完整解码；PCM FFT 对 3s 内 12 个 0.25s 循环季度窗口逐一验证 800Hz 为主导（>其他 400/1200/1600 至少 10 倍），证明重复的是新选源区间而非旧区间/静音；随后添加 `loop=false` 对照音乐裁 250..500ms 后 duration 变为 250000（非循环原行为）；源音乐文件 sha256 不变。

## 回归测试结果（本任务日志）

| 套件 | 命令 | 结果 | 日志 |
| --- | --- | --- | --- |
| 新审查回归 | `.venv\Scripts\python.exe -m pytest -q tests/p3/test_du04_review_timeline.py` | **5 passed**（12.33s） | `review-fix-timeline-final-own.log` |
| 原 DU-04 | `.venv\Scripts\python.exe -m pytest -q tests/p3/test_du04.py` | **8 passed**（25.11s） | `review-fix-timeline-du04.log` |
| 后端边界 | `.venv\Scripts\python.exe -m pytest -q tests/p3/test_du04_boundaries.py` | **12 passed**（32.06s） | `review-fix-timeline-boundaries.log` |
| selection 相关 | `.venv\Scripts\python.exe -m pytest -q tests/p3/test_du04_selection.py` | **10 passed**（36.78s） | `review-fix-timeline-selection.log` |
| legacy-subtitle 相关 | `.venv\Scripts\python.exe -m pytest -q tests/p3/test_du04_legacy_subtitles.py` | **4 passed**（14.05s） | `review-fix-timeline-legacy-subtitles.log` |
| 契约修复回归 | `.venv\Scripts\python.exe -m pytest -q tests/p3/test_du04_contract_fixes.py` | **6 passed**（11.91s） | `review-fix-timeline-contract-fixes.log` |

以上各套件均仅 1 条既有 `StarletteDeprecationWarning`，无 failed/skip。

## 未测项与限制

- 按任务安排未重跑全量 backend、DU-01～03 全量、前端检查/E2E、OpenAPI/文档检查（主代理统一）。
- 未调用真实/付费 Provider/ASR；旧字幕 pending 恢复测试使用本地 loopback HTTP 桩，不能替代真实模型验收。
- 未使用真实历史旧 SQLite 备份；旧计划按基线 schema/API 形状构造。未独立评审 restorer/plans 其他代理代码，只验证与 Timeline 边界的接口回归。
- Reviewer 探针仅复跑 F02/F03 三个函数至本任务自己的新日志；R1 报告、Reviewer 探针脚本和原日志未修改；未修改/重写 `contract-audit.md` 等既有记录。
- 本记录不构成独立 R-04 复审；最终需 Reviewer 针对包含本改动的新不可变候选 SHA 复查。
