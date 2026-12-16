# DU-07 R031 实现与本地实测证据（固定产品/测试 SHA 77a1e0a）

日期：2026-12-16  
状态：**Developer 实现与本地实测完成，待独立 Reviewer 对固定新 SHA 复查；不自签 R031、AT031、完整 DU-07、HC-07。** 仅收敛 R031（自动避让+最终混音归一化+用户手改保护），未扩 R031/DU08/高级DSP/新关系表/新模型/独立调度器；未操作 DU09/DU10/main；未 push/PR/合并/公网/付费Provider/读取 `.env` 旧Key/私有媒体/18004/陌生进程。

## 固定对象与环境

- 基线：`4683d900238948679f4f389b66836c7c470535bf`（R030 R2固定证据，产品 `efe004b`；R030切片独立R2证据 `2103d56` 仅R030，不等同完整DU07）。
- D1原契约：`3b0d6bad1d2178f6d211eb0ce9496cfe5678cd93`；D1补充01（实现前提交，纠正旧hash/stale/重试/同意scope/全局目标/侧链保护）：`9989a7a0dc84ca97a464c3189fc8d9b9f0533992`；原 `contract-d1.md`/`probes/` 首红未覆盖。
- **最终固定产品/测试 SHA：`77a1e0a77e2ca20d5e1e331cfa346439199398ae`**（branch `feat/phase3-du07-r031-20261216`，worktree `C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-du07-r031-20261216`）。
- 验证使用原 DU05 venv 绝对路径、`PYTHONPATH=<worktree>`、已有 PATH FFmpeg/FFprobe，`web/node_modules` 为本地 junction 指向既有锁一致副本，无安装新依赖。E2E 端口15673/18602/19691启动前查无占用、`reuseExistingServer=false`，结束后无残留。
- 固定 SHA 后仅新增本 `implementation/` 证据文件；`git diff 77a1e0a -- server tests/p3 web/src web/e2e contracts docs/ARCHITECTURE.md docs/RTM.md docs/ROADMAP.md docs/DECISIONS.md README.md` 为空。DSP两模块及4份正式DSP tests相对`4683d90`（已审`163a503`字节）diff为空。

## 实现摘要

1. **单一旧快照/冻结Job canonical边界**（`server/timeline.py`）
   - `_timeline_payload/_timeline_serialized/_ref`：`Timeline.model_dump` 后仅省略默认新字段（`audio_master={"normalization":"off"}`、`protected_properties=[]`），已有字段顺序/旧raw字节/旧hash不变；非默认字段保留。
   - `_load_ref`严格校验 `row.payload_hash`、raw `payload_json` UTF-8 sha256、严格 typed Schema(`extra=forbid`/ObjectId/有限范围)与canonical序列化hash，不符500 `timeline_invalid`；`_store`/history/rebase/字幕恢复/export/preview/subtitle冻结/`_frozen_timeline`/preview input_digest共用边界；旧row不重写。真实旧raw夹具 `tests/p3/fixtures/du07_r031_old_raw.json` 的旧ref `2ad305ef...f8dc`、旧 export/preview/subtitle input hash保持精确；旧导出/字幕冻结输入通过同一canonical校验；未知字段/篡改/坏hash拒绝。回滚旧二进制不能读新增非默认字段（未伪造兼容）。
2. **Schema/Registry/统一命令**（`effects.py`/`timeline_models.py`/`timeline.py`/`agent.py`/`models.py`/`app.py`）
   - `REGISTRY_VERSION="du07.1"`；新增music-only `ducking@1`：`enabled(boolean)`、`threshold_db[-60,-6]`、`ratio(1,20]`、`attack_ms[1,500]`、`release_ms[20,2000]`、`amount_db[1,24]`，无动态属性/keyframes；显式单位；Registry含只读normalization preset/算法/目标/容差/6轮上限/限幅器描述；每Clip最多4效果上限保持。
   - Timeline新增typed `audio_master`(默认off)与`protected_properties:["audio_master_policy"]`；新增`set_audio_master`命令加入手动/Agent联合与提示；48k限制。`ProtectedProperty/PROTECTED_PROPERTIES`48项，`MAX_AUTHORIZATION_GRANTS=48000`（capacity上界，非实际对象数）；开放 `POST /normalization-scope-previews`、`POST /normalization-authorizations`；OpenAPI 31 paths + 生成TS同步。
3. **音乐自动避让**（`server/timeline_render.py`）
   - 侧链取处理后原声轨stem（遵循volume/mute/keyframes/fade/绝对样本对齐，求和为stereo）；无原声/静音/muted原声侧链为anullsrc/零，不duck。仅music `ducking enabled=true` 在其自身音量/关键帧/fade/crossfade后应用 `sidechaincompress`，固定makeup=1/knee=1/link=maximum/detection=rms/level_sc=1，`mix=1-10^(-amount_db/20)`封顶最大衰减。
   - **双方1s保护尾再精确trim**（main与sidechain均pad到total+48000后压缩再atrim=total_samples），修复探测03暴露的`sidechaincompress` EOF补零；不改任何视频/字幕/其他Clip属性/用户手改字段；保留R030先精确PCM混音WAV再封装。
   - 手动关闭走`enabled=false`保留effect记录并保护`effects.ducking.*`；`_clip_field`缺省ducking返回None；Agent改/删受保护ducking、等效volume/gain/fade触发exact字段或`audio_gain_policy`；`audio_gain_policy`加入ducking参数与有界processed-original控制快照，Agent改受保护ducking所依赖原声clip音量/淡变/区间等产生music `audio_gain_policy`冲突（测试定向覆盖）。
4. **完整最终混音归一化与AAC copy**
   - 渲染顺序：所有stem（含ducking）→ `amix normalize=0` + 总线 `alimiter=limit=0.95:level=0:latency=1` → 精确 `audio-mix.wav`(pcm_f32le,total_samples) → [normalize] 已审 `normalize_audio` → 最终H.264/AAC MP4。normalize off保持R030现有路径（240000/204800、连续PTS、priming1024、discard640/0不回退）。
   - normalize on时资源预检stems+mix+DSP估算/磁盘/64GiB上限；因已审DSP `_ordinary_path`普通Windows路径不能超260，渲染器将精确混音以hardlink或复制放入唯一短系统临时工作区(同一DSP不可变pair语义)，DSP成功后只使用 `result` 不可变 `pcm_output/aac_output/pair_manifest`（`resolve_audio_pair`单引用校验），封装用 `-c:a copy` 直接复用已测AAC，不重建hint、不重编码AAC/PCM；无论成败/取消删除短临时工作区。
   - 发布前审计最终MP4：默认`-xerror`完整解码样本精确==quantized total samples、解码PCM SHA与DSP `aac_output`解码PCM SHA逐位相同、包数=`ceil(N/1024)+1`、首pts=-1024/skip1024、每包duration1024、数据PTS连续、末discard=`ceil(N/1024)*1024-N`、无意外中间裁剪、AAC 48k stereo/priming1024/duration_ts精确；最终容器独立loudnorm复测（测试中）在登记容差。
   - 线性不可行DSP返回 `authorization_required`且0动态：Job失败 `normalization_dynamic_authorization_required`，不发布、旧Artifact/current保留；动态仅在显式单次授权后 `allow_dynamic=true`（上限6轮/增益界/TP门槛不降），报告 `max_sample_reduction_db`（20s产品测试>25dB，探测约30.569dB）；`silence_or_below_gate`明确`target_met=false`、warning、不冒充-16达标；`normalization_target_unmet`/`unmeasurable_too_short`/超时/资源/取消不发布、安全message无路径/stderr、旧成片不变。
5. **单次许可、用户显式同意、全局保护与发布fence**
   - `audio_master_policy`全局冲突/授权仅合法 `clip_id==timeline.id` + `property=="audio_master_policy"`；真实Clip冲突不得用timeline.id，未知Clip目标拒绝；手工`set_audio_master`保护master，Agent改master在master受保护或存在受保护音频Clip时只生成1条全局冲突（old/new含audio_master+受影响保护Clip策略/value与digest），1条exact grant单次消费；不伪造每Clip grants；Agent选中Clip上下文不得改全片master（`outside_selected_scope`）。
   - 渲染级 `normalization_authorization` 绑定owner/project/timeline_id/base_revision/timeline_ref/purpose/audio_master/preset/algorithm/expected_samples/allow_dynamic/overrides_protected_audio/affected_protected_clips+scope_digest/candidate_fingerprint；scope预览返回准确受保护Clip/属性与摘要及动态风险文字；创建必须携带 `ack_scope_digest`，服务端事务内重算匹配；不同preview/export各自purpose单次令牌；`jobs.create(before_create=...)`同一`BEGIN IMMEDIATE`校验并写不可变 `normalization_authorization_consumption`；普通幂等重放/缓存命中/活跃去重不重复消费，缓存命中不消费新提交token且不回显未采用token；`jobs.retry`拒绝复制归一化权限/重试被消费或动态/覆盖许可失败的任务；`plans._queue_next`自动render不复制权限，需要覆盖时拒绝，普通off路径保持。
   - 仅normalized preview/export在Artifact ready+成功receipt同一SQLite写事务复核当前`active_timeline_ref`==冻结ref、取消/项目active/租约/授权consumption candidate匹配/最终输出content_hash；期间手改推进revision则Job失败`stale_job`、pending文件/发布文件清理、无ready normalized产物/成功receipt，旧成功Artifact/current/下载字节不变；普通off路径保持DU03-06历史发布语义。成功同事务写不可变 `normalization_render_receipt` 绑定artifact_id/content_hash/audio_mix/pcm/aac/解码PCM hash/授权id/mode/测量。
6. **最小GUI/预览/兼容**（`web/src`）
   - TimelineEditor新增music ducking开关/阈值/比率/起音/释放/最大衰减输入与“保存自动避让”、工具栏“响度归一化开关”、归一化策略提示；新增 `NormalizationConsent` 角色对话框（显示purpose、范围摘要、受保护Clip/属性、动态限幅风险，勾选后重取范围，用户确认后才调用创建授权/导出或预览）。
   - ducking或normalize开启时 TimelinePreview/WorkspacePage 标“渲染预览”，RenderedPreview使用低清真实任务并复用相同renderer/Registry/preset；低清preview缓存键含canonical timeline/ref/assets/Registry du07.1/config(compiler+normalization preset/algorithm)/permission；旧du06.1预览config stale。
   - 文档同步：`docs/ARCHITECTURE.md`新增R031实际接入；`README.md`、`docs/README.md`、`docs/RTM.md`、`docs/ROADMAP.md`、`docs/DECISIONS.md`更新当前状态（HC-04已PR23 yi-1127补验通过候选0fd0bae；HC-05 Draft24/HC-06 Draft25依赖式已发仍未过；R030仅切片独立R2通过；R031待独立Reviewer；HC-07未签）及验证上限/说明。

## 实际验证（全部在固定 SHA `77a1e0a` 或标明首红）

### 首红/中间失败与设置失败（原样保留，不覆盖）

- **实现前兼容首红** `first-red-compat.log/xml`：在改动前对旧raw fixture测试，`1 failed in 2.11s`，`TimelineService` 尚无 `_timeline_serialized`（真实先红）；实现后同一测试修复通过。
- **长Windows路径首红** `intermediate/impl-first-tests-02.log`/`04.log`/`debug-longpath.log`：归一化测试在pytest深临时目录运行时DSP普通路径超过260，`tempfile.mkdtemp`/publish报`publish_failed`/worker `internal_error`；定位后使用短私有系统临时工作区（DSP模块不改），后续测试绿。
- **测试夹具错误首红** `intermediate/impl-first-tests-11.log`：deep路径测试表达式漏括号 `TypeError`；修正测试后绿。
- **既有测试夹具适配首红** `intermediate/impl-regression-01.log`/`03.log`：旧版本/41上限/Registry期望断言4类失败（合法契约变化已同步）以及 `_persist_timeline` 夹具使用非canonical raw导致3项`timeline_invalid`；更新夹具走 `_timeline_serialized`、同步版本48/48000/ducking联合后 `4 passed`，最终累计95 passed。早期R030 E2E/样式首红日志保留于runtime与`e2e-r031-01.log`（Playwright对话框因CSS隐藏，修复可见样式后通过）。
- **D1合成探测**：原`ducking-probe-01/02/03`首红与`04`绿、`normalization-probe-01`绿原样留在上一级，不改写；发现sidechaincompress EOF需双方1s保护尾、release=250ms需约0.8s settle，并用于产品实现与测试窗口。

### 固定 SHA 后最终结果

- **后端累计** `final-backend-02.log/xml`：**95 passed, 1 warning in 336.12s (5:36)**，串行有界未跑DSP245/全仓三根/其余E2E。分模块：
  test_du07_r031 18 + test_du07 6 + test_du07_r030_review_fixes 5 + test_du06 11 + test_du06_media 12 + test_du06_contract 12 + test_du06_boundaries 4 + test_du06_recovery 1 + test_du06_preview_long_paths 1 + test_du04_contract_fixes 6 + test_du05_contract 3 + test_du05_boundaries 5 + test_du05_review_contract 5 + test_du05 6 = 95 passed。
  覆盖：旧raw/旧Job兼容、canonical篡改拒绝、ducking 6s真实288000样本包络/纯静音/无原声/loop/44.1k/多music/极端release2000/amount24、normalize线性5s真实MP4、动态20s真实MP4独立loudnorm与DSP AAC解码hash逐位、动态未授权4s保旧、权限scope ack/单次消费/缓存不消费/旧rev拒绝、全局保护1 grant/exact/跨表示/侧链控制、publish fence在mix/DSP/发布前3边界及preview fence、失败/取消/资源/未达保旧/retry guard、silence bypass、深含引号/方括号/分号数据根preview/export、OpenAPI/TS/真实API/GUI。
- **Web** `web-check-final-02.log`：`npm run check` typecheck通过、**18 test files / 100 tests passed**（含新增`NormalizationConsent.test.tsx`3项）、vite build通过；耗时约9.90s测试、build约930ms。
- **真实浏览器E2E R031** `e2e-r031-final-02.log`：**1 passed (32.7s，test 12.7s)**（端口15673/18602/19691启动前查空、结束后无残留）：上传含原声视频与配乐WAV→GUI加轨→设置music ducking并保存→开启归一化→对话框显示当前受保护music Clip/ducking字段/scope摘要→分别确认preview/export两次不同purpose单次授权→preview/final真实FFmpeg Job成功；最终JSON `final-e2e-r031-metrics.json`：preview/final均 **96000样本（2s×48k）**、95 AAC包、data94、首pts-1024、末pts95232、末discard256、priming1024、`linear_gain` target_met=true、preview/final解码PCM最大差≤1e-5；两个receipt/authorization_id按purpose分离；媒体hash见`media-manifest.json`（视频/截图仅留ignored runtime，未提交）。
- **受影响R030 E2E** `e2e-r030-affected-final-02.log`：**1 passed (32.7s，test 12.5s)**，端口无残留；保持R030 5s/240000样本、连续AAC包、正确priming/discard640、preview/final全长一致与撤销语义；媒体hash见manifest。
- **OpenAPI/文档** `openapi-check-final.log` **CHECK OK paths=31**；`docs-check-final.log` 通过（54历史blob、62映射、14 DU、1038活动链接）；`media-manifest.json`记录最终合成媒体/截图/JSON的运行路径、bytes、sha256；未提交媒体/Base64/秘密。
- **不变量核对**：`git diff --exit-code 4683d90 -- server/audio_dsp.py server/audio_dsp_mux.py tests/p3/test_du07_dsp_helpers.py tests/p3/test_du07_dsp_normalize.py tests/p3/test_du07_dsp_review_fixes.py tests/p3/test_du07_dsp_r2_fixes.py` = 0（DSP两模块与4份正式DSP tests全未变）；`git diff --name-only 77a1e0a -- server tests/p3 web/src web/e2e contracts docs/ARCHITECTURE.md docs/RTM.md docs/ROADMAP.md docs/DECISIONS.md README.md` = 空。

### 最终固定前后的唯一测试收紧

首次固定候选 `087b0d5` 后，为满足纯静音/静音原声±0.3dB定向验收，进一步收紧 `test_r031_ducking_real...` 的初静音/尾窗断言至±0.3dB、`test_r031_ducking_muted_original...` 音乐幅度相对0.20在±0.3dB内（不放宽任何门槛），形成最终固定 `77a1e0a`；`087b0d5` 的95项后端日志保留为 `intermediate/final-backend-before-test-tighten.log/xml`，随后全部最终后端/Web/E2E均在 `77a1e0a` 重新实跑通过。

## 未运行/限制/待独立复核

- **独立Reviewer未执行**：不自签 R031/AT031/完整 DU07。待独立 Reviewer 读取D1/补充、固定产品`77a1e0a`与最终证据HEAD，亲自复测真实媒体包络/最终MP4样本/LUFS/TP/授权/consent/fence/旧snapshot。
- 未运行真实 Qwen/Agent/ASR 或任何付费 Provider；Agent命令/授权使用既有loopback测试；无 `.env`/旧Key/私有媒体/新依赖/新模型。
- 未做人类试听/创作质量/HC-07；未验证真实语音/环境声误触发、听感、动态限幅听感与创作取舍；HC-04已由PR23候选0fd0bae补验通过（用户提供状态），HC-05 Draft24/HC-06 Draft25依赖式已发仍未过；R030仅切片独立R2通过。
- 未真实运行2h全规模/真实磁盘写满/长时取消、POSIX/Linux/UNC/网络盘/跨登录会话服务器（DSP workdir guard仅同Windows登录会话Local mutex；短临时工作区跨盘fallback copy与配额预检未在真实2h盘验证）、全播放器/硬件兼容/AAC true-peak绝对保证；`normalization_type`仅loudnorm测量元数据，不作为模式依据。
- 未重复DSP245、全仓三根或其它22个E2E；未触碰 main `2d94641`/DU09/DU10/旧现场；无push/PR/合并/公网部署。旧二进制不能反向读取含新字段的新快照（回滚限制已在D1/架构说明）。
