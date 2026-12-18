# DU10当前实现与验证（2026-12-16 Asia/Shanghai）

状态：**代码已实现并完成本地回归；正式三场景实片与HC-10未通过**。用户明确确认DU09通过并授权继续DU10，随后确认口播/篮球原片及人工标注尚未准备。不得据此进入DU11。

基线：750b491，分支feat/phase3-du10，工作目录D:/AIclip/du09。开工已有两个未跟踪DU09证据路径保留，不覆盖、不纳入本次提交。git fetch origin因本机代理无法连接失败，未核验最新main/远端CI，不声称合并或发布。业务目标提交c3551d6，独立复核及运行证据随后单独提交。

## D-10-1 范围与契约

P3-R039：版本化分镜/Asset原片微秒区间匹配、候选、依据、缺口、人工修正、补拍缓存；P3-R040：保留campus/talk/basketball ID，升级1.1，结构化硬规则+Markdown拍摄/转场/音频/关键帧知识，冻结完整快照；P3-R042：按场景与实际所选区间给建议，未知明确不确定，不自动写回计划。P3-R041真实语义与动作边界尚待原片验证，不声明历史降级已解决。

当前链：ShootingPlan→MatchCommand→每分镜/Asset分析缓存→shot_matches不可变版本→人工核对→match-render→既有Job/Worker→真实FFmpeg→Artifact。独立匹配revision、planning revision、项目revision各有职责；不借用未来DU05 Timeline事务。

模型在写事务外执行；跨key持久claim互斥，重复请求不取消原claim。提交复核全部输入，失败保留原匹配；手改保留，语义/Skill变化时needs_review。缓存键含素材hash/区间、分镜语义、Skill完整知识、模型版本与endpoint。成功响应/用量路径在analysis_traces中记录；本地fixture明确标loopback-fixture，注入单测标injected-test，不能作为真实模型证据。

## D-10-2 本地真实路径

合成红/蓝色视频经过真实上传、探测、原片区间校验、Worker、FFmpeg渲染、解码及鉴权下载。语义模型为显式fixture，验证工程链路，不证明校园叙事、口播句尾或篮球动作正确。相关IR在测试数据库/Job的shot_matches快照，媒体路径见media-manifest.json。

浏览器用例包含：无素材缺口→上传→自动匹配→人工改区间与依据→刷新恢复→确认导出→真实Artifact。此前缺失浏览器路径已通过指定已安装Chromium目录解决；错误label已修正。

## D-10-3 实际运行

- cumulative-final.log：203 passed，9 subtests passed；其中包含完整旧回归、DU09与当时DU10。之后追加的trace/工具边界，final-delta-fixed.log：9 passed。
- frontend-latest.log / frontend-final.log：51 tests、TypeScript与生产构建通过（以日志实际完成输出为准）。OpenAPI快照与真实app一致，24条路径。
- e2e-cumulative-fixed.log：19项浏览器断言全部ok，含DU01/02/03/09及DU10真实FFmpeg路径；**Windows进程清理仍挂起，整体命令由自有会话Ctrl+C停止，不记为完整E2E命令退出成功**。此前taskkill失败记录保留；E2E专用wrapper现使用停止文件通知生产Worker正常退出，生产代码无测试开关。端口已停止监听，但环境进程/管道清理问题仍未完全关闭（RV10-07）。
- docs-check.log：check_phase3历史校验因本浅克隆缺phase2-final-20261208 Tag失败，未伪造Tag或删除断言；局部检查覆盖62条需求/14个DU与824个链接，发现既有浅克隆历史证据缺口（docs-local.json）；无新增DU10失效链接。
- 首次失败及修复前日志原样保留；FFmpeg最初未在PATH、硬链接发布受限，已配置现有工具并给Windows使用无覆盖原子rename后真实媒体回归通过。旧封闭OpenAPI测试增加3条明确路由，未放宽断言。

## R1/R2与退出

独立Reviewer读任务/正式需求/基线diff/原始证据并运行定向正负向及前端复测，见review.md及reviewer-*.log。不能把自审或fixture冒充真实验收。正式三场景素材/标注、真实Provider与独立看片尚缺；自动化清理问题与历史Tag/远端核验保留技术限制。

HC-10未开放。真实输入格式、运行命令、崩溃claim恢复见[DU10交接](../../../DU10_HANDOFF.md)。没有推送、PR、合并或公网部署。

## 证据提交阻塞

业务提交c3551d6已成功。新增证据已保存并暂存，但普通git commit因现有历史对象4543a706d02168d9aecc93cac653014dd7e0d053（docs/evidence/DOCUMENTATION_CLEANUP_20261215.md）缺失而失败，未改写或伪造该历史文件。当前HEAD仍为c3551d6。获取完整对象后可提交暂存证据；不把当前证据声称为已提交或远端发布。

随后通过已连接GitHub读取首个历史blob，核对完整Git blob SHA后仅补回该对象；重试继续因GRILL_ME_SOURCE.md对象f1fcdeebb883a01c4291d23f7164b3a094047db4缺失失败。索引另有大量未取得的既有证据对象，当前不把补齐整个稀疏克隆扩散为DU10工作，未使用占位内容或改写历史来强行提交。

## 后续素材复验

用户后续提供的10条视频和四组标注已检查；原素材缺失状态不再适用。RV10-07清理挂起已修复并独立复验，累计19项E2E自然退出0。真实Provider规划502与口播听审仍待完成。当前进度以[素材复验](../materials-20261216/summary.md)及其独立review为准；本文件原始失败/未运行记录保留。
