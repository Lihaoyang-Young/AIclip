# DU10 素材检查与继续开发

最新状态：用户后续运行已完成真实规划并取得两次视频响应，第二候选越界292微秒触发本地502。精度修复、40项相关回归和独立复核见[当前记录](../precision-fix-20261216/summary.md)；下文较早规划失败不代表本次失败原因，真实复验及HC-10仍待完成。

2026-12-16（Asia/Shanghai）。业务基线 `c3551d6176f7ffb650727ac59db13c73c8974fdd`，本轮是该提交后的工作区增量，尚未推送。原有已暂存证据、DU09其他工作和原始ZIP均保留。

## 素材结论

已安全解压用户在仓库提供的 `视频素材 (2).zip`。10条真实视频、四组标注，足以继续本DU的三场景验证，不要求因为使用公开素材或不同人物而重新拍摄。原始标注不改写；派生JSON在忽略目录 `outputs/du10-inputs/user-package-20261216/`。

| 组别 | 适用范围及处理 | 冻结时长 |
| --- | --- | --- |
| 校园S1 | 建筑前走出、步行交流、草地休息的主题蒙太奇；不虚构三组人物为同一个人 | 15–25秒 |
| 校园S2 | 走廊、取书、座位学习的主题蒙太奇；先两条素材保留取书缺口，再追加pickup，核对匹配/缓存变化 | 20–30秒 |
| 口播 | 自有栈排列讲解录屏，有原声；32句标注，9句必保留并按依赖顺序；不要求校园主题或真人出镜 | 50–60秒 |
| 篮球 | 三条独立训练回合；本轮按用户标注优先采用01和03，02可选，不能虚构比赛比分/时间线 | 12–18秒 |

独立视觉复核发现篮球01原标注8.4秒结果结束过早：8.425/8.65秒球仍在圈沿附近，8.9秒才明显入网。派生验收结果单元延长到9.25秒，原始标注保留；依据见 [review.md](review.md)。口播工具确认有音轨，但当前Developer/Reviewer模型不能接收工具音频内容，均未听审，不将用户校正转写冒充独立听审。公开素材许可为包内来源声明，本轮未独立核验外链许可。

## 本轮完成

- 四组可直接运行的JSON清单，固定素材、句子/动作、依赖、时长、S2补拍资产；保存源文件/清单SHA256，见 [media-manifest.json](media-manifest.json)。
- 真实验收脚本新增冻结时长检查、按同源无缝相邻Clip核对完整句/动作、S2补拍前后缺口/ID/hash/缓存检查、失败阶段、规划/绑定提前保存、输入快照和非空输出目录拒绝。没有降低句尾或关键动作边界。
- 新增 `scripts/du10_reference_preview.py`，按用户标注直接调用现有探测/FFmpeg编辑器，生成参考成片。四组全片解码与正式默认编码轨道检查通过；参考片不发模型调用，不算自动匹配通过。
- 修复测试生命周期：测试专用Uvicorn/Vite/Worker与loopback Provider直接启动，通过唯一stopfile退出，不依赖Windows shell/taskkill，不改生产Provider/权限。
- 新增普通PowerShell入口 `scripts/du10_run_materials.ps1`；真实Provider、失败停止、无自动重试，新目录保留每次证据。原片ZIP加入精确Git忽略规则，未提交私有媒体。

| 参考片 | 量化时长 | 内容核对状态 |
| --- | --- | --- |
| `outputs/du10-reference-standard-20261216/campus-s1/output.mp4` | 23.2秒 | 标注区间/解码通过，主观观看待确认 |
| `outputs/du10-reference-standard-20261216/campus-s2/output.mp4` | 23.5秒 | 标注区间/解码通过，主观观看待确认 |
| `outputs/du10-reference-standard-20261216/talk/output.mp4` | 56.5秒 | 标注区间/解码通过，句尾与接缝听审待确认 |
| `outputs/du10-reference-standard-20261216/basketball/output.mp4` | 12.866667秒 | 标注区间/解码通过；独立检查旧参考版关键结果，标准版复核见review |

以上均为 `human_annotation_reference_not_model_output`，原声/无声输入按正式默认保留或补合法静音AAC轨。不是AI模型选段，也没有因此签HC-10。

## 实际验证

- 后端DU10及验收工具：12项通过，退出码0，见 [backend-final.log](backend-final.log)。
- 前端类型检查通过；本轮完整浏览器累计回归19项通过，自然退出码0，见 [e2e-cumulative.log](e2e-cumulative.log)。使用明确loopback模型替身和真实FFmpeg，不作真实模型证据。
- 独立Reviewer复跑DU10 E2E：1项通过、自然退出码0，三端口关闭；RV10-07关闭。历史挂起日志保留。独立复测详见 [review.md](review.md)。
- 四条标准参考片实际FFmpeg生成并完整解码，见 `reference-*.log` 和私有 `reference.json`；两脚本help、PowerShell入口语法检查通过。
- 未重跑所有历史后端测试；前一轮累计结果仍在 `../local-20261216/`，不与本轮12项混算。

## 真实模型失败与下一步

已使用真实DashScope HTTPS和私有配置启动篮球验收：项目创建成功，规划阶段HTTP502，视频分析/AI成片尚未执行。原始结果保留于 `outputs/du10-real-basketball-20261216/result.json`。随后非计费models GET通过当前进程配置的 `127.0.0.1:15732` 代理超时；这是独立连接诊断，不能据此断言502唯一根因或零计费。没有绕过代理或重复发起计费请求。

在可连接Provider的普通PowerShell中可执行：

```powershell
Set-Location D:\AIclip\du09
.\scripts\du10_run_materials.ps1 -Scenes basketball
```

首组成功后，可按 `-Scenes campus-s1,campus-s2,talk` 运行其余组；默认不传Scenes会运行全部四组。脚本会产生真实模型费用。S2自动按两条初始素材→缺口匹配→追加取书补拍→复用旧分析并补新分析的顺序执行；每个场景都必须通过内容/时长门槛才渲染。失败保留证据，不自动重试。运行完成仍需Reviewer看原片/成片及口播真实听审；D/R全部通过后才开放HC-10。

本轮没有完整真实模型输出，P3-AT039～042保持部分实现/待实片验证，不签DU10通过，不进入DU11。远端main/CI未核验、既有缺失Git历史blob导致证据提交受阻等限制仍保留，不能将本轮本地检查写成远端发布完成。

## Windows PowerShell 入口编码修复（2026-12-16）

用户在 Windows PowerShell 运行入口时遇到 ParserError。修复前脚本为无 BOM 的 UTF-8，中文在 Windows PowerShell 5.1 中按系统编码读取，实际复现 3 个解析错误。仅给 `scripts/du10_run_materials.ps1` 增加 UTF-8 BOM，脚本逻辑和正文不变。

修复后通过 `System.Management.Automation.Language.Parser.ParseFile` 验证：Windows PowerShell 5.1.26100.10248 和 PowerShell 7.6.9 均为 0 个解析错误；字节检查确认 BOM 存在，四组冻结输入清单均存在。本次未运行真实模型或 FFmpeg，未重试既有计费请求，DU10/HC-10 状态不变。
