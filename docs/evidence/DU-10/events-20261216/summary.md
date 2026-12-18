# DU10 独立事实观察与统一事件分配

2026-12-16，基于当前 feat/phase3-du10 工作区，HEAD仍为c3551d6176f7ffb650727ac59db13c73c8974fdd；没有提交、push、PR或合并。保留原始两次篮球失败、人工标注和参考片，不将人工标注输入观察或配对制造通过。

## 实现

- 新 `complete-events-v1` 管线：每条原片独立观察完整动作/整句/场景，不发送当前分镜或剪辑时长目标；观察和原始响应/usage单独持久化。文字配对只返回已观察event_id，后端提供素材与完整区间，拒绝虚构event_id及越界。不完整或不确定观察不能由配对提升为supported。
- 前置语句/动作记录为依赖。候选既可使用事件本身（其前置内容必须已在更早分镜播放），也可使用包含原片上下文的完整区间。依赖不从验收标注推导，来自真实观察记录。分配后清除歧义也裁减失去上下文的后句，导出再次核对依赖。
- 全局有界精确搜索优先覆盖必拍，再覆盖可选；自动选择互不重叠，人工区间提前保留且manual-null不被填回。同等最优或达到50,000节点预算时说明原因并留待选择，不按UUID顺序任取结果。
- 视频观察与文字配对分层缓存，进度不失效、分镜语义变化只重配、补拍只新增视频观察。新管线版本隔离旧schema=2结果；旧shot_matches读取为stale，不直接沿用旧目标驱动视频结果。观察成功而文字失败仍保留观察。
- 新增视频调用/观察缓存命中/文字调用/配对缓存命中计数，provider_calls是视频与文字真实调用总数。空观察跳过文字调用，正式S2验收按轨迹验证，不虚构调用量。MatchCandidate新增dependencies，OpenAPI/生成TypeScript/API响应校验/fixture及浏览器用例同步，无数据库表迁移。

## 验证

最终相关四组pytest **57 passed**（11.48秒），见 [affected-final57.log](affected-final57.log)，包括严格微秒边界、真实FFmpeg、观察缓存/语义编辑/补拍计数、未知事件拒绝、保守置信度、依赖/歧义、人工保护、搜索预算、关闭loopback后的缓存安全、空观察调用量。独立Reviewer对其中56项通过，并只读验证历史真实匹配stale；见 [review-independent.md](review-independent.md)。最后增加的空观察验收计数测试由Developer另行及累计验证。

前端typecheck、51项单元测试及生产构建通过，见 [frontend.log](frontend.log)。累计浏览器19 passed，47.5秒，含新观察→配对→显式选择、实际Worker/FFmpeg产物及旧DU01/02/03/09路径，见 [e2e.log](e2e.log)。浏览器使用明确loopback fixture，不是真实语义验收。OpenAPI快照检查通过24个路径，diff检查通过。

全量pytest首次220 passed/3 failed/6 subtests passed（166.38秒）：失败均为旧EditorTest在系统含特殊字符临时目录下FFmpeg拼接文件路径读取失败，见 [cumulative-first.log](cumulative-first.log)。将TEMP/TMP指向仓库内专用目录后原3项全部通过并含3个subtests，见 [editor-final.log](editor-final.log)，未改测试断言或编辑器代码。不把分组复测写成同一全量命令全部通过。中间frontend因App测试fixture未同步新增计数字段出现50 passed/1 failed；同步实际响应字段后51项通过。

## 真实尝试与当前阻塞

离线复核通过后，仅发起一次真实篮球尝试：`outputs/du10-real-events-basketball-20261216-v1/`。项目创建成功，规划阶段HTTP502，尚未生成新拍摄计划，**新版视频观察、文字配对及成片未执行**。失败保留result及私有数据库，不自动重试，不猜测是否计费。

随后仅请求不生成内容的 `/models` GET，经当前进程的127.0.0.1代理超时，URLError/TimeoutError，见 [network-probe.json](network-probe.json)。不据此断言502的唯一来源；没有绕过代理、自动重发生成或更换模型。需在能连接原Provider的普通PowerShell跑新版单组篮球，再按实际结果决定其余场景。

```powershell
Set-Location D:\AIclip\du09
.\scripts\du10_run_materials.ps1 -Scenes basketball
```

本轮实现、离线和浏览器检查通过；真实内容正确性、校园S1/S2、口播句尾听审、篮球动作结果及HC-10仍未通过。不得将架构改进直接当作模型识别或最终创作质量通过。
