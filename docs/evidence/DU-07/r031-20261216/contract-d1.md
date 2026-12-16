# DU-07 R031（自动避让与响度归一化）D1 最小接入技术契约

日期：2026-12-16  
状态：**D1 可行性/最小契约冻结候选，等待主会话技术核对后另行实现；不是 R031、AT031、DU-07、HC-07 或独立 Reviewer 通过。**  
范围：本轮只新增本契约及 `probes/` 下两个独立合成探测脚本、唯一名原始日志/JSON。未改生产代码、正式 tests、Schema/OpenAPI、前端、SQLite DDL、DSP 两模块及 4 份正式 DSP tests；未调用付费 Provider、读取 Key/私有媒体、访问 18004/公网、push/PR/合并或操作 DU-09。

隔离工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-du07-r031-20261216`，分支 `feat/phase3-du07-r031-20261216`，从 R030 R2 固定证据 HEAD `4683d900238948679f4f389b66836c7c470535bf`（产品 `efe004b1a40784d2ba1a286c524f53febe8c69ca`）创建；原 R030/Reviewer/DSP/DU06/DU09 现场只读。R030 R2 证据 `2103d56cb42a98ca62383c1dc6804473baa40a78` 只关闭 R030 切片，不能替代 R031。

已实际读取（不是只读旧摘要）：`AGENTS.md`、`docs/PROJECT_PLAN.md`、`docs/ROADMAP.md`、`tasks/DU-07.md`、`docs/PRD.md` R031/相关条目、`docs/ACCEPTANCE.md` P3-AT031 与 G-01～G-08、`docs/ARCHITECTURE.md`、`docs/RTM.md`、`docs/DECISIONS.md`、`docs/OPEN_QUESTIONS.md`、`docs/UI_DESIGN.md`、`docs/evidence/RECOVERY_20261216.md`（主 archive），以及真实代码 `server/timeline_models.py`、`server/effects.py`、`server/timeline.py`、`server/agent.py`、`server/models.py`、`server/app.py`、`server/preview.py`、`server/timeline_render.py`、`server/artifacts.py`、`server/jobs.py`、`server/worker.py`、`server/audio_dsp.py`、`server/audio_dsp_mux.py`、当前 R030/R031 相关前端与测试，以及已独立通过的 DSP 契约/证据 `docs/evidence/DU-07/dsp-review-fixes-20261216/contract-v2.md`、`docs/evidence/DU-07/dsp-r2-fixes-20261216/contract-r2.md`、`docs/evidence/DU-07/normalization-probe/summary.md`、`docs/evidence/DU-07/normalization-review/summary.md`、`docs/evidence/DU-07/preflight/contract-proposal.md`。

---

## 1. 需求/用例映射与当前事实

### 1.1 需求、验收与 D1 映射

| 需求/验收 | 正式要求 | 本 D1 的唯一落点 | 未来验证要点 |
| --- | --- | --- | --- |
| P3-R031 / P3-AT031 | 背景音乐对白避让、音量归一化，阈值与目标参数可追溯，保留用户手改属性；含对白和间隙样例测音乐包络；归一化后响度在登记容差；用户保护音量未经许可不改 | §2.1 music Clip Effect `ducking@1` + 原声轨处理后包络侧链；§2.2 最终完整混音后 `NormalizationConfig` DSP；§2.3 保护/单次授权；§3 流程；§4 字段；§5 测量；§6 量化向量 | 真实 FFmpeg/WAV PCM 包络、完整最终混音 LUFS/TP、AAC 复用与最终容器样本/包数、静音/间隙/无音轨/loop/混采/overload、保护/授权/撤销/CAS/取消保旧 |
| P3-R024 / P3-AT024 | 用户手改属性自动保护；Agent 覆盖具体对象与属性须授权，绑定 revision/范围/单次消费 | `effects.ducking.*` 字段保护；`audio_gain_policy` 扩展纳入 ducking 的物理等价投影；Timeline 级 `audio_master_policy` 单个全局冲突；渲染级受保护/动态单次授权 | Agent 改/删 ducking、以 volume/gain/fade 等效绕过、改全局归一化；错误/多/少/重复 grant；旧 revision/已消费拒绝；undo/redo |
| P3-R026 / P3-AT026 | Effect Registry 注册参数类型、范围、动态能力、预览模式、渲染实现与测试；未知效果拒绝 | `ducking@1` 严格 typed Schema，无动态属性；Registry 增加只读 normalization preset 描述；`REGISTRY_VERSION` 升为 `du07.1`；`/api/effects` 与生成 TS/OpenAPI 同步 | 有效/无效字段、NaN/布尔代数、单位、范围边界、轨道能力、未知效果/动态属性拒绝、前后端一致 |
| P3-R023 | 所有编辑提交带 expected_revision；陈旧页面/Agent/预览不得覆盖新状态 | 沿用 `TimelineCommandRequest.expected_revision`、`_commit_candidate` 单写事务 CAS、`timeline_command` 幂等收据；归一化授权绑定 base_revision/timeline_ref/candidate；渲染入口与发布 current 检查 fence | 并发手改/Agent/预览/导出；陈旧 409 草稿保留；旧预览/旧 Artifact 不抢 current |
| P3-R029 / P3-AT029 | 近似/复杂预览标明；复杂效果用低清 FFmpeg 预览；正式成片以 FFmpeg 为准 | ducking 或归一化开启时前端不得宣称即时等效，走既有低清 `timeline_preview`；preview/export 共用 `_render`、同一 `audio_master`/ducking/算法/preset；preview CONFIG 含 `du07.1` 和 normalization 算法版本 | preview/final 样本数、包时序、PCM hash/LUFS 一致；旧缓存版本 stale；陈旧回包不替换当前 |
| G-01～G-08 | 差异可定位、真实前后端、真实 FFmpeg、权限/CAS/失败保留/限额、累计回归、独立 Reviewer、证据/唯一 HC | 本 D1 提供字段/无效例/调用图/错误码/向量/实现顺序；实现后走 G-01～G-08，独立 Reviewer 与 HC-07 未完成 | 未跑项目不得写通过；独立 Reviewer 固定新 SHA 复核；HC-04～08 仍延期/未通过 |

### 1.2 当前代码事实（用于取舍，不是已实现能力）

- `server/timeline_models.py`：`Timeline` 有 `schema_version=1`、固定轨 `video-v1/audio-original/audio-music/subtitle-s1`；`TimelineClip.effects` 每 Clip 至多 4 个、同 `registry_id` 至多一个；`Effect.registry_id` 目前只有 `transform/volume/fade_in/fade_out`；`PROTECTED_PROPERTIES` 目前 41 个，`MAX_AUTHORIZATION_GRANTS = MAX_CLIPS * len(PROTECTED_PROPERTIES) = 41000`；尚无全局音频字段、无 `set_audio_master`、无 ducking。
- `server/effects.py`：Registry 真源版本目前 `du06.1`；`PARAM_MODELS`/`DEFAULTS`/`RANGES`/`EFFECT_PROPERTIES`/`POLICY_PROPERTIES` 已支撑严格 typed 效果；fade 的 `renderer` 已为 `ffmpeg-du06-du07`、`preview=approximate`；`units` 目前只识别 `_us`/位置/裁切/ratio，新增 dB/ms/bool 不能沿用含糊映射。
- `server/timeline.py`：`_prepare_candidate` 在深拷贝候选上整批执行、全量 `validate`、计算手工/Agent 冲突；手工改动逐字段写入 `Clip.protected_properties`；Agent 候选基于 `audio_gain_policy` 做跨静态音量/关键帧/淡变的物理等价保护；`_commit_candidate` 在单个 `BEGIN IMMEDIATE` 写不可变 `timeline` 快照、`timeline_command` 收据、项目 CAS/状态、undo/redo 栈，并失效旧 `waiting_approval` 提案；`execute`/`approve` 已有幂等收据。渲染与预览没有消费 Agent 授权之外的渲染级单次授权。
- `server/agent.py`/`server/models.py`/`server/app.py`：Agent 输出严格 `{"summary","commands"}`，`AgentCommand` 判别联合；`POST /authorizations` 精确匹配冲突集合 `(clip_id, property)`，授权文档 + `authorization_consumption` 单次消费 + 提交同一事务；`AuthorizationGrantRequest.property` 是 `ProtectedProperty` 枚举、`maxItems=MAX_AUTHORIZATION_GRANTS`；`GET /api/effects` 返回 Registry；尚无规范化授权接口。
- `server/timeline_render.py`：`_audio` 逐 Clip 渲染 s16le WAV（含 resample、mono/stereo、atempo、静态 volume、volume 关键帧、fade_in/out、交叉淡化互补 fade）；`_mux` 已按 R030 修复把全部音频经 `adelay/apad/atrim/amix/alimiter=limit=0.95:level=0:latency=1` 先输出精确 `audio-mix.wav`（`pcm_f32le`），`context.check(progress=0.85)` 后由 FFmpeg 封装 H.264/AAC192k/MP4；R030 严格向量证明 240000/204800 样本、连续 1024 包 PTS、priming 1024、尾 discard 640/0、preview/final 一致。`alimiter latency=0` 会造成 239 样本延迟，已明确拒绝。
- `server/preview.py`：`PreviewService.create` 以完整 timeline JSON/ref、资产 hash、Registry 版本、`CONFIG={"width":640,"height":360,"fps":30,"audio_sample_rate":48000,"codec":"h264","compiler":"du06.1"}` 做输入摘要、幂等/缓存；`render` 校验 CONFIG/Registry 后仅把 canvas 复制成 640×360，调用同一个 `TimelineRenderer._render`；发布 `kind=preview`，不混入正式 Artifact/current。
- `server/artifacts.py`：`publish` 先 FFprobe/完整解码，写入 pending，再原子发布文件，最后单个写事务完成 Artifact ready/Job 终态/project current；失败或取消不替换 `last_success_artifact_id`，旧 ready Artifact 与历史保留。`server/jobs.py::create` 已有 `before_create(connection, current_row) -> expected_revision` 事务钩子，可在同一 `BEGIN IMMEDIATE` 中消费授权后再 CAS/插入 Job；幂等/活跃去重在钩子之前返回原 Job。
- 已审 DSP `server/audio_dsp.py` / `server/audio_dsp_mux.py` 已独立 R3 关闭：`NormalizationConfig(mode="off"|"normalize", allow_dynamic=bool, target_i_lufs=-16.0, target_tp_dbtp=-1.5, target_lra_lu=11.0, algorithm_version="bounded_crest_normalizer_v2", preset_id="du07_frozen_v1")`；目标/容差/preset 固定不可由调用方修改；`allow_dynamic` 明确只是内部能力门，不是最终用户授权；线性不可行且 `allow_dynamic=False` 返回 `status="authorization_required", failure_reason="dynamic_processing_not_authorized"`, 0 attempts、不发布；动态最多 6 轮、峰值目标不降，失败保留旧引用；成功/静音旁路返回不可变 `(pcm_output, aac_output, pair_manifest)`（v2 manifest 只读解析），`output_aac_decoded_samples` 精确；DSP 2h 上限 `MAX_NORMALIZATION_SAMPLES=2h*48000`，估算额外工作字节 `source_bytes+128+8N+max(4096,ceil(0.75N))+65536+16384`。DSP 的两模块和 4 份正式 tests 本轮/后续均不改。
- 前端 `EffectsInspector` 目前只对 `volume`/`transform` 做数值表单和关键帧；`TimelinePreview`/`WorkspacePage` 已对音频 fade 提示渲染预览；`web/src/effects.ts` 只即时合成 transform/volume/fade，不包含 ducking/归一化。任何“即时预览仍按原音乐/原响度播放”都是失真，必须明确走渲染预览或显示限制。

---

## 2. 唯一推荐最小方案（不列多套可选大方案）

**原则**：不新建关系表/DDL、第二 Timeline、第二发布路径、调度器或大 DSP 框架；不实现多个可选算法/高级 GUI/自动语音识别新模型；把所有新增放进现有 Clip/Effect、Timeline typed JSON、统一命令、Registry、Preview/Export Job、Artifact 发布和已审 DSP 调用链。分两条但共用同一最终混音阶段：

1. **音乐避让**：`ducking@1` 是音乐 Clip Effect；对白控制取当前 Timeline 中“原声轨”片段经现有音量/关键帧/淡变处理并对齐后的音频能量，只压缩带 ducking 的音乐 Clip。
2. **响度归一化**：Timeline typed `audio_master.normalization`（默认 `"off"`）；渲染时对**完整最终混音**（已含原声、音乐、音量/关键帧/fade/crossfade、ducking、总线限幅）的精确 PCM WAV 调用已审 `normalize_audio`；成功则直接将 DSP 返回并已测的 AAC M4A **copy** 封装进最终 MP4，不重新编码音频；默认线性安全，动态必须显式单次用户许可。

### 2.1 Ducking（音乐 Clip Effect `ducking@1`）

**位置**：仅 `track.role == "music"` 的音频 Clip 可含 `ducking`，每 Clip 至多一个（沿用同 registry id 唯一、每 Clip 最多 4 效果的既有约束）。不放 Timeline 全局开关，不建控制关系表；控制源是当前 Timeline 的原声轨，不新增用户选择关系。

**严格参数（`StrictModel`, `extra="forbid"`, 所有数值 strict/有限，拒 bool 代替数）**

| 参数 | 类型与默认 | 严格范围/单位 | 说明 |
| --- | --- | --- | --- |
| `enabled` | strict bool，默认 `true` | `true/false` | 显式开关；缺省整个 effect 等价 off；`false` 短路不压缩但保留 effect/受保护策略 |
| `threshold_db` | strict float，默认 `-30.0` | `[-60.0, -6.0]` dBFS | 内部转线性 `10**(dB/20)` 给 sidechain 检测阈值；不得越界/NaN/Inf |
| `ratio` | strict float，默认 `4.0` | `(1.0, 20.0]` | 只用大于 1 的严格下界；`>20`/`<=1` 拒绝 |
| `attack_ms` | strict float，默认 `20.0` | `[1.0, 500.0]` ms | 与 FFmpeg `attack` 同毫秒单位 |
| `release_ms` | strict float，默认 `250.0` | `[20.0, 2000.0]` ms | 与 FFmpeg `release` 同毫秒单位；实测 250ms 呈指数尾，完全恢复需约 0.8s（§5/探测 02/03），测试要用“已恢复窗口” |
| `amount_db` | strict float，默认 `12.0` | `[1.0, 24.0]` dB | 最大音乐衰减（有界、可追溯）：内部 `mix_pct = 1 - 10**(-amount_db/20)`，输出 `(1-mix)*dry + mix*wet`，理论下限恰为 `-amount_db`；探测 04 实测 12dB 设置下对白期约 `-11.64dB` |

`ducking` 没有 `dynamic_properties`/`keyframes`；`set_keyframes` 传 `registry_id="ducking"` 或给 ducking effect 填非空 keyframes 均 422（`invalid_edit`/`unsupported_dynamic_property`）。未知参数/未知 registry id 拒绝，不静默忽略。`PARAM_MODELS` 新增 `DuckingParams`；`Effect.registry_id` 与 `RemoveEffectCommand.registry_id` 增加 `ducking`；Registry 单位显式映射 `boolean/dBFS/dB/ms/ratio`，不再用当前含糊的 `else "ratio"`；`registry()` 中 ducking：`preview="rendered"`、`renderer="ffmpeg-du07"`、tests 指向未来正式 `tests/p3/test_du07_r031.py`（以及既有 du07 回归）。

**侧链检测与处理（只影响音乐）**

1. `_audio` 继续按现有代码渲染每个 Clip 的精确处理 stem（s16 WAV）：原声和音乐均先受 `volume`、`volume.gain` 关键帧、`fade_in/fade_out`、交叉淡化互补 fade、loop 选中源区间循环、绝对样本 delay 等影响。**对白检测读取的是原声轨处理后的可听 stem**（已遵循 mute/静态音量/关键帧/fade），不读取视频、字幕、music 或原始未处理 Asset；不修改原声 stem。
2. 在 `_mux` 的精确混音 filtergraph 中构造一条原声侧链总线：所有未静音/音量>0 的 original 轨 Clip 按现有排序（`z_order, timeline_start, id`）以 `adelay={start_samples}S:all=1, apad, atrim, asetpts=PTS-STARTPTS` 对齐到成片绝对 48k 样本，`amix=inputs=K:duration=longest:normalize=0` 求和；无 original Clip 时使用 `anullsrc=r=48000:cl=stereo` 全零总线。**纯静音原声、muted/volume=0 原声、无原声轨都得到零侧链，因此不会全时 duck，只保持干音乐。**
3. 仅对存在且 `enabled=true` 的 ducking 音乐 Clip，在其自身 stem 已经应用原有音量/关键帧/fade/crossfade 之后，对整段（含 delay/前置静音/loop 尾）应用：
   `sidechaincompress=threshold={10**(threshold_db/20)}:ratio={ratio}:attack={attack_ms}:release={release_ms}:makeup=1:knee=1:link=maximum:detection=rms:level_sc=1:mix={1-10**(-amount_db/20)}`
   固定 `makeup=1`, `knee=1`, `link=maximum`, `detection=rms`, `level_sc=1` 为服务器常量，不暴露更多参数。`amount_db` 由 wet/dry mix 上下界实现；ratio/threshold 控制进入衰减的速度和深度，amount 只设最大衰减保护。
4. **R031 探测发现必须固化保护尾**：`sidechaincompress` 对两个输入在 EOF 处可能吞/截短输出；若事后仅 `apad=whole_len=total_samples`，会在尾部补零导致音乐尾音被静音（probe 03：`tail_settled_5.00_5.90 = -0.498dB`，诊断 5.5–5.9s 被尾部补零；probe 04 在 main 与 sidechain 双方先 pad 到 `total_samples + 48000`（1s 保护尾）、`sidechaincompress` 后再 `atrim=end_sample=total_samples` 恢复全长后，尾窗 0.0dB、lag=0、MSE=0）。因此实现必须使用该“双方 1s 保护尾→精确 trim 到 total_samples”的顺序，保护尾默认 1s 且经 R030 向量复验。
5. 多个带 ducking 的音乐 Clip 可分别对同一侧链总线做压缩（侧链 label 需 `asplit` 或等价分支）；每个音乐 stem 只压缩自己的分支，混音时再与未处理原声及其他音乐相加；不改动任何其他 Clip 的 IR 或波形。随后继续 `amix normalize=0`、`apad/atrim=total_samples`、既有总线 `alimiter=limit=0.95:level=0:latency=1`，输出精确 `audio-mix.wav`（`pcm_f32le`，R030 P001 路径）。整个混音阶段仍先写 PCM WAV 再由 FFmpeg 封装，禁止回退到 filtergraph 直接 AAC/MP4 或 `alimiter latency=0`。
6. **只在生效后不改其他字段**：ducking 不修改 `volume`、`volume.gain` 关键帧、`fade_in/fade_out`、原声、视频帧或字幕；这些仍是独立受保护属性。控制源只读，不形成反馈链。
7. 前端手动开关：音乐 Clip 面板提供“自动避让：开/关”与阈值/比率/起音/释放/最大衰减的最小数字输入（Registry 读范围和单位）。首次手动开启/调整通过统一 `set_effect`；手动关闭发送 `enabled=false`（保留 effect 记录与参数，不发送 remove），因此 `effects.ducking.*` 受保护，Agent 不能以等效 `volume/gain/fade` 改写绕过（§2.3）；没有 ducking 的旧快照默认 off。

### 2.2 响度归一化（Timeline `audio_master` + 最终混音后 DSP）

**作用对象/阶段**：整个成片最终混音（final mix），不是 per-Clip。原因：AT031 要求“归一化后响度在登记容差”，响度是最终混音的性质；per-Clip 归一化既不能保证全片目标，又会改变受保护 Clip 的音量/关键帧/fade/ducking 语义。阶段固定在：

`所有 stem 处理（含 ducking）→ amix + 总线 limiter → 精确 audio-mix.wav（total_samples）→ [normalize_audio] → 已测 AAC copy → 最终 MP4`

**Timeline typed 字段（旧快照默认 off）**

```
class AudioMaster(StrictModel):
    normalization: Literal["off", "normalize"] = "off"

class Timeline(IRModel):
    ...
    audio_master: AudioMaster = Field(default_factory=AudioMaster)
    protected_properties: list[Literal["audio_master_policy"]] = Field(default_factory=list, max_length=1)
```

- 目标/容差/preset/算法版本**不是客户端可调字段**：固定使用已审 DSP 常量（`I=-16.0 LUFS`, `TP=-1.5 dBTP`, `LRA=11.0` 为处理参数, PCM I 容差 `±0.3 LU`, AAC I 容差 `±0.5 LU`, PCM TP 上限 `-1.4 dBTP`, AAC TP 上限 `-1.0 dBTP`, `max_attempts=6`, `gain [-24,+36] dB`, 每步 `[-12,+18] dB`, limiter `sample_peak_lookahead_limiter_alimiter` ceiling `-2.0..-3.0` 启动 `-2.0` 步进 `-0.5`, `algorithm_version="bounded_crest_normalizer_v2"`, `preset_id="du07_frozen_v1"`）。`timeline.audio_sample_rate` 必须为 48000 才能启用 normalize；非 48k 明确 422 `normalization_requires_48k`，不暗中重采样时间轴。（资产源 32/44.1/48/96k 仍由现有 `_audio` 的 `aresample` 统一到 48k；那是既有混采处理。）
- 命令：新增严格判别命令 `{"type":"set_audio_master","normalization":"off"|"normalize"}`，加入 `TimelineCommand` 与 `AgentCommand`；`_apply` 仅改 `audio_master.normalization`。手工命令实际改变该值时，将 `"audio_master_policy"` 加入 `Timeline.protected_properties`（只增不静默删；undo/redo 依快照恢复原有保护列表）。Agent 提示与命令联合同步，不提供任何 target/tolerance/allow_dynamic 字段。
- Registry 增加只读 normalization 描述（`preset_id/algorithm_version/目标/容差/上限/allow_dynamic仅内部能力门且必须独立单次授权`），由 `server/audio_dsp.py` 的已审常量派生，纳入 `RegistryResponse`/OpenAPI/生成 TS；`REGISTRY_VERSION` 升为 `du07.1`，`PreviewService.CONFIG["compiler"]="du07.1"` 并包含 normalization 算法/preset 标识，旧 `du06.1` 预览任务明确 stale，不静默复用。
- 现有 `SetAudioCommand`/`set_effect` 不变；归一化不写任何 Clip 字段。

**默认线性安全优先；动态绝不偷偷开启**

- 每个渲染 Job 的内部冻结 `normalization_permission` 默认 `allow_dynamic=false`；仅当 Job 创建时原子消费了匹配的显式单次动态授权才可为 true。`NormalizationConfig.allow_dynamic` 只由服务端根据这个冻结权限设置；客户端不能直接传 `allow_dynamic` 或修改 preset。
- 若 `audio_master.normalization=="normalize"`，渲染器调用已审 `normalize_audio`：
  - 线性可行且 PCM/AAC 复测达标 → `status="target_met", mode="linear_gain"`，发布成功；报告统一增益/dynamic_processing 字段（`applied=false`），不声称动态。
  - 线性不可行（或线性后 TP 超限）→ DSP 返回 `status="authorization_required", failure_reason="dynamic_processing_not_authorized", attempts=[]`（0 次动态渲染）；渲染 Job **失败**，error_code=`normalization_dynamic_authorization_required`（若同时缺受保护覆盖许可则优先报 `normalization_override_authorization_required` 或包含两者 scope 待授权），不发布新 Artifact/不替换 current，旧 Artifact/历史保持。
  - 用户看到显式提示（必须显示动态限幅的非线性/显著衰减风险；本机探测 20s 高 crest 向量实测最大瞬时衰减 `30.569dB`、crest `32.89→16.51dB`、LRA `2.9→0.1 LU`，不是无损）后，创建一次性授权（`allow_dynamic=true`），再以新幂等键提交/重试新 Job；授权只消费一次。
  - 若 DSP `status="silence_or_below_gate"`：这是显式旁路（`target_met=false`, `mode="bypass_silence_or_below_gate"`, `fidelity_claim="bypass_no_gain_no_limiter"`），不是归一化达标；输出用 DSP 的 canonical bypass AAC（精确样本、未放大/未加限幅），Job 成功但 `warnings`/结果必须标明 `normalization_bypassed_silence` 及 bypass_reason；UI/AT031 不能把它报告为 -16 LUFS 达标。
  - `status="normalization_target_unmet"`（含 `max_attempts_exhausted`、`gain_bound_reached_or_no_change`、`limiter_ceiling_floor_reached`、`no_progress_at_ceiling/no_progress_plateau`、`dsp_pipeline_failed` 等）或 `unmeasurable_too_short`：Job 失败，error_code=`normalization_target_unmet`，事件/安全结果中保存 `failure_reason`、attempts 摘要、输入/输出 hash 与实测值（非有限写 null+reason，不写 NaN/Inf），不发布；不降低目标/容差、不把失败降级成未归一化成片。
  - 资源/超时/取消/校验异常：映射见 §7，绝不发布部分文件或覆盖旧 Artifact；`quota_bytes`/`timeout_s`/`cancel_event` 全部传入已审 DSP，不修改 DSP 资源/样本上限。

**不可变 pair 与最终 AAC 复用（不重建 hint 路径）**

- 渲染器只通过 `result.pcm_output`/`result.aac_output`/`result.pair_manifest` 使用 DSP 产物，或调用一次 `resolve_audio_pair(manifest, workdir=..., cancel_event=..., timeout_s=...)` 验证并解析；**不得**用 `workdir/normalized.wav` 或重建旧 hint 路径，也不得读取两次引用混搭版本。校验 `output_pcm_sha256`/`output_aac_sha256`、`output_pcm_samples == output_aac_decoded_samples == expected_samples`。
- **选择“复用已测 AAC copy”而非 PCM 重新编码**：`result.aac_output` 已由 DSP 完整解码、独立测 R128/样本/包，且是自定义 M4A 精确 edit list/priming 的 48k 立体声 AAC-LC 192k。最终 MP4 封装命令使用基视频（有字幕后烧录时才重编码 H.264；否则 `-c:v copy`）和 `result.aac_output`，`-map 0:v:0 -map 1:a:0 -c:a copy`，按既有 `-t quantized_duration`/faststart/时长规则封装；**不重新编码 AAC/PCM**。否则重新编码会改变 AAC 的 LUFS/true-peak/priming，不能把 DSP 对原 AAC 的测量声称为成品测量。
- **费用/服务边界**：归一化与 ducking 全部是本机已有 FFmpeg/已审 DSP 的本地处理，不调用付费 Provider/ASR/模型、不产生外部计费；每次采用的单次授权只绑定技术范围/revision/candidate/输出，与费用或预算授权无关，也不能拿生成任务的费用授权替代本技术许可。原片 Asset/媒体文件始终只读，处理仅在 job 私有临时 workdir 中生成新文件，绝不覆盖上传原片或历史 Artifact。
- **成品最终验证**：发布前对最终 MP4 做独立检查（在已有 `ArtifactService._verify_output` 基础上，针对归一化产物在渲染器/发布链路加严）：
  1. 默认完整 `-xerror` 解码最终 MP4 的音频，解码样本数**精确等于** `total_samples=(quantized_duration_us*48000+500000)//1000000`；
  2. 最终 MP4 AAC 码流与 DSP `aac_output` 的已测音频解码 PCM hash 一致（探测验证 copy 后逐位一致）；若不一致则失败，不偷偷回退重编码/不宣称已测 AAC 等于成品；
  3. 包审计：包数=`ceil(N/1024)+1`（1 priming+data）、首包 `pts=-1024`/`skip_samples=1024`、数据包步长严格 1024、最后 `discard_padding=ceil(N/1024)*1024-N`、`initial_padding=1024`、`duration_ts=N`、无 PTS gap；无 `-xerror` 解码错误；
  4. 最终视频仍 H.264/yuv420p/1280×720/30fps（preview 640×360）并完整解码；最终独立复测（测试中，或发布校验）最终容器 AAC 的 LUFS/TP 属于登记容差且与 DSP 报告一致（探测 5s 线性 M4A 与 MP4 均 -15.95 LUFS/-12.62 dBTP，20s 动态均与 DSP AAC 一致；逐位 PCM 一致是比容差更强的保障）。
- 探测 01 已实测：DSP `normalize_audio` 的 `resolve_audio_pair` 单引用解析成功，M4A 与 `-c:a copy` 进 H.264 MP4 后解码 PCM SHA-256 逐位相同，5s 线性 240000 样本/236 包/首 -1024/末 239616/末 discard 640，20s 动态 960000 样本/939 包/末 959488/末 discard 512；`normalization_type` 仅作为 loudnorm 测量元数据，不作为处理模式。
- 未归一化分支（`off`）继续走 R030 已修的 `audio-mix.wav → FFmpeg AAC/MP4` 路径，不改为 copy；不改 `alimiter latency=1`；R030 严格样本/包/PTS/取消回归保持。

### 2.3 预览/导出与 preflight/实际测量

- preview 与 export 共用 `TimelineRenderer._render`；`PreviewService.render` 只复制 canvas 为 640×360，音频采样率/`audio_master`/ducking/Registry/算法/preset 完全一致；`PreviewService.CONFIG` 和预览输入摘要包含 `du07.1` 与归一化 preset/algorithm 标识，旧版本缓存/在制 Job 409/stale 或 410 失效，不把旧预览冒充新配置。低清预览与正式导出的音频归一化配置与授权 scope 完全同构（仅 job type/purpose 不同，动态单次授权按 purpose 分开，不能拿 export 授权做 preview 或反之）。
- export `create_export` 已冻结 timeline JSON/ref/input_digest 到 Job 并在项目状态设 `render_job_id/render_input_hash`；renderer 入口校验 project active、state `render_input_hash == claimed.input_hash`、冻结 ref hash，`publish` 时再按 input_hash 判定 current；运行中任何手动/Agent 编辑推进 revision 会把 `render_input_hash` 清空/改变 → 旧任务在入口或发布阶段失败/stale，不发布/不覆盖新 current，旧成功 Artifact/旧 history 不被破坏。预览旧回包由前端 project/id/revision 隔离，缓存键含完整 timeline ref/资产 hash/Registry/preview config，旧预览不替换当前。
- 前端显示：`ducking` 或 `audio_master.normalization=="normalize"` 存在时，时间轴/工作区不能显示“即时预览”或保持旧音乐/原响度伪播放；至少显示“渲染预览（避让/归一化以 FFmpeg 为准）”并引导使用既有 `timeline_preview` Job。若要提供浏览器近似播放必须另标近似并说明与最终不一致；本 D1 推荐**不新写 WebAudio 压缩器/响度模拟**，直接走既有真实低清预览，避免双算法漂移。动态授权失败后的 UI 只显示清晰动作与风险提示，不做高级 DSP 控制台。

---

## 3. 实际调用图（未来实现路径）

```
[手工编辑/手动按钮]
React TimelineEditor / EffectsInspector
  └─ POST /api/projects/{id}/command-previews
       └─ TimelineService.preview_commands -> _prepare_candidate(dry-run, 无写入)
  └─ 用户确认 -> POST /api/projects/{id}/commands (session+CSRF, expected_revision, idempotency_key)
       └─ TimelineService.execute (BEGIN IMMEDIATE, 幂等收据)
            ├─ _prepare_candidate(origin="manual")
            │    ├─ _apply: set_effect(ducking) / set_audio_master / move/trim/fade...
            │    ├─ validate: Registry严格参数、music-only ducking、48k normalize、fade/keyframe...
            │    └─ 手工diff: 变更字段写入 Clip.protected_properties；set_audio_master 写 Timeline.protected_properties["audio_master_policy"]
            └─ _commit_candidate: 不可变 timeline 快照 + timeline_command收据 + project状态/CAS + undo/redo栈 + 失效旧waiting_approval

[Agent 编辑/覆盖授权]
POST /agent-tasks -> agent_edit Job -> Worker AgentService.run_task
  ├─ 调用已配置 Provider（真实模型未在D1验证）；严格 AgentProposal(AgentCommand)
  ├─ _validate_scope -> TimelineService.prepare_agent_batch -> _prepare_candidate(origin="agent")
  │    ├─ 既有 clip 字段保护；audio_gain_policy 扩展覆盖 ducking/volume/keyframes/fades 跨表示
  │    └─ 全局 audio_master_policy 单个冲突（clip_id=timeline.id；含受影响受保护Clip策略摘要）
  ├─ 有冲突: 单事务复核 lease/取消/base ref -> waiting_approval(result含conflicts+candidate_fingerprint)
  │    └─ UI 逐项勾选 -> POST /authorizations (grants 精确集合)
  │         └─ AgentService.approve (BEGIN IMMEDIATE): 校验job/revision/fingerprint/grants -> 写 authorization文档
  │              -> commit_agent_in_transaction -> _verify_and_consume_authorizations(写 authorization_consumption 单次)
  │              -> _commit_candidate -> Job succeeded + authorization_command幂等收据 (同事务)
  └─ 无冲突/授权通过 -> CAS commit；旧提案/旧授权随revision失效

[渲染级归一化单次授权：动态能力 或 覆盖受保护音频]
POST /api/projects/{id}/normalization-authorizations (session+CSRF)
  └─ TimelineService.create_normalization_authorization:
       读取当前 active Timeline/ref/hash；要求 audio_master.normalization=="normalize"
       计算 expected_samples、固定preset/algorithm、受保护音频Clip scope摘要、purpose(preview|export)、allow_dynamic请求
       若既不需要动态也不覆盖受保护音频 -> 422 normalization_authorization_unnecessary
       在 project_documents 写不可变 normalization_authorization 文档(无DDL)
       UI 明确显示范围：受保护Clip覆盖列表(线性) + 可选动态限幅风险(允许动态) + 仅当前revision/单次

[预览 job]
POST /preview-jobs (timeline_id, expected_revision, idempotency_key, 可选 normalization_authorization_id)
  └─ PreviewService.create:
       校验归属/revision、媒体hash、输入摘要(timeline含audio_master/ducking + registry du07.1 + CONFIG含normalization算法/preset)
       缓存/幂等命中 -> 返回已有preview/job(不重复处理)
       新 job -> jobs.create(..., before_create=事务内校验并消费 normalization_authorization，绑定job_id/revision/candidate)
       -> Worker claim -> PreviewService.render: 校验CONFIG/registry/frozen timeline -> lowres canvas copy
       -> TimelineRenderer._render -> ArtifactService.publish(kind="preview") (不修改正式current/last_success)
       -> normalization_render_receipt(同发布事务记录输出hash/授权id/候选)

[正式导出 job]
POST /export-jobs (timeline_id, expected_revision, idempotency_key, 可选 normalization_authorization_id)
  └─ TimelineService.create_export:
       校验归属/idempotency；冻结 timeline JSON/ref/input_digest；state CAS render_job_id/render_input_hash
       新 job -> jobs.create(..., before_create=事务内校验并消费 normalization_authorization)
       -> Worker claim -> TimelineRenderer.render:
            project active + state.render_input_hash==claimed.input_hash + _frozen_timeline hash 校验
            -> _render
                 ├─ _video (不变)
                 ├─ _audio (逐Clip既有音量/关键帧/fade/loop；ducking只在此之后作用于music)
                 ├─ _mux 混音阶段: 原声侧链总线 + music ducking(双方1s保护尾后精确trim) -> amix -> alimiter(0.95,latency=1)
                 │      -> 精确 audio-mix.wav (pcm_f32le,total_samples) -> context.check(0.85)
                 ├─ [仅normalize] normalize_audio(audio-mix.wav, dsp_dir, NormalizationConfig(allow_dynamic=冻结权限), expected_samples=total_samples, cancel_event=...)
                 │      校验不可变 pair/manifest；status=target_met/bypass -> 取 result.aac_output
                 │      否则 authorization_required/normalization_target_unmet -> raise 明确错误码，不发布
                 ├─ 最终封装: normalize -> base视频 + result.aac_output (-c:a copy)，不重编码AAC；
                 │            off -> R030现有 base + audio-mix.wav (-c:a aac)路径
                 └─ 最终MP4严格音频解码/样本/包/priming/discard/与DSP AAC解码PCM hash核实
            -> ArtifactService.publish(kind="render", result_details含测量/模式/授权id/输入输出hash)
                 pending -> store.publish -> 单写事务: artifact ready / Job succeeded / current(last_success if input_hash仍匹配)
                 + normalization_render_receipt(同事务，绑定 authorization_id(可空)、artifact content_hash、mix/PCM/AAC hash、候选)
            旧Artifact/旧current/旧IR历史在失败/取消/stale时原样保留
```

---

## 4. 数据模型、API、保护/授权、错误码（最小字段精确清单）

### 4.1 新增/变更的最小字段

| 位置 | 最小新增/变更 | 兼容/迁移 |
| --- | --- | --- |
| `TimelineClip.effects` (既有) | 新 `registry_id="ducking"`, version=1, params 严格 6 字段（§2.1）；仅 `audio-music` | 旧快照无 ducking=off；无需改 Clip 其他字段 |
| `Timeline` | 新增 `audio_master: {"normalization":"off"|"normalize"}`（默认 off）；新增 `protected_properties: ["audio_master_policy"]`（默认空） | 旧 payload 缺字段按默认读取，不改写旧 payload/hash；下一次编辑后才包含默认字段；`schema_version` 仍 1（新增兼容默认字段；旧二进制因 `extra="forbid"` 不能反向读新快照，见 §8 回滚限制） |
| `server/effects.py` | `REGISTRY_VERSION="du07.1"`；`DuckingParams`；`PARAM_MODELS["ducking"]`；严格单位；`Effect`/`RemoveEffectCommand` registry 字面量；`EFFECT_PROPERTIES` 增加 6 个 `effects.ducking.*`；Registry 只读 normalization preset 描述；`tests`/`renderer`/`preview` 元数据 | Registry 响应增字段需同步 OpenAPI/TS/测试；fade 既有 `approximate`/`ffmpeg-du06-du07` 保持 |
| `server/timeline_models.py` | `ProtectedProperty`/`PROTECTED_PROPERTIES` 增加上述 6 个 + `audio_master_policy`（共 48 个）；`MAX_AUTHORIZATION_GRANTS=1000*48=48000`；`AudioMaster`/`SetAudioMasterCommand`；`TimelineCommand`/`AgentCommand` 联合加入；`SetEffectCommand` 复用 | 所有测试/文档/OpenAPI 中 41/41000 更新为 48/48000（合法契约增长，不放宽保护） |
| `server/agent.py` | 系统提示增加 ducking 与 `set_audio_master`；其余沿 `AgentCommand`/统一命令/授权 | 真实 Qwen 未实调；loopback 仅工程测试；不能把模型输出当代码/表达式 |
| `server/models.py`/`app.py` | `NormalizationAuthorizationCreateRequest/Response`；`TimelineExportRequest` 增可选 `normalization_authorization_id: ObjectId|None`；`POST /api/projects/{id}/normalization-authorizations`（session+CSRF） | 不新增表；不改变现有 `/commands`、`/authorizations`、`/preview-jobs`、`/export-jobs` 既有请求必填字段/语义；旧调用不传 auth id 仍线性默认 |
| `project_documents`（既有 JSON 文档） | 新 kind：`normalization_authorization`（授权范围/绑定）、`normalization_authorization_consumption`（job_id 单次消费）、`normalization_render_receipt`（成功发布输出hash绑定） | 不新增表/列/迁移；与 `authorization`/`authorization_consumption` 相同单写事务/CAS 体系；文档不可变、旧记录只读 |
| `server/preview.py`/`timeline_render.py`/`artifacts.py` | CONFIG/compiler `du07.1` + normalization标识；`create` 支持 before_create 消费授权；`_mux` 增加侧链 ducking/归一化/AAC copy/最终音频校验；publish 同事务写 receipt/扩展 result/events；错误码映射 | R030 off 分支保持精确既有行为；DSP 模块/正式 DSP tests 不改 |

### 4.2 保护属性与精确授权规则

**新增 `ProtectedProperty` 枚举（不计已有）**：`effects.ducking.enabled`、`effects.ducking.threshold_db`、`effects.ducking.ratio`、`effects.ducking.attack_ms`、`effects.ducking.release_ms`、`effects.ducking.amount_db`、`audio_master_policy`。合计 `PROTECTED_PROPERTIES=48`（原 41 + 7），`MAX_AUTHORIZATION_GRANTS=48000`。`audio_master_policy` 用于 Timeline 全局范围，冲突/授权的 `clip_id` 使用 `timeline.id`（合法 ObjectId；不是虚构 Clip，不扩展关系表）；`MAX_AUTHORIZATION_GRANTS` 仍为理论上限 1000×48，单个全局冲突只占 1 项 grant，绝不为 1000 Clip 各发一条伪 grant。

1. **手工 diff**：沿用 `_prepare_candidate(origin="manual")` 逐实际变化字段；`_clip_field` 对 `effects.ducking.*` 缺省 effect 返回 `None`（不把“无 effect”与默认开启混同），effect 存在时按 `defaults(effect)` 取值；手动首次开启/调整 ducking 的同时受保护该字段；手动关闭 `enabled=false` 保护 `enabled` 并保留 effect 记录，Agent remove 仍产生冲突；`audio_gain_policy` 手工投影不自动 blanket 加锁（保持现有“实际改变字段”原则）。手工 `set_audio_master` 实际改变时把 `audio_master_policy` 加入 Timeline 保护列表。
2. **Agent 逐 Clip diff（保留 R030 既有冲突精确行为）**：现有直接字段冲突照旧；`_clip_field("audio_gain_policy", timeline)` 的 canonical 值扩展为包含原 `volume/muted/volume effect/audio_fades/linked_transitions` + `ducking` effect 完整参数（无 effect 为 null）。若受保护音频谱系字段（static volume/muted、volume.gain/关键帧、fade_in/out、ducking 任一参数）与任何同 Clip 的其他音频增益表示发生变化（包括添加/删除 ducking、改变其他 fade、静态增益替代 fade/duck、ducking 的 off/阈值变化替代受保护音量等），生成**单个** `audio_gain_policy` 冲突（逻辑与 R030 现有 `cross_gain_fade`/`unprotected_fade_change` 对称扩展，不改变既有 fade 单字段直改只报字段的行为）。这样手动显式开/关 ducking 受保护，Agent 不能用等效 volume/gain/fade 绕过。
3. **Agent 全局 `audio_master_policy` 冲突**：当 Agent 命令改变 `audio_master.normalization`，满足任一条件需要冲突：
   - `Timeline.protected_properties` 含 `audio_master_policy`（用户手改过归一化）；或
   - `normalization` 从 off→normalize 或 normalize→off（或任何值变化）且当前任意音频 Clip 有受保护的音频增益属性（volume/muted/volume.gain/关键帧/fades/ducking/audio_gain_policy）。
   冲突只有一项：`{"clip_id": timeline.id, "property": "audio_master_policy", "old_value": canonical_scope_before, "new_value": canonical_scope_after, "old_digest": sha256(...), "new_digest": sha256(...)}`；canonical_scope 包含 `audio_master` 及按 clip_id 排序的受影响受保护音频 Clip 的 policy 快照/digest（或需明确摘要的对象集合）。候选指纹沿用 `authorization_fingerprint(timeline_id, base_revision, job_id, commands)`；`POST /authorizations` 只需 `{clip_id: timeline.id, property:"audio_master_policy"}` 一条精确 grant，原子消费一次；旧/少/多/错 revision/已消费均按现有错误拒绝。Agent 同批也直接修改受保护 Clip 字段时，另外按逐 Clip 冲突集合计，不遗漏。
4. **渲染级单次归一化授权（与编辑授权分离）**：`NormalizationConfig.allow_dynamic` 不是用户授权；`Timeline.audio_master.normalize` 只是期望设置。创建 `normalization_authorization` 时服务端生成/绑定：
   - 范围：`owner_id`, `project_id`, `timeline_id`, `base_revision`, `timeline_ref`(revision+hash), `purpose`(`preview`|`export`), `audio_master`, `preset_id`, `algorithm_version`, `expected_samples`（由 quantized_duration_us 精确算）, `affected_protected_clips`（排序的 clip_id + 音频保护属性 + 旧/当前 policy digest）, `allow_dynamic`(bool，用户明确请求), `overrides_protected_audio`(bool，服务端计算), `candidate_fingerprint`=`sha256(canonical(上述所有 scope 字段 + "allow_dynamic": true/请求值))`, status/created_at/idempotency 收据。
   - 单次消费：`POST /preview-jobs` 或 `/export-jobs` 的新 Job 创建事务中，在 `jobs.create(before_create=...)` 内校验授权文档 owner/project/timeline/revision/ref hash/expected_samples/preset/algorithm/affected scope/purpose 全部匹配当前冻结 Timeline，并确认无 `normalization_authorization_consumption`，然后插入不可变 consumption 文档（`authorization_id, job_id, consumed_at, candidate_fingerprint`）；授权消费与 Job 插入同事务，幂等重放/活跃去重/缓存命中不重复消费、不再启动处理。任何 Timeline revision 推进/手改/undo/redo/旧字幕恢复使绑定旧 revision 的授权永久不可消费。
   - 何时需要：
     * `normalize` 且存在受保护音频 Clip：需要 `overrides_protected_audio=true` 的授权；否则新 Job 创建明确 409 `normalization_override_authorization_required`（不排队/不处理），提示列出受保护 Clip/属性及“归一化作用于完整最终混音、会改变其有效增益”；不伪造 Clip grants。
     * 需要允许动态：需要 `allow_dynamic=true` 的授权；否则先按线性跑，若 DSP 返回 authorization_required 则 Job 失败 `normalization_dynamic_authorization_required`（0 动态渲染、无输出），UI 引导创建动态授权（若同时有受保护 Clip，同一授权同时记录两项 scope，避免两次令牌）。
     * 两者都不是（无受保护 Clip，仅线性/静音旁路）：不需要单次授权，仍由显式 `set_audio_master` + 显式 `POST /export-jobs`/`/preview-jobs` 触发；结果仍写 normalization_render_receipt。
   - 输出绑定：成功发布时在 `ArtifactService.publish` 的同一 SQLite 写事务增加不可变 `normalization_render_receipt`（无 DDL，project_documents kind），记录 `authorization_id`(可空)、`job_id`、`artifact_id`、`artifact_content_hash`、`audio_mix_sha256`、`output_pcm_sha256`、`output_aac_sha256`、`output_aac_decoded_sha256`、`candidate_fingerprint`、`timeline_ref`、`base_revision`、`mode`、`status/target_met`、`failure_reason`(若有)、`measurements`/`dynamic_processing`（安全有限 JSON，无路径/密钥/原始 stderr）。授权在实际计算前绑定候选/范围/输入；输出确切 hash 在发布事务与 Artifact ready 原子绑定；任何 copy 验证/样本/包/hash 不符失败不发布、不写成功 receipt。`preview` 与 `export` 各自目的授权/回执，不混用。
5. **锁/权限/两用户/CSRF/幂等**：沿用 session+CSRF（401/403）、owner/project 过滤（他人/未知404）、locked Clip 命令拒绝（409 `clip_locked`）、`expected_revision` CAS/幂等收据、Agent 授权旧 revision/已消费/范围不匹配拒绝；`/normalization-authorizations` 和 `/effects` 都鉴权，不信任客户端 actor/owner/路径。旧预览/产物只读隔离不变。

### 4.3 有效/无效 JSON 例（最小字段示例；完整有效请求还需真实 timeline/clip id 与已有必填字段）

**有效 A：音乐 Clip 开启 ducking（统一命令，手工或 Agent 同一命令结构）**

```json
{
  "timeline_id": "tl-main",
  "expected_revision": 12,
  "idempotency_key": "duck-on-001",
  "commands": [
    {
      "type": "set_effect",
      "clip_id": "clip-music-1",
      "effect": {
        "registry_id": "ducking",
        "version": 1,
        "params": {
          "enabled": true,
          "threshold_db": -45.0,
          "ratio": 8.0,
          "attack_ms": 20.0,
          "release_ms": 250.0,
          "amount_db": 12.0
        },
        "keyframes": []
      }
    }
  ]
}
```

补丁式关闭（保留策略与保护）：`{"type":"set_effect","clip_id":"clip-music-1","effect":{"registry_id":"ducking","version":1,"params":{"enabled":false}}}`（旧 params 合并）。`set_effect` 的 `params` 只提供已注册字段；`enabled` 必须严格 JSON boolean。

**有效 B：Timeline 归一化设置（线性默认）**

```json
{
  "timeline_id": "tl-main",
  "expected_revision": 13,
  "idempotency_key": "master-norm-001",
  "commands": [
    {"type": "set_audio_master", "normalization": "normalize"}
  ]
}
```

**有效 C：手工/Agent 全局覆盖授权（Agent 提案冲突 grant；单个全局 scope，不按 Clip 发 1000 条）**

```json
{
  "timeline_id": "tl-main",
  "expected_revision": 13,
  "job_id": "agent-job-abc",
  "idempotency_key": "approve-master-policy-001",
  "grants": [
    {"clip_id": "tl-main", "property": "audio_master_policy"}
  ]
}
```

**有效 D：创建渲染级单次归一化授权（用户显式请求允许动态；服务端计算 scope/指纹）**

```json
{
  "timeline_id": "tl-main",
  "expected_revision": 13,
  "purpose": "export",
  "allow_dynamic": true,
  "idempotency_key": "norm-auth-001"
}
```

响应示例（字段名/结构待实现按 schema 冻结，至少含）：

```json
{
  "authorization_id": "norm-auth-0123456789abcdef",
  "status": "active",
  "timeline_id": "tl-main",
  "base_revision": 13,
  "purpose": "export",
  "expected_samples": 240000,
  "allow_dynamic": true,
  "overrides_protected_audio": true,
  "affected_protected_clips": [
    {"clip_id": "clip-original-1", "protected": ["volume"], "policy_digest": "…64hex…"}
  ],
  "preset_id": "du07_frozen_v1",
  "algorithm_version": "bounded_crest_normalizer_v2",
  "candidate_fingerprint": "…64hex…"
}
```

**有效 E：导出 Job 请求携带单次授权**

```json
{
  "timeline_id": "tl-main",
  "expected_revision": 13,
  "idempotency_key": "export-norm-001",
  "normalization_authorization_id": "norm-auth-0123456789abcdef"
}
```

（旧客户端省略 `normalization_authorization_id` 仍合法：线性默认；若需要动态会在 worker 失败 `normalization_dynamic_authorization_required`，不偷偷动态。）

**无效例及服务端结果（统一候选/事务失败，整批不写、旧状态不变）**

| 无效请求/状态 | 预期 HTTP/错误码（ServiceError/job error_code 区分见 §7） |
| --- | --- |
| ducking 放在 `video-v1` 或 `audio-original` Clip | 422 `effect_track_mismatch`（`validate` 的轨道能力拒绝，不静默忽略） |
| `params`: `{"enabled":0}`/`{"enabled":"true"}`；`threshold_db`: `-61`/`-5`/NaN/字符串；`ratio`: `1`/`21`/bool；`attack_ms`: `0.5`/`501`；`release_ms`: `10`/`2001`；`amount_db`: `0`/`25`；未知参数 `knee`/`lookahead` | 422 `invalid_edit`（Pydantic strict 校验失败，包含 `extra=forbid`；不执行/不写 revision） |
| ducking `keyframes` 非空，或 `set_keyframes` registry_id=ducking/property=threshold_db | 422 `unsupported_dynamic_property`/`invalid_edit`；ducking 无动态属性 |
| `set_effect` registry_id `"loudnorm"`/`"compressor"` 或 version 非严格 int 1 | 422 `invalid_edit`；Registry 不静默接受未知效果 |
| `set_audio_master` 加 `target_i_lufs`/`allow_dynamic`/`preset_id`/`tolerance`；或 `normalization:"dynamic"` | 422 `invalid_edit`；客户端不能改目标/容差/算法/动态能力 |
| `audio_sample_rate != 48000` 且 `set_audio_master normalize` | 422 `normalization_requires_48k`（不暗中重采样时间轴） |
| 导出/预览传 `normalization_authorization_id` 但实际 timeline 修订/ref/hash/purpose/expected_samples/受保护 scope 不匹配 | 409 `normalization_authorization_invalid`（或 `revision_conflict`/`normalization_authorization_scope_mismatch`，均由服务端重算，不信任响应）；无 Job/不消费 |
| 同一 `normalization_authorization_id` 第二次创建新 Job（不同幂等键） | 409 `normalization_authorization_consumed`；首次 Job 的幂等重放仍返回原 Job 200/201 `created=false`，不重复处理 |
| 有受保护音频 Clip，未带匹配 `overrides_protected_audio=true` 授权就请求 normalize 导出/预览 | 409 `normalization_override_authorization_required`（无 Job/无处理，提示逐 Clip 受影响范围；不伪造 1000 grants） |
| 无受保护 Clip 且 `allow_dynamic=false`、DSP 线性不可行 | Job 失败 error_code `normalization_dynamic_authorization_required`（0 次动态渲染/无新 Artifact/旧 Artifact  intact），不是 HTTP 200 成功 |
| DSP `status=target_met` 失败/动态未达、`unmeasurable_too_short`、超时/配额/取消 | Job 失败 `normalization_target_unmet`/`normalization_unmeasurable_too_short`/`normalization_timeout`/`normalization_resource_limit`/`cancelled`；不发布、不覆盖旧 Artifact/current |
| Agent 在手工保护 `volume` 后以 `effects.ducking.*`/`volume.gain`/fade 等效改动绕过 | `waiting_approval` 冲突 `audio_gain_policy`（精确单次 grant 才能覆盖）；直接改受保护字段报对应字段冲突；超上限 413 `authorization_limit`（max_grants=48000） |
| Agent 在手工 `set_audio_master` 后或受保护音频 Clip 存在时改 `audio_master` 未带精确 grant | `waiting_approval`/409 `property_protected`（冲突仅 `{"clip_id":timeline.id,"property":"audio_master_policy"}`）；错误/少/多/重复/旧 revision/已消费 grant 按现有 409 `authorization_scope_mismatch`/`authorization_invalid`/`revision_conflict` |
| 运行中手改 Timeline 后旧导出/预览尝试发布 | 入口或发布检查 409 `stale_job`/`revision_conflict`（`render_input_hash`/ref hash mismatch）；旧成功 Artifact/旧预览/旧历史保留，新 current 不被旧任务覆盖 |

---

## 5. 预览/导出测量表（含本轮真实探测值；产品实现需以真实 API/FFmpeg 复测）

### 5.1 本轮实际合成探测（只证明接口可行性，不是产品通过）

证据目录 `docs/evidence/DU-07/r031-20261216/`；脚本 `probes/probe_ducking.py`、`probes/probe_normalization_mux.py`；媒体/工作目录在 ignored `runtime/r031-20261216/`，无媒体入库。

| 探测 | 唯一运行名 | 实际结果（原始日志/JSON 原样保留） |
| --- | --- | --- |
| Ducking FFmpeg 参数/包络 | `ducking-probe-01` | **首红（脚本缺陷）**：FFmpeg lavfi 表达式解析失败 `No option name near '48000:d=5.0:c=stereo'`；改为 Python 直接写确定性 s16 WAV，不改断言/阈值 |
| Ducking 包络 | `ducking-probe-02` | **首红（探测窗口过紧）**：5s/240000 样本；对白窗 `-11.6414dB`，但 1.80–2.35s 窗 `-1.9854dB`、3.90–4.90s 窗 `-0.5357dB`（release=250ms 指数尾未完全恢复）；纯静音原声全窗 0.0dB；保留日志/JSON；结论：测试必须用已恢复窗口，不把 release 误解为瞬间归零 |
| Ducking 包络/保护尾 | `ducking-probe-03` | **首红（固化了 EOF 风险）**：6s/288000 样本、逐项窗口调整后，对白 `-11.6414dB`、间隙 `2.40–2.90s=0.0dB`、初静音 `0.0dB`；但 `sidechaincompress` 后仅 apad 导致尾 `5.00–5.90s=-0.4980dB`（诊断 5.5–5.9s 补零），未通过 `tail_settled`/MSE；保留日志/JSON；结论：双方必须加 1s 保护尾再精确 trim |
| Ducking 最终探测 | `ducking-probe-04` | **passed=true（1/1 绿）**：6s/288000 样本精确；对白窗 `-11.6414/-11.6414dB`；release 演进窗 `1.60–1.80=-10.5067dB`, `2.00–2.20=-1.0140dB`；已恢复间隙 `2.40–2.90=0.0dB`、尾 `5.00–5.90=0.0dB`、初静音 `0.0dB`；纯静音原声所有窗口 `0.0dB`、尾最大逐样本差 `0.0`；最佳 lag=0、MSE=0.0；`mix=0.748811356849`；原始媒体 SHA/命令见 JSON/log |
| Normalization + AAC copy 集成 | `normalization-probe-01` | **passed=true（1/1 绿，首次运行即绿）**：只读导入已审 `server.audio_dsp`，无生产改动。①5s 低 crest `0.025sin440+0.015sin1000`：`allow_dynamic=False -> target_met/linear_gain/1 attempt`，PCM/AAC `240000` 样本；AAC I=-15.95 LUFS, TP=-12.62 dBTP（PCM I=-15.95/TP=-12.74）；M4A 与 `-c:a copy` 入 1280×720 H.264 MP4 后解码 PCM SHA **逐位相同**；MP4 236 包、首 pts=-1024、末 239616、首 skip=1024、末 discard=640、duration_ts=240000、initial_padding=1024；M4A/MP4 loudnorm 均 `-15.95/-12.62`。②4s 高 crest `0.005sin440+0.8sin11000` 2ms/2s：`allow_dynamic=False -> authorization_required/failure_reason=dynamic_processing_not_authorized/target_met=false/attempts=0/outputs_published=false`，workdir 无文件。③20s 同公式高 crest：`allow_dynamic=True -> target_met/bounded_dynamic_crest/5 attempts`，PCM/AAC `960000` 样本，I=-16.06 LUFS，TP PCM=-1.65/AAC=-1.72 dBTP；`max_sample_reduction_db=30.569242`, `input_sample_crest_db=32.8909 -> output_sample_crest_db=16.514057`, LRA 2.9→0.1；最终 MP4 939 包、首 -1024、末 959488、末 discard 512、600 帧视频、解码 PCM 与 M4A 逐位相同，loudnorm 与 M4A 一致；`normalization_type` 仅 loudnorm 测量元数据 |

**探测计数**：2 个独立小型探测脚本（不重复 DSP245/全仓矩阵/E2E）；ducking 4 次唯一运行（3 红 1 绿：01 脚本解析、02 释放窗、03 无保护尾）；normalization 1 次运行（1 绿，含线性 copy、动态拒绝、动态授权 copy 三个 case）。未修改 DSP 阈值/资源/样本上限；未读取/复用旧 Key/私有媒体/Provider。

### 5.2 产品实现验收测量表（未来真实 API/FFmpeg 路径，不用探测替代）

| 场景/向量 | 预期能力/授权 | 输出与精确断言（产品测试待跑） |
| --- | --- | --- |
| R030 回归（off + ducking off） | 无新授权 | 原 R030 严格测试不变：5s 尾部/连续到 5s 均 240000 样本、4.25s 非整数帧 128 帧=204800、包数/priming/尾裁/PTS 连续/无 1024 容差；preview/final 全长 max diff ≤1e-5；`alimiter latency=1` 不回退。仅 Registry 版本断言按实现升级为 `du07.1`（需同步正式测试契约） |
| 音乐避让 6s 对白+间隙（§6 V2） | `ducking` 手工/Agent/预览/导出 | preview/final 解码精确 `288000` 样本；WAV/混音包络：对白已起音窗衰减 ≤-6dB 且不低于 `-(amount_db+0.6)`（探测 -11.64dB）、已恢复间隙/尾相对干声在 ±0.5dB（探测 PCM 0.0）；纯静音/静音原声/无原声不 duck（±0.3dB）；视频帧/字幕时间不变；最终容器 AAC 包 283（282 data+priming）、末 discard 768、首 priming 1024、PTS 连续 |
| 静音/无原声/无音轨/loop/混采 | ducking 或 normalize | 原声静音/不 duck；music loop 先选源区间重复再整段 duck，无重启动瞬态错误且样本精确；源 32/44.1/48/96k 统一 48k，样本精确；无音轨路径在 normalize off 保持 anullsrc；normalize on 时对零混音显式 `silence_or_below_gate`/`target_met=false`/warning，不冒充达标 |
| 线性归一化 5s 低 crest（§6 V4） | `set_audio_master normalize`；无受保护 Clip 时无需单次授权 | preview/export 均 `target_met/linear_gain`、attempts=1、增益可追溯（探测 +15.25dB）；PCM I ∈[-16.3,-15.7] LU、AAC I ∈[-16.5,-15.5] LU；TP PCM≤-1.4、AAC≤-1.0；精确 `240000` 样本、236 包、首 -1024/末 239616/discard 640/priming1024；最终容器解码 PCM hash 与 DSP `aac_output` 解码 hash 相同；final 复测 LUFS/TP 与 DSP AAC 一致；preview/final 音频差异 ≤1e-5（目标逐位/相等） |
| 动态未授权 4s 高 crest（§6 V5） | 无动态授权/allow_dynamic=false | worker Job 失败 `normalization_dynamic_authorization_required`；DSP 0 attempts、`outputs_published=false`、无新 Artifact、旧 Artifact 字节/下载 200 不变、旧 current 保留；预览也同样明确失败，不生成伪动态预览 |
| 动态授权 20s 高 crest（§6 V6） | 显式 `normalization-authorizations` 单次授权；受保护 Clip 时同一授权含覆盖 scope | `target_met/bounded_dynamic_crest`、attempts≤6（探测 5）、报告最大衰减显著（探测 30.569dB）与 crest/LRA 改变；PCM/AAC I/TP 在登记容差；精确 `960000` 样本/939 包/首 -1024/末 959488/discard 512/priming1024；最终 MP4 解码 PCM 与 DSP M4A 逐位相同且 final 复测一致；授权第二次新 Job 409 `normalization_authorization_consumed`；错误 purpose/revision/scope 409；旧 revision 失效 |
| 保护/授权/undo/CAS（§6 V7） | 手工/Agent 混合 | 手工 ducking/volume/fade 自动保护；Agent 等效 gain/fade/ducking/volume 绕过被 `audio_gain_policy` 单冲突拦截；精确 grant 一次批准提交+consumption；重放幂等、旧 revision/已消费拒绝；手工/Agent `set_audio_master` 与受保护 Clip 只产生单个 `audio_master_policy` 冲突（clip_id=timeline.id；3/多 Clip 仍 1 grant）；旧/少/多/重复 grant 拒绝；undo/redo 新 revision 恢复旧字段/保护，旧授权/旧预览/旧任务失效 |
| 运行中手改 fence（§6 V8） | 导出/预览运行中手动编辑 | 旧 Job 在入口/发布前失败 `stale_job`/`revision_conflict`；旧 Artifact/旧 current/旧历史完好、下载字节不变；新 revision 可重新预览/导出；旧 normalization 授权不可复用 |
| 取消/超时/磁盘/失败保旧（§6 V9） | 在 ducking/mix/DSP/封装/发布边界取消/注入失败/配额不足 | Job `cancelled`/`normalization_timeout`/`normalization_resource_limit`/`normalization_target_unmet`；无 `output.mp4`/无新 ready Artifact/current 不变；TemporaryDirectory 清理私有 DSP 版本/staging；DSP 不重建 hint、不发布部分 pair；旧 Artifact/旧 IR 历史可查 |
| 预览/Registry/契约（§6 V11） | `/api/effects`、`/api/workspace`、OpenAPI | Registry 版本 `du07.1`；ducking 参数 Schema/单位/范围/无动态属性、normalization preset 描述；`PROTECTED_PROPERTIES=48`、`MAX_AUTHORIZATION_GRANTS=48000`；OpenAPI/生成 TS/前端 Registry 一致；旧 `du06.1` 预览 stale，旧快照默认 off；`scripts/check_phase3.py`、`export_openapi.py --check`、Web check/受影响后端/E2E 复跑记录 |

---

## 6. 可复现量化测试向量（未来正式测试登记，不弱化）

1. **V1 R030 回归**：使用既有 `tests/p3/test_du07.py`、`tests/p3/test_du07_r030_review_fixes.py` 和官方 `web/e2e/du07.spec.ts` 的 5s 尾静音/连续到 5s/4.25s 128 帧交叉淡化向量；严格默认解码 240000/204800、236/201 包、PTS 连续、priming1024、discard640/0、preview/final 全长一致；仅当实现将 Registry 从 `du06.1` 升到 `du07.1` 时同步更新 `test_r030_p002...`/`test_du06_contract`/E2E 的版本断言，保持其参数/渲染器/测试引用断言不放宽。
2. **V2 Ducking 对白+间隙（6s）**：48k stereo s16/f32；music 全程 `0.20*sin(2π440t)`；original 在 `[0.50,1.50)` 与 `[3.00,4.00)` 为 `0.80*sin(2π1000t)`，其余静音；ducking `threshold_db=-45, ratio=8, attack_ms=20, release_ms=250, amount_db=12, enabled=true`。已实测 PCM 参考：对白已起音窗 `[0.80,1.40)`/`[3.30,3.90)` 增益 `-11.6414dB`；release 演进 `[1.60,1.80)=-10.5067dB`, `[2.00,2.20)=-1.0140dB`；已恢复间隙 `[2.40,2.90)` 与尾 `[5.00,5.90)` 均 `0.0dB`；初静音 `[0.05,0.40)=0.0dB`。产品 AAC 验收容差：对白窗衰减 `<= -6dB` 且 `>= -12.6dB`；已恢复间隙/尾与无 duck 干出声 RMS 差 `<=0.5dB`；初静音/纯静音原声 `<=0.3dB`；完整解码 288000 样本、包审计 283 包/首 -1024/末 287744/discard768。
3. **V3 静音/无控制源/关闭**：将 V2 原声替换全零或 `muted/volume=0` 或移除 original 轨（仅音乐+视频）；所有窗口 20log10(RMS_duck/RMS_dry) 绝对值 `<=0.3dB`；`enabled=false`/`remove_effect`/无 ducking 时不压缩；侧链读取的是处理后原声（给 original 加 fade/volume，要求 duck 包络随处理后能量变化，不按原始未处理波形全时 duck）。
4. **V4 线性归一化（5s）**：48k stereo f32 mix，左右 `0.025*sin(2π440t)+0.015*sin(2π1000t)`，`audio_master.normalize`；`allow_dynamic=false`；预期 `target_met/linear_gain`、1 attempt、增益约 +15.25dB；I/TP 容差见 §5；精确样本 240000、包 236、首 -1024/末239616/discard640/priming1024；DSP `aac_output` 与最终 MP4 解码 PCM SHA 相同，final 侧独立 loudnorm/wav 校验在容差内（探测值 -15.95 LUFS/-12.62 dBTP）；preview/final 同音频且差异 ≤1e-5。
5. **V5 动态门禁+单次许可（4s 高 crest）**：mix `0.005*sin(2π440t)+0.8*sin(2π11000t)*burst`，`burst=1` 当 `mod(t,2)∈[1.0,1.002)`；`allow_dynamic=false` 必须 `authorization_required`/`dynamic_processing_not_authorized`/0 attempts/无输出/无文件；旧 Artifact SHA/下载不变。创建 export 目的 `normalization_authorization(allow_dynamic=true)` 后新幂等键导出成功前须验证动态结果达标/尝试≤6/报告真实性；同一 authorization_id 新 Job 第二次 409 `normalization_authorization_consumed`；用 preview 目的/旧 revision/改过后 protected scope 都拒绝；动态授权失败/取消不发布。
6. **V6 动态授权 20s 高 crest（N02）**：同 V5 公式 20s；`allow_dynamic=true` 单次授权；预期 `target_met/bounded_dynamic_crest`、attempts≤6（探测 5）、`max_sample_reduction_db` 显著（探测 `30.569242`，>25dB 且如实报告，不能隐藏动态标志）、crest/LRA 动态副作用报告完整；PCM/AAC I 与 TP 满足登记容差（探测 PCM -16.06/-1.65，AAC -16.06/-1.72）；精确 960000 样本/939 包/首 -1024/末 959488/discard512/priming1024；最终 MP4 解码 PCM 与 M4A 逐位相同，Loudnorm 复测一致；preview 若开启动态需独立 preview 授权并产出同音频。
7. **V7 保护/Agent/undo/CAS**：
   - 手工 `set_effect ducking` 开启/关闭/改参数 → 保护对应 `effects.ducking.*`；Agent 改同一字段需精确字段冲突；Agent 改 volume/fade/volume.gain 或添加/移除 ducking 与手工音量/淡变/ducking 交叉 → 单个 `audio_gain_policy` 冲突；错误/多/少/重复 grant 拒绝；正确 grant 一次提交并消费，幂等重放不重消费；undo/redo 恢复原参数与保护语义。
   - 手工改 `set_audio_master` 或任一音频 Clip 手工音量/fade/ducking 后，Agent 提议 `set_audio_master`：无论受影响受保护 Clip 多少（测试至少 3 个，理论上限 1000），冲突只有单个 `{"clip_id": timeline.id, "property": "audio_master_policy"}`；批准只需 1 条 grant；old_value/new_value/digest 覆盖当前 master + 受影响 policy 摘要；旧 revision/已消费/错误属性/错误 clip_id 409；手工 `set_audio_master` 后 Agent 关闭/开启也被单冲突拦截；undo 后保护/revision 正确。
   - 导出/预览有受保护音频 Clip 时未带 `overrides_protected_audio` 单次授权：409 `normalization_override_authorization_required`，无 Job；携带正确单次授权后成功并写 `normalization_render_receipt`（含 artifact content_hash/输入输出 hash/授权 id）；授权不会扩展到另一 revision/另一 purpose/另一 Job。
8. **V8 运行中手改 fence**：在 `_render` 的混音/ducking/DSP/封装阶段注入一次真实手动 `set_audio`（或 `set_audio_master`）命令推进 revision；旧 export/preview 必须失败 `stale_job`/`revision_conflict`；新 revision 不等于旧授权；旧 Artifact 下载字节/旧 current/旧 IR/undo 历史完整；无新 pending/ready 孤儿；旧 normalization 授权文档状态随 revision 失效不可消费。
9. **V9 取消/超时/磁盘/失败保旧**：在 ducking/混音/DSP/封装/发布阶段分别取消/注入 DSP 失败/配额不足/磁盘不足/目标未达；Job 终态明确错误码；无新正式/预览 Artifact、旧 current/last_success 不变；DSP staging/临时目录清理（旧失败日志保留，不覆盖）；配额/磁盘按 `estimate_work_bytes` + 混音/stems 预检，不因资源失败破坏旧状态；不降低 6 轮/峰值目标/样本容差。
10. **V10 边界组合**：mix 源 32/44.1/48/96k；music loop 选中源区间循环 + ducking；静音原声/静音音乐；无音频轨（normalize off 与 on 的 bypass_silence 情况）；三路同相 overload 输入过 `alimiter 0.95` 峰值不超 ~0.95 且样本精确；短于 0.4s 归一化返回明确 `unmeasurable_too_short`/`normalization_target_unmet` 不伪成功；视频/字幕时间/帧不被音频处理改变。
11. **V11 Registry/OpenAPI/前端/累计**：新字段/枚举/范围/有效无效样例（§4.3）；`/api/effects` 与 workspace Registry 一致；OpenAPI/TS 生成检查；`ProtectedProperty` 48 与 `MAX_AUTHORIZATION_GRANTS=48000` 回归（旧 41/41000 测试更新，不弱化精确授权/错误范围）；Web 新增 ducking/normalization 开关、渲染预览标签、动态授权风险提示及错误保留单测/E2E；回归 R030/DU04/05/06/07 受影响测试与构建；原片/旧 Artifact/旧快照默认 off。

---

## 7. 错误码与失败/资源/授权语义汇总

| 层 | 情形 | 错误码/位置 | 保证 |
| --- | --- | --- | --- |
| HTTP/Schema | 未登录/CSRF/非 owner/他项目 | 401/403 `unauthorized`/`csrf_invalid`、404 `project_not_found` 等现有 | 沿用现有鉴权/归属，不泄露路径/对象 |
| HTTP/命令 | 非法 ducking/未知效果/未知参数/布尔代数/越界/keyframes/错误轨道 | 422 `invalid_edit` 或 `effect_track_mismatch`/`invalid_track_command`/`unsupported_dynamic_property` | 整批候选不写，revision/历史/授权不变 |
| HTTP/命令 | 旧 revision/幂等冲突/锁/旧授权 | 409 `revision_conflict`(current_revision)、`idempotency_conflict`、`clip_locked`、`property_protected`、`authorization_scope_mismatch`、`authorization_invalid`(details.reason) | 保留草稿/旧状态；不部分提交 |
| HTTP/授权创建 | normalize 关闭、非法 purpose/allow_dynamic 类型、无需授权、旧 revision/重复幂等不同体 | 422 `normalization_not_enabled`/`normalization_authorization_unnecessary`/`invalid_edit`；409 `revision_conflict`/`idempotency_conflict`；413 `authorization_limit`(仅超过 MAX=48000) | 不写 authorization/不创建 Job |
| HTTP/Job 创建 | 缺所需受保护覆盖授权、授权 scope/revision/purpose/expected samples 不匹配、已消费、非本 owner | 409 `normalization_override_authorization_required`/`normalization_authorization_invalid`/`normalization_authorization_scope_mismatch`/`normalization_authorization_consumed`；404 不存在 | before_create 同事务失败，不建 Job、不消费 |
| Worker/DSP | 线性不可行且无动态许可（DSP authorization_required） | Job error_code=`normalization_dynamic_authorization_required`（结果/事件含 security-safe reason=`dynamic_processing_not_authorized`、目标/preset、attempts=0；不泄露路径） | 0 动态渲染、无输出、旧 Artifact/current/IR 保留 |
| Worker/DSP | 归一化目标未达/6轮耗尽/平台/增益界/limiter 下限/测量不可用/过短 | Job error_code=`normalization_target_unmet`（details.failure_reason 如 `max_attempts_exhausted`/`gain_bound_reached_or_no_change`/`limiter_ceiling_floor_reached`/`no_progress_at_ceiling`/`dsp_pipeline_failed`；`unmeasurable_too_short` 可用 `normalization_unmeasurable_too_short`） | 不发布、不降级成未归一化成功、保留所有尝试与旧 current |
| Worker/资源 | 配额/磁盘/超时/取消/DSP 校验/发布/最终 copy 校验失败 | `normalization_resource_limit`（details 安全 reason 如 `workdir_quota_exceeded`/`insufficient_disk_space`）、`normalization_timeout`、`cancelled`、`normalization_failed`/`invalid_artifact`（样本/packet/PCM hash/PTS/discard 不符） | 清理本次私有 staging/pending，不覆盖旧 Artifact/current/IR history；旧成功下载仍 200 |
| Worker/并发 | 运行中手改/旧项目/删除/租约丢失 | 409 `stale_job`/`revision_conflict` 或 `LeaseLost`/`cancelled` | 旧 Worker 不能发布/抢 current；旧历史只读 |

DSP 内部 `failure_reason` 与 `status` 保持已审模块原样，不修改模块/阈值；产品侧只做安全映射和持久记录。所有 Job result/事件/receipt 使用 `_json_safe`/严格 JSON，非有限测量写 null+`non_finite_raw` 原因，无本地路径/密钥/原始 stderr。

### 7.1 资源、预算和时间边界

- 2h 上限：N=345,600,000 样本；精确混音 `audio-mix.wav` f32 立体声 `N*8=2,764,800,000` 字节（约 2.575 GiB）；DSP 估算额外工作字节（input_bytes=混音大小）`source_bytes + 128 + 8N + max(4096, ceil(0.75N)) + 65536 + 16384 ≈ 5,788,882,048` 字节（约 5.391 GiB）；若与混音同时存在合计约 7.966 GiB，另加逐 Clip s16 stems/临时文件（理论上可能更多）。因此不能默认套用 8 GiB 就保证 2h 可跑：渲染器必须在写入前汇总 job workdir 已存在/预计总字节（stems+mix+DSP 估算）、`shutil.disk_usage`/`DISK_RESERVE_BYTES` 与冻结的 job quota，任何不足明确失败并清理，不提高 DSP 上限、不删除旧版本/历史。实际 2h 全规模/真实磁盘写满未在探测/本轮验证。
- 时间/取消：传入 `context.cancel_event` 与有界 `timeout_s`（不晚于 Job 允许范围，遵循 DSP `DEFAULT_TIMEOUT_S=3600`/`MAX_TIMEOUT_S=43200` 内外层设置；由产品配置冻结），DSP 每个流式读写检查取消/截止，取消后临时版本不发布；`TemporaryDirectory` 清理清理本次 job 的 mix/stems/DSP版本，不碰历史/其他 job。
- 并发锁：DSP 的 `_workdir_guard` 是 Windows Local kernel mutex/目录文件身份，仅实测同 Windows 登录会话本地盘；本方案每个 Job 使用唯一 workdir 不共享，不宣称服务账号跨会话/POSIX/UNC/网络盘/断电安全；部署需按 `docs/DEPLOYMENT.md` 本地持久盘，后续在真实服务器补验。

---

## 8. 迁移、旧快照兼容与回滚边界

1. **旧 Timeline/旧快照默认 off**：缺 `audio_master`/`protected_properties`/ducking effect 的 payload 由 Pydantic 默认值读取为 `normalization="off"`、无 Timeline 保护列表、无 ducking；`TimelineService._load_ref` 用存储的 `payload_hash` 校验，不重写旧 payload、不改变旧 hash。旧项目打开/预览/导出默认走与 R030 完全相同的音频路径（除 Registry 版本升级导致旧 preview cache stale，需要新预览；旧 preview Artifact 仍历史可下载）。下一次新编辑快照包含新默认字段；旧历史快照/收据/媒体不改写。
2. **旧计划/旧字幕/旧 render Job**：`legacy_edit_plan`/legacy subtitle recovery 不新增字段或行为，按默认 off；部署时已在制旧 export Job 若其冻结 timeline 无新字段，新代码按 off 安全继续（或按现有 stale/revision 规则失败）；其输出不因升级偷偷启用 ducking/normalize。
3. **旧 Registry/预览缓存**：`REGISTRY_VERSION=du07.1`、`PreviewService.CONFIG compiler=du07.1` + normalization 标识使旧 du06.1 preview job 明确 `preview_version_stale`/cache miss，不复用旧近似/无归一化预览作为新配置结果；旧 `du06.1` 测试/文档版本断言同步更新，不删除旧能力测试（P002 fade approximate/renderer/tests 断言仍保留，仅版本值合法升级）。
4. **总授权上限迁移**：`PROTECTED_PROPERTIES` 41→48、`MAX_AUTHORIZATION_GRANTS` 41000→48000；OpenAPI `maxItems`、`server/models.py` 描述、`docs/ARCHITECTURE.md` 说明、现有精确上限测试（旧 41001 场景改为 48001 并保留全量 41+7 集合断言）同步；这是新增保护字段导致的合法上限增长，不减少硬约束、不用全局授权替代精确对象/属性匹配。
5. **回滚限制（诚实声明）**：新增字段在 `Timeline` 上且 Pydantic `extra="forbid"` 读取；新 revision 的快照包含 `audio_master`/`protected_properties`/ducking，旧二进制不能反向读取新快照（保留旧快照只读；不可把新 revision 指针强行退回旧代码并声称兼容）。如需回退发布，应保留新代码可读性或显式导出/迁移旧版本；本轮不改共享 Schema v2/无新表，但文件/快照前向不兼容需在部署迁移记录中说明。
6. **旧 current 保护**：新任务失败/取消/stale 只保留本次 pending/临时文件清理，不触碰 `last_success_artifact_id`、旧 ready Artifact、旧预览历史、原片 Asset 或旧 Timeline 快照；新任务成功时才按现有 `current`/`render_input_hash` 规则更新当前指针，旧成功件仍可下载为历史。正常静音旁路成功（带明确 warning、`target_met=false`）是可下载的新结果，按既有“成功输出更新 current、旧件保留”一致处理并显式标明旁路，不把旧 current 删成不可用。

---

## 9. 未来实现触及文件清单与顺序（本轮均未改）

**明确不改**：`server/audio_dsp.py`、`server/audio_dsp_mux.py` 及 4 份正式 DSP tests（已审 `163a503`/R3；只读导入常量/调用 `normalize_audio`/`resolve_audio_pair`）；第二 timeline/关系表/DDL/调度器/新发布路径/新模型/付费 Provider/旧 `.env`/Key 不引入；R030 正式测试的 P001/P003 断言不放宽。

**最小改动文件（按顺序）**

1. **契约/文档/测试计划冻结**：本 `contract-d1.md` 经主会话技术核对后，更新 `docs/ARCHITECTURE.md`（Registry `du07.1`、ducking/audio_master/48 属性/48000、全局 audio_master_policy、单次 normalization 授权/回执、preview/final copy）；后续实现证据前不误写 RTM/ROADMAP 已通过。
2. **Schema/Registry/命令层**：`server/audio_dsp` 只读导入常量 → `server/effects.py`（DuckingParams/REGISTRY_VERSION/单位/registry normalization 描述/属性枚举）→ `server/timeline_models.py`（Effect/RemoveEffect registry 字面量、ProtectedProperty/PROTECTED_PROPERTIES/MAX 48000、AudioMaster/Timeline 字段、SetAudioMasterCommand、联合类型）→ `server/models.py`（NormalizationAuthorization 请求/响应、TimelineExportRequest 可选 auth id、描述）→ `scripts/export_openapi.py` 重新生成 `contracts/openapi.json` 与 `web/src/api/generated.ts`。
3. **统一命令/保护/授权**：`server/timeline.py`（`_clip_field` ducking/audio_gain_policy、`_apply` set_audio_master、手工/Agent diff、audio_master_policy 单冲突、normalization authorization create/validate/consume helper、export create auth 参数）；`server/agent.py`（prompt/命令联合/approve 沿用）；`server/app.py`（新授权路由+CSRF/错误映射）；`server/jobs.py` 用现有 `before_create` 钩子（仅在需要时小幅调整类型/调用说明，不新调度器）。
4. **渲染/DSP 接入**：`server/timeline_render.py`（ducking sidechain/保护尾、refactor `_mux` PCM mix/normalize/AAC copy、不可变 pair、最终音频验证、错误码、资源预检、效果警告/结果）；`server/preview.py`（du07.1 CONFIG/normalization标识、auth consume/caching、低清同一渲染）；`server/artifacts.py`（发布同事务 normalization_render_receipt/最终验证协作、旧 current 保护）。
5. **前端最小 UI/类型/预览**：`web/src/api/contracts.ts`（如需要 keep 生成类型）、`web/src/effects.ts`（ducking 若不做即时合成不得伪造，识别为渲染/忽略并标注）、`web/src/components/TimelineEditor.tsx`（音乐 ducking 开关+最小数字参数、归一化开关、受保护/提示）、`web/src/components/EffectsInspector.tsx`（如复用/新增最小参数面板）、`web/src/components/TimelinePreview.tsx`、`web/src/pages/WorkspacePage.tsx`（ducking/normalize → 渲染预览标签、旧预览隔离、动态授权失败提示/一次性确认入口，避免高级 GUI）。
6. **正式测试/累计回归（实现阶段添加，D1 未改）**：新增 `tests/p3/test_du07_r031.py`（V1～V11、单元/边界/保护/授权/取消/资源/copy 样本包审计），更新受影响旧测试版本/上限预期（仅合法契约变化）；新增/扩展 `web` Vitest（ducking/归一化/授权提示/预览标签/旧草稿）与 `web/e2e/du07.spec.ts` 或 `du07-r031.spec.ts`（真实 API/FFmpeg/preview/final/样本包/下载/两用户/CSRF）；运行有界受影响后端集、Web check、官方 E2E，保存首红与最终固定 SHA 证据；DSP 245/全仓三根不重复作为本 D1 通过依据。
7. **文档/证据/Reviewer**：实现后按 AGENTS 更新 `docs/ARCHITECTURE.md`、`docs/RTM.md`、`docs/ROADMAP.md`、`docs/DECISIONS.md`、必要 README/OpenAPI/docs check；固定产品/测试 SHA 交独立 Reviewer 才可声称 R031/AT031 技术通过；HC-07 仍延期/未通过。

---

## 10. 还缺的条件 / 未验证事项（不得伪造）

- **人类/听感/创作质量**：无真实语音、环境声、音乐试听；ducking 的 attack/release/amount 听感、对白清晰度、音乐自然度、阈值误触发（能量检测会把响亮非对白原声当控制源；不新增 ASR/VAD 模型，不宣称“识别到语义对白”）；真实素材音量/响度目标、特殊声道/反相/高频 true-peak、2h 听感与播放器兼容均未验。HC-07 未执行、未通过。
- **正式模型/Provider**：未配置/调用正式 Qwen 或付费 ASR；Agent 新 prompt/`set_audio_master`/ducking 命令只设计，未真实模型生成/拒绝验证；无新费用授权，`cost_json` 与计费未知不虚构；loopback 仅工程测试。
- **服务器/平台**：仅当前 Windows 本机、相同登录会话、本地 Python venv/FFmpeg `2026-10-22-git-bf0e831606-full_build-www.gyan.dev`；DSP Local kernel mutex/同登录会话限制不能外推 Linux/POSIX/服务账号跨会话/UNC/网络盘/断电；真实服务器磁盘配额、2h 全规模 PCM/DSP 配额/超时/取消/并发、磁盘写满、成品容器在目标播放器/硬件兼容未验。
- **实现本身未发生**：D1 的本轮探测只验证了：(a) FFmpeg `sidechaincompress` 通过 `mix` 界定量衰减、静音原声不 duck、需双方 1s 保护尾再精确 trim、lag=0；(b) 已审 DSP `normalize_audio` 的不可变 pair、线性 target_met、动态拒绝 authorization_required、动态单次能力（由测试调用传入）+ AAC copy 进 H.264 MP4 的精确样本/packet/priming/PCM hash 一致。**尚未实现/未测试**真实 Timeline API/命令/Registry/OpenAPI/授权文档/前端/Artifact 发布集成、按状态码映射失败保旧、运行中手改 fence、真实 preview 低清 Job、完整 `web/e2e`、受影响累计回归、独立 Reviewer 复核；任何未跑项不得在后续实现证据中写成通过。
- **残余技术风险/待实现时验证**：sidechaincompress EOF/多原声叠加/多音乐分支/loop/48k 以外源率/极端参数（ratio 接近 1、amount 24、release 2000）在正式产品路径的实测；`audio_mix.wav` 2.7GB 级临时空间与发布失败清理；FFmpeg 版本变化对 sidechain/ AAC copy 包时序/priming 的影响（版本进 Registry/cache/证据）；全局 `audio_master_policy` 单 scope 与现有精确授权/错误码/41000→48000 测试的完整兼容；动态授权 UI/重试/预缓存语义；旧工程/旧预览/旧快照迁移及回滚前向不兼容；R030 全部精确向量在实现后的未回归复跑。以上均需后续实现阶段真实运行并由独立 Reviewer 复核。

**下一步**：等待主会话对本 D1 技术核对/反馈后，再按 §9 顺序实现与验证；不自动开始产品代码。
