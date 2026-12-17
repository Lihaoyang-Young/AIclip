# DU-07 R030 音频衔接产品最短切片 Developer 证据（2026-12-16）

**仅 R030 内部模块→产品最短纵向切片 Developer 证据；未独立 Reviewer 复核，
不自签 DU07 / R031 / 完整 AT030 / HC-07。** R031 自动避让、归一化产品接入和
用户授权未启用；DSP 两模块及正式 DSP tests 未改动（与进入树逐字节相同）。

## 固定对象 / 范围

- 产品 worktree：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-du07-product-20261216`
- 分支：`feat/phase3-du07-product-20261216`；进入/父基线
  `5f58158994168940088fed0fa3b079d158c26c20`（合并 `cfb3862`，DU06 父 `4222cb6`/
  产品 `db0c88f`，DSP 父 `171c9ad`/产品 `163a503`）。
- **最终固定产品/测试 SHA：`b795f981b4bfaabf66132a4c2a4c0d72882c16c1`**。
- D1 文档提交：`7b5d93183264e758631fbbd1a9e1e1041ed8ee6a`（实现/首红之前冻结）。
- 改动范围：`server/timeline.py`（能力/边界/保护投影）、`server/timeline_render.py`
  （逐样本音频 fade、全时间线音频补齐、效果说明）、`server/agent.py`（工具说明）；
  前端音频控制/即时预览/渲染预览标签与 CSS；新测试 `tests/p3/test_du07.py`、
  `web/src/components/TimelineEditor.du07.test.tsx`、`web/e2e/du07.spec.ts`、补充
  `web/src/effects.test.ts`；本证据目录。未改共享 storage/DU09/其他 DU 现场，
  未改 Registry/OpenAPI Schema 字段、未新增命令类型或数据库表、未安装依赖、未 push/PR/合并。

## 需求/实现映射

| 需求 | 实际实现 | 实际验证 |
| --- | --- | --- |
| 音频淡入/淡出 | 复用 `du06.1` 现有 `fade_in`/`fade_out(start_us,duration_us)` 到 audio 轨；Renderer `aeval` 按本地 `t` 逐样本乘 `clip.volume * volume.gain(t) * fade_in * fade_out`，再保留旧 `fade_map` 视频转场原声 `afade` 与总线 limiter/AAC；GUI 片段首尾秒输入，0 移除效果；即时预览 WebAudio 使用同一公式 | `test_du07_audio_fades_real_pcm_formula...` 48k stereo PCM 逐样本误差 `<6e-5`，起点/中点/平台/尾部/结束；E2E GUI 淡入实测 |
| 相邻音频交叉淡化 | 无新 Schema：GUI 同批 `move_clip(current)`（仅首尾相接时）＋A `fade_out`/B `fade_in` 稀疏显式重叠；已有精确重叠直接加互补 fade。冻结线性互补权重 `A*(1-u)+B*u` | API 真实 440/880 Hz 混合导出在重叠 1.57/1.75/1.93s 权重分别近 `0.86/0.14`、`0.5/0.5`、`0.14/0.86`；接缝 RMS 非静音，结束后旧源消失；整批一次 undo/redo |
| J-Cut / L-Cut | 复用现有 `move_clip`/`trim_clip` 的 `link_mode=current`：J 仅提前关联原声，L 仅扩原声 `source_out` 到 Asset 可剪源尾；视频/字幕/源字幕不被修改，源越界拒绝整批 | 产品测试 J-Cut 1.5s 原声先入但 1.75s 画面仍 red、2.15s 才 blue、VTT 不变；L-Cut 原声延到 2.5s、源越界 `3.2s` 422 `source_out_of_range` 无 revision/doc 写；E2E GUI 同时操作 L/J 后视频/字幕时间不变 |
| 音量关键帧/静音/多轨/过载/tail | 保留静态×关键帧；静音/volume=0 不贡献音频；`_mux` 在 `amix` 后补 `apad` 到 Timeline 总样本长度再 `alimiter=0.95`；loop 先重选源再整 Clip 本地时间施加一次 fade | 48k stereo/44.1k mono 混合、loop 0.25/0.5/0.75/1.0 envelope 精确；两轨全静音 `<1e-4`；两 0.8 波形重叠 peak `0.80<peak<=1.0` 且 RMS>0.3；PCM/AAC 192k 48k stereo 解码正常 |
| GUI / 预览 / 导出 | `TimelineEditor` 音频片段面板新增淡入秒/淡出秒/保存、交叉淡化秒/与下一段交叉淡化（禁用无下一段、严格边界校验、确认说明）；现有当前轨位置/裁切完成 J/L 并加提示；即时预览公式含 fade；音频 fade 触发“渲染预览”入口；低清预览与正式导出同一 `_render` | Web `npm run check`：typecheck/vitest 95 passed/build；E2E 真实端口 15673/18602/19691 通过，低清 640×360/150帧与正式 1280×720/150帧各5.000s；解码音频公共部分完全相同 `max_abs=0.0`、RMS 一致，撤销仅回退交叉淡化批次 |
| 保护/授权/undo/CAS/回滚 | 手动 fade 自动进入既有 `PROTECTED_PROPERTIES`；音频 `audio_gain_policy` 增加 `audio_fades`，检测静态 volume/gain ↔ fade 的物理等价绕过、未保护另一 fade 绕过；Agent 统一工具允许提案但受精确单次授权消费；整批候选验证/事务/CAS/undo/redo 不变 | Agent 用例：手改 volume 后 Agent fade 仅冲突 `audio_gain_policy`，批准单次消费成功、undo/redo；手改 fade 后 Agent 改静态 volume 仅冲突 policy；直接改受保护 fade 只冲突 exact `effects.fade_in.duration_us`；改另一未保护 fade 冲突 policy；坏第二 fade 整批无写入；锁定音频 move+fade 批次 409 `clip_locked` 无部分写；`test_du06_boundaries` 旧保护语义通过 |

## 失败与首红保留（未删除/放宽原断言）

- `red-01.log`：pytest basetemp 父目录不存在，setup 6 errors（非功能首红）。
- **`red-02.log/xml`**：首次真实产品首红 **5 failed / 1 passed**。音频 fade 一揽子
  返回 422 `effect_track_mismatch`；J/L 已由现有 current move/trim 工作，保留为回归。
- `green-01`：实现后 3 failed（测试期望处发现真实问题：交叉淡化移轨后音轨只到3.5s而
  时间线4s；`_mux` 增加全时间线 `apad` 修真实尾长；其余为测试在正弦零点采样和测试保护
  字段预期）。该日志保留。
- `green-02`：剩余1测试把 `duration_us=10` 误当作 Schema 拒绝（实际是 clip 边界
  `invalid_fade` API 拒绝）；改为 Schema 类型无效样例后 `green-03` **6 passed**。
- `web-targeted-01`：2 failed 为测试内重复 render 未 cleanup；测试清理后 `web-targeted-02` 23 passed。
- `web-check-01`：1 failed 为新单测误把 volume 静态 gain 与 keyframe 叠加（DU06既有语义
  keyframes 覆盖静态 gain，实际产品测试用 Clip.volume）；修正单测期望后 `web-check-02`
  **17 files / 95 tests passed + typecheck/build**。
- `e2e-01.log`：E2E真实截图/流程走到比较断言，失败仅因测试把解码样本数差478误当振幅差；
  复核公共 PCM 最大振幅差为 0.0；修正度量后 `e2e-02` 通过，`e2e-03` 固化并输出 metrics。
- `impacted-01`：冻结前定向 34 passed。**最终 `final-backend-01`**：66 passed（见下）。

## 最终固定 SHA 运行

产品/测试 SHA：`b795f981b4bfaabf66132a4c2a4c0d72882c16c1`（`product-commit.txt`）。

- **后端累计 `final-backend-01.log/xml`：66 passed，156.14s**：
  test_du07 6；test_du06 11；test_du06_media 12；test_du06_contract 12；
  test_du06_boundaries 4；test_du06_recovery 1；test_du04_contract_fixes 6；
  test_du05_contract 3；test_du05_boundaries 5；test_du05 6。
- **Web `web-check-02.log`：typecheck 通过，17 test files / 95 tests passed，`vite build` 通过**。
- **E2E `e2e-03.log`：1 passed，31.8s（test 11.3s），真实 ports 15673/18602/19691**。
  产物：`du07-preview.mp4`（640×360 H264/yuv420p/150帧/5.000s/AAC 48k stereo）、
  `du07-final.mp4`（1280×720/150帧/5.000s/AAC 48k stereo），`du07-editor.png`，
  `du07-audio-metrics.json`。E2E 验证 start fade RMS `0.0326` < middle `0.3535`，
  end tail RMS 0；preview/final解码公共 PCM 最大差 0.0，文件 SHA 见 manifest。
- `openapi-check-01.log`：`scripts/export_openapi.py --check` OK（paths=29，未新增/漂移 Schema）。
- `docs-check-01.log`：固定候选下 `scripts/check_phase3.py` 通过（本地 Tag/历史 blob/
  需求/DU/活动文档链接）。
- 真实媒体/证据清单：`media-manifest.json`、`backend-runtime-media-hashes.json`；
  最终 E2E 4 文件 + 后端合成媒体 173 文件 / 14,443,428 B 全部在 gitignored `runtime/`，
  未提交大媒体/私有视频/长 Base64/秘密。DSP 两模块及4个正式DSP测试相对进入树无差异；
  独立 DSP R3 的245/2skip证据继承不复跑。

## 未运行/限制

- 未执行独立 Reviewer；未签 DU07/AT030/AT031/HC07。E2E 使用显式 loopback Provider 仅工程测试，
  非真实 qwen3.8-omni-flash/付费 ASR 验收；未读旧 `.env`/Key/私有媒体，无公网/push/合并。
- **未进行人类试听**；生成的预览/正式媒体仅测量，听感/创作质量待 HC07。
- 线性交叉淡化非 equal-power；不宣称任意不相关素材无响度凹陷；总线 `alimiter=0.95`
  sample limiter 非 true-peak/编码后绝对保证；AAC 192k 真实解码峰值/样本已测，未做所有播放器/硬件。
- 未做 R031 ducking/归一化/产品单次授权接入；未跑完整仓所有测试、Windows 外/POSIX、
  main 2d94641 的 DU09/workspace 最新合并兼容；未重跑 DSP 245（继承未改文件 R3证据）。
- 未生成真实语音/音乐听音样本，仅合成音频/画面向量；未启用真实外部 Provider。

## 主会话后续

请安排独立 Reviewer 对固定产品 `b795f981b4bfaabf66132a4c2a4c0d72882c16c1` 与本证据 HEAD
复核 R030 UI/API/真实预览导出/保护/边界；主会话后续才做 R031 与产品整合/HC。当前为本
R030 最短可用切片 Developer 交付，不自签通过。
