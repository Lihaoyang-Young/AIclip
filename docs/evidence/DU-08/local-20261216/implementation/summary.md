# DU-08 本地实现与累计实测证据

日期：2026-12-16  
状态：**Developer实现与本地累计完成，待独立Reviewer；不签AT032～034、完整DU08或HC08。**

## 固定对象与范围

- **固定产品/正式测试SHA：`46646c2693a81f345d33cdf1ba24fea9b6e17c61`**。
- D1 `95f9140`；最短实现`a9ca5fa`；合入已独立通过的R031修复形成`efa4392`；最终累计/媒体/UI/微秒修复固定为上述SHA。
- R031固定`c09a311`/证据`8e1c059`经独立R2 `091067a`通过，仅R031；完整DU07/HC07未签。
- 本文件及原始日志属于固定SHA后的证据提交。固定SHA后未改`server/tests/p3/web/src/web/e2e/contracts`；DSP两模块及4份正式DSP tests保持已审字节。
- 仅本地合成媒体、真实FFmpeg、loopback Provider；无付费Qwen/ASR、旧Key/.env、私有媒体、DU09/10、main合并或公网部署。

## 实际产品能力

1. Registry `du08.1`：五种显式重叠转场fade_white/slide_left/wipe_left/zoom_in/blur，映射固定xfade，不再只显示菜单。
2. `set_playback_rate` 0.25～4：source区间不变，linked原声/源字幕/效果曲线同步重定时；独立轨不动。零偏移与非空时长helper分离，避免+1us。
3. `rotate`动态角度、`color`动态亮度+contrast/saturation+4预设、`blur`；严格数值/枚举、共享linear/hold/smoothstep，最多4效果/4096关键帧。
4. 最多4视频轨、唯一显式z_order、透明qtrle/RGBA叠加、PIP transform预设；叠加轨不支持crop/fade/transition会明确拒绝。`audio_mode=linked|muted|none`控制原声。
5. 同一命令预览/CAS/幂等/undo/redo/Agent授权。保护全集60、容量60000；静态角度/亮度与曲线跨表示由effective策略拦截。未新增Timeline默认字段，旧canonical raw/hash不改。
6. 最小GUI：转场、视频层/原声选择、PIP、组合效果、0.5/1/2速度、层序；新增视频轨插入V1后，网格行数随真实轨数。扩展画面与R031音频均明确渲染预览，旧DU06视觉关键帧文案保留。

## 最终结果（固定SHA内容）

### 后端累计

`cumulative-final-02.log/xml`：**105 passed, 1 warning in 378.78s**。

同一串行命令包含：DU08 6、R031 22、R030 review fixes 5、DU07 6、DU06 11+12+12+4+1+1、DU04 contract fixes 6、DU05 3+5+5+6。没有跑全仓三根、DSP245或其它E2E。

真实向量包括：

- 五转场各105帧/3.5s，固定中点五种不同帧hash；滑动/擦除左右像素和淡白中点分别断言。
- 2x：60帧、96000样本、曲线0/1/2s、独立字幕不动；0.5x：240帧、384000样本，源cue 1～3s，完整解码。
- 动态亮度起中末均值递增；rotate+color+blur组合三点帧hash不同。
- 双层PIP背景/窗口RGB，层序改变输出改变；muted/none原声、4层上限、层序冲突、crop/fade叠加拒绝、undo与失败保revision。
- R031资源预检/许可/精确AAC、R030精确240000/204800路径及DU04～06累计均通过。

### Web

`web-check-final-02.log`：typecheck通过，**18 files / 107 tests passed**，Vite build通过。包括DU08新增命令/组合预设、R031渲染预览和DU06视觉关键帧文案回归。

### 官方浏览器E2E

`e2e-affected-final-08.log`：同一固定代码、串行单worker，**5 passed (1.4m)**：

- DU06 2条；
- R031 1条；
- R030 1条；
- DU08 1条。

DU08路径：GUI上传/加轨→fade_white预检/应用→新增V2→blue原声muted→PIP→rotate/color/blur组合→2x→低清preview→正式export→下载。preview/final均105帧/3.5s，最终1280×720 H.264/yuv420p，完整解码，**168000音频样本**；晚段绿色RGB `[0,127,0]`，未冻结已结束PIP。IR含V1/V2相邻、4效果、retime后0/0.5/1s曲线。V2轨高度≥50px，修复前16px反例不再存在。

`final-e2e-du08-metrics.json`保存完整IR/FFprobe；`media-manifest.json`绑定最终MP4/PNG/JSON的路径、bytes、SHA256。最终DU08 MP4 `38129ca6…5c`，preview `eb0fdd4c…5b`；媒体只留ignored runtime，未提交视频/Base64/秘密。最终截图由主会话实际查看，V1/V2相邻且V2可见。

### 契约/文档

- `scripts/export_openapi.py --check`：paths=31一致；生成TS已同步。
- `scripts/check_phase3.py`结果见`docs-check-final.log`。
- OpenAPI/TS包含新命令、效果、60保护属性；DU05～07旧版本/容量断言按合法DU08迁移同步，原媒体阈值未放宽。

## 首红与修复（均原样保留）

1. `probes/alpha-probe-01`：普通透明color经转换角落alpha变255；02改透明clear后通过。
2. 初期test fixture失败：speed构造漏`type`、原声排序断言误按ID、错误响应shape误写；只修夹具，产品断言未放宽。
3. Web测试首轮：合法新增audio_mode契约同步；新增测试的details可见性/异步初始化夹具修正后通过。
4. `first-integration-contract-red-01`：4个du07.1/48/48000旧断言失败；DU08迁移为du08.1/60/60000并同步新增Registry枚举后4项通过。
5. `cumulative-01`：**2 failed / 103 passed**。F05真实暴露零偏移字幕+1us；另一个为OpenAPI新增保护集合。分离offset/duration helper并补全精确集合，定向3项通过，最终105全过。
6. E2E首次DU08通过但截图人工发现V2被固定4行CSS隐藏；弱`toBeVisible`仍通过，`e2e-layer-height-red-03`用行高断言得到**16px＜50px**真实失败。动态网格修复后通过，并将新轨插入视频轨后。
7. `e2e-affected-final-05`：1 failed/4 passed，旧DU06视觉预览前缀被DU08改动；06再次暴露视觉关键帧误带“音频淡化”。不修改旧断言，区分audio/visual/du08文案，07单例通过，最终5条全过。

## 未运行与保留限制

- **DU08独立Reviewer尚未执行**；本汇总不是AT032～034、DU08或HC08签字。
- 未跑全仓根测试、DSP245、其余E2E；105项是明确列出的受影响累计，不冒称全仓。
- 未做真实Qwen/ASR/付费Provider、正式main最新整合、真实服务器/POSIX/UNC/跨账号、2h媒体/真实盘满/断电、全播放器/硬件。
- 未做人耳/创作质量/HC07/HC08。自动RGB、帧数和PCM验证不能代替人类试听与交互验收。
- 叠加轨crop/fade/transition为本切片明确不支持项；视频层最多4，非专业蒙版/插件系统。
- 旧二进制不能前向读取新效果/命令；旧快照不新增默认字段。R031视频暂存预算仍是启发式，不是编码输出数学保证。
