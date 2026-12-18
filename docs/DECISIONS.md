# 第三阶段25轮决策记录

DU11 恢复开发中。后端定向 20 项、前端 140 项和 DU11 浏览器验收通过。跨版本回归仍有失败，真实生成、AT048、完整 R2 和 HC11 未完成。 [复测记录](evidence/DU-11/recovery-20261218/summary.md)

### 此前记录

## 2026-12-18 DU11 R1修复与暂停

独立R1对c71f46c退回5项：旧payload回写状态、关开关阻断对账、Worker取消分叉、候选Asset重复、素材库不实时刷新。修复分别采用最新request写收据、submit-only策略门、Worker所有cancelled出口补偿、request派生稳定Asset身份及Workspace Asset快照同步。25项官方/原Reviewer探针、Web137和DU11 E2E通过，但在独立R2前不关闭发现。用户随后明确要求保存并暂停；不启动修复后全仓或R2，详见[R1修复记录](evidence/DU-11/r1-fixes-20261218/summary.md)。

## 2026-12-18 DU11受控生成工程边界

在“不删除Must、未验证不伪通过”的前提下，DU11复用现有`generation_policy`、持久Job、project_documents、Asset和统一Timeline命令，不建内存任务或第二Timeline。视频请求先冻结指纹再单独授权；每次submit包括重生成均需新授权，auto模式不例外。未知提交/查询、Worker中断和不支持cancel的远端任务进入对账，禁止自动重试；通用Job retry不得复制旧生成授权。

关闭总开关采用防数据损失的保守行为：保留已有素材、已采用Clip和普通剪辑，只阻止新请求。生成候选完成媒体校验后仍需人工预览采用，来源、参考hash、usage和许可未知可见；未采用不进入成片。图生/首尾帧保留严格契约，但安全参考传输未验证前明确拒绝，不用假文件或不经审核的直接add_clip通过AT048。

UI由产品自动定位新候选的审核操作区，正式Chromium同时断言播放器与采用按钮在视口内，无测试代滚。以上均为Developer工程选择，当前loopback/FFmpeg证据不签真实Provider、独立Review或HC11；详见[D1契约与实测](evidence/DU-11/baseline-20261218/summary.md)。

## 2026-12-18 DU10现状与DU11进入顺序例外

当前用户要求核对GitHub PR评论、整理文档并开始DU11，同时提示DU10可能因开发难度存在妥协。实际公开证据只支持以下结论：DU08的HC08已明确通过并合并；DU10已合并，校园S1/S2/篮球目检通过，但最终交接暂缓口播，且公开评论没有正式HC10通过。不能把合并或用户推测写成HC10通过，也不能自行删除口播、三场景或其他Must。

用户“开始DU11”的明确指令作为前置顺序例外执行：允许在main `e61e448`的隔离分支开展DU11 D1及后续工程工作；不视为HC10补签、范围削减、付费生成、push/PR/merge或部署授权。DU10证据债继续保留，DU11仍需独立Review、真实Provider与HC11。评论逐项核对见[交接记录](evidence/PR27_PR28_HANDOFF_20261218.md)。

## 2026-12-17 DU08接入HC07通过后的main

PR #29最终版本`b9a3361`已由组员明确签“HC-07验收通过”并由组员合并，main合并提交为`f0ca94b`。保留DU08原证据Head `a047fbd`和原独立R2 `8e930cd`，在隔离分支以普通merge接入上述main，不改写原产品、审查或回退历史。七个文本冲突必须同时保留main的DU04～07/DU09事实与DU08功能；Workspace保留规划页分支，TimelinePreview同时保留扩展画面和音频渲染提示。OpenAPI/生成TS从整合后的真实应用重建，重跑DU08、DU07及累计回归、独立增量复核和完整远端CI；这些不代签HC08，不自动合并或部署。组员预体验另指出转场预检结果难找；产品在所有预检成功后自行reveal提交前确认，转场失败在同一操作区就近显示并reveal，正式E2E以`toBeInViewport`验证且无测试代滚，不改变预检只读、CAS或应用语义。[本地整合证据](evidence/DU-08/main-integration-20261217/summary.md)。

## 2026-12-17 HC07同关卡布局与失败恢复退修

PR29组员对`0d6dfab`的复验仍未通过，返回同一DU07/HC07，不新设人类关卡。授权UI继续采用可换行工具区和独立失败反馈区，禁止预览/时间轴内的许可正文被flex压缩；宽屏导出正文内部滚动、操作区固定，许可在挂载和异步scope展开后均进入可见位置。此决定只调整交互布局与可见性，不改变单次授权、purpose、revision/CAS、DSP/AAC或响度目标，也不以下载断言代替人类试听。

正式浏览器回归同时覆盖1440×700、1100×700、360×640，失败后从主按钮直接重试，以及成功导出后再次失败时旧成片的API/交付页字节一致下载。首红、中间测试探针修正和最终实测见[第二轮退修证据](evidence/DU-07/hc07-layout-retry-20261217/summary.md)；独立R2/R3已PASS，R2 Low F01经`f288562`修复并由R3独立关闭，无新阻断；[审查索引](evidence/DU-07/hc07-layout-retry-20261217/review.md)。远端CI和HC07仍分别验收，未通过前不合并。

## 2026-12-17 HC07回退恢复与AAC末包契约

尊重组员对误合并PR26的`ecdddc8` main回退，不重写main、原分支或审查历史。从该main新建分支，以`3aec742`反向恢复完整DU07并验证其文件树与`586cb04`一致，再提交`8fa1453`修复；禁止在新PR明确HC07通过前合并或自动合并。

AAC校验兼容的是两种有精确语义的合法末包：完整1024帧＋discard，或已缩短为`1024-discard`且仍带相同discard。新增呈现终点必须等于冻结Timeline样本数，保留包数、非末包1024、PTS/priming/discard、完整解码样本及PCM SHA校验和非法反例；不改DSP/封装算法、响度目标或授权purpose。授权UI仅调整正文滚动、长字段换行与操作区布局，不改变单次许可语义。首红、Windows9.0.2实测及HC07原始不通过回执见[修复证据](evidence/DU-07/hc07-aac-consent-20261217/summary.md)。

## 2026-12-17 PR #26 main整合与评论补漏

保留DU07原固定候选`8e1c059`及全部独立审查历史，以普通merge接入main `9ec9e06`，不重写产品提交。文档冲突保留main已合并的DU04～06/DU09事实并叠加DU07状态；OpenAPI/TS从合并后的真实应用重新生成，Workspace同时保留DU09规划页与DU07渲染预览判定。整合后必须重跑受影响回归和完整远端CI，不自动合并或签HC07。

评论审计覆盖PR #23～27：无未解决review thread；PR #26 reviewer要求解决main冲突并排查Linux `aac_sample_count_mismatch`，纳入本轮。PR #23～25的非阻断UI建议单独保留，不借冲突处理暗改旧验收范围。

实测闭环：merge `eb64505`及修复`1c0df21`保留原候选/main双亲；Linux固定FFmpeg9.1全仓620过/32skip，Windows定向13、前端124、OpenAPI33及文档检查通过。Ubuntu8.0.1/8.1 AAC尾部裁剪原始失败与9.1对照、DSP便携首红均归档。CI固定9.1构建及SHA，不改精确断言；NTFS源写fence两项在非Windows明示平台限制。尚待独立整合Review和远端完整CI，不签HC07。证据见[PR26整合记录](evidence/DU-07/pr26-main-integration-20261217/summary.md)。

## 2026-12-16 DU08本地最小接入决策

用户明确继续本地07/08并可使用DeepSeek Flash。R031先经独立退修/修复/R2通过再合入DU08。DU08复用统一Timeline/Registry/渲染，不建第二真源：五转场采用显式重叠；速度保持source区间并联动原声/源字幕/曲线，零偏移与非空时长函数分离；有限4层以显式z_order和透明RGBA中间文件实现，不开放蒙版/插件/任意表达式。保护全集按实际60项/60000上界同步，新增效果不绕过上一位用户手改。所有首红、UI行高和旧文案回归保留，累计绿不替代独立Reviewer或HC08。

## 2026-12-16 F02：恢复字幕的专有父实例组

新独立R2不通过，F01原六例修复不代表E6整体关闭；F02 High复现于合法current-only替换后
null-group视频恢复字幕，linked移动/删除仍留孤儿。原报告/首红原样保存，新恢复worktree
从`4180285`建立，不改旧SHA/现场。选择复用现有typed linked_group_id，在候选真正创建新cue时
只为其父实例及该cue建专有新组并避让已有组；无API/Schema/DDL/模型变化，不猜旧音频/独立字幕归属。
原immutable收据、undo/redo、缺覆盖、CAS/授权失效和原子回滚不变。
[本轮契约/证据](evidence/DU-05/review-f02-fixes-20261216/summary.md)明确兼容边界；
DU06固定`c4460`的后继`72871b1`已在新隔离分支整合产品修复，不写既有DU06或Reviewer现场。
长根141红是另一线待处理问题，本轮未改storage/database/proxy，未代签R2/HC/正式模型。
Developer固定候选6812971实际根264＋9子测试、DU05/旧恢复60、新增9、前端81、
受影响E2E4/累计E2E20通过；所有首红/中间失败与报告原字节留存，独立Review待主会话。
新隔离DU06候选977171f包含c4460后继72871b1和本修复，实际DU06全部文件＋F01/F02恢复63项通过；
不改原DU06/Reviewer现场，不拿此定向结果冒称DU06全量或HC通过。

## 2026-12-16 DU05-R2-F01 恢复修复补充

固定`5fbdd26`的独立R2中断，但确认High：当前恢复字幕不能原样复制到移位/裁切/换源/删除后的所有历史。
本轮从该SHA隔离新建`fix/phase3-du05-recovery-20261216`，产品固定
`b8a51fd450df7bd97d8dbb7be87d55b16ccfa594`。选定源坐标transcript+真实成功chunk覆盖缓存，
按历史每个视频实例独立投影；缺覆盖明确pending/gaps并保留既有显式恢复入口，
不凭空编字幕、不在历史回放额外ASR。保留独立手改/删除字幕、undo/redo、immutable收据、
授权失效与恢复事务回滚、旧成片。无API/DDL/模型替换，详见[本轮D1及证据](evidence/DU-05/review-r2-fixes/summary.md)。
这只是Developer修复；新独立Reviewer待主会话安排，R2/HC05未通过，DU05未完成。
本轮不push、不合并/部署、不触碰其他DU或无关上传实现。
Developer实际结果：固定产品新增14项、DU05/旧字幕累计45项、短独立目录根回归
255项+9子测试、前端81项/typecheck/build通过；7种真实FFmpeg导出核对时长/VTT/帧。
长路径根回归141失败/114通过及SQLite备份原始trace也保留，不用最终绿色覆盖首失败。
这些均是Developer工程证据，独立复审/HC/正式模型仍未通过。

来源：[拉取项目准备面试](chatgpt-conversation://6b1b9aea-d108-83ea-9a69-d5eaa63886b5)。已按游标读至最早一页，共29个对话回合，包含全部25次决策与补充澄清；未从缓存预览推断缺失轮次。原文摘录及消息ID见[来源记录](evidence/GRILL_ME_SOURCE.md)。对话是历史证据，当前执行范围以本次用户请求和本包PRD为准。

## 决策总表

2026-12-16恢复增量：用户要求新DU06 Developer只读保全原未完成merge，
在新worktree/本地分支重现并按显式sha清单恢复，保留E1/E2/E5/E7/E8与DU06语义；
E8依完整41属性重算为41000并保留exact scope/单次消费；
E7同一显式读事务补回Registry/preview，GUI使用该Registry。
原失败原件不改写，E2E走真实保护批准流程而非移除保护/放宽断言或加timeout。
E6的R2-F01 High与长路径上传500均不宣称关闭，待主会话各自固定修复SHA整合。
无子代理、无push/PR/公网/付费模型/DU09/10；R06与HC04–08不代签。
详见[接管契约](evidence/DU-06/recovery-20261216/plan.md)。

后续接到固定4180285后，先提交本地恢复证据再合入三产品文件与14项映射测试；
唯一架构文档冲突保留DU06整个扩展和新源坐标恢复契约，产品候选c4460b3。
实际同SHA根295+9、定向67、web91/check、官方E2E21通过；既往首红、
无效尝试与一次代理并发500仍保留，未改storage/database/proxy去重复主会话工作。
F01为“候选已整合、待独立R2”，HC不代签；[最终证据](evidence/DU-06/recovery-20261216/summary.md)。

最新执行安排（2026-12-16）：用户明确无人值守期间可延期全部人类检查、按情况推进DU-05～DU-08，并做好GitHub存档/交接。见[原文与授权边界](evidence/UNATTENDED_DU05_DU08_20261216.md)；不代签HC，不削减范围、不合并/公网部署、不增加付费调用、不操作DU-09。

| 轮次 | 用户选择 | 已确认方向 | 对应P3需求 | 用户消息ID |
| --- | --- | --- | --- | --- |
| R01 | G | 四个增量工作包 | P3-R007、P3-R008、P3-R009、P3-R010、P3-R013、P3-R047 | 933e5937-43a5-4931-9429-9af402b68d88 |
| R02 | C | 拍摄与剪辑柔性关联 | P3-R013、P3-R035、P3-R038、P3-R039 | e333d963-8c91-4e7f-8453-d0e41f6a0d56 |
| R03 | C | 可视化拍摄规划 | P3-R035、P3-R036、P3-R055 | 34c78718-0444-4554-9051-624d1cc33adc |
| R04 | D | 对话与可编辑工作区 | P3-R037 | fa38d6ec-9235-4c63-9ec1-f41f977ae0bd |
| R05 | C | React/TS与FastAPI | P3-R002 | d8d66bac-6e21-47d6-9f61-4ec6fbe96ce6 |
| R06 | E | 传统空间布局与新手交互 | P3-R002、P3-R014 | 3ffa14d4-159a-476b-a213-865224e949c7 |
| R07 | C | 简化多轨并预留扩展 | P3-R016、P3-R017、P3-R018 | 7b18bfe2-3b81-411c-b54b-ce1fcf8ca59a |
| R08 | E | 完整Timeline架构分级实现 | P3-R016、P3-R017、P3-R026、P3-R028、P3-R034 | 0a939e6d-575c-4e7d-8515-495214160754 |
| R09 | E | 混合预览与后续缓存优化 | P3-R018、P3-R019、P3-R029 | d803cccf-ded2-4e65-b52e-80a45226f3cf |
| R10 | C | 均衡音视频效果库 | P3-R010、P3-R026、P3-R027、P3-R028、P3-R030、P3-R031、P3-R032、P3-R033 | 70bd3332-ef65-415b-89d6-b3fd30642a18 |
| R11 | E | 通用生成接口与可见开关 | P3-R043、P3-R044、P3-R047、P3-R048 | 3b771bb2-fb55-413c-9eed-60d5d44d851f |
| R12 | B | 逐次生成授权与用途菜单 | P3-R044、P3-R045、P3-R048 | 74da7d22-4517-46bf-8b04-6bcccd8977f3 |
| R13 | C | 人工评估生成素材、辅助定位 | P3-R046 | cfe36fb6-a4ee-44a1-8108-46c794feaa14 |
| R14 | E | 分层Agent与统一原子工具 | P3-R008、P3-R011、P3-R012、P3-R020、P3-R050 | 45d18caa-12a6-41c6-bf98-43a8361b2e26 |
| R15 | D | 事务、保护、撤销与冲突 | P3-R006、P3-R021、P3-R022、P3-R023、P3-R024、P3-R051、P3-R052 | 20c532f3-27d6-43a3-9674-850c2ec98011 |
| R16 | D | 自动上下文和显式引用 | P3-R025、P3-R053、P3-R054 | 5290fa62-2d90-4dc3-9809-9716571b5483 |
| R17 | E | 增量Scene Skill共享知识 | P3-R040、P3-R042 | dc9ad42d-6ae6-4824-9600-ea3352961743 |
| R18 | G | 极简SQLite、本地媒体；原“单机10人”由2026-12-15后续指令取消 | P3-R003、P3-R004、P3-R005、P3-R006、P3-R015、P3-R049、P3-R056、P3-R057、P3-R058、P3-R059 | 84d3f81a-e336-4578-b236-64ba82f2c607 |
| R19 | E | 轻量原型先行、纵向切片 | P3-R002 | 19e8a398-ee1a-4fdf-a3c0-04581ff439de |
| R20 | E | 不设期限、不削减、均衡DU | P3-R062 | 5fab1550-bc78-4438-82b7-a97c9c302c28 |
| R21 | C | 受约束高自主开发 | 治理要求见PROJECT_PLAN/AGENTS | 0ce5d578-c1c2-4de4-8373-a3071774defc |
| R22 | B | Developer与独立Reviewer | 治理要求见PROJECT_PLAN/AGENTS | 3e79abdb-4e5e-4328-ac7c-205e491ffe56 |
| R23 | C | 工程、场景与新手验收 | P3-R041、P3-R060、P3-R061 | d6dbb8f7-cb32-44f4-8016-090b9170cbd5 |
| R24 | C | 契约驱动Markdown文档体系 | P3-R001、P3-R062 | 0be8ae92-7394-4f1a-84fe-9a802c41f79a |
| R25 | F | 直接重构与Git基线保护 | P3-R001、P3-R007、P3-R008、P3-R009、P3-R010、P3-R011、P3-R012、P3-R013、P3-R014、P3-R040、P3-R041 | 5d7798f5-0785-4385-a439-1205e5f5a836 |

## 关键补充与替代关系

- R1：已建立完整剪辑闭环，新增拍摄助手、前端、自然转场和辅助生成；真实素材为主体。源码确认已有基础淡黑，不把第三阶段写成从零转场。
- R5：团队前端知识为0，前端由AI完成。React+TypeScript+FastAPI是确认；Vite、Tailwind、shadcn等具体库为建议，DU-01选择并验证。
- R6：用户明确偏好中央预览、底时间轴的熟悉布局，反对小而密按钮和把“AI优先”理解成纯聊天。
- R7→R8：关键帧并非可删专业功能；R8明确L1/L2为P0，L3为P1，L4排除。可视化专业曲线编辑器未单独确认，先用预设与属性面板满足表达，不虚构全套专业编辑器承诺。
- R11→R13：R11选择通用接口E，人物一致性等依赖模型；R12明确逐次授权B与用途菜单，不由三协作模式自动授权；R13人工评价且辅助生成不是核心研究重点。不是删除生成闭环。
- R12用户附了1张图，读取工具仅返回附图占位，无法核实图中逐字菜单和默认项；文本中的用途类别完整保留，细节列入未决。
- R18：用户补充单台服务器最多10人注册，最终G而非纯JSON的A。项目与媒体后端归属、哈希密码和并发限制前置，注册人数不等于并发渲染数。
- R18后续变更（2026-12-15当前会话）：用户明确“把最多10人这个限制去掉吧”，取消固定人数上限；R18其余SQLite、本地媒体、归属、安全和资源并发方向不变。原HC-02是历史验收，不冒充新行为已人审。
- R19→R25：保留轻量原型和每DU可运行的纵向切片；R25的F替换R19中“迁移期间持续保留旧入口”的要求。历史通过Git和归档保留，不长期双架构。
- R20：不设固定期限、不得削减；P0/P1/P2只决定次序，明确排除仍排除。R21强调人类检查适中；R24的12个为暂定，审查后14个处于已讨论10–14范围，拆分依据见ROADMAP。
- R22：所有DU独立Reviewer，非高风险任务才审；无需自研多Agent调度框架。
- R23：3–5名新手测试只在最后DU，同一最终HC汇总；工程、三场景、UI与成片都要验收。
- R24：唯一ID、权威位置、上下文可由仓库恢复，状态、决策、证据持久；不区分人类/AI文档。
- R25：最终明确选择**F**。旧推荐C及重写D均非最终选项。开发单元内部可以暂不可运行，单元结束必须恢复可运行与回归。

## 本次编制新增的设计提案

14个DU的具体边界、62个ID、API名称、整数微秒时间基准、Registry字段、会话安全实现、UI配色尺寸、性能目标、候选配额/管理形态是本次根据源码形成的工程设计，尚未经过开发验证或逐项人类确认。它们服务已确认方向；不得把这些设计细节反写成Grill Me原话。未决与建议见[OPEN_QUESTIONS](OPEN_QUESTIONS.md)。

## 决策变更规则

追加日期、旧决定/需求ID、原因、影响、替代决定、负责人确认、受影响用例和证据。不得删除原记录。技术内细节可由AI自主决定；需求/硬约束/验收口径变更必须具明确授权。

| 日期 | 变更 | 状态 |
| --- | --- | --- |
| 2026-12-11 | 基于最新固定SHA编制本计划，14DU与需求映射 | 文档已编制，代码与产品未验收 |
| 2026-12-11 | DU-01选择Vite、React 19、TypeScript 5.9、原生CSS、Lucide图标；FastAPI提供同源健康与元信息API，OpenAPI生成前端类型。原生CSS减少新手项目的构建和主题依赖；TypeScript 5.9受openapi-typescript 7.13对等依赖约束。仅改变非关键实现库，不改变产品范围或验收口径。 | HC-01通过并接受本轮Chromium范围；远端CI run 49118444097 已成功，DU-01收口 |
| 2026-12-13 | DU-02采用组员合并 PR #18 后的 `main@b0b8551` 作为新开工基线。该提交仅合并元信息，与已验收 `a599f10` 无内容差异；固定计划基线、Tag 和 `history/phase2` 不变。记录见 evidence/DU-02/b0b8551。 | D-02-1进行中，不改变需求或验收口径 |
| 2026-12-13 | DU-02契约盘点确认需以SQLite跨进程事务替代Workspace对象锁，并登记AT004–006真实素材/Job/下载/分析路径依赖DU-03的验收时序风险。详见 evidence/DU-02/b0b8551/contract.md。 | 负责人已明确选择DU-03累计补验：允许DU-02先过HC-02，DU-03在HC-03前补齐真实子项并回链；RTM保持部分通过直至完成，总标准不降低 |
| 2026-12-14 | DU-02实现选用Python stdlib sqlite3、Argon2id（argon2-cffi 25.1.0）、SHA-256会话/CSRF哈希和双提交Cookie；项目API采用CAS与创建幂等键，真实Uvicorn进程重启纳入测试。仅改变非关键实现细节，不引入新模型或改变范围。 | Developer检查完成，待独立Reviewer |
| 2026-12-14 | DU-02首次审查的R02-01～03阻断已修复，修复后全量98项+9子测试、前端22项、E2E 8项通过；修复后独立复查因5小时额度中断，尚未通过。保存恢复入口 evidence/DU-02/6c39261/resume.md。 | 阻塞，HC-02未执行，不启动DU-03 |
| 2026-12-14 | 子代理成本与Provider沟通约定：后续优先使用Flash级低成本模型，调用前用models工具核对当前可用准确ID（可评估DeepSeek V4.1 Flash等）。阿里平台Key曾被误删；此前Alibaba/qwen3.8-flash子代理不可用时主会话回退默认代理但未主动通知，属于沟通遗漏。以后Provider不可用必须显式报告，不静默替换。不记录或恢复旧Key。 | 长期执行约定；DU-02不受影响，DU-03真实模型前需新授权配置 |
| 2026-12-14 | 新独立Reviewer使用已核对的 `opencode/deepseek-v4.1-flash-free#high`，对 `17cc0ef` 逐项复测R02-01～06并明确AI复核通过。新增低风险R02-07：非ASCII CSRF比较产生500；Developer在HC前统一修复普通修改与退出路径，新增真实Uvicorn原始Latin-1回归。最终全量99项+9子测试、前端22项、E2E 8项通过。 | 最终修复提交待同一Reviewer针对复审；HC-02未执行，不启动DU-03 |
| 2026-12-14 | `a5b01f0` 的R02-07针对复审通过。复审新增R02-08清单Windows路径和R02-09中文缓存静默miss；均在HC前修复，后者改为UTF-8字节常量时间比较并增加中文material/result连续命中回归。后续复杂独立Review/排障使用Flash时优先 `#max`，不以降低成本为由削弱推理和复测。 | 最终候选待Flash max针对复审；HC-02未执行，不启动DU-03 |
| 2026-12-14 | 最终代码 `e5a49406592aaf83ef0d15613555eb0a5d49f98f` 经同一独立Reviewer以DeepSeek V4.1 Flash max针对复审通过，R02-01～09全部关闭；Reviewer实测全量100项+9子测试、真实E2E 8项、缓存矩阵13/13、清单79/79及契约检查通过。 | Developer/Reviewer AI检查全部通过，进入唯一HC-02等待组员；不启动DU-03 |
| 2026-12-14 | 模型选择补充：本轮使用 `opencode/deepseek-v4.1-flash-free`。官方可用准确ID为 `deepseek/deepseek-flash`（DeepSeek V4.1 Flash 1017），清单报价输入$0.15/M、输出$0.60/M；负责人提示官方上下文更长，但当前无实测质量/上下文对比。长上下文Review可优先评估官方版，使用前核对Provider配置和费用，不宣称未测优势。 | 长期模型选择参考；不为已通过的DU-02复审重复调用 |
| 2026-12-14 | 组员 `yi-1127` 在PR #19明确登记HC-02通过，用户原文“确认通过，反馈吧”“正常，没有困惑”；审核机100项+9子测试、前端22项、E2E 8项及同HEAD CI通过。验收反馈H02-01：Windows autocrlf使7个历史文件字节变化；新增 `history/** -text`，Developer干净工作树复现修复前失败和修复后通过。 | DU-02通过，允许DU-03；只修验收环境属性，不重开HC；AT004～006剩余真实子项继续DU-03补验，合并需另行授权 |
| 2026-12-14 | DU-03从已通过HC-02的 `dc2358d` 建立 `feat/phase3-du03`；origin/main仍为DU-01 `b0b8551`，DU-02 PR #19未合并，不能把本地基线写成main。两个OpenCode free Flash探索均因Free usage limit失败且无结果；负责人明确授权DU-03必要子代理使用官方 `deepseek/deepseek-flash#max`，按清单输入$0.15/M、输出$0.60/M、缓存读$0.003/M计费。 | D-03-1已完成并进入D-03-2；记录实际子代理调用，不将授权扩大到阿里Qwen/ASR或读取旧Key；Provider失败已显式通知，无静默替换 |
| 2026-12-15 | DU-03实施调整：Asset增加受控audio输入；workspace计划公开source_id到asset_id/hash绑定；新评估立即失效旧selection/render，retry更新当前Job指针；删除由最后Worker退出后finalize并清理目标文件；分析缓存排除纯RenderOptions/模式/项目元数据，字幕不修改分析Skill快照。OpenAPI、前端、调用方和回归已同步；公开路由不新增selection/render，而由plan-approvals入队。 | 仅调整本DU实现契约，不改变Must或验收门槛；离线边界证据见 evidence/DU-03/dc81538；真实Qwen/ASR、Reviewer和HC-03未完成 |
| 2026-12-15 | DU-03独立R1未通过：Reviewer实测145项+9子测试、前端28、E2E12通过并实际抽帧/频谱，但复现custom prompt未发送、selection缓存过度失效、批准删除残留等7项缺陷。Developer逐项修复后全量151项+9子测试、E2E12通过。 | R1退回修复完成，待同一Reviewer针对修复提交R2；不得进入HC-03，真实Qwen/ASR仍阻塞。证据见 evidence/DU-03/bc7ca84 |
| 2026-12-15 | DU-03 R2确认F1～F6及F7原场景关闭，但新增旧waiting assessment/A→B→A和替代评估pending旧批准2项时序缺陷。Developer补精确回归并修复，当前全量153项+9子测试、E2E12通过。 | R2仍未签，待同一Reviewer对修复提交复核；不得进入HC-03。证据见 evidence/DU-03/2408524 |
| 2026-12-15 | 同一Reviewer对 `dd18ea7` 独立复测后明确签署：离线工程R2通过，R1/R2全部发现关闭，无新增；全量153项+9子测试、前端28、E2E12通过。 | 仅离线R2通过；真实Qwen/ASR、S1/S2、真实计数与HC-03仍阻塞，DU-03未完成，不启动DU-04。证据见 evidence/DU-03/dd18ea7 |
| 2026-12-15 | 新授权环境下首次真实S1调用 `qwen3.8-omni-flash` 成功返回并记录14909 total tokens，但自定义英文prompt替代默认提示后未携带目标及Skill合法节点，模型返回 venue_setup/match/result 而被拒绝。修复为保留完整custom文本并始终附加目标和原样节点枚举；新增实际请求payload回归，修复前失败、修复后全量154项+9子测试通过。 | 真实验收继续，需重启Worker复跑；ASR、S1成片、S2与HC-03仍未完成。实际费用未知，不填0；不读取或记录Key。 |
| 2026-12-15 | Reviewer签署 `5fd55de` 产品prompt修复，独立核对custom/default实际payload、prompt hash和完成后的cache命中；同时发现验收工具R3-F1～F3。Developer在 `eed9a37` 修复输出路径/本地密码、合法1～4次选段调用和字幕/Artifact绑定校验，新增工具回归，全量156项+9子测试通过。 | 产品修复可继续真实验收；工具修复待同一Reviewer针对关闭。真实S1/S2/ASR与HC-03未完成。证据见 evidence/DU-03/eed9a37 |
| 2026-12-15 | 同一Reviewer针对复审关闭R3-F1～F3，并将日志绝对路径残余R3-F4在 `bb046b6` 独立复测关闭；工具测试两轮2/2通过，无新增缺陷。 | 产品和工具均签署可继续真实验收；仍需原授权Worker重启，真实S1/S2/ASR及HC-03未完成。证据见 evidence/DU-03/eed9a37/review-r3-closure.md |
| 2026-12-15 | 正式S1页面第二次真实运行：评估13258 tokens、选段12591 tokens均成功，活跃重放0新增；渲染因24.023999999999997秒与24024000us往返被判TIME_RANGE，在ASR/FFmpeg前失败。`d7755ff` 统一持久边界与重校验比较的整数微秒域，保留原raw Validator；新增真实FFmpeg回归修复前失败，后全量157项+9子测试通过。 | Reviewer签署并独立验证篡改矩阵均拒绝；待Worker加载修复重跑正式S1。真实ASR/Artifact/S2/HC-03未完成。证据见 evidence/DU-03/d7755ff |
| 2026-12-15 | 无需Worker重启先完成真实S2两轮评估：结构、稳定ID/hash、changed-media miss、supersede、缺口/补拍绑定均通过，共31909 tokens；但第二轮把红蓝圆环/黄色目标件虚构成“黄色环与锥体”。Reviewer判S2-F1高严重度事实质量失败，另记术语和默认prompt_source元数据低风险项。前端28项/build通过；E2E因现有Vite锁未启动。 | 当前S2 revision 2禁止批准/渲染，不得进入HC-03；Worker可用后按冻结参数重跑，若改prompt/Skill须新冻结版本并重跑两轮。恢复入口 evidence/DU-03/c74a3d9/resume.md |
| 2026-12-15 | 正式S1第三次页面运行完成真实评估/选段/ASR/38.033333秒MP4与完成后缓存，独立媒体1141帧/5条烧录字幕通过；ASR为2成功1失败且明确warning。默认prompt来源与活跃重放对话问题修复；不同新键并发经单SQLite事务原子化。S1同获准计划Core/FFmpeg配乐+淡黑和缺失配乐回退通过，0模型/DB发布。 | S1技术/AI画面和诊断对照由Reviewer通过；全量159项+9子测试、前端28、E2E12通过。人工听音/创作质量和HC-03未完成。证据见 evidence/DU-03/5161caa、8eff7bc |
| 2026-12-15 | S2 v2两轮真实调用30225 tokens，事实物体/动作/结果和30秒算术通过，但第一轮把现有活动写进补拍action/purpose，Reviewer判高严重度结构失败；另有镜头边界和中性措辞低项。 | v2计划禁止批准/渲染；冻结v3明确混合节点action/purpose/fallback语义并完整重跑，不随机重抽。证据见 evidence/DU-03/ddac135 |
| 2026-12-15 | S2 v3两轮真实调用31206 tokens，纯/混合缺口字段、30秒算术、补拍绑定均通过；但第二轮反复把黄色六边形目标底座/立柱写成“锥状标记”，Reviewer判事实质量高严重度失败。推动目标件有连续画面支持，抓取缺口保留正确。 | v3禁止批准/渲染；v4须明确可用物体词汇、镜头切分与身份中性表述并完整重跑。证据见 evidence/DU-03/b8de2df |
| 2026-12-15 | S2 v4两轮真实调用33034 tokens，缺口字段、黄色目标件和第二轮30秒算式通过；但第一轮summary无时长算式，第二轮虚构橙色锥体，采访0–12跨转场。Reviewer判结构/事实仍失败。 | v4禁止批准/渲染；v5要求每轮显式算式、禁止所有颜色锥体猜测并收紧镜头/观看表述。证据见 evidence/DU-03/8f99140 |
| 2026-12-15 | S2 v5第一轮真实调用17022 tokens后invalid_assessment：结果纯缺口source_ids=[]却在evidence写“素材中无…”，现有parse_creation反虚构校验拒绝；未进入第二轮。 | 不改解析器放行；v6明确纯缺口evidence为空，完整重跑。证据见 evidence/DU-03/0c66254 |
| 2026-12-15 | S2 v6完整两轮真实调用36840 tokens，独立Reviewer判结构和事实通过：纯缺口空evidence、混合补拍字段、两轮30秒算式、物体/镜头/身份/结果和接触圆环均符合要求。仅机器人数量、小边界和桌前双手3项低严重度非阻断精度残留。 | DU-03全部AI门槛通过，进入唯一HC-03准备；需发布GitHub和组员明确通过，未签DU、不启动DU-04。邀请草案见 evidence/DU-03/ddb0034/hc03-invitation.md |
| 2026-12-15 | 用户明确授权push `feat/phase3-du03` 并新建PR发布HC-03、不合并。分支已非强制push，创建 [PR #20](https://github.com/Lihaoyang-Young/AIclip/pull/20)，含真实结果、5步体验及已知限制。 | HC-03已发布、等待组员结论；DU-03仍未完成，不启动DU-04，不合并PR。 |
| 2026-12-15 | v6首次验收因真实数据目录已有10个测试账号而注册429，未创建项目/调用模型。用户明确取消10人上限；不从数据库删除账号、不切换目录作为绕过。移除AuthService配额检查及Settings字段，PRD/AT003/架构/部署/README/任务同步为不限人数但保留同规范用户名事务+唯一索引、密码/会话/节流。 | 新回归在旧代码[429,429]失败，修复后相关3项通过；全量159项+9子测试、前端28/build、OpenAPI/文档检查通过；独立Review关闭RL-1/RL-2并AI通过，重启API/Worker后继续v6。测试账号是否清除不影响本次解锁；没有执行数据删除。 |
| 2026-12-15 | 只读核对发现DU-02 PR #19已于2026-12-14T06:46:57Z合并，远端main为 `f500f2d6f1729fe2fcfadc948a09fae2fb26971f`。 | 更新活动文档；历史证据不改写。DU-03分支仍未push，HC发布/new PR仍需授权。 |
| 2026-12-15 | PR #20审核侧发现 `d97b7e3` 远端CI在npm ci之前运行pytest，Playwright静态导入使非法路径测试先报模块缺失。`57fc976` 将npm ci前移，并把浏览器加载延迟到mode/path/local-URL安全校验后；无依赖隔离测试保留并加强原断言。 | 本地159项、前端28项、隔离E2E12项及OpenAPI/文档通过；远端run 49509107587完整成功（159项、前端28项、E2E12项、无skip），同一独立Reviewer本地及远端关闭复核通过、无发现，原PR阻塞关闭。HC-03未执行；产品/冻结请求未变，真实S1/S2证据保留原651b6ba来源。证据见 evidence/DU-03/57fc976。 |
| 2026-12-15 | 用户在审核机真实注册、上传S1、评估、两次批准、看片/听音、下载、刷新复开和未批准36秒重评后旧成片保留体验后，明确“通过，合并”；`yi-1127` 在 [PR #20](https://github.com/Lihaoyang-Young/AIclip/pull/20#issuecomment-7732206678) 可追溯记录HC-03通过并执行合并。 | DU-03通过，merge commit `269241e45f9a72c0ae2b0efde15709988bc158b8`。保留首次30秒/字幕关闭参数纠正、切换/收尾略突兀、审核机重建样例字节差异及新版未完整解码/核时等边界；#14/#15不自动关闭。用户授权更新main后推进DU-04，但文档整理期间未开始DU-04实现。 |
| 2026-12-15 | 用户明确要求审查整理本地文档并区分初始计划、既往智能体内容和人类明确要求。采用来源/效力双轴，保留初始计划P、可追溯智能体A、作者未核实U、历史S、人类H和机器M；10个活动区重复文件由固定history副本保留，外部旧稿移入agent/archive。 | 本地分支 `docs/local-cleanup-20261215` 独立Review最终PASS，DC-01～05关闭；仅文档/证据/文档校验脚本变化，未push/合并，不启动DU-04实现。证据见 evidence/DOCUMENTATION_CLEANUP_20261215.md。 |
| 2026-12-15 | 用户明确指令：“修改一下开发计划：从现在开始并行开发du04和du09，在GitHub上发一下”。DU-04与DU-09从 `main@269241e` 以 `feat/phase3-du04`、`feat/phase3-du09` 隔离并行，DU-09原DU-08前置改为DU-03；DU-09自行落实规划域CAS/原子保存/手改保护，DU-11前置改为DU-08与DU-10均通过。 | 仅改变执行顺序与依赖编排，不删除需求、不合并HC-04/HC-09、不省略独立Review或累计回归。计划已随已审查文档整理发布为 [PR #21](https://github.com/Lihaoyang-Young/AIclip/pull/21)，未合并；本决策记录不冒充功能实现或人类验收。审查与发布记录见 [并行计划变更记录](evidence/PLAN_PARALLEL_DU04_DU09_20261215.md)。 |
| 2026-12-15 | 用户明确纠正：“等一下，你不负责du09，du09由其他组员负责”。当前开发线只负责DU-04；DU-09负责人改为其他组员，实际进度由组员确认。 | 误启动的DU-09代理已cancelled；本地96756ba及3个未提交代码文件保留供组员核对，不清理、不覆盖、不推送。本助手不再开发或审查DU-09；PR #21职责表述同步纠正，HC-09仍未执行。 |
| 2026-12-15 | DU-04技术实现选择：Timeline/命令收据复用既有版本化 `project_documents` 与单写事务，不做共享DB DDL；整数微秒、绝对帧/48k样本量化；新渲染从冻结IR编译，旧EditPlan仅作一次迁移输入。删除保留空隙、排序紧密重排、替换不沿用旧源字幕、字幕改时解除联动。 | 属Developer自主技术细节，未减少P3-R016～019或验收。实际运行、迁移影响和失败链见DU-04 evidence；独立R-04与HC-04不得由Developer代签。 |
| 2026-12-15 | 用户恢复DU-04并要求尝试更多DeepSeek V4.1 Flash子智能体，观察分工对速度和质量的影响。先将暂停现场保存为本地WIP `a5a110b`，同步已合入PR #21的 `origin/main@1e1d601`；新增main差异仅文档/文档检查，不包含DU-09产品代码。 | 当前只推进DU-04；使用清单中的官方 `deepseek/deepseek-flash#max` 分工并记录任务、时间、验证及返修；不把非受控实验写成普遍速度/质量结论，不扩大至Qwen/ASR调用授权。 |
| 2026-12-15 | DU-04恢复后以3个Flash Developer子任务并行补边界、预览、契约复现。修复旧queued selection的空Timeline初始化误冲突、ASR无效行、旧字幕缺失、旧短片段迁移、视频loop/锁/跨源联动/上限状态码；旧字幕用已批准的持久任务先提交正式IR再渲染。前端加入实际WebAudio增益、播放时钟/资源释放、纯改字联动和409/迟到回包草稿保护。 | 后端修复`b7be9bd`全量199项+9子测试通过；前端候选`4f767a3`53项/typecheck/build通过。累计E2E第二轮17通过/1导航初始化竞态失败仍需修复；独立R-04尚未通过、HC-04未执行。分工耗时/原始失败与协调成本见[分工记录](evidence/DU-04/flash-experiment/experiment.md)，不冒充加速对照实验。 |
| 2026-12-15 | DU-04导航竞态修复`5fd7fa6`；独立R1对4f767a3退回6项发现，Developer在ad24d2f修复旧字幕取消/冲突恢复死路、raw字幕校验/开关、loop裁源保长、代理缓存/残留、错误契约。 | 同一Reviewer对固定产品候选`ad24d2f6a7229a8e7b8a13cf393015c8c3c65fa7`独立R2技术通过：全量214项+9子测试、前端65/typecheck/build、官方E2E18、导航repeat5与真实字幕恢复UI/媒体通过。保留R04-R2-F01 Low派生代理删除竞态延迟回收和未做真实生产升级/付费ASR/部署限制；进入唯一[HC-04](evidence/DU-04/flash-experiment/human.md)，不代签人类、不启动DU-05、不推送产品分支。 |
| 2026-12-15 | 用户明确要求“把体验要求发到pr要求组员审查”，授权发布DU-04分支和HC-04审查请求。 | 已非强制push `feat/phase3-du04` 并创建[PR #23](https://github.com/Lihaoyang-Young/AIclip/pull/23)，正式请求yi-1127/zjq456审查，含启动、样例、六步体验与回评模板。仅发布、未合并；HC-04仍待人类明确结论，不启动DU-05、不操作DU-09。详见[发布记录](evidence/DU-04/flash-experiment/publication.md)。 |
| 2026-12-16 | 用户在“HC-04延期、DU-05有条件开工，不把未验收写成通过”的方案后明确确认：“ok，标记hc04延期，然后继续后面的开发”。 | HC-04现为延期、未执行、未通过；允许隔离DU-05做实现与独立AI复核，保留HC-04补验和独立HC-05。补验失败回修DU-04并回归DU-05；不自动开工DU-06、不新增付费Provider/合并/DU-05发布授权，DU-09仍由其他组员负责。同步PR #23延期说明，依据/基线/边界见[决定记录](evidence/HC04_DEFERRED_DU05_CONDITIONAL_20261216.md)。 |
| 2026-12-16 | DU-05 D1契约与实现选择：复用DU-04同一`TimelineService`与既有`project_documents`版本化JSON/单写事务，不新增共享DB DDL（schema仍v2）；请求禁止客户端actor/owner，服务端派生；手动编辑按实际改变字段写入`protected_properties`（普通裁切不重复保护派生`duration_us`）；Agent任务为持久`agent_edit` Job，模型调用在写事务外经Settings既有Qwen兼容HTTP；受保护变更进入`waiting_approval`，`POST /authorizations`在单事务内校验提案指纹/revision/逐字段grant、创建授权+消费事件、整批提交并更新Job；undo/redo持久化新revision快照。 | 属Developer在本DU自主API/实现细节，未削减P3-R020～025、DU-03三模式或DU-04回归；契约/有效无效Schema/未决项见[DU-05 contract](evidence/DU-05/implementation/contract.md)与[ARCHITECTURE](ARCHITECTURE.md)。授权不用于绕过硬约束；旧授权随revision推进永久失效。 |
| 2026-12-16 | DU-05本地实现与验证完成Developer侧D1-D3：以真实FFmpeg合成媒体/FFprobe/完整解码/抽帧/音频信号验证手动音量保护→Agent裁切→整批一次undo/redo、逐字段授权消费一次、移除芯片不暗传、并发CAS/两用户/CSRF/幂等/取消重试/重启、延迟Agent冲突不覆盖和旧字幕恢复失效；isolated loopback Provider验证真实HTTP/任务/失败/超时/单次调用计数，不冒充正式模型验收。 | 最终代码实际结果：根`pytest -q` **228 passed/1 warning/9 subtests passed（439.33s）**；DU-05定向14 passed；前端typecheck+10文件76 tests+build通过；全量Playwright E2E **19 passed（2.5m）**；OpenAPI 26 paths与生成TS一致；文档869活动链接通过。首失败、误用pytest路径的一次DU-04边界回归与修复、E2E首失败及主会话b136614首轮1 provider_timeout/定向3复跑均保留不覆盖。R-05独立复核与HC-05未执行、HC-04仍延期未通过；正式付费Qwen/ASR调用未授权/未执行，真实模型验收阻塞如实登记，DU-05未完成未验收。详见[实现证据](evidence/DU-05/implementation/summary.md)。 |
| 2026-12-16 | DU06在无人值守授权下从9f4c1f9隔离开发；Registry du06.1严格Schema/单位/范围/动态能力，统一命令扩展效果/关键帧/显式转场，局部曲线裁切保留smoothstep子域，跨表示音量/透明度保护投影；640×360持久预览与720p正式Artifact隔离，缓存冻结ref/hash/版本/配置。 | 不变更主模型、IR v1/SQLite v2、Must或验收门槛。逐样本aeval保左右、mono显式复制；DU07复用volume.gain，预研响度失败不算产品完成。默认E2E端口保留，环境覆盖隔离DU06与DU05。第一次失败与修复、精确实测及未测见[DU06证据](evidence/DU-06/implementation/summary.md)；R06待独立Reviewer、HC06延期未通过、正式Qwen验收仍缺授权。 |
| 2026-12-16 | DU07 R031 D1及补充01经主会话技术核对后实现：music-only `ducking@1`严格参数+处理后原声侧链（双方1s保护尾后精确trim，`amount_db`由wet/dry mix封顶，无原声/静音不duck，Agent改保护ducking/等效gain/fade/原声控制侧链按exact字段或`audio_gain_policy`授权）；Timeline typed `audio_master.normalization`默认off，渲染在完整最终混音精确PCM之后调用已审DSP，线性优先、动态仅显式单次许可；成功复用DSP不可变`aac_output`以`-c:a copy`封装并校验最终样本/包/priming/discard/解码PCM hash；未归一化路径保持R030 `alimiter latency=1` PCM→AAC精确路径。渲染级授权先以`/normalization-scope-previews`返回精确保护对象/scope_digest，经用户确认`ack_scope_digest`后创建单次`normalization_authorization`，与Job enqueue同事务消费；受保护覆盖或动态均分purpose单次令牌，幂等/缓存命中不重复消费/不回显未采用token，retry/自动render不复制权限；成功发布同事务写`normalization_render_receipt`，normalized preview/export在ready事务复核active ref/lease/cancel/授权/输出hash，期间手改stale不采用且旧Artifact保持。旧payload/Job通过canonical Timeline序列化（默认新字段省略）保持原hash，`_load_ref`严格校验raw/payload/canonical hash与schema；保护全集48/`MAX_AUTHORIZATION_GRANTS=48000`（capacity上界），全局`audio_master_policy`一条grant合法目标仅timeline.id；Registry `du07.1`、preview config含算法/preset，DSP两模块/4正式tests不改、无DDL/关系表/第二发布路径/新模型。 | 属Developer在R031 D1契约内自主实现，不削减P3-R031/AT031 Must或下调动态度/6轮/响度门槛；R030 P001/P003严格断言与旧历史证据不改写。实现与本地真实FFmpeg/Web/浏览器证据见[implementation summary](evidence/DU-07/r031-20261216/implementation/summary.md)，仅Developer主张，独立Reviewer/AT031/完整DU07/HC-07仍未签；真实Qwen/ASR/听感/服务器/POSIX/UNC/2h/全播放器未验。 |
| 2026-12-16 | 正式独立R1（固定产品6e3ce79，报告[review-r1-resumed](evidence/DU-05/review-r1-resumed/review.md)）不通过：2 High（DU05-R1-E2循环音乐独立时长漏保护、DU05-R1-E6旧字幕恢复未协调undo/redo历史导致无关undo丢字幕并回pending/导出409）＋4 Medium（E1项目expected_revision被忽略、E5 dry-run后待批准落库竞态、E7 workspace多读非快照混搭、E8 grants上限20无法完整批准合法21冲突）；E3整批回滚/E4授权故障回滚为负向通过。Developer在隔离分支`fix/phase3-du05-r1`（从9f4分叉并ff整合正式R1证据提交e5ee1da）修复；不修改原DU05产品/R1原件，不push/合并/操作DU-09。 | 选定契约：E1幂等重放优先+新请求项目revision CAS且前端用最新project_revision；E2仅loop独立duration_us必保护（单命令与同批），普通非loop派生时长不冗余保护；E5待批准状态在Agent handler内单事务复核lease/cancel/active ref/revision后原子落库，竞态推进则cancelled/proposal_stale并清空result_json，所有后续revision推进同步失效并清空；E6采用历史rebase策略：恢复写`recovery`收据但不加入undo栈，把保留undo/redo快照副本合并恢复字幕/元数据存`timeline_history`并替换栈引用，无关undo/redo保留字幕/pending=false/导出202/旧Artifact不变/不重复ASR，不删历史；E7新增`Database.read_snapshot()`显式`BEGIN DEFERRED`与`server/workspace.py`单事务一致读，前端拒绝终态result.new_revision>timeline.revision或ref不一致并可见有界重同步；E8统一`MAX_AUTHORIZATION_GRANTS=MAX_CLIPS(1000)×受保护属性(8)=8000`，OpenAPI maxItems=8000，端点超限413`authorization_limit`，exact scope与Agent 50命令上限不变。共享SQLite schema仍v2不新增DDL。契约增量见[contract-delta](evidence/DU-05/review-fixes/contract-delta.md)。 |
| 2026-12-16 | Developer完成DU05-R1-E1/E2/E5/E6/E7/E8红测→修复→本地复测：正式R1原脚本自检E1/E2/E5/E6/E8 reproduces=false、E3/E4 passed（E6实际undo_kinds=[manual]、undo后字幕仍在/pending=false/export 202；E7旧timeline_service.current钩子不再被新单快照reader调用，以显式in_transaction+并发提交回归验证）。 | 实际结果（最终补强后）：根`pytest -q` **241 passed,1 warning,9 subtests passed（470.26s，raw/final2-root-pytest.txt）**；受影响定向49 passed（123.51s，raw/final2-targeted.txt）；补强E2同批两条trim命令/单步undo/单次消费与E5 dry-run租约丢失fencing两项测试先红后绿2 passed（7.48s，raw/green-backend-8.txt；首跑测试自身笔误红日志raw/red-extra-1.txt、red-extra-2.txt保留）；前端typecheck+13文件81 tests+build通过（raw/final2-web-check.txt）；官方全量Playwright E2E **19 passed（2.5m）**（端口15173/18002/19091运行前后无旧监听、结束后由Playwright清理，用户18004未触碰；raw/final2-e2e-full.txt）；OpenAPI 26 paths与生成TS一致（raw/final2-openapi-check.txt）；文档918活动链接通过（raw/final2-docs-check.txt）。红测首失败、E6初版“独立可撤销恢复”自检仍复现的失败日志全部保留于[review-fixes/raw](evidence/DU-05/review-fixes/raw/first-failures.md)（实际见raw日志）。R2独立复核尚未执行、HC-05延期未通过、正式真实Qwen/ASR验收仍阻塞（product model仍qwen3.8-omni-flash，无新付费调用/旧Key）；DU-05未通过/未完成，不得自签或宣布第三阶段完成。修复证据见[review-fixes/summary](evidence/DU-05/review-fixes/summary.md)。 |


## 2026-12-15 DU09 当前会话执行决定

用户明确要求本工作区进行DU09开发，承接隔离DU09线；不覆盖DU04线。采用main@1e1d601作为实际开发基线；原固定计划基线及历史保持。ShootingPlan使用project_documents独立快照/命令审计/幂等预占，不占用共享迁移编号，也不冒用DU05事务。手工字段默认保护，AI只写明确选中对象，冲突409、矛盾进度422，失败不发布候选。依赖锁不降级；兼容检查与正式验收分开，真实模型/浏览器未通过不进入HC-09。

## 2026-12-15 DU09 正式补验与HC入口

用户在普通PowerShell完成锁依赖安装、两项真实浏览器用例和两次真实模型调用；Developer和Reviewer分别用锁版本重跑标准前端检查（37项及生产构建）。保持Python实际为3.12.14、浏览器报告来源用户运行、局部范围与保护原始证据可核验，不虚报全部旧E2E或整个阶段通过。独立技术复核通过，现进入唯一HC-09，等待用户明确结论后才可进入DU10。

## 2026-12-15 HC09-PROGRESS-01修复

保持服务端正式进度契约：分镜filmed同步全部清单true，planned/skipped同步false；仅清单编辑则全部完成为filmed，否则planned；无进度编辑保留skipped。前端按同一规则即时展示，最后一次用户进度动作决定该镜头的提交来源，跨镜头独立，不改变版本CAS或后端矛盾422拒绝。旧冲突草稿由用户选择分镜或清单为准，保留文字/备注；不默默丢弃或替人选择。HC-09首次不通过后回同关复验。

## 2026-12-15 HC09草稿版本保护续修

草稿持久化首次手工编辑时的baseRevision，保存继续使用该基准；刷新、跨阶段返回与409后reload均不得静默重置版本。缺版本或基准已变化时展示最新值与草稿值供对照；明确确认仅更新本地基准，仍须另点保存并接受服务端CAS。保留文字/备注，目标不存在则禁止直接换绑，允许查看复制或主动放弃。有草稿时先保存或放弃再解除保护，避免保护操作改变版本。原进度联动及422校验保留。CI增加失败trace/报告保留，不放宽断言、超时或重试。当前仅完成本地工作区修复与独立回归，远端CI和HC结论独立登记，见[续修证据](evidence/DU-09/hc09-progress-fix/continuation.txt)。

## 2026-12-16 DU10匹配边界

后续用户要求继续推进：针对目标诱导和重复选段，将视频观察与分镜文字配对分开，并统一分配完整事件；不向观察注入人工验收标注。事件依赖在实际播放顺序中满足，不简单给每个后句重复拼入上下文。自动选择有并列最优、预算不足或事实不确定时保留缺口，人工可明确选择。新管线版本隔离旧缓存，视频与文字计费分列。真实复验受当前工具代理连接阻塞，不能凭离线测试宣称内容质量通过。见[新版证据](evidence/DU-10/events-20261216/summary.md)。

后续内容检查决策：真实模型对同一原片给出不同动作叙述并在两个分镜重复采用重叠区间。保留候选与依据，自动重叠区间必须明确复核后导出，人工明确采用的重复片段允许保留；旧记录只读呈现时也执行保护。冻结人工标注仅作验收与诊断，不自动替换模型结果制造通过，不因内容失败整套重试碰运气。见[当前证据](evidence/DU-10/content-fix-20261216/summary.md)。

后续真实响应精度修复：请求中的三位小数把5.046708秒显示成5.047秒，候选因此越界292微秒。秒数改用六位小数，匹配同时提供数据库整数微秒合法区间；继续严格拒绝越界，不通过夹取、容差或自动重试掩盖失败。修复后真实复验仍待执行，见[证据](evidence/DU-10/precision-fix-20261216/summary.md)。

用户确认HC-09通过并授权DU10；使用独立本地分支。匹配存于project_documents，独立revision与规划版本/CAS，持久请求互斥避免跨进程重复付费。原片区间用整数微秒，补拍按分镜语义/素材hash/Skill完整快照/模型及endpoint复用分析；状态勾选不触发语义重分析。手改区间在语义变化后保留并要求重新核对，不能静默当作已确认。输出仍用DU03真实FFmpeg Job/Artifact链，在发布事务复核匹配输入。JSON结构化规则仅可覆盖target_s/pace/subtitles，Markdown知识作为冻结快照参与缓存。未完成DU04–08能力不在此冒充已交付。用户确认真实口播/篮球及人工标注未准备，不标历史内容降级已解决。

## 2026-12-16 审核机本地DU05整合

在独立克隆中整合PR #24固定HEAD `4cde044194b9c0fa49b7f973c6111d8cd126f211` 与已合并main `2d9464107a7665b74891ed7f887747f521022a47`。保留DU05事务/保护/历史、DU09规划/进度/草稿保护及DU04工作区修复；API快照与TS从合并后的应用重新生成，不以整文件择边覆盖另一线功能。

HC04已在本地集成版0fd0bae通过，HC09已在750b491通过，分别见[HC04回执](https://github.com/Lihaoyang-Young/AIclip/pull/23#issuecomment-7760571543)和[HC09回执](https://github.com/Lihaoyang-Young/AIclip/pull/22#issuecomment-7758487055)。早先延期/不通过记录保留为历史；不要求重做已通过关卡。DU05新集成候选仍待本轮累计回归及独立复核；正式模型与HC05未通过。不推送或合并远端、不读取旧凭据、不调用付费模型。
