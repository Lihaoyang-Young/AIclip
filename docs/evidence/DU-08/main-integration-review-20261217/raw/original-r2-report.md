# DU-08 R2 独立复核报告 — 原三项发现全部关闭，签固定 DU08 工程范围

## 结论

**原 DU08-SPEED01（Medium）、DU08-AGENT01（Medium）、DU08-BOUND01（Low）均经原样反例与独立扩展探针关闭；未发现新阻断。** 对固定产品/正式测试 `12f8dddc0dd4ec5a90b9524035762518ee0f7561`（证据 HEAD `a047fbd0818cd525036271c9cc0486cef5c65605`）的 DU08 工程范围给出通过结论。**不签** HC08/听感、真实 Provider/ASR、服务器/POSIX/UNC/跨账号、真实 2h/盘满、完整 DU07/第三阶段，不进入 DU09/10。

## 固定对象、隔离与绑定核对

- 固定产品/正式测试 SHA：`12f8dddc0dd4ec5a90b9524035762518ee0f7561`
- 固定最终证据 HEAD：`a047fbd0818cd525036271c9cc0486cef5c65605`
- 原退修产品/测试 `46646c2`/证据 `31dbaa4`、原独立 Review 证据 `c322bfbba7ee512c8fcb730b84aeca463578a261`（只读保留）；原 R1 报告/三个原始反例测试/helpers/records 已读取并记录 SHA 于 `original-r1-snapshot.json`；测试文件复制到本 Reviewer 证据目录后 SHA 与原文件一致。
- Reviewer 新隔离树：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-du08-r2review-20261216`，分支 `review/phase3-du08-r2-20261216`，从 `a047fbd` 新建（创建前确认路径/branch 不存在）；仅自有 `docs/evidence/DU-08/review-r2-20261216/` 与 ignored runtime。
- 核对 `12f8ddd..a047fbd` 的 `server/web/tests/contracts` diff 为空；`46646c2..a047fbd` 的 `web/contracts` diff 为空，仅 `server/timeline.py`、`server/timeline_models.py`、`tests/p3/test_du08.py`、`docs/ARCHITECTURE.md` 变更。`4683d90..HEAD` 的 `server/audio_dsp.py`、`server/audio_dsp_mux.py` 与 4 份正式 DSP tests 零差异（未改 DSP，未重跑 DSP245/正式 DSP tests）。完整 diff 保存 `full-fix.diff`。
- 实际读取原 R1 `report.md`/三反例源码及 records、Developer `r2-fixes/summary.md`/`review.md`/`first-red-reviewer-01`/`reviewer-green-02`/`formal-new-01`/`cumulative-final-107`/E2E/metrics/manifest/reviewer-green-records 与完整修复 diff 和当前代码，不只看回执。
- 环境：原 DU05 `.venv\Scripts\python.exe` 绝对路径、cwd/PYTHONPATH 本树；`web/node_modules` 从固定 Developer 锁一致副本本地 robocopy，无新装/lock 修改；未读 `.env`/旧 Key/私有媒体，未调用付费 Provider/ASR，未碰 18004/陌生进程。E2E 端口仅 15909/18909/19909，启动前/后 0 listener、`reuseExistingServer=false`。无 push/PR/merge/产品/正式测试/旧证据修改。

## 原发现关闭证据

### 1. DU08-SPEED01 — Closed

- **修复审查**：`server/timeline.py:1294–1304` 删除统一 `old_rate=clip.playback_rate`，在循环内每个 `item` 保存 `item_old_rate=item.playback_rate`，用 `retime_effects(item.effects, item_old_rate, new_rate)` 后再设 `item.playback_rate=new_rate`。每个对象按自身旧→新速率重定时。
- **原反例原样复跑**：复制到 R2 证据目录的 R1 `test_review_du08_speed.py::test_review_du08_speed_current_then_linked_keeps_audio_own_old_rate_retime`，`original-01.log/XML` **3 passed，6.86s** 之一；`original-records/speed-diverged-current-then-linked.json`：current 2x 后 audio rate1/dur4s/fade1s；随后 linked 1x：audio rate1/dur4s/fade仍 `{start_us:1,000,000,duration_us:1,000,000}`（原错误2s/2s已消除）。
- **独立扩展探针** `test_review_r2_extra_du08.py::test_r2_speed_each_item_own_old_rate_volume_keyframes_source_cue_and_current`（`extra-02.log/XML`；`r2-extra-records-02/r2-speed-per-item-own-clock.json`）：
  - 4s 视频+原声：video 有 fade_in(1s) 与 rotate 曲线 [0,2s,4s] smoothstep；audio 有 fade_in(1s,1s) 与 volume 关键帧 [0:1, 2s:0.5 smoothstep, 4s:1]；另有独立字幕。
  - 先 video `2x current`：video rate2/dur2s，rotate times 0,1,2；audio rate1/dur4s，fade1s 与 volume 关键帧 0,2,4 不变；独立字幕不变；audio 未被加 `playback_rate` 保护。
  - 再通过真实 `_prepare_candidate` 对带源字幕的 Timeline 应用 video `0.5x linked`：
    - video 自身 old2→new0.5 倍率×4：rate `1/2`、dur `8,000,000`、fade dur `2,000,000`、rotate times `[0,4,8]s`、values `[0,90,180]`、interpolations 均保持 `smoothstep`；
    - audio 自身 old1→new0.5 倍率×2：rate `1/2`、dur `8,000,000`、fade `{start:2,000,000,duration:2,000,000}`、volume times `[0,4,8]s`、values `[1.0,0.5,1.0]`、interpolations `[linear,smoothstep,linear]` 全保留；
    - 源字幕按新0.5x映射 rate `1/2`、timeline_start `1,000,000`、dur `2,000,000`、source区间 `0.5–1.5s` 不变、linked group保持；独立字幕仍 rate1、1s/1s 不动。
  - 证明视频/源字幕/音频各按自身时钟映射；current/linked 语义与保护无回退。
- **状态**：已关闭。

### 2. DU08-AGENT01 — Closed

- **修复审查**：`server/timeline.py:106–107` `_clip_field("playback_rate")` 返回 `clip.playback_rate.model_dump(mode="json")`，故冲突 old/new 与 `_value_digest` 均为 JSON 安全字典。
- **原反例原样复跑**：`test_review_du08_protection.py::test_review_du08_agent_protected_playback_rate_returns_exact_conflict_not_internal_error` 在 `original-01` 通过；`original-records/agent-protected-playback-rate-conflict.json` Job `status=waiting_approval`、`error_code=null`，冲突含 `(clip_id,duration_us)` 与 `(clip_id,playback_rate)`。
- **独立扩展探针** `test_review_r2_extra_du08.py::test_r2_agent_exact_playback_rate_conflicts_digests_grants_single_commit_audio_unchanged_and_json_safety`（`extra-02` 通过；`r2-agent-exact-conflicts-grants-json-safe.json`）：
  - 真实 loopback Agent 对手动保护 playback_rate 的视频提案 `2x→1x current` 得 `waiting_approval`；精确冲突仅2项：`duration_us old=2,000,000,new=4,000,000`，`old_digest/new_digest` 与 `sha256(_json_dumps({"value": old/new}))` 实算一致；`playback_rate old={"num":2,"den":1},new={"num":1,"den":1}`（JSON 字典），old/new digest 与实算一致（`old b3e503...`、`new 4858f9...`）。
  - 错误 scope：缺 duration（仅 playback_rate）、缺 rate（仅 duration_us）、多 grants（多余 transition）、错 clip（audio clip）均返回 **409 `authorization_scope_mismatch`**；尝试前后 timeline revision=4、project revision=7、authorization/consumption 文档计数均0，无部分授权。
  - 正确 exact grants：HTTP **201**，Job `succeeded`，timeline revision **4→5**、project revision **7→8**；video rate1/dur4s；audio仍 rate1/dur4s且 `effects` 与批准前完全一致（fade/volume keyframes不变）；authorization 文档2条、consumption 2条，properties 精确 `{duration_us,playback_rate}`。
  - 同幂等键重放：HTTP **200 `created=false`**，revision 不再推进、consumption 仍2（单次）。
  - 其它保护字段 JSON-safe 审计：对当前Timeline全部 clips 的59个 clip 级 `PROTECTED_PROPERTIES` 加全局 `audio_master_policy` 共 **119** 个字段逐一调用 `_clip_field`/`json.dumps(...,allow_nan=False)`/`_value_digest` 均无异常；并复跑原 R1 `test_review_du08_protection60_manual_playback_z_order_effective_agent_approval`（`extra-protect-01`，**1 passed，13.40s**）确认 effective rotate/color、z_order Agent审批仍通过。
- **状态**：已关闭。

### 3. DU08-BOUND01 — Closed

- **修复审查**：`server/timeline_models.py:381–386` `SetPlaybackRateCommand.supported_rate` 改为精确整数比较 `if 4 * num < den or num > 4 * den: raise`。
- **原反例原样复跑**：`test_review_du08_rate_boundary_uses_exact_rational_not_float` 在 `original-01` 通过；`original-records/speed-rational-boundary.json`：大整数 `(4*10^20+1)/10^20` 与 `10^20/(4*10^20+1)` 均 `accepted=false`。
- **独立扩展探针** `test_review_r2_extra_du08.py::test_r2_rate_exact_integer_bounds_model_and_api`（`extra-02` 通过；`r2-rate-exact-integer-bounds.json`）：
  - Model 接受精确 `4/1`、`1/4` 及 `10^20` 放大的精确4、1/4、略内侧值；拒绝 `(4*scale+1)/scale`、`scale/(4*scale+1)`、`5/1`、`1/5`；`TimelineCommandRequest` schema 同样拒绝大整数越界。
  - 真实 API：video 2s → `4/1 current` 成功 rate `4/1`、duration `500,000`；再 `1/4 current` 成功 rate `1/4`、duration `8,000,000`；随后4个越界请求全部 **422**，timeline revision 保持4不变；`/api/effects` `playback_rate.minimum=0.25,max=4.0` 不变。
- **状态**：已关闭。

## 实际独立运行总览

| 检查 | Reviewer 实际结果 | 原始证据 |
| --- | --- | --- |
| 原 R1 三个反例（文件/内容未改复制） | **3 passed，6.86s** | `original-01.log/XML`、`original-records/`、`original-r1-snapshot.json` |
| 新正式 2 项（精确边界 + current/linked分歧与Agent审批） | **2 passed，4.42s** | `new-formal-01.log/XML` |
| DU08 正式 8 项全量（真实 FFmpeg/API/loopback） | **8 passed，44.01s** | `du08-r2-01.log/XML` |
| R030 strict 5 + R031 selected 5（旧raw/canonical、ducking registry、override授权、linear AAC copy、旧raw frozen篡改） | **10 passed，58.26s** | `regression-01.log/XML` |
| Reviewer R2 独立扩展探针（per-item时钟/Agent精确授权/BOUND API） | **3 passed，7.22s**（首跑 `extra-01` 仅 Reviewer 审计循环误把全局 `audio_master_policy` 当 clip 字段，已保留日志并修正） | `extra-02.log/XML`、`r2-extra-records-02/` |
| 原 R1 保护/effective/z_order 回归 | **1 passed，13.40s** | `extra-protect-01.log/XML` |
| 官方 DU08 E2E（15909/18909/19909，reuse=false） | **1 passed，38.9s（test 15.0s）**；端口前后0 | `e2e-du08-r2-01.log`、`runtime/review-r2-20261216/e2e-du08-r2-01/` |
| 独立 E2E 媒体/截图审计 | 通过 | `du08-media-audit-r2.json`、`du08-media-audit-r2.log` |
| OpenAPI / docs | paths=31一致；54/62/14DU/1039链接通过 | `openapi-check-01.log`、`docs-check-01.log` |
| Web / contracts | 相对 `46646c2` diff 为空；**未重跑 Web 107 全量**（共享前端/契约无变化，明确未运行） | `git diff --name-only 46646c2 HEAD -- web contracts` 空 |

## 独立媒体/截图结论

- 官方 DU08 E2E R2 自跑产物（`du08-media-audit-r2.json`）：preview/final 均 **105 帧/3.500000s**，640×360/1280×720 H.264 yuv420p；各 **168,000** AAC 48k 立体声样本、166包、首 pts -1024/首 skip1024、末 pts 167936/末 discard960、连续1024、中间无裁剪；preview/final 全长 PCM 最大差 **0.0**。preview SHA `eb0fdd4c...`、final SHA `38129ca6...`（与 metrics 及历史确定性值一致）。
- 像素实采：preview/final t0.5 背景/PIP外红 `[252,0,0]`、PIP中心蓝 `[0,0,254]`；t1.0 旧PIP区红 `[252,0,0]`；t2.0 背景及旧区绿 `[0,126,0]`；timeline V1/V2 相邻、z `[0,1]`、V2 4效果 transform/rotate/color/blur、rotate关键帧中点在500,000us、rate2x、duration3,500,000、blue原声muted。
- 截图 `runtime/review-r2-20261216/e2e-du08-r2-01/du08-editor.png` SHA `fd05300efc69cce4b85d3bdc2e7a5892b2d6471a5a0fb0036f3139f196dd95b4`、100,674B、1280×800；Reviewer 已实际打开查看：V1/V2 相邻行均可见、V2行高≥50px、顶栏「渲染预览」、界面正常。

## 逐项范围与回归确认

- `46646c2..a047fbd` 修复仅3个源码/测试文件+架构文档；其余 DU08 已通过范围（五转场、全部预设/动态效果、透明PIP/多层/音轨选择、旧raw/off、60/60000保护、GUI）未改产品实现，其原固定证据只读保留；本次改动涉及的保护/变速/边界均通过原反例、新正式2项、DU08正式8项及独立扩展验证。
- R030 strict 5与R031 selected 5通过，精确PCM/AAC与许可/旧raw路径未回退；DSP模块及正式测试零差异。

## 未运行/限制

- 未重跑 Web 107（`web/contracts` diff 为空，明确未运行）；未跑 DSP245/正式DSP tests/全仓根/其它E2E；未做真实人耳/HC08、真实 Qwen/ASR/付费 Provider、真实服务器/POSIX/UNC/跨账号、真实2h/盘满、断电/全播放器。不签 HC08/听感/真实 provider/服务器/第三阶段。
- Reviewer 首跑 `extra-01` 仅审计循环把全局 `audio_master_policy` 当 clip 属性导致 AttributeError；已保留日志、按真实全局投影 `_audio_master_scope` 修正并重跑 `extra-02` 3 passed。无产品/正式测试/旧证据被修改。
