# 文档索引、来源与归档边界

整理日：2026-12-15。本索引由开发智能体编制，是导航和来源说明，**不是新的人类需求或验收结论**。当前产品进度仍以 [ROADMAP](ROADMAP.md)、当前任务和 [RTM](RTM.md) 为准。

## 先读什么

- 当前进度：[ROADMAP](ROADMAP.md)与[RTM](RTM.md)。最新团队状态：DU-03已通过HC-03/PR #20；DU-04候选`0fd0bae`已由PR #23 yi-1127补验通过HC-04；HC-05 Draft24、HC-06 Draft25依赖式已发仍未过。当前开发线为DU07 R031实现候选（R030切片独立R2通过，R031/AT031/整DU07/HC-07未签），DU-09/10由其他组员负责，进度以组员确认为准。历史责任变更见[并行计划变更记录](evidence/PLAN_PARALLEL_DU04_DU09_20261215.md)。
- 需求与硬边界：[PRD](PRD.md)、[ARCHITECTURE](ARCHITECTURE.md)、[ACCEPTANCE](ACCEPTANCE.md)。
- 人类选择及后续替代关系：[DECISIONS](DECISIONS.md)；原始对话证据：[GRILL_ME_SOURCE](evidence/GRILL_ME_SOURCE.md)。
- 新文档或归档文件加入 `docs/`、`tasks/`、`templates/` 后，必须运行 `python scripts/check_phase3.py`，不得靠删除链接检查掩盖断链。

## 来源和效力是两个维度

“初始计划”和“智能体生成”并不互斥：第三阶段计划包就是智能体依据人类选择编制的。只有可追溯的人类原文才能称为明确要求；计划、总结或审查中出现“用户希望”字样本身不构成原始证据。

| 来源代码 | 含义 | 不能据此推断什么 |
| --- | --- | --- |
| H | 可追溯的人类原文、明确选择或书面验收结论 | 同文件内智能体的解释、推荐或技术实现不一定是人类原话 |
| P | 2026-12-11 初始第三阶段计划包，由智能体依据H编制 | 不把计划提案、建议参数或推测反写成人类已确认要求 |
| A | 有可追溯依据的开发/Review智能体状态、修复、审查与交接记录 | AI Review不是Human Checkpoint；Developer总结不是独立复测 |
| U | 作者或原始出处未核实 | 成员角色、职责、签名或“负责人要求”等文本不自动证明实际作者；含H引用时须回源核验 |
| S | 从固定第二阶段基线导入的历史快照，作者可能混合 | 不用旧排期、旧Streamlit约定或旧完成度推进第三阶段 |
| M | 测试、CI、API或浏览器产生的机器记录 | 可解码、结构化JSON或测试绿不自动等于真实模型/创作质量通过 |

## 活动文档地图

| 文档 | 来源 | 当前效力与阅读方式 |
| --- | --- | --- |
| [AGENTS](../AGENTS.md) | P + 后续明确指令 | 活动执行协议；治理依据可追溯至DECISIONS，但协议措辞本身不是逐字人类原文 |
| [PRD](PRD.md)、[ARCHITECTURE](ARCHITECTURE.md)、[ACCEPTANCE](ACCEPTANCE.md) | P + A | 活动需求、契约和验收；变更须有记录，不能从初始编制状态推断当前完成度 |
| [ROADMAP](ROADMAP.md)、[RTM](RTM.md) | P + A | 活动进度与需求映射；以最新记录为准，不读初始“未开始”作为当前状态 |
| [DECISIONS](DECISIONS.md) | H + P + A | 逐行阅读：R01–R25选择及有明确出处的后续变更可追溯至H；分析、技术选型和状态更新含P/A |
| [OPEN_QUESTIONS](OPEN_QUESTIONS.md) | P + A | 活动未决项与外部条件；建议不是人类决定，已由HC或后续指令解决的条目应保留解决记录 |
| [PROJECT_PLAN](PROJECT_PLAN.md) | P | 初始开发策略和固定基线；开头“尚未开始”只描述2026-12-11编制时点 |
| [UI_DESIGN](UI_DESIGN.md)、[DEPLOYMENT](DEPLOYMENT.md) | P + A | 活动设计/部署契约；实际通过范围仍由对应证据和RTM决定 |
| [REPOSITORY_REVIEW](REPOSITORY_REVIEW.md) | P | 初始固定源码审查和历史测试分层；不是当前产品验收报告 |
| [PACKAGE_VALIDATION](PACKAGE_VALIDATION.md) | P | 初始文档包校验快照；其中“所有DU未开始”仅属于编制时点 |
| [SOURCE_MANIFEST](SOURCE_MANIFEST.md)、[CHECKSUMS](../CHECKSUMS.md) | P + M | 初始导入完整性清单；保留原始路径事实，后续活动变化以Git为准 |
| [GRILL_ME_SOURCE](evidence/GRILL_ME_SOURCE.md) | H + A | 原始对话证据：仅 `userMessage` 为H，`agentMessage` 为A；不得混签 |
| [LOCAL_TESTS](evidence/LOCAL_TESTS.md) | P + M | 初始规划时的本地测试记录，不覆盖后续DU结果 |
| `docs/evidence/DU-XX/` | A + M，部分含H | `summary/fix/real-*` 多为Developer记录，`review*` 为独立AI审查，`raw` 为机器/公开平台记录；只有 `human.md` 中可追溯的人类原文或链接属于H |
| `tasks/DU-01.md`–`DU-14.md` | P + A | 初始任务书加实际执行状态；未来DU未启动状态不得被整理操作改变 |
| `templates/` | P | 活动模板，不是已发生的人类验收或Review结论 |
| [第二阶段历史快照](../history/phase2/README.md) | S + M | 固定、字节校验的历史证据；不改写、不作为第三阶段活动排期 |

仓库外的 `D:\dev\projects\AIclip\agent\AIclip-项目交接.md` 是本地A类交接入口，不是仓库权威契约；其中引用的人类决定仍须回到DECISIONS、PR原文或其他可追溯记录确认。

## 2026-12-15 重复入口归档

本次独立审查、来源纠正和失败修复链见[文档整理维护记录](evidence/DOCUMENTATION_CLEANUP_20261215.md)。

以下活动区文件与 `history/phase2/` 中对应文件逐字节一致。整理采用“**保留固定历史副本，移除活动区重复入口**”，不是删除历史。表中“原活动路径”只记录整理前位置；权威阅读位置是右列。

| 原活动路径 | 来源 | 固定保留位置 | 归档理由 |
| --- | --- | --- | --- |
| `REPORT.md` | S | [history/phase2/REPORT.md](../history/phase2/REPORT.md) | 2026-11-21第二阶段中期报告，已有固定同字节副本 |
| `tasks/V0.0.md` | S | [history/phase2/tasks/V0.0.md](../history/phase2/tasks/V0.0.md) | 旧第二阶段任务，活动区相对链接会误读第三阶段路线图 |
| `tasks/V0.1.md` | S | [history/phase2/tasks/V0.1.md](../history/phase2/tasks/V0.1.md) | 同上 |
| `tasks/V0.2-V0.5.md` | S | [history/phase2/tasks/V0.2-V0.5.md](../history/phase2/tasks/V0.2-V0.5.md) | 旧排期已有固定副本 |
| `tasks/VERSION-TASK.md` | S | [history/phase2/tasks/VERSION-TASK.md](../history/phase2/tasks/VERSION-TASK.md) | 第二阶段版本模板，不与DU-TEMPLATE混用 |
| `docs/evidence/Phase2Handoff.md` | S | [固定副本](../history/phase2/docs/evidence/Phase2Handoff.md) | 第二阶段交接历史证据，已有固定副本 |
| `docs/evidence/PublicFootage.md` | S | [固定副本](../history/phase2/docs/evidence/PublicFootage.md) | 公开素材历史许可/复验记录，已有固定副本；DU-10引用已改指历史 |
| `docs/evidence/V0.0.md` | S + M | [固定副本](../history/phase2/docs/evidence/V0.0.md) | 第二阶段验证记录，已有固定副本 |
| `docs/evidence/V0.1.md` | S + M | [固定副本](../history/phase2/docs/evidence/V0.1.md) | 同上 |
| `docs/evidence/Workspace.md` | S + M | [固定副本](../history/phase2/docs/evidence/Workspace.md) | 第二阶段工作区验证记录，已有固定副本 |

`SOURCE_MANIFEST` 中的原始基线路径不改写，因为清单描述的是固定提交中的位置，而不是当前活动导航。

## 明确不归档的内容

- 初始计划、契约、未决项和打包校验：它们提供需求来源和基线，不因后续开发开始而变成冗余。
- `docs/evidence/DU-XX/` 中的失败、旧prompt、resume、Review、人类评论和原始日志：即使已有更新结论，也保留完整修复链，不随机清理。
- `history/phase2/` 的任何原文件：固定blob受校验保护。
- 无法确认作者或含负责人裁定、组员签名、人类验收的记录：只能按实际内容标注，不能统称为“旧AI草稿”后抹除。
- PR #20、DU-03和HC-03记录：HC-03通过及PR合并在本次整理期间发生，已按可追溯人类记录回填；整理本身不参与或替代该验收。
