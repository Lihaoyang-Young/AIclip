# DU-08 本地开发 D1：扩展转场、视觉效果与有限多层合成

日期：2026-12-16  
状态：Developer D1，非R032～034、AT032～034、DU08或HC08通过。R031固定候选仍由独立Reviewer另树复核；本树从其证据`16ac1aa`切出，后续07修复必须整合。

## 基线与真实调用链

- worktree `AIclip-du08-local-20261216`，branch `feat/phase3-du08-local-20261216`，基线`16ac1aa5319106a1bc7497f1eaf316c57e7b396a`，创建前路径/分支不存在，工作区clean。
- 复用`TimelineService._apply/_prepare_candidate`、统一手动/Agent命令、command-preview、CAS、保护授权、undo/redo、冻结Timeline render/preview/export；不新增表、第二Timeline、第二发布路径或Provider。
- `playback_rate`、Track `z_order`和`Effect.keyframes`已有Schema/部分渲染，但字段存在不等于能力完成。本DU新增明确命令和Registry能力，不另造平行状态。
- 前期12组原生向量与7组空间向量仅为FFmpeg可行性；本轮透明探测另保留`alpha-probe-01`首红和`02`绿。首红证明普通`color=black@0`经格式转换后背景alpha仍变255；改为透明clear＋`colorchannelmixer=aa=0`后，qtrle第0帧中心/角落alpha为128/0，第30/45帧255/0，动态alpha命令真实生效。不是产品通过。

## R032：五种扩展转场

新增严格枚举：`fade_white`、`slide_left`、`wipe_left`、`zoom_in`、`blur`，分别编译到FFmpeg `fadewhite/slideleft/wipeleft/zoomin/hblur`。方向固定并由名称声明，不接受客户端FFmpeg表达式；本切片不开放任意角度/方向字符串。

- 与`cross_dissolve`相同，均为两个同轨相邻Clip的**显式重叠**：设置命令只扣一次重叠并移动既定下游组，Renderer不能重复扣时长。
- `duration_us`至少一个目标帧，相邻转场总长必须小于Clip；非法接缝、重复/未知参数、过短片段、旧revision均拒绝并整批回滚。
- 低清preview与正式export共用renderer和Registry `du08.1`；复杂转场标渲染预览。测试使用非均匀色块，在固定帧区分滑动、擦除、缩放和模糊，不以菜单/native成功代替产品输出。

## R033：变速、动态视觉效果和预设

### `set_playback_rate`

```json
{"type":"set_playback_rate","clip_id":"video-id","playback_rate":{"num":2,"den":1},"link_mode":"linked"}
```

- 新命令允许1/4～4倍（Registry声明；GUI首先提供0.5/1/2），source_in/out保持不变。非loop Clip：`new_duration=round(source_span/new_rate)`；输出局部时间映射`source=source_in+local*rate`。
- linked模式原子处理同linked_group的视频、原声和源引用字幕；current只改当前对象。独立音乐、手改独立字幕不动。loop音乐不属于本命令支持范围，明确拒绝。
- 同一源事件的局部效果/关键帧时间：`new_time=old_time*old_rate/new_rate`，整数微秒单次取整；fade start/duration同样映射，插值与curve domain保留。不得把曲线退成静态。
- 源字幕保留source区间和Asset/hash，按新rate重算timeline_start/duration，并同步cue自身playback_rate以满足IR不变量；0.5x与2x同时验证画面帧数、48k PCM样本、VTT边界。手动独立字幕不暗中跟随。
- 变速导致同轨/帧量化重叠、超过2h、非法有理数、锁/保护冲突时失败保旧；不暗中ripple无关片段。手动实际修改保护`playback_rate`及联动字段；Agent沿用逐字段精确授权。

### Registry效果

- `rotate@1`：`angle_deg` [-180,180]，支持既有linear/hold/smoothstep关键帧；编译受控数值角度到`rotate`。
- `color@1`：`brightness` [-1,1]（支持关键帧）、`contrast/saturation` [0,2]，以及`preset=custom|vivid|mono|soft`。预设只给固定contrast/saturation基值，再乘用户数值；brightness另行叠加，公式和范围写入Registry/架构，不接受任意滤镜串。
- `blur@1`：`sigma` [0,40]，编译`gblur`，超限/NaN/未知字段拒绝。
- 每Clip最多4效果、每属性100点和Timeline4096点保持。效果顺序冻结为源速度/裁切→基础fit→fade→rotate→color→blur→transform（多层透明路径的允许子集见下）；组合至少rotate＋color＋blur真实采样，动态角度或亮度起中末符合共享曲线。

## R034：有限视频层、层序和画中画

### 最小命令与音频选择

- 手动`add_video_track`创建服务端ID的video轨，最多4条视频轨；`z_order`必须唯一且0～100。已有四轨旧项目不新增默认字段，不改旧raw/hash。
- `set_track_layer(clip_id,z_order)`通过Clip定位所属视频轨，GUI/Agent均可使用；保护路径`z_order`表示该Clip所属Track层序，严格限定视频轨。新增`playback_rate/z_order`后保护全集50、capacity上界50000，同步OpenAPI/TS/旧DU契约测试；旧R031固定审查对象不因此改变。
- `add_clip`增加请求级`audio_mode=linked|muted|none`，默认`linked`保持旧行为。`muted`创建联动原声但默认mute，`none`不创建原声；该选择不增加Timeline新字段。已有原声继续用`set_audio`精确控制，音乐轨不受影响。
- 基础层为最低`z_order`的有视频Clip轨，沿用顺序/转场Renderer。其余轨按z递增叠加；每条轨内仍禁止未声明重叠，跨轨允许同时间叠加。层序改变必须以窗口/背景像素证明输出不同。

### 有界透明叠加路径

- 叠加Clip用qtrle/RGBA透明中间文件，最终统一overlay到完整时长基础层；首红发现的透明背景问题必须在产品测试中覆盖，不能用黑底冒充透明。
- 叠加轨支持transform的scale/position_x/position_y/opacity和rotate/color/blur。`transform.scale=0.25`＋受控位置即画中画预设，opacity使用本轮实测sendcmd/colorchannelmixer，不接受表达式注入。
- 本最短切片的叠加轨明确不支持cross-track transition、crop和fade；出现即`unsupported_overlay_effect/transition`，不静默忽略。基础层仍支持完整DU06～07效果。不是专业蒙版/插件系统。
- 跨轨原声默认由`audio_mode`决定并进入同一最终mix/ducking/normalization；失效Asset、丢失音频流、取消、渲染失败保旧Artifact。复杂多层必须标低清渲染预览，不宣称浏览器多层即时预览等于成品。

## 测试与退出边界

1. 先保留Schema/命令未实现首红，再完成一条真实纵向：两层＋PIP＋0.5x/2x＋rotate/color/blur，真实preview/export并完整解码。
2. 五转场逐一固定帧RGB/几何断言及短片边界；速度公式、字幕、音频精确样本、动态效果起中末、多效果组合、层序互换、音频mute/none。
3. CAS/幂等/undo/redo、手动保护/Agent授权、选中范围、最多4层/4效果/资源与失效Asset负例；R030精确PCM/AAC、R031许可与off路径累计抽测。
4. Web类型检查/单元/build和官方DU08浏览器路径；OpenAPI生成TS、docs check。源码冻结后一次受影响累计，不平行跑全量大矩阵。
5. 独立Reviewer另固定提交复审后才可能签工程范围；真实语音/创作听感、HC08、POSIX/UNC/服务器/2h/盘满和全播放器仍需如实保留。旧二进制前向读新效果/命令不属于兼容承诺，旧快照不新增默认字段。
