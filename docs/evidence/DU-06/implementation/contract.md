# D-06-1 · 基线、实施契约与冻结测试规则

开始：2026-12-16（实际墙钟见 commands.log）；分支 feat/phase3-du06，
HEAD `9f4c1f95c8996d3285d3fb8b065046d1c3c476fd`，继承产品 DU05 `6e3ce79`。
首次 status 仅 `?? docs/evidence/DU-06/`（两份已完成的环境安装日志）。
不重装依赖、不读旧 .env、不新增付费调用、不修改 DU09。
HC04–08 延期依据为 `../../UNATTENDED_DU05_DU08_20261216.md`；
最后实际通过人类关卡为 HC03。R06 待独立 Reviewer，不由 Developer 代签。

## 调用链与迁移

GUI / AgentProposal → 严格判别联合命令 → TimelineService._prepare_candidate →
全量 Registry / 时间 / 归属校验 → 既有 BEGIN IMMEDIATE + CAS + 历史快照。
Worker 从冻结正式 IR 编译真实 FFmpeg；不建立第二编辑真源。
保持 Timeline schema_version=1，新增字段均有兼容缺省值，Registry 独立版本
`du06.1`；旧空 effects/transitions 无需写回或破坏历史 hash。
SQLite 保持 v2。OpenAPI、生成 TS、调用方、精确版本断言同步。
DU05 E1/E2/E5/E6/E7/E8 不在本分支抢修，待主会话给出固定修复 SHA。

## 参数与 Schema

`GET /api/effects` 返回 Registry 参数 JSON Schema、单位、范围、默认、动态
支持、浏览器预览能力、FFmpeg 实现标识及测试引用。未知 ID/version/参数、
bool-as-number、NaN/Inf、超范围和不支持动态参数均拒绝，不能静默忽略。

- transform：scale 0.1–4（倍，1）；position_x/y -1–1（画布比例，0）；
  opacity 0–1（1）；crop_left/top/right/bottom 0–0.9（画布比例，0）。
  对向 crop 之和必须小于 1。上述全部可动画。
- volume：gain 0–4（倍，1），可动画，乘以 Clip.volume。
- fade_in/out：start_us、duration_us 为 Clip 局部整数微秒；非动态，
  start+duration 不超 Clip，duration 至少一帧。即时预览。
- Keyframe：property、time_us、value、interpolation=linear|hold|smoothstep；
  同属性时间严格递增且 [0,duration]，每属性最多 100 点。
  smoothstep 明确定义 `u*u*(3-2*u)`；hold 为左值保持，到右端切换；
  端点外保持首/尾值。静态默认由 Registry 补齐，不由两端猜测。

有效命令例：
`{"type":"set_effect","clip_id":"c1","effect":{"registry_id":"transform","version":1,"params":{"scale":1.2},"keyframes":[]}}`；
`{"type":"set_keyframes","clip_id":"c1","registry_id":"transform","property":"opacity","keyframes":[{"time_us":0,"value":0,"interpolation":"linear"},{"time_us":1000000,"value":1,"interpolation":"linear"}]}`。
无效例：scale=true/5；unknown params；动态 fade duration；重复/倒序/越界点；
crop_left+crop_right>=1；视频使用 volume 或音轨使用 transform。
实际可执行完整样例由 test_du06*.py 保存，不以省略对象冒充完整 IR。

## 转场时间与保护

set_transition 使用 clip_id、可选 to_clip_id、transition_type、duration_us、
可选 start_us 和显式 ripple_mode（linked / all_downstream）。
hard_cut duration=0；fade_in/out 在单 Clip 内；fade_black 为两片内部
淡出/淡入，保持时长；cross_dissolve 为相邻 Clip 显式重叠。
5s 红 + 6s 蓝，设置 1s dissolve 后蓝起点=4s，输出末端=10s；
Renderer 使用该绝对位置，不再扣一次。更新/移除转场先恢复旧 overlap 再应用新值。
一个 Clip 的入/出转场总长不得超过 Clip；短于一帧、超长、多邻接
不兼容、非邻接和间隙拒绝。后续 trim/move/reorder 若破坏已声明
转场，整批拒绝，必须显式在同批先调整转场。

linked：移动目标及其下游视频的联动原声/源字幕；独立音乐和独立字幕保持。
all_downstream：额外移动起点在旧接缝之后的独立音频/字幕。
提交前 POST `/api/projects/{id}/command-previews` 返回实际候选与 changes，
GUI 显示总时长、每对象旧/新位置；该 API 不写 revision / undo / 授权。

手改保护扩展到每个静态参数、每个属性的关键帧数组与 outgoing transition；
不使用整个 effects 字段粗粒度保护。新 effect、修改、移除、trim 导致
重映射、删片均经相同差异算法；Agent 不得绕过。授权 property Schema
包含同一 allowlist，旧/新摘要、候选指纹、revision、单次消费保持 DU05 语义。
trim 将原局部时间减去裁掉头部的播放时长；在保留区间边界采样插入关键帧，
保留原曲线（smoothstep 子区间用明确曲线区间参数，不能重新拉伸）。
延长范围端点外保持。替换后以新时长裁剪已有点并显示变化。

## 预览与发布

即时基础渐变、近似 transform/volume 关键帧明确标注；
cross_dissolve / fade_black 走真正 640×360、30fps、48kHz 的持久
timeline_preview Job，不复用 720p 正式 Artifact。缓存输入含 project/owner、
Timeline ref/revision、所有 Asset hash、Registry version、分辨率与配置；
同输入并发去重，失效文件不得命中，重试保留旧 attempt。
预览在独立 Artifact kind=preview 存储，不更新 last_success_artifact_id、
render_input_hash 或 workflow_stage。鉴权、CSRF、租约 fencing、取消、
完整解码、hash 校验与当前 revision 匹配全部为服务端责任。
浏览器项目/id/revision 双重 fencing；旧响应仅可标历史，不能回滚当前预览。

## 冻结验证门槛

真实 FFmpeg 逐种转场/效果，ffprobe + 完整解码；
10s 样例必须 300 帧；正式规格 1280×720 H264/yuv420p/AAC48k stereo；
低清必须 640×360（不是正式成片按钮换名字）。
色卡采样 RGB 容差每通道 12（有损编码）；关键帧和基础渐变固定时间采样；
字幕边界最多一帧；PCM 包络/频率投影按测试冻结预期比较。
首失败日志用唯一文件保留，不能覆盖后假称首轮通过。
最终根 pytest、web check、官方 E2E 全量、OpenAPI、文档校验；
未运行、skip、正式 Qwen/ASR（缺授权）、独立 R06、HC06 均明确登记。

## D2 实施补充（不降低冻结门槛）

已只读 DU07 preflight 原始提案（三文件），未复制/修改其目录。
volume 统一定义为 `Clip.volume * Registry volume.gain(local_time)`，DU07
必须复用而非另乘一份。动态 gain 改用逐样本 `aeval`，左右声道独立；
mono 明确复制到左右，stereo 保留两声道，不使用默认 -3.0103dB 矩阵。
静态 volume/muted 保护对新增 gain/曲线/视频关联转场投影为
`audio_gain_policy`；同一 transform 属性静态值/关键帧跨表示覆盖使用
`effective.transform.<property>`，opacity 与 fade 跨表示覆盖使用
`visual_opacity_policy`。授权枚举同步，仍是一次精确候选的逐字段授权。

测试基础端口支持 `AICLIP_E2E_API_PORT/WEB_PORT/PROVIDER_PORT`（默认保留
18002/15173/19091）；DU06 用 18602/15673/18603，与 DU05 和既有18004
隔离。API、Vite、Provider、Worker及测试 HTTP 调用从同一配置派生；
`reuseExistingServer=false`，不杀/复用其他会话服务，不延长既有超时。
