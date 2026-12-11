# AIclip 第三阶段完整Markdown文档包

版本1.0 · 2026-12-11（Asia/Shanghai）· 固定main：7bdbd350568eac7f90bbe74253e5bc8818bc9aea。

本包完成25轮决策恢复、最新私有仓库固定版本审查和开发计划编制；尚未执行第三阶段开发DU。采用最终F：直接重构+Git基线保护，最大限度复用Python核心，收敛React/FastAPI/Timeline，不长期维护双架构。

## 阅读入口

- [PROJECT_PLAN](docs/PROJECT_PLAN.md)：总体执行与Git基线。
- [PRD](docs/PRD.md)：62条唯一需求定义，保留P1/P2并区分候选。
- [ARCHITECTURE](docs/ARCHITECTURE.md)：核心状态、Timeline、事务、预览、生成和Job契约。
- [ROADMAP](docs/ROADMAP.md)：14个DU的顺序、工作量、依赖和实际进度主入口。
- [RTM](docs/RTM.md)：需求→任务→用例→AI证据→人类关卡。
- [ACCEPTANCE](docs/ACCEPTANCE.md)：通用门槛、逐需求用例、真实媒体与最终发布判断。
- [DECISIONS](docs/DECISIONS.md)：25轮选择、补充与替代关系。
- [UI_DESIGN](docs/UI_DESIGN.md)：页面布局、状态、AI上下文与新手交互。
- [DEPLOYMENT](docs/DEPLOYMENT.md)：单服务器、最多10注册用户、权限/并发/备份恢复。
- [AGENTS](AGENTS.md)：Developer、独立Reviewer与唯一HC执行协议。
- [DU-01](tasks/DU-01.md)至DU-14：每DU独立任务、D/R检查点和一个常规Human Checkpoint。
- [任务模板](tasks/DU-TEMPLATE.md)及[证据模板](templates/EVIDENCE-TEMPLATE.md)、[审查模板](templates/REVIEW-TEMPLATE.md)、[人类关卡模板](templates/HUMAN-CHECKPOINT-TEMPLATE.md)。
- [仓库审查](docs/REPOSITORY_REVIEW.md)、[未知登记](docs/OPEN_QUESTIONS.md)、[固定源清单](docs/SOURCE_MANIFEST.md)、[来源原文](docs/evidence/GRILL_ME_SOURCE.md)、[包完整性](CHECKSUMS.md)。

## 审查结果的实际边界

固定SHA的GitHub CI已核实72项通过。本地Core46项和媒体6项分组通过，默认含#!临时路径媒体测试曾失败，改普通临时目录后同组通过；本地全量AppTest尝试长时间不完成后中断，未声称本地全量通过。详细环境和原始报告在仓库审查与evidence。
本次没有实调真实云模型、生成Provider、部署服务器、重新观看历史私有视频或做新手验收。对应事项如实标未验证，不能从文档存在推断功能完成。R12附图未恢复图像，确切菜单文案保留待核。

## 目录与第二阶段保护

history/phase2保存固定SHA的全部54个文本blob（含原AGENTS、README、REPORT、docs、tasks、源码、测试、CI和配置），Git blob摘要全部核对一致。历史Markdown内部相对链接保持原样；旧文档引用的未提交本地outputs和私有证据分支媒体仍需相应访问，不改成虚构的本包文件。

本包是文档及审查证据，包含源码历史文本快照以便复核；不是完整Git镜像、不附密钥、虚拟环境、原视频或部署产物。原repo检出未覆盖，未commit、建Tag/分支或push。

## 合入现有仓库的方法

1. 先检查dirty状态和main SHA；不要覆盖已有未提交工作。
2. 验证本包CHECKSUMS及history的blob清单，历史文件保留不可覆写。
3. 依DU-01在正式开发检出创建本地基线Tag与feat/phase3；本次打包未执行这些命令。
4. 保留history/phase2后，用本包根AGENTS、README、活动docs与tasks/DU-*替换/增加活动第三阶段文档。现有tasks/V*留作历史引用，不继续按14天排期开发。
5. 从ROADMAP/DU-01开始，只执行当前获授权DU；AI检查和独立Reviewer完成后停在唯一HC。未经人类明确通过不进入下一DU。
6. 本包未授权任何推送、PR或生产发布。需要公开发布时先完成可审查产物与全部必要验证。

## 开发启动提示

以下为可复制的未来工作指令，当前包交付本身不等于执行它：

> 阅读根AGENTS、docs/PROJECT_PLAN与docs/ROADMAP，核对当前进度和固定SHA。执行下一个前置HC已通过且尚未完成的DU，按任务书和权威需求/契约自主实现、测试、修复。用独立Reviewer复测正式规格和原始证据，全部AI检查通过后生成真实证据与简明人类体验步骤，停在本DU唯一Human Checkpoint。不得删减需求、隐藏失败或擅自推送。
