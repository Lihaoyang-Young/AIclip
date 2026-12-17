# DU-07 DSP 安全模块 D1 预登记契约（实现前冻结）

- 登记时间：2026-12-16T02:09:17+08:00（首次实现/测试写入之前）。
- 工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du07`；分支 `feat/phase3-du07`；基线/进入 SHA `659497f474beba3eaf870c6a4ad808170671e2c2`；前序可运行基线 `7bdbd350568eac7f90bbe74253e5bc8818bc9aea`。
- 角色与边界：DU-07 工程 Developer 协作者，仅实现不依赖 DU-06 未来 Schema 的生产级可复用 DSP 内部模块与真实测试；**不是 DU-07 全流程完成，不是 R031/AT031/HC-07 通过，也不是独立 Reviewer 签核**。R-07-2 未执行；HC-07 延期/未通过。
- 不修改：`server/timeline_render.py`、`server/timeline_models.py`、`server/timeline.py`、`server/agent.py`、`server/app.py`、`web/`、共享 `tasks/`、`docs/RTM.md`、`docs/ROADMAP.md` 或其它 DU 文件；不新建 HTTP/CLI 渲染第二入口；不引入新依赖（仅标准库 + PATH 中真实 FFmpeg/FFprobe）；不读旧 `.env`/Key，不调用 Provider，不 push/合并/公网。
- 允许写入范围：新增 `server/audio_dsp.py`、新增 `tests/p3/test_du07_dsp*.py`、新增 `docs/evidence/DU-07/dsp-implementation/`；测试/证据合成媒体仅放 gitignored `runtime/`，不嵌入证据。

## 1. 目标与非目标

目标：把独立 DSP 审查（`docs/evidence/DU-07/normalization-review/report.md`）的 8 项风险落实为可复用、流式、可取消、有硬边界、可严格 JSON 审计的归一化内部模块，并附真实 FFmpeg/FFprobe 实测向量测试；另提供不与 DU-06 Registry 冲突的纯样本级音量曲线/fade/crossfade 数学帮助函数。

非目标：不宣传 DU-07 产品全链路完成；不修 DU-05 原缺陷；不假定/实现 DU-06 Registry/关键帧/预览 Schema；不改 TimelineRenderer 或 Job/授权/发布 Schema；不证明任意素材（含 2 h 真实音乐/语音/听感）都能达目标；不证明 sample-peak 限幅器对任意高频内容满足 true peak；不把 `normalization_type` 当处理模式；不把 `allow_dynamic=True` 当作最终用户授权。

## 2. 模块接口（自包含 typed 契约）

文件：`server/audio_dsp.py`。未来由同一 `TimelineRenderer` 在完整最终混音后、AAC 封装前调用 `normalize_audio(...)`；本模块不是 HTTP/CLI 入口。

### 2.1 异常（公开字段安全）

- `AudioDspError(RuntimeError)`：属性 `code: str`、`message: str`（中文可理解、无本地绝对路径/密钥/stderr 原文）。
- 子类：`AudioDspValidationError`、`AudioDspResourceError`、`AudioDspCancelled`、`AudioDspTimeout`。
- 错误码固定集合（至少）：`invalid_normalization_config`、`invalid_argument`、`invalid_workdir`、`invalid_output_path`、`input_not_found`、`invalid_expected_samples`、`invalid_timeout`、`invalid_quota`、`invalid_cancel_event`、`unsupported_audio_format`、`media_unreadable`、`input_too_long`、`input_sample_count_mismatch`、`ffmpeg_unavailable`、`workdir_quota_exceeded`、`insufficient_disk_space`、`cancelled`、`timeout`。
- 探测/扫描/测量/渲染/编码/中间验证异常：输入不可读/无音轨在进入 DSP 前抛公开安全 `AudioDspValidationError`；已进入归一化流程后的 FFmpeg/编码/中间文件异常统一转为显式失败结果 `status="normalization_target_unmet"`、`failure_reason="dsp_pipeline_failed"`（`diagnostics["pipeline_error_code"]` 为内部阶段码，不含路径/stderr），不遗留 running/异常半状态，不发布输出。取消/超时始终传播为 `AudioDspCancelled`/`AudioDspTimeout` 并清理工作文件。

### 2.2 `NormalizationConfig`（frozen dataclass，`__post_init__` 严格校验）

字段（全部显式，不接受未知键）：

- `mode: Literal["off", "normalize"] = "off"`（关闭 / 启用；非此二值拒绝）。
- `target_i_lufs: float = -16.0`（必须等于服务端冻结目标，不允许客户端扩大/修改）。
- `target_tp_dbtp: float = -1.5`（同上）。
- `target_lra_lu: float = 11.0`（同上）。
- `allow_dynamic: bool = False`（必须严格 Python `bool`，拒 `0/1` 等；仅表示调用方服务端已核验动态处理许可；**不是最终用户/owner/project/revision/单次授权证明**）。
- `algorithm_version: str = "bounded_crest_normalizer_v2"`（固定版本，其它值拒绝）。
- `preset_id: str = "du07_frozen_v1"`（固定服务端 preset，其它值拒绝）。

容差与算法边界是模块常量，不暴露为 config 字段：客户端不能传入/扩大 PCM±0.3、AAC±0.5、TP 门槛、6 轮、增益/步长/ceiling 界。

**授权保护声明（模块文档必须明确）**：调用方必须在构造 `NormalizationConfig(allow_dynamic=True)` 前，由统一命令/任务服务验证 owner/project/timeline revision/受保护属性精确 old-new digest/单次授权/锁/CAS；本模块不能、也不得被用来绕过保护或最终授权。保护音量/关键帧/fade/duck/遗留 `Clip.volume` 由未来产品接入负责，本模块不读写 IR。`allow_dynamic=False` 且线性不可行时，必须在任何动态渲染/编码前返回 `status="authorization_required"`、`mode="none"`、`attempts_used=0`、`dynamic_processing.applied=false`、无输出发布；线性尝试后才发现 TP 超界需切动态时同样在动态渲染前返回授权拒绝（已有 1 次线性测量诊断，仍 0 次动态渲染）。

### 2.3 `normalize_audio(...)`

```python
normalize_audio(
    input_path: str | os.PathLike[str],
    workdir: str | os.PathLike[str],
    config: NormalizationConfig,
    *,
    output_pcm_path: str | os.PathLike[str] | None = None,
    output_aac_path: str | os.PathLike[str] | None = None,
    expected_samples: int | None = None,
    cancel_event: threading.Event | None = None,
    timeout_s: float = 3600.0,
    quota_bytes: int = 8 * 1024**3,
) -> NormalizationResult
```

- 参数校验：所有数值必须 finite，显式拒 `bool`；路径不接受非法类型；`expected_samples` 为 `None` 或严格 int `1..345,600,000`（2 h×48 kHz）；`timeout_s` finite 数值 `(0, 43200]`；`quota_bytes` 严格 int `1..64 GiB`；`cancel_event` 为 `None` 或提供可调用 `is_set()`；`config` 必须为 `NormalizationConfig` 实例。非法参数在任何 FFmpeg/文件写入前抛 `AudioDspValidationError`。
- 输入：只读；`input_path` 必须为存在文件。输出默认 `workdir/normalized.wav`、`workdir/normalized.m4a`；若显式给出两路径，解析后必须位于调用者隔离 `workdir` 内、父目录存在且为目录、不能指向符号链接逃逸、不能等于输入或彼此相同。`workdir` 必须为已存在目录。**输出只写调用者隔离 workdir**。
- `mode="off"`：校验参数/路径后立即返回 `status="off"`、`mode="off"`、`target_met=false`、0 次命令、不读写/发布输出、不修改既有目标。
- 取消/超时：统一 `_ExecutionContext.check()`；每个 FFmpeg/FFprobe 命令以 0.05 s 轮询 `communicate`/流队列并杀死子进程；流式读取每块检查。取消抛 `AudioDspCancelled(code="cancelled")`，超时抛 `AudioDspTimeout(code="timeout")`；`finally` 清理私有 staging 目录；既有输出目标不变。

### 2.4 `NormalizationResult`（frozen dataclass）

公开字段：

- `schema_version = "du07.audio_dsp.v1"`、`algorithm_version`、`preset`（冻结目标/容差/界字典）、`config`（显式配置回显）。
- `status`：仅 `off` / `target_met` / `silence_or_below_gate` / `unmeasurable_too_short` / `authorization_required` / `normalization_target_unmet`。
- `mode`：`off` / `bypass_silence_or_below_gate` / `linear_gain` / `bounded_dynamic_crest` / `none`。
- `target_met`：仅当 `status=="target_met"` 时为 `true`；旁路、关闭、过短、授权拒绝、未达目标全部 `false`。
- `failure_reason` / `bypass_reason` / `mode_selection`（`gain_required_db`、`predicted_linear_tp_dbtp`、`linear_feasible`、`allow_dynamic`、`requested_mode`、`rule`）。
- `input_sha256`（源文件流式哈希）、`canonical_input_pcm_sha256`（源经固定 48 kHz 双声道 float32 规范链后的原始 f32le 流式哈希）、`input_probe`（去路径 format/audio 白名单字段）、`input_stats`（流式扫描统计）、`input_samples`、`expected_samples`（调用方给定时必须与实测规范输入样本数相等，否则 `AudioDspValidationError`；未给定时以实测样本数为期望）、`input_measurement`（有限化 loudnorm JSON）。
- `attempts_used`、`attempts`（元组）：每轮含 `attempt`、`mode`、`cumulative_gain_db`、`gain_delta_from_previous_db`、`ceiling_dbfs`、`limiter` 参数、`filter`（仅服务端模板数值，无客户端表达式）、`pcm_measurement`、`pcm_checks`、`pcm_stats`、`pcm_file_sha256`、`pcm_stream_sha256`、`pcm_samples`、`aac_encoded`、`aac_measurement`、`aac_checks`、`aac_probe`、`aac_samples`、`aac_file_sha256`、`aac_decoded_stream_sha256`。
- `final_output`（仅成功或显式旁路发布后非空；失败为 `null`）：最终 PCM/AAC 测量、校验布尔、测值/哈希/样本数/旁路 canonical 流哈希一致检查。
- `outputs_published`、`dynamic_processing`（见 §4；含 `applied`、`algorithm`、`mode`、`requires_ui_authorization_for_dynamic_processing`、`requires_explicit_master_authorization`、`limiter_parameters`、`fidelity_claim`、动态副作用数值或线性逐样本误差）。
- `diagnostics`：`tool_versions`、`commands`（**脱敏 argv**：输入→`<input>`，工作目录文件→`<workdir-file>`，其它绝对路径→`<path>`；无 secrets/stderr）、`resource`（估算/配额/检查时磁盘自由字节/实测 staging 峰值字节与峰值文件数）、`timeout_s`、`elapsed_ms`。
- 非序列化属性 `pcm_output: Path | None`、`aac_output: Path | None`（仅成功后指向调用者 workdir 内目标）；`to_dict()`/`to_json()` 不包含任何路径。
- 严格 JSON：`to_dict()`/`to_json()` 拒绝/不输出裸 `NaN`/`Infinity`/`-Infinity`、Path、stderr、绝对路径、密钥；loudnorm 非有限原字符串仅进 `non_finite_raw` 字符串表；`normalization_type` 仅作原始测量元数据并显式标 `normalization_type_interpretation="loudnorm_measurement_metadata_only"`，代码中绝不用于分支/模式判定。

## 3. 冻结算法、门槛与参数（不得弱化）

- 规范格式：48 kHz、双声道、`pcm_f32le`；单声道复制到 L/R（`pan=stereo|c0=c0|c1=c0`），双声道严格保留 L/R（`pan=stereo|c0=c0|c1=c1`），其它声道数拒绝；重采样 `aresample=48000` + `aformat=sample_fmts=flt:channel_layouts=stereo`。输出 WAV 显式 `-c:a pcm_f32le -ar 48000 -ac 2 -f wav`。
- 成功门槛（独立测量实际输出，不拿 target/output 字段冒充实测）：
  - 目标 I=`-16.0 LUFS`、处理目标 TP=`-1.5 dBTP`、LRA 参数 `11.0`（非任意素材保证）。
  - PCM：`|input_i + 16| <= 0.3 LU`、`input_tp <= -1.4 dBTP`。
  - AAC 192 kbps（`-c:a aac -b:a 192k -ar 48000 -ac 2 -f ipod`，`.m4a`）：完整解码（`-xerror`，强制 `-f mov`）后独立 R128 `|input_i + 16| <= 0.5 LU`、`input_tp <= -1.0 dBTP`。
  - 样本数：PCM 与 AAC 完整解码均精确等于期望 48 kHz 样本数；FFprobe 强制 `-f mov` 校验 `codec_name=="aac"`、`sample_rate=="48000"`、`channels==2`、容器 `duration` 与期望时长绝对差 `<=0.002 s`。
  - 仅以上全满足且（线性模式）逐样本线性校验通过时 `status="target_met"`。
- 输入 R128 测量：固定 filter 链（规范链 + `loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json`）；解析最后一个 `{"input_i"...}` JSON 块；PCM 中间 WAV 用强制 `-f wav` 读取测量；AAC 测量/解码用 `-f mov`。不把 `normalization_type` 当模式。
- 模式选择：`g_req=-16.0 - input_i`；`predicted_tp=input_tp + g_req`（均需 finite）；线性可行当且仅当 `g_req` 在 `[-24,+36]` 且 `predicted_tp <= -1.5`（含极小浮点容差）；否则请求动态。动态且 `allow_dynamic=False` 在渲染前授权拒绝。
- 动态固定参数：最多 `MAX_ATTEMPTS=6` 轮；累计增益界 `[-24,+36] dB`；步长修正 `clamp(-16 - measured_i, -12, +18)` dB；每轮从原始输入用同一规范链+本尝试累计增益重新渲染（不级联多轮限幅）：`volume=factor,alimiter=limit=10^(ceiling/20):attack=1.0:release=25.0:level=0:latency=1:asc=0,pan=stereo|c0=c0|c1=c1`；ceiling 初始 `-2.0 dBFS`，范围 `[-3.0,-1.5]`，仅 PCM/AAC TP 超界时每轮下降 `0.5 dB`，永不上调。
- 静音/短音频分类（NR-05）：输入测量 `input_i` 非有限时：
  1. 流式扫描 `peak <= 1e-8` → `status="silence_or_below_gate"`、`mode="bypass_silence_or_below_gate"`、`bypass_reason="digital_silence_peak_at_or_below_1e-8"`、0 轮、旁路发布规范 PCM（不施加任何增益/限幅，输出 PCM 流哈希必须等于规范输入流哈希）并编码/完整校验 AAC；`target_met=false`。
  2. 规范样本数 `< 19200`（0.4 s，实测 0.4 s 可测、0.3 s 不可测）且 `peak > 1e-4`（约 -80 dBFS，明显可听）→ `status="unmeasurable_too_short"`、`mode="none"`、`failure_reason="r128_unmeasurable_too_short"`、0 轮、**不当作静音、不发布/不覆盖输出**。
  3. `peak <= 1e-4` 且 `input_i` 非有限 → `silence_or_below_gate` 旁路，`bypass_reason="below_gate_peak_at_or_below_1e-4"`。
  4. 其它 `input_i` 非有限（长度≥0.4 s、peak>1e-4、低于 R128 gate）→ `silence_or_below_gate` 旁路，`bypass_reason="below_r128_gate"`。
  - 真数字静音（含 0.1/0.25 s）优先 `peak<=1e-8` 归旁路静音；可听 0.1/0.25 s 归 `unmeasurable_too_short`；0.5 s 可测正常线性达标。
- 多轮平台/无进展检测（NR-03）：动态模式每轮失败后与上一失败轮比较（使用 PCM 实测 I/TP）：若增益增加 `>=0.5 dB` 且 `|ΔI|<=0.05 LU` 且 `|ΔTP|<=0.05 dBTP`：若两轮 ceiling 均在 `-3.0` 下限，立即以 `failure_reason="no_progress_at_ceiling"` 终止；否则连续 2 次转移（即连续 3 轮）平台以 `no_progress_plateau` 终止。不得把仍在改善的 6 轮成功路径（如 R10）提前误杀。
- 到界/上限失败：`max_attempts_exhausted`（第 6 轮后仍未达标且非上述更具体原因）、`gain_bound_reached_or_no_change`（无 TP 超界且累计增益已到界/无变化）、`limiter_ceiling_floor_reached`（需继续降 ceiling 但已在 -3.0）、`linear_verification_failed`（线性模式 PCM/AAC 达标但逐样本线性校验失败）。失败**绝不发布/不覆盖既有目标**，`attempts` 保留逐轮测量/哈希/命令诊断。
- 线性模式旁路：仅均匀 `volume`；每轮用真实 FFmpeg 流式双流对照计算 `linear_max_abs_error`（对 `input*factor`，阈值 `<=1e-5`）及比较样本数，明确报告 `fidelity_claim="sample_verified_uniform_linear_gain"`，不从 I 数值推断无损；动态明确报告瞬时衰减/占比/受限 10 ms 块/输入输出 crest/RMS/LRA（从实际流式对照和独立测量得出），`fidelity_claim="dynamic_limiting_side_effects_reported"`，并声明 sample-peak limiter 非 true-peak 普适保证。旁路报告 `fidelity_claim="bypass_no_gain_no_limiter"`。

## 4. 流式、工作文件、资源与原子发布（NR-02/NR-07）

- 全部 PCM 扫描/双流对照/哈希/样例统计用固定小缓冲流式读取（PCM 流队列块 `16384 B`、队列上限 4；每块最多 `2048` 帧；文件哈希块 `1 MiB`），绝不全量 `read()/list/array` 整片音频，不构造 6 份大 PCM；逐样本统计 O(1) 内存（含 10 ms 滑动最小 RMS 和受限 10 ms 块计数用常数状态）。
- 工作文件：每次调用在 `workdir` 内建私有随机 staging 目录；最多同时存在当前轮一对文件（PCM WAV + AAC M4A，`<=2` 个大文件）；轮次间使用 `a/b` 槽并先删除上一轮文件；不保留历史轮大文件，证据只留 JSON/哈希/脱敏命令。成功/旁路发布用 `os.replace` 原子移入目标（同 workdir 卷内）；失败/异常 `finally` 清空 staging；不覆盖既有成功目标。
- 已知格式强制 demuxer（NR-02）：本模块生成/读取的所有 WAV 用 `-f wav`（输入若为 RIFF/WAVE 或 `.wav` 也强制 `-f wav`）；AAC 输出 `-f ipod`、读取/ffprobe/测量/完整解码强制 `-f mov`；原始流输出显式 `-f f32le`。杜绝合法 WAV 被自动探测误判 mpegts；任何中间探测/解码/编码错误转显式失败结果（§2.1）。
- 资源检查：输入流式规范扫描得到精确样本数 `N` 后（不写大文件）计算 `estimated_peak_bytes = 128 + 8*N + max(4096, ceil(0.75*N)) + 65536`（2 h N=345,600,000 约 3.024 GB）；检查 `workdir` 当前文件总字节 + 估算 `<= quota_bytes`，且 `_disk_free_bytes(workdir) >= 估算 + 32 MiB` 预留；否则抛 `AudioDspResourceError` 且不创建 staging/不写输出。每轮渲染/编码后实测 staging 文件数与总字节并记入 `diagnostics.resource` 峰值，若总用量超配额即中止清理；写出前验证输出位于 workdir。
- `_disk_free_bytes` 为模块内可注入故障点（测试可 monkeypatch 注入低磁盘；只能用于故障注入，不替代正式 DSP）。

## 5. 样本级辅助数学（不与 DU-06 Registry 冲突）

仅纯函数/数据类型，不读写 IR、不注册效果、不是第二套 Registry；未来 DU-06 冻结真源类型后由主会话适配/复用，避免重复动态 volume 接口：

- `GainKeyframe(time_us:int, value:float, interpolation: Literal["linear","hold","smoothstep"])`：严格拒绝 bool/NaN/Inf、time_us<0、value∉[0,4]、未知插值；`compile_gain_curve(points, *, duration_us, sample_rate=48000, default_value=1.0)` 要求严格递增时间（重复/逆序拒绝）、`<=duration_us`、duration/sample_rate 严格 int 有界、default_value finite∈[0,4]；返回 `GainCurve.gain_at_sample(sample_index)` 按该样本时间 `n/sample_rate` 精确取值：`linear: a+(b-a)u`、`hold: a`、`smoothstep: a+(b-a)(3u²-2u³)`，`u=clamp((t-ti)/(tj-ti),0,1)`；首点之前用 `default_value`，末点之后保持末值。
- `fade_gain(sample_index,total_samples,*,fade_in_samples=0,fade_out_samples=0,curve="linear")`（curve 另支持 `"smoothstep"`）：严格 int/范围，`fade_in+fade_out <= total_samples`，样本级淡入/淡出乘数；不做隐式截短。
- `crossfade_weights(position,length,curve="linear")`（curve 另支持 `"equal_power"`）：`u=position/length`, `0<=position<length`, `length>=1`；linear `(1-u,u)`，equal_power `(cos(πu/2), sin(πu/2))`；不声称任意相关素材响度保证。
- Ducking 不在本模块先造第二接口；留待 DU-06/DY-07 冻结接入时用真实 FFmpeg sidechain 或统一引擎实现并实测（避免无 schema 约束的重复实现）。

## 6. 测试与证据计划（先红后绿，真实测量）

测试文件：`tests/p3/test_du07_dsp_helpers.py`、`tests/p3/test_du07_dsp_normalize.py`（可新增 `tests/p3/test_du07_dsp_negative.py`）。使用 DU-05 锁定 `.venv\Scripts\python.exe`，真实 FFmpeg/FFprobe 版本 `2026-10-22-git-bf0e831606-full_build-www.gyan.dev`，无 mock 处理；测试替身仅用于取消/超时/低磁盘/编码故障注入。

必须覆盖（断言不得放宽）：

1. 配置/参数边界：NaN/Inf/bool/越界/未知版本/目标扩大/输出越出 workdir/非法 timeout/quota/expected_samples/非法 cancel_event；off 0 命令不改输出；严格 JSON 无 NaN/Inf/无路径。
2. 原 N01 普通（linear，逐样本误差≤1e-5，L/R 相同，样本数精确，动态未用，`normalization_type` 不误导模式）。
3. 原 N02/V12 高 crest（dynamic 允许，≤6 轮达标，真实 limiter 副作用报告，对齐误差≤1e-4，最小 10 ms RMS>1e-4，AAC 完整校验）。
4. 原 N03 强 stress（dynamic ≤6 轮达标或无边界触碰，实际测量）。
5. 原 N04a/4b 静音与 -90 dBFS 低 gate（旁路 `silence_or_below_gate`、`target_met=false`、0 轮、PCM 规范流哈希不变、AAC 未放大/样本精确）。
6. 原 N05 10 s fade + 刻意数字静音（linear 逐样本误差≤1e-5、PCM 静音窗 peak/rms≤1e-7、AAC 静音窗≤1e-3、fade 单调、保持段无新静音）。
7. 原 N06 12 s 左右不同内容（dynamic 达标、L/R 非单声道、频段无串漏、稳定窗缩放一致、受限联动副作用报告）。
8. 原 N07 多采样率 32/44.1/48/96 kHz 8 s（linear 达标、样本精确、频率/缩放误差）、44.1 kHz 12 s 高 crest 动态达标；另 mono 输入复制 L/R 与 stereo 保留独立。
9. 独立反例：R01b ceiling 平台 → `no_progress_at_ceiling` 及时失败（≤4 轮、<6）且无输出；R02b ceiling 下限 → `limiter_ceiling_floor_reached`，3 轮，PCM TP 超界不伪造成功；R03b +36 增益上界（同时覆盖 NR-02 曾被误判 mpegts 的 4 s 1 kHz 0.001 中间 WAV）→ 显式 `gain_bound_reached_or_no_change` 2 轮、所有命令 WAV 读取含 `-f wav`、无异常/无输出；R04 -24 下界 → 安全失败；R05 无动态许可 V12 短版 → `authorization_required`、0 轮、0 次 alimiter、不改目标；R06a 0.1/0.25 s 可听 → `unmeasurable_too_short` 独立失败，不是静音；R06b 0.5 s → linear 达标；R07 fade+静音高 crest → 6 轮 `max_attempts_exhausted` 安全失败且记录静音窗统计；R08 单侧 0 → dynamic 达标、PCM 右声道精确 0、AAC 样本精确；R09 反相 → dynamic 达标、PCM/ AAC TP 与反相残差实测；R10 20 s 压力 → 第 6 轮成功且不被 no-progress 误杀。
10. 负向工程路径：已存在目标在失败/取消/超时/配额/低磁盘/注入编码故障后字节不变且无 staging 残留；取消中途触发 `AudioDspCancelled`；超时触发 `AudioDspTimeout`；低配额与 monkeypatch 低磁盘触发 `AudioDspResourceError`；注入编码故障转 `normalization_target_unmet`/`dsp_pipeline_failed`；20 s 向量记录实测 staging 峰值字节/文件数（≤2 大文件）且受估算/配额约束。
11. 样本级辅助数学纯函数：linear/hold/smoothstep 样本值、默认值/端点、fade、crossfade、非法输入拒绝。

证据目录 `docs/evidence/DU-07/dsp-implementation/`：`contract.md`（本文件）、`first-red.log`（实现前测试首次红，原样保留）、`commands.log`、`pytest-final.log`、`results.json`、`hashes.json`、`summary.md`。若过程中出现失败，保留首红/失败日志并复测，不放宽断言；合成媒体仅放 `runtime/`，证据不嵌媒体/秘密/长 Base64。`summary.md` 记录实际 SHA、命令、实测值、失败与修复、限制（2 h 未实际运行、sample-limiter 高频 true peak 边界、R-07-2 未执行、HC-07 延期）、后续 DU-06/DU-05 固定产品整合步骤。本模块定向测试绿不等于 R031/AT031/DU07 完成。
