# DU-04 / DU-09 并行计划变更记录（2026-12-15）

## 人类明确指令

当前会话用户原文：“修改一下开发计划：从现在开始并行开发du04和du09，在GitHub上发一下”。

这是H类当前指令，替代原ROADMAP的全部顺序执行策略，仅改变执行顺序与依赖编排，不改变PRD需求ID、Must或ACCEPTANCE门槛。

## 初次计划的开工基线与隔离（后经责任纠正）

共同产品基线：`main@269241e45f9a72c0ae2b0efde15709988bc158b8`。

- DU-04：`feat/phase3-du04`，工作区 `C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du04`，Developer D-04-1已启动并继续。
- DU-09：初次计划时曾误由本助手启动 `feat/phase3-du09` / D-09-1；用户随后明确它由其他组员负责，本助手已停止，详见末节。
- 两线使用不同目录与分支；本计划变更不包含它们的产品代码，也不代表任一DU已通过Review或Human Checkpoint。

## 计划调整

- DU-04保持DU-03前置；DU-09前置由DU-08改为DU-03，与DU-04并行。
- DU-05仍等待HC-04，DU-10仍等待HC-09；DU-11改为同时等待HC-08和HC-10，避免并行后绕过画面/多轨线。
- DU-09在ShootingPlan规划域自行实现同一命令入口、version/expected_revision CAS、候选快照原子提交、手改属性保护、审计与回滚，不依赖未完成的DU-05；R035～R038及AT035～AT038不变。
- 两线分别进行独立Review和HC-04/HC-09；共享迁移、OpenAPI、导航和公共组件采用可加性协调，后合入线基于更新main复测两线。

## 已执行验证

计划提交 `eb14ec9ed0bfe05a388ba84880e6112e589ec34b`：

- `python scripts/check_phase3.py`：54个历史Git blob/Tag、62条需求映射、14个DU、742条活动相对链接通过。
- `git diff --check`：通过。
- 本次为计划/文档变更，未运行产品全量测试，未据此宣称任何新功能、真实模型或人类验收通过。

## 独立计划Review（责任纠正前时点）

独立Reviewer会话 `ses_d86ac6ad6ffehhhhy7G26Rn4qd` 对 `cfbc056..eb14ec9` 及累计 `269241e..eb14ec9` 只读复核，结论 **PASS，无发现**，可发布PR但不可据此合并或签署HC。

Reviewer实际核对：

- 计划diff仅10个Markdown，PRD/ACCEPTANCE与产品代码无变化；累计分支仅含已审查文档整理、证据、文档校验脚本和本计划。
- 两个实际产品分支/隔离工作区均从269241e建立，D1状态真实；HC-04/HC-09未执行。
- 活动区无DU-09仍等待DU-08的旧要求；历史时点记录保持原文，由新决策 supersede。
- 表格、Mermaid、任务书和正文中的DU-11均要求DU-08与DU-10；DU-05/10及其他前置未被放宽。
- R035～R038/AT035～AT038保持原映射和P0；规划域CAS、409/current_revision、草稿保留、原子回滚、属性保护和局部目标隔离均明确属于DU-09，不因DU-05未完成而省略。
- 独立复跑 `python scripts/check_phase3.py` 为54/62/14/742通过；两个diff范围 `git diff --check` 均通过。Reviewer未运行产品测试，也未签署HC-04或HC-09。

## GitHub发布

用户已明确授权“在GitHub上发一下”，执行范围为推送本计划/整理分支并创建PR，不包括合并、发布两个产品分支或对公网部署。

已推送 `docs/local-cleanup-20261215` 并创建 [PR #21](https://github.com/Lihaoyang-Young/AIclip/pull/21)，创建时HEAD为 `81e0ce12906e33b4b12839e634388a14d7c58c58`。本条发布记录随后回填，PR最新HEAD以页面为准；未合并。DU-04按用户后续“之后直接开始du4”继续推进，不等待本计划PR合并。

## 责任纠正与DU-09保留现场

用户随后明确：“等一下，你不负责du09，du09由其他组员负责”。

- 本助手立即中断误启动的DU-09会话 `ses_d8685f49affdcE6tPGdt7MaSKU`，返回状态为cancelled；不再向该DU分派开发或Review工作。
- 保留工作区 `C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du09` 和本地分支 `feat/phase3-du09`，不清理、不覆盖、不提交、不推送。
- 停止时HEAD为 `96756ba124a2a5e2a681262baba09321da0b46c8`（`docs: establish DU-09 planning baseline and contracts`），含DU-09基线/契约文档和证据；这不是独立Review或HC-09通过。
- 停止时存在未提交修改：`server/database.py`、`server/models.py`、`server/services.py`。其内容未由本助手继续完成或审查，负责组员接管前必须自行核对；不得以 `git clean`、强制checkout或覆盖方式抹除。
- 远端没有 `feat/phase3-du09` 分支，本次误启动未发布DU-09产品代码。
- 当前职责：本助手只继续DU-04；DU-09由其他组员负责，其实际进度、证据和验收由负责组员确认。并行路线及DU-11双线汇流条件不变。
