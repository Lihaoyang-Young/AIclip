# DU07 D1 前期契约提案（未实现、未签核）

日期：2026-12-16（原始命令日志用UTC）。读取HEAD：`9f4c1f95c8996d3285d3fb8b065046d1c3c476fd`。角色仅为Developer前期契约/DSP测量协作者，不是DU07实现者或独立Reviewer。

## 1. 范围、依据和当前事实

已读 `AGENTS.md`、`docs/PROJECT_PLAN.md`、`docs/ROADMAP.md`、`tasks/DU-07.md`、PRD R030/031、RTM对应行、ACCEPTANCE AT030/031及G01～08、ARCHITECTURE C04～08、无人值守授权；已读下表真实代码/断言。HC03是路线图最后明确通过的人类关卡；HC04～08延期不是通过。最新授权允许前期推进；本委派仍只允许写本preflight及 `runtime/du07-preflight/`，不提交/push、不改共享文档/产品/测试、不操作DU09、不读旧.env/Key、不新增付费ASR。

| 读取位置 | 已有行为/缺口（不是新发现签核） |
| --- | --- |
| `server/timeline_models.py:15-28,57-85,227-323` | 微秒、两小时、1000 Clip、0～4静态volume；Effect/Transition是扩展容器；现有命令只有set_audio等，尚无本提案API；DU05保护字段是有限枚举 |
| `server/timeline.py:726-734,796-859` | linked_group会整体裁源/移动；仅current编辑并不永久解联；trim字幕当前按r=1差值；不能直接用此组实现有偏移的J/L再继续linked trim |
| `server/timeline.py:998-1062,1239-1316` | set_audio仅音频轨；资源/源引用全量校验；候选深拷贝+逐字段保护；目前只比较已枚举Clip字段，非Clip全局配置/新Effect不会自动受保护 |
| `server/agent.py:51-67` / `server/models.py:555-591` | Agent提示+判别联合、授权字段枚举均须同步；只改Schema会造成实际模型不会调用/授权无法表达 |
| `server/timeline_render.py:288-406` | 源→重采样→s16 PCM→atempo→静态volume→旧淡黑audio fade；绝对样本delay、amix normalize=0、sample limiter0.95、AAC；没有duck/loudness/dynamic gain |
| `core/editor.py:107-163,207-250,265-347` | 旧每段PCM避免AAC接缝填充；音乐0.2+总线限幅；坏音乐可见回退；无duck/R128 |
| `core/transcription.py:26-85,99-141` / `server/timeline_subtitles.py:168-189` | ASR返回源时间；已有恢复按视频锚映射且支持r；不得因J/L偷偷重跑ASR或以视频位置覆盖音频锚 |
| `web/src/components/TimelinePreview.tsx:116-148,192-239` | 所有声音来自独立audio元素，画面muted；WebAudio静态0～4增益；80ms重同步阈值是近似预览，不是DSP采样精度保证 |
| `tests/test_editor.py:63-94,113-133` | 连续音频/格式/静音尾与失败保留 |
| `tests/p3/test_du04_review_timeline.py:314-424` | 音乐只循环选中源区间、频谱断言；不能退化成只查音轨 |
| `tests/p3/test_du04_contract_fixes.py:415-435,569-600,649-681` | 源/字幕联动、锁定联动对象整批回滚、仅替换当前轨不污染旧源 |
| `tests/p3/test_du05_boundaries.py:694-735` | 手改volume的等待授权/重启后批准/新revision |
| `tests/p3/test_du03_workflow.py:2344-2404` | 真PCM音乐频率、淡黑、缺失/损坏配乐可见回退且保留旧成片 |

DU06另一工作区尚未冻结；**没有读取、改动或假定其Registry/关键帧/preview API已存在**。下面名字是具体待衔接提案，不能直接发给当前服务。DU06冻结后逐项对照真实字段，采用其同一Registry/命令入口/时间函数，避免第二套实现。音量关键帧在DU06需求R028与DU07实际混音执行间有重叠，应明确由谁交付并做累计回归，不重复乘增益。

## 2. 推荐IR（逻辑形状；待DU06固定Schema适配）

保持源只读、整数微秒、正有理数速率、半开区间、48k立体声正式输出。旧IR的缺省行为必须仍是无新增处理；不要以metadata任意JSON绕过类型校验。

1. `Clip.volume`保留0～4**静态线性幅度乘数**，0是真静音；GUI可显示dB但服务端仍同一量纲。Registry动态volume曲线为额外无量纲乘数，默认1；有效增益公式见第5节。若DU06已把volume定义成绝对值，必须统一一次迁移，而不能再叠加另一个volume效果。
2. Registry注册 `audio_gain@1`、`audio_fade@1`、`audio_ducking@1`（仅音频Clip）。每种至多一个实例，参数typed、extra forbid；不收任意FFmpeg表达式/工具代码。
3. 音频跨淡化用现有 `Timeline.transitions` 的新受控type `audio_crossfade`，两端是音频Clip而非视频Clip；curve明确 `linear` 或 `equal_power`。duration仅验证**已有重叠区**，编译器不再扣时长。两个音频实例复用Asset也必须有不同Clip ID。
4. 推荐增设typed `Timeline.audio_master`，缺省 `{normalization:null}`；参数包含I/TP/LRA目标、容差与算法版本。响度是实际最终混音结果的性质，不应把“每段分别归一化”冒充整个成片达到目标。此新增全局域需要第4节保护和命令引擎扩展，当前v1不是现成功能；冻结前由主Developer确认可加字段或明确schema升级迁移方案。
5. 推荐原声音频Clip增设typed `audio_link: {video_clip_id, mode:"split", subtitle_clip_ids:[...]}` 作为来源/关系说明。拆分后音频及其源字幕使用**新的独立linked_group_id**，不再和视频共组；视频引用不是强制等时/等源裁切约束。与播放真源仍是各Clip的source/timeline区间，不从offset再生成第二份时间。

效果片段示意（缺少完整Clip其余必需字段，不是当前有效API样例）：

```json
{
  "volume": 0.8,
  "effects": [
    {
      "registry_id": "audio_gain",
      "version": 1,
      "params": {"volume": 1.0},
      "keyframes": [
        {"property": "volume", "time_us": 0, "value": 0.25, "interpolation": "linear"},
        {"property": "volume", "time_us": 1000000, "value": 1.0, "interpolation": "hold"},
        {"property": "volume", "time_us": 2000000, "value": 0.5, "interpolation": "linear"}
      ]
    },
    {
      "registry_id": "audio_fade",
      "version": 1,
      "params": {"in_us": 200000, "out_us": 300000, "curve": "linear"},
      "keyframes": []
    }
  ]
}
```

关键帧采用DU06真源类型与属性名后调整上例；时间是Clip**局部播放时间**，不是源时间。keyframe的interpolation作用于该点到下一点；端点外保持首/尾值，0点无keyframe则使用params.volume；linear为 `a+(b-a)u`，hold为左值，smoothstep为 `a+(b-a)(3u²-2u³)`，`u=clamp((t-ti)/(tj-ti),0,1)`。最后端点可等于duration作为边界值，播放仍不包含该点。禁止同属性重复时间、逆序、越界、NaN/Inf/bool代数、未注册动态参数；零增益不能用log插值。

动态gain值建议同样限0～4；静态与动态相乘最高16，编译/预览不可偷偷夹到4，必须依总线峰值策略治理并向用户显示超载提示。

`audio_fade`：in/out均≥0，分别≤Clip duration且和≤duration，超限拒绝而非悄悄夹短；边界目标为从0到1/从1到0。若与跨淡化叠加，乘积明确展示，不偷偷取消。loop先重复**选中源区间**，再按整个Clip局部时间施加动态/fade，不在每个循环重复fade。

`audio_ducking`参数建议：

```json
{
  "control_clip_ids": ["dialogue-a", "dialogue-b"],
  "threshold": 0.02,
  "ratio": 8.0,
  "attack_ms": 20.0,
  "release_ms": 250.0,
  "knee": 1.0,
  "makeup": 1.0,
  "detection": "rms",
  "algorithm_version": 1
}
```

仅music目标；control必须是本Timeline已选原声音频Clip，去重、非自身、不得形成反馈链。控制是按**成片绝对样本**对齐后的可听原声，尊重mute/静态gain/关键帧/fade/crossfade；控制静音时音乐不降，轨道空白是零。用户明确把这些原声作为对白控制源，不把所有环境声宣传成“识别到对白”。可复用已有ASR cue标记辅助选择，但源字幕映射后才能用；没有字幕时明确说明基于原声能量，不新增付费识别。真实语音/环境声误触发与听感仍待产品实测。

参数范围建议threshold[0.001,0.5]线性幅度、ratio[1,20]、attack_ms[1,1000]、release_ms[20,2000]、knee[1,8]；makeup固定1，detection仅rms，所有浮点有限且拒bool。保护尾长须按冻结参数和FFmpeg版本验证；实验只证明默认release250 ms时补1 s有效，不能外推所有参数都安全。

## 3. 命令、时间关系与有效/无效例

统一 `POST /api/projects/{id}/commands`，沿用timeline_id、expected_revision、idempotency_key、context、authorization_refs；owner/actor只能服务端派生。

待增命令语义：

- `split_audio(clip_id, video_clip_id, subtitle_mode:"follow_audio"|"keep_timeline")`：仅接受确实同源的原声/视频实例；检查所有会修改的音频/字幕锁；创建独立音频组与来源关系。不是从视频再复制一条重叠音频。follow_audio只认该实例的源cue，不按同Asset全局抓字幕。
- `set_effect/set_keyframes`：复用DU06真实字段，对audio registry capability验证，不另开裸patch接口。
- `set_audio_crossfade(from_clip_id,to_clip_id,duration_us,curve,placement:"existing_overlap")`：两端严格存在/同音频链/真实重叠长度等于duration；如需移动，先由同批move_clip做显式位移，预览列全变化。跨越第三Clip、同一端同时出现多重fade边、音频→视频、loop歧义均拒绝。
- `set_audio_master(normalization:null|{target_i_lufs:-16.0,target_tp_dbtp:-1.5,target_lra_lu:11.0,tolerance_lu:0.5,algorithm_version:1})`：修改Timeline typed域；必须纳入undo/redo、hash、保护和Agent候选，不能只是导出时的隐式开关。目标范围建议I[-30,-9]、TP[-6,-1]、LRA[1,20]；容差由服务端preset冻结，不让客户端随意增大来伪通过。

J-Cut候选整批（提案，当前服务不接受split_audio）：

```json
{
  "timeline_id": "tl-example",
  "expected_revision": 12,
  "idempotency_key": "split-jcut-001",
  "commands": [
    {"type": "split_audio", "clip_id": "audio-next", "video_clip_id": "video-next", "subtitle_mode": "follow_audio"},
    {"type": "move_clip", "clip_id": "audio-next", "timeline_start": 1000000, "link_mode": "linked"}
  ]
}
```

有效前态：video-next源[1,4)、Timeline[2,5)，audio-next原本同源[2,5)，源cue[1.2,1.6)原映射[2.2,2.6)。后态video不变，音频[1,4)，cue[1.2,1.6)，提前1 s；画面/字幕只改变显式允许的对象。L-Cut前片video [0,2)、audio源[0,2)，若Asset有真实[0,3)可剪范围，可在独立音频组把source_out扩到3 s，尾音延至3 s；**不能把不存在的源音用apad伪造延长成功**。

不支持的命令/错误样例：source_in=-1/bool/float；超源source_out；audio无流但请求J/L；重复control IDs/他项目Clip；视频上audio_gain；fade总长超duration；关键帧同时间双值；不存在重叠却只写crossfade；master目标NaN；locked字幕随音频移动。均整批422/409，已有revision/授权/历史不变，不能先split再让move失败留下半状态。

源映射（r=num/den）：

- 源到成片：`timeline_start + (source_t-source_in)*den/num`，保留整数/有理精度，最终边界统一取整；成片到源：`source_in + (timeline_t-timeline_start)*num/den`。
- 原声ASR cue跟随**选中的音频实例**映射，不跟随画面。源trim后先求交，再用音频rate映射；音频move仅加delta。手改文字仍联动；手改cue时间解除源联动，不强制追随J/L；如果用户明确要求keep_timeline须显示可能不同步提示。
- 音频trim从旧source_in向后Δsource时，动态曲线在新局部0采旧曲线 `Δsource/r` 的值并平移剩余点；out trim求交并补边界值。不把point原时间当源时间；relink仅在同源/等速/源区间和起点匹配时成功，否则拒绝而非抹掉用户偏移。DU08变速时应复用此映射，当前不声称完成。
- `Q(t)=floor((t*48000+500000)/1000000)`；Clip样本区间 `[Q(start),Q(end))`，长度为差，不逐段round(duration)。音频不量化到视频帧；输出总长仍取既有quantized_duration_us，尾部pad后统一trim。无画面音频尾按既有规则显示黑背景，GUI要让用户看见，不暗自截掉L尾。

## 4. 保护/授权、CAS和资源约束

**不能用Effect代替volume来绕过手改保护，也不能以总线归一化不改IR.volume为理由跳过批准。**

建议可落地的保守方案：新增逻辑保护属性 `audio_gain_policy`，其canonical值包含静态volume/muted、gain关键帧、fade、duck参数、该Clip参与的音频crossfade和master normalization配置（只含受控参数，不含Job/measurement簿记）。新手动改任一音量域时自动保护该policy；旧IR若已有`volume`保护，读取候选比较时**派生视同policy也受保护**，不重写历史文件。Agent对该policy的任何变化生成明确冲突旧/新值与digest；静态volume本身变化时仍保留既有volume冲突，不吞掉原保护语义。更细路径可在DU06真源上拆分，但不能留旁路。

- 这要求把现有 `_clip_field`/候选差异检查扩展为有before/after Timeline上下文的投影器，保证跨淡化和master变化也能投影到每个受影响Clip；原来仅遍历八个字段的代码不够。`ProtectedProperty`、`AuthorizationGrantRequest/Record`、GUI、Agent提示/schema同步扩展。手改新对象的音量效果也要保护，不能沿用“新增媒体Clip不整体保护”而漏掉用户明确画的曲线。
- master开关影响所有实际可听Clip；Agent选中范围只有一个Clip时不能借master改全片，返回outside_selected_scope。局部duck只改选中music目标，读取其他对白控制是依赖而非可写范围，diff/提示必须显示。
- locked禁止修改，不因授权绕过；授权只覆盖精确对象/属性的旧/新digest、candidate fingerprint、owner/project/timeline/job/base_revision，一次性消费。副作用对象（源cue、crossfade另一端、master受影响Clip）也进入完整候选与冲突清单；不静默skip受保护音乐或默默关闭归一化。
- 沿用DU05等待批准、精确grants集合、单个BEGIN IMMEDIATE提交/消费/undo快照，不能先写音频分析结果再独立改IR。源读取/DSP/模型都在短事务外；提交前CAS、租约fence、取消位、项目active、Asset hash、base ref重验。新revision使旧提案/授权/预览失效；undo产生新revision，旧批准不能复活。
- 继承401/CSRF403/他人与未知404；422非法能力/输入；409版本/锁/过期授权；413资源；429队列。错误有code、trace和可理解提示，不带本地路径/Key。导出/低清预览/响度结果下载同一owner/project鉴权。
- 现有限额：2 h、1000 Clip、16轨、每批50命令、Agent选中50、授权refs/grants20，默认render并发1。新增提案：同时活跃audio≤32、单duck控制≤16、每动态属性≤128点、Timeline≤4096点、每Clip≤8效果、crossfade≤128边、命令JSON≤1 MiB；以冻结后实际产品配置为准，不能仅客户端限制。授权冲突超20时显式拒绝/明确扩容与回归，不截断冲突或把同一Agent任务拆成多次半提交。
- 2 h stereo float32 stem单份约2.76 GB；不能因有1000 Clip上限就预生成1000条全长PCM。采用片段stem、有限活跃mix/chunk、预估磁盘配额与取消/超时、失败清理pending；不要把本实验一次全量读PCM的分析器用于生产两小时文件。DSP版本/FFmpeg版本/声道矩阵/输出preset一起进入缓存key。

上述保护/迁移没有在本工作区实现或测试，是DU07 D1必须解决的集成项，不是可跳过的“以后完善”。

## 5. DSP顺序、峰值和响度发布规则

推荐固定顺序：

1. 冻结IR/hash/Registry版本/流选择和可剪范围；原媒体只读。精确源trim并reset PTS，显式重采样/声道矩阵到48k float PCM；不得先pad再把超源J/L当有效。非1速率沿用受控atempo，随后按绝对端点pad/trim；DU08另测速率音质/时间。
2. 对每Clip施加静态volume、局部动画gain、局部fade及显式crossfade权重。`gain(t)=volume*K(t)*F(t)*C(t)`，muted直接0。用 `aeval=exprs='val(ch)*g(t)':c=same` 或等效逐样本实现；表达式仅服务器由有界typed关键帧编译。不能把 `volume:eval=frame` 当采样精确，实测阶跃约晚24 ms。立体声不许只处理val(0)后把左声道复制到右。
3. 根据成片绝对样本对齐的可听对白stem构造sidechain，不使用视频fade_map暗中给已split音频施加旧fade。音乐在其自身gain/fade/crossfade后duck，对白不经过duck；控制不能反馈到自身。压缩器输入双方加保护尾再截回真实总样本数，防止native EOF吞尾。
4. 所有stem按绝对样本delay混合，`amix normalize=0`，没有音频生成显式零。所有输入在混合前固定声道布局/转换矩阵；原生stereo保留左右，mono复制还是-3 dB矩阵必须preset固定。实验用复制，不代表产品已决定该听感。
5. 如果请求归一化，对**完整最终混音**第一遍测量I/TP/LRA/threshold；全静音或低于gate时返回 `silence_or_below_gate`、无增益处理，不把±Inf作为JSON数值或第二遍参数。目标、测值、算法模式、offset、gain/limiting、输入hash都记录；`linear=true`不保证实际linear，必须读`normalization_type`（本次普通音调也fallback dynamic）。
6. 运行受控第二遍，采样率显式回48k，独立复测PCM，再编码AAC192k，解码后独立复测I/TP、峰值/长度/接缝。sample limiter不是true-peak limiter；未归一化分支也要约束混音峰值。最终AAC若超峰须安全再处理/重编码并重新测，不以“PCM≤0.95”推断AAC不过载。4倍过采样true-peak限制是待测候选，不在本次声称已验证。
7. 如果归一化未在冻结容差内，**本次处理失败而非带成功标签降级发布**，保存原始测量和last_success。高crest V12已实证裸两遍不普适；下一Developer应先实现并预登记有限次数再处理/压缩/增益策略，仍不能达标就显式 `normalization_target_unmet`，不能无限循环、静默换目标或默认丢掉该向量。普通未请求归一化的导出不因此阻塞。

登记建议：I=-16 LUFS±0.5（AAC实测），TP目标=-1.5 dBTP且AAC上限-1 dBTP，LRA=11为处理参数而非任意素材保证达到的响度范围；均是工程提案，不是PRD指定数字。用户保护/听感优先，经明确本次授权才可改变动态；不能用归一化去消除用户刻意的静音/淡入淡出。

发布沿用 `TimelineRenderer.render → ArtifactService.publish` 的不可变pending→探测/完整解码→原子文件→DB登记；增加音频测量作为发布前条件。验证失败、取消、过期lease、项目删除、陈旧revision不覆盖旧成片/当前preview。响度报告Artifact/Job result用有限JSON，非有限响度写null+reason，不能泄露路径或把raw `-inf`当JSON浮点。旧revision最多历史登记，不能抢新revision当前指针。

唯一允许可见回退仍包含既有P2“缺失/损坏legacy配乐按原声导出”契约；回退后若用户同时请求归一化，须对**实际回退后的混音**重测并标明素材缺失，不能复用有配乐的测量。新手动音乐缺失按现有明确失败策略处理，不擅自扩成所有错误都可吞。

## 6. DU06衔接/产品验收待办（本次均未执行）

| 集成点 | 冻结后具体动作 |
| --- | --- |
| Registry/关键帧 | 复用真实time/property/interpolation类型、效果ID/version/作用轨/capability；导出OpenAPI与TS、valid/invalid vectors；同一volume不叠两套 |
| 转场 | 音频crossfade不同于视频dissolve；检验DU06移动下游联动组后原声/字幕保持显式关系，5+6-1=10而非扣两次；video fade不能强迫split音频fade |
| 命令/Agent/保护 | 候选引擎、typed audio_master及新保护投影、精确授权、undo/redo、真实Provider命令范围同步；无Key/无预算只登记阻塞，不重读旧环境 |
| 预览 | 简单gain/fade/JL做WebAudio近似并显示模式；duck/R128走DU06真实低清preview job，缓存含完整配置/hash/revision；旧回包不抢新图；未实现WebAudio压缩不能标即时一致 |
| 导出 | `_audio/_mux`保持浮点直到最终编码、源trim不泄漏、声道保真、EOF尾保护、响度后验发布门槛；正式H264/yuv420p/720p30/AAC48k stereo不变 |
| UI | 声音面板只显示音量/淡入淡出/J或L偏移/音乐避让/归一化简单控制；dB/静音易懂、受保护提示、批量时间变化/等待授权/失败保留；技术细节进报告而非新手主面板 |

G01～08逐项状态：本次只有G01部分契约阅读与G07本机native原始证据；G02前后端构建/浏览器**未跑**；G03正式API/模型/媒体纵向**未跑**；G04权限/CAS/授权/失败发布仅提案**未跑**；G05累计产品回归**未跑**（未重跑DU05全量）；G06独立Reviewer**未执行**；G08 HC07**延期/未通过，无试听评价**。

后续测试应把native向量移植到真实Timeline/API导出，另补：两用户读写/媒体/测量隔离；未知效果/超额/NaN；受保护volume通过gain/duck/master间接修改被拦及单次批准；clip锁/字幕锁；陈旧Agent与导出；幂等不重DSP、取消/重启/发布故障保留原片及旧Artifact；静音/空轨/多采样率/完整stereo；J/L后trim/move/reorder/replace/undo和字幕手改；DU06 dissolve重叠/关键帧累计、P2音乐坏文件回退；GUI保存/冲突草稿/近似与渲染预览标签；真实语音+环境+音乐试听与HC07。V12未解前不能把归一化能力记为全部通过。
