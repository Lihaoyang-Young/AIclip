# DU-07 R030 产品最短切片 D1（实现前冻结）

日期：2026-12-16；产品 worktree `AIclip-du07-product-20261216`，分支
`feat/phase3-du07-product-20261216`，进入 SHA
`5f58158994168940088fed0fa3b079d158c26c20`（产品合并 `cfb3862`，DU06 父 `4222cb6` /
产品 `db0c88f`，DSP 父 `171c9ad` / 产品 `163a503`）。

## 1. 范围/需求映射/非目标

- 本轮只做 **P3-R030 / P3-AT030** 的音频衔接最短纵向产品切片（GUI→统一命令/保护/
  history/CAS→冻结 IR→真实 FFmpeg 低清预览/正式导出）。
- **R031 不做**：不启用 `audio_dsp.normalize_audio`、不限幅归一化、不新增 ducking/master
  normalization/用户音量自动改写、不增加付费模型/ASR/Provider 调用。现有静态/关键帧
  音量、`alimiter=0.95` 和原声/音乐轨保持不变；DSP 独立模块两文件及正式 DSP tests 不改。
- 不以本切片宣称 DU07/AT030/AT031/HC07 通过；R031、独立 Reviewer、人类听感/创作质量、
  DU05/06全部产品回归、main 2d94641 的 DU09/workspace 快照兼容不在本轮签核内。
- 复用现有 `Effect` Registry `du06.1` 的 `fade_in`/`fade_out`（`start_us`/`duration_us`）
  与 `volume(gain,keyframes)`，复用 `TimelineService` 统一命令批次、CAS、幂等、
  undo/redo、保护与单次授权，不新增平行状态表/字段/命令类型/Registry 版本；
  不修改 OpenAPI/Schema/生成 TS（因无 Schema 字段变化）。现有正式契约测试回归保持。

## 2. 实际调用链

- GUI：`web/src/components/TimelineEditor.tsx` 音频片段面板设置音量、静音、淡入/淡出，
  对相邻同轨音频生成一个交叉淡化批次；J/L 使用现有“仅编辑当前轨”规则与位置/源区间
  裁切。请求统一走 `POST /api/projects/{id}/command-previews`（必要时预检）及
  `POST /api/projects/{id}/commands`，写入 `expected_revision`/幂等键。
- `server/timeline.py` `_prepare_candidate`→`_apply`/`_effect`/`_move`/`_trim` 在深拷贝
  候选上整批验证；失败不写 revision/history；成功同事务写 Timeline、命令历史、撤销/重做
  和项目 revision CAS。保护/Agent 授权路径在 `_prepare_candidate` 计算冲突，
  `_verify_and_consume_authorizations` 单次消费精确 field digest。
- 预览：`TimelinePreview` 对活动音频元素按局部播放时间采样静音/静态音量/动态 gain/
  淡入淡出并叠加多轨；出现音频淡化时标明可请求 `RenderedPreview`（640×360 真实 FFmpeg
  低清任务），即时 WebAudio 为近似预览，不冒充逐样本导出。`PreviewService` 冻结输入
  哈希/revision/Registry/DSP 后调用同一 `TimelineRenderer._render`。
- 导出：`TimelineRenderer._render`→`_audio`→`_mux`，真实 FFmpeg 解码/重采样/声道处理，
  逐样本 aeval 施加静态音量×动态 gain×音频 fade，再由 `adelay` 绝对样本定位、
  `amix normalize=0` 多轨相加、`alimiter=0.95`、AAC 192k；正式 Artifact 完整解码/校验
  后不可变发布；失败保留旧成功输出/历史。
- J/L：`move_clip`/`trim_clip` 的 `link_mode="current"` 只修改目标音频 Clip
  （`_linked` 返回单元素），不写视频/字幕/源字幕时间；资产源区间与声明的
  `source_in/source_out` 必须仍在 Asset 可剪范围内，超过源尾拒绝，不靠 pad 伪造原声。

## 3. 冻结语义（可测）

### 3.1 音轨/效果能力与公式

- `video` 轨允许 `transform`、`fade_in`、`fade_out`；`audio` 轨允许
  `volume`、`fade_in`、`fade_out`；`subtitle` 轨不允许 Effect。沿用
  `effect_track_mismatch` 拒绝错轨（Audio 上 transform、Video 上 volume、字幕上效果）。
- 统一有效幅度（本地播放时间 `t`，秒；音频在目标 48 kHz 的样本时刻 `t=i/48000`）：
  `muted ? 0 : clip.volume * volume.gain(t) * fade_in(t) * fade_out(t) * upstream_video_fade(t)`。
  现有视频转场沿 `fade_map` 对联动原声的旧淡化继续保留并相乘，不删除/替换；现有
  `volume` 关键帧 linear/hold/smoothstep、0..4 界与静态 `Clip.volume` 0..4 不变。
- `fade_in`：`u=clamp((t-start_us/1e6)/(duration_us/1e6),0,1)`，系数为 `u`
  （区间前 0，区间内线性 0→1，之后 1）。
- `fade_out`：同式 `u`，系数为 `1-u`（区间前 1，区间内线性 1→0，之后 0）。
  二者可同时存在并按乘积；同一 Registry 每 Clip 最多一个实例。视频 fade 保持原语义。
- 严格边界：`fade_*` 必须满足 `start_us>=0`、`duration_us>0`、`start_us+duration_us <=
  clip.duration_us`；音频还要求 `duration_us * audio_sample_rate >= 1_000_000`（至少覆盖
  一个采样间隔，不做静默夹短）。越界/不足/未知参数/bool 按现有 422 Schema/`invalid_fade`
  拒绝整批，旧 revision 不变。裁切与已有 fade 相交沿用 DU06 拒绝并提示先同批移除/
  调整 fade；不悄悄缩放。
- `loop` 音频先重复选中源区间，再在整个 Clip 本地时钟施加一次 fade/关键帧（不每循环
  重置），`apad/atrim` 在效果前统一到 Clip 目标样本数（现有 `_audio` 顺序保持）。
- `muted=true` 或 `clip.volume==0` 不贡献音频（含淡入淡出后的零/静音）；多轨空白保持
  静音；不因其他轨有 fade 改变轨道时长或自动生成声音。

### 3.2 相邻音频交叉淡化（组合现有原语，无新关系表）

- 交叉淡化由**同一命令批次**表达：两个同轨相邻音频片段 A→B 发生长度 `D` 的显式重叠，
  A 设置 `fade_out{start_us=A.duration_us-D,duration_us=D}`，B 设置
  `fade_in{start_us=0,duration_us=D}`。重叠区间内
  `out=A*(1-u)`、`in=B*u`，`u=(t-B.timeline_start)/D`；区段起点 B 权重 0、终点 A 权重 0，
  中间线性互补（等幅线性，**不是 equal-power**）。外部多轨仍相加；峰值由现有总线 limiter
  约束，不承诺任意素材不衰减。
- GUI 仅对当前音频轨紧邻的下一 Clip 生成；要求 `0 < D < min(A.duration_us,B.duration_us)`
  （整数微秒取整后严格满足），至少一个采样间隔。若二者原本首尾相接，批次含
  `move_clip(B,timeline_start=B.start-D,link_mode="current")`；若已由先前显式操作形成
  恰好等于 `D` 的重叠（例如视频交叉溶解经 linked 移动的联动原声），不重复移动，仅加
  互补 fade。其它非相邻/已重叠长度不等于输入/跨越中间片段/越界由 GUI 拒绝或服务端
  Schema 整批拒绝。
- 视频、字幕及 B 的 video linked Clip 不随音频 `current` 移动；其他轨不受影响。现有音乐
  可 loop，不把 loop 标识跨轨复制。撤销恢复整个批次（位移和两端 fade）。
- 线性 mid 对相同同相信号归一化权重和为 0.5+0.5=1、和为常规满幅；不宣称对不相关素材
  提供等功率响度。

### 3.3 J-Cut / L-Cut（现有 current move/trim）

- **J-Cut**：后续原声在画面之前进入。选中对应原声 Clip，用
  `move_clip(link_mode="current")` 提前 `timeline_start`（非负）；`source_in/source_out`
  不变，video/subtitle/源字幕的 `timeline_start` 不变。重叠的先前音频仍按轨道相加。
- **L-Cut**：前段原声音尾晚于其画面结束。选中原声 Clip，用
  `trim_clip(link_mode="current", source_out=...)` 在其 Asset 可剪源范围内延长音频；
  `duration_us` 按既有整数映射更新，video/subtitle 不变；超过源范围 `source_out_of_range`
  整批拒绝，不能把不存在源音 `apad` 伪造成功。源入点裁切也沿用该规则。
- 保留 `linked_group_id` 关系：后续以 `linked` 移动该组仍整体平移、保留已产生的音画
  偏移；`current` 仅编辑目标音频，不暗改画面或字幕。跨组/多轨由上述可见操作表达。

### 3.4 GUI 最小控制

- `TimelineEditor` 音频面板增加：淡入秒、淡出秒（片段首尾，输入 0 移除对应效果；保存时
  同批 set/remove fade_in/out；选择片段/冲突草稿恢复初值）；交叉淡化秒及“应用交叉
  淡化”按钮（仅紧邻同轨下一段可用，显示将下移的音频/总时长变化；提交前确认，使用一个
  commands 批次）；音频位置/源区间继续通过现有“仅编辑当前轨”完成 J/L，并给出明确提示。
- 不新建页面/路由/框架；冲突 409 保留现有草稿并对新字段同样保留；失败提示无路径/秘密。

### 3.5 预览一致性与验收测量

- 即时预览：按前述同一增益公式在活动音频元素（含重叠双元素）应用 WebAudio gain；
  没有 WebAudio 时按现有受限近似并提示。fade/volume 关键帧/重叠均标明近似；提供/
  自动显示真实低清 FFmpeg 渲染预览入口（同 `_render`），低清产物不冒充正式 Artifact。
- 导出与低清预览由同一渲染器执行音频效果、绝对样本定位、混音、限幅与 AAC 编码；
  真实解码 PCM/AAC 测开始/中/末/接缝/重叠内线性权重/静音/单声道/立体声/混合采样率/
  原声+音乐；测峰值不过载（总线 sample limiter ≤0.95 的 PCM 目标，AAC 编码后允许
  合理编解码偏差但不得削波越界）、RMS/频率幅度、精确预期样本/时长；字幕 VTT 时序和
  视频帧不漂移。
- 保留并运行受影响 DU04–DU06 工程测试/深 preview/render；E2E GUI 真实端口优先
  15673/18602/19691 先查占用、不碰 18004/陌生进程；生成真实听音样例/媒体 hash 于
  runtime，注明**未人类试听**，不冒充听感/HC通过。

## 4. 保护、Agent、授权、回滚与迁移

- 手动批次修改的 `effects.fade_in.*`/`effects.fade_out.*`/`volume`/位置等按现有
  `PROTECTED_PROPERTIES` 自动保护；`audio_gain_policy` 对音频 Clip 纳入 `audio_fades`，
  并检测物理等价绕过：手动保护静态 volume/gain ↔ Agent 改音频 fade，或手动保护 fade ↔
  Agent 改静态 volume/gain 或未保护的另一 fade，均产生精确 `audio_gain_policy` 冲突
  （直接改同一已保护字段仍保留既有逐字段冲突）。Video `visual_opacity_policy` 与
  linked video transition 的旧语义保持不变。
- Agent allowlist/统一工具不变（已支持 set_effect/remove_effect/move/trim）；prompt 补充
  音频 fade/交叉淡化/J-L说明。未获单次精确授权不改用户手改音量/fade/位置；授权仍按
  clip+property+old/new digest、candidate fingerprint 精确一次消费。R031 自动归一化/
  ducking不启用，不因全局总线 limiter 而绕过保护。
- 无效/失败批次（错轨、fade 越界、源越界、锁定、CAS/idempotency/保护冲突）整批回滚，
  revision/history/原片/上次成功输出保持；undo/redo 对批次保持原子并可恢复。
- 有效样例：audio fade_in/out inside clip；video fade沿用；相邻音频 batch 交叉淡化；
  current J/L；legacy volume+new fade 叠加。
- 无效样例：audio transform / video volume / subtitle fade；fade duration 0/负/bool/浮点/
  跨 clip 尾/不足一采样；交叉淡化 D=0 或 >=任一端时长；move 到负时间/trim 超源范围；
  锁定目标；未授权 Agent 手改保护；坏 CAS/重复幂等键。

## 5. 证据与检查顺序

先提交本 D1，再写/运行 `tests/p3/test_du07.py` 与前端 DU07 单测得到首红并保留；随后最小
实现，先定向红转绿，再在冻结产品 SHA 上一次有界累计：DU07新测试、受影响 DU04/05/06
产品测试（含 `test_du06_media.py`、`test_du06_contract.py`、`test_du06_boundaries.py` 与
深 preview/render smoke，按实际修改选择）、`web npm check/build`、最小真实 E2E。独立
模块245不重跑；若 DSP 文件未改只核 SHA/入口不冒称重跑。证据落此目录及 runtime，不同
媒体/秘密/base64不入库。未独立 Reviewer 前不自签 DU07/AT/HC。

## 实现前/实现中补充冻结（不改变门槛）

- 音频 mux 在 `amix normalize=0` 后、总线 `alimiter=0.95` 前补
  `apad=whole_len=total_samples,atrim=end_sample=total_samples`：短于时间线/黑场/静音尾的
  音频末混音补齐到整个 Timeline 采样长度，避免 J/L/交叉淡化移动后 AAC 轨道提前结束；
  不改变视频帧、VTT 或已有 `alimiter`。原声/音乐视频尾音和黑场回归仍须通过。
- 音频 `fade_in`/`fade_out` 的单个区间边界各自校验；两个 fade 可在同片段重叠并按乘积，
  不额外禁止；GUI 的淡入/淡出按钮分别锚定片段首尾。
- `audio_gain_policy` 仅对 audio Clip 增加 `audio_fades` 投影（旧字段保留），因此无
  OpenAPI/TS Schema 字段变化；`REGISTRY_VERSION`/`PROTOCOL` 版本仍为 `du06.1`。
- 文本/媒体证据仅存此新目录/root ignored runtime，不嵌入大媒体/base64。
