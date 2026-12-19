# 第三阶段需求追踪矩阵

2026-12-19 DU11 四项阻断问题已修复并通过独立定向复测。旧版真实文生用途 3/4；解释性画面、账单和完整验收待核。保持 Draft，HC-11 未签。[复查记录](evidence/DU-11/r2-20261219/review.md)

### 此前记录

## 2026-12-18 PR27/28 当前核对（优先于下方历史记录）

- P3-R032～R034：HC08 已由组员明确通过，验收 `49b7a75`；PR27 合并为 main `067ed58`，最终 Head CI `50129718074` 与合并后 CI `50200711449` 均通过。
- P3-R039～R042：PR28 已合并为 main `e61e448`，但这只是工程代码状态。校园 S1/S2/篮球目检通过；口播正式验收、S2 补拍证据包和三段成片独立内容复核仍有公开记录缺口，HC10 未签，不用合并状态填成通过。
- P3-R043～R049：当前用户明确允许开始 DU11，作为 HC10 未签情况下的顺序例外，不代表验收豁免。当前仅进入 D1 基线/契约，真实 Provider、独立 Reviewer 和 HC11 均未执行。
- 评论链接、已修问题与遗留项详见 [PR27/PR28 交接核对](evidence/PR27_PR28_HANDOFF_20261218.md)。

## 2026-12-17 PR #29完成及DU08 main整合状态（历史）

- P3-R016～R019：HC04已通过，PR #23已合并；[人审回执](https://github.com/Lihaoyang-Young/AIclip/pull/23#issuecomment-7760571543)。
- P3-R020～R025：HC05及明确范围的真实Qwen裁切补验通过，最终`0cf8541`，PR #24已合并；[人审回执](https://github.com/Lihaoyang-Young/AIclip/pull/24#issuecomment-7772207224)，正式ASR不在该次通过范围。
- P3-R026～R029：HC06手动体验通过，最终`6ac0a6c`，PR #25已合并；[人审回执](https://github.com/Lihaoyang-Young/AIclip/pull/25#issuecomment-7773407972)，付费模型修改保护效果不在该次通过范围。
- P3-R030～R031：PR #29最终`b9a3361`的独立R2/R3、完整CI `50083827441`及[HC-07人工复验](https://github.com/Lihaoyang-Young/AIclip/pull/29#issuecomment-7811281592)均通过；组员已合并为main `f0ca94b`。三项退修、真实听感、分别授权及失败保旧均在本次人类通过范围。
- P3-R032～R034：原DU08固定产品`12f8ddd`/证据`a047fbd`已由原独立Reviewer R2 `8e930cd`通过，SPEED01/AGENT01/BOUND01均关闭；PR #27整合main `f0ca94b`的本地回归已完成，独立增量复核已PASS、无阻断；新完整CI未通过前不签整合完成。HC08仍未通过。
- P3-R035～R038：HC09已通过，PR #22已合并；[人审回执](https://github.com/Lihaoyang-Young/AIclip/pull/22#issuecomment-7758487055)。

以下旧恢复补充与行内Developer/Reviewer状态均保留对应时点含义，不改写历史原始证据。

## DU-06 分支历史记录

当前隔离集成：DU06既有977171f合入DU05冻结4cde044/产品e2d3c65。
上游Storage/F02/INT-F01已有相应独立关闭证据，不能据此签本DU06集成通过；
保留Low SR-CALLER-01、正式模型/HC与main新变化未整合限制。
下方为各候选形成时的历史状态，不再代表上游发现仍未修。

2026-12-16恢复状态优先说明：R018/R022关联**DU05-R2-F01候选4180285已整合，
High仍待独立R2结论**，volume-only E6回归不证明历史move/trim/replace/delete/redo映射正确；
Windows长路径上传500另由主会话修复，短路径回归不等于修复通过。
R026–029恢复整合、单快照Registry/preview与全量复跑见
[DU06恢复证据](evidence/DU-06/recovery-20261216/plan.md)；独立R06/HC06均未通过。

R026–029最新工程证据对应c4460b3：根295+9、定向67、web91/check、
官方E2E21，详见[最终汇总](evidence/DU-06/recovery-20261216/summary.md)。
这不关闭共享长路径/代理500或取代独立R2/R06与人类验收。

2026-12-16最新补充：P3-R018/R022累计的新独立R2对4180285不通过（F02 High、L01）。
原R1 E1/E2/E5/E7/E8已独立技术验证不代表整体验收；本轮Developer新候选6812971，
新增9项、DU05/旧恢复60项、完整默认短目录根264项＋9子测试、web81、累计E2E20项通过，
详见[F02修复证据](evidence/DU-05/review-f02-fixes-20261216/summary.md)。
长目录原141红未关闭；新独立复审/HC/正式模型仍未通过，不用短目录绿色抵消红色。

PRD为需求权威、ACCEPTANCE为用例权威。本表维护关联与**实际状态**，初始均未实现/未执行；不得继承P2“通过”。测试文件名称为建议落点，Coding Agent可调整路径但不得丢ID映射。

| 需求 | 主DU | 用例 | 建议自动测试入口（待创建） | Developer / Reviewer证据 | Human | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| [P3-R001](PRD.md#p3-r001) | [DU-01](../tasks/DU-01.md) | [P3-AT001](ACCEPTANCE.md#p3-at001) | scripts/check_phase3.py | [Developer证据](evidence/DU-01/6279312/summary.md)；[Reviewer AI通过](evidence/DU-01/6279312/review.md) | [HC-01 通过](evidence/DU-01/6279312/human.md)（2026-12-13） | 通过 |
| [P3-R002](PRD.md#p3-r002) | [DU-01](../tasks/DU-01.md) | [P3-AT002](ACCEPTANCE.md#p3-at002) | tests/p3/test_du01.py；web/src/App.test.tsx；web/e2e/du01.spec.ts | [Developer证据](evidence/DU-01/6279312/summary.md)；[Reviewer AI通过](evidence/DU-01/6279312/review.md) | [HC-01 通过](evidence/DU-01/6279312/human.md)（2026-12-13） | 通过 |
| [P3-R003](PRD.md#p3-r003) | [DU-02](../tasks/DU-02.md) | [P3-AT003](ACCEPTANCE.md#p3-at003) | tests/p3/test_du02.py；web/e2e/du02.spec.ts | [DU-02证据](evidence/DU-02/6c39261/summary.md)；[Reviewer AI通过](evidence/DU-02/6c39261/review.md)；[基线](evidence/DU-02/b0b8551/baseline.md)；[取消人数上限变更审查](evidence/DU-03/651b6ba/review.md) | [HC-02历史通过](evidence/DU-02/6c39261/human.md)（旧契约）；[HC-03通过](evidence/DU-03/ddb0034/human.md)（含新注册体验） | 通过（不限注册变更AI+HC-03；HC-02为旧契约历史） |
| [P3-R004](PRD.md#p3-r004) | [DU-02](../tasks/DU-02.md) | [P3-AT004](ACCEPTANCE.md#p3-at004) | tests/p3/test_du02.py；tests/p3/test_du03*.py；web/e2e | [DU-02证据](evidence/DU-02/6c39261/summary.md)；[Reviewer AI通过](evidence/DU-02/6c39261/review.md)；[DU-03累计补验](evidence/DU-03/dc81538/boundary-matrix.md)；[离线R2](evidence/DU-03/dd18ea7/review-r2-closure.md) | [HC-02 通过](evidence/DU-02/6c39261/human.md)；[HC-03累计通过](evidence/DU-03/ddb0034/human.md) | 通过（离线R2+真实累计补验+HC-03） |
| [P3-R005](PRD.md#p3-r005) | [DU-02](../tasks/DU-02.md) | [P3-AT005](ACCEPTANCE.md#p3-at005) | tests/p3/test_du02.py；tests/p3/test_du03*.py；web/e2e | [DU-02证据](evidence/DU-02/6c39261/summary.md)；[Reviewer AI通过](evidence/DU-02/6c39261/review.md)；[DU-03累计补验](evidence/DU-03/dc81538/boundary-matrix.md)；[离线R2](evidence/DU-03/dd18ea7/review-r2-closure.md) | [HC-02 通过](evidence/DU-02/6c39261/human.md)；[HC-03累计通过](evidence/DU-03/ddb0034/human.md) | 通过（离线R2+真实累计补验+HC-03） |
| [P3-R006](PRD.md#p3-r006) | [DU-02](../tasks/DU-02.md) | [P3-AT006](ACCEPTANCE.md#p3-at006) | tests/p3/test_du02.py；tests/p3/test_du03*.py；web/e2e | [DU-02证据](evidence/DU-02/6c39261/summary.md)；[Reviewer AI通过](evidence/DU-02/6c39261/review.md)；[DU-03累计补验](evidence/DU-03/dc81538/boundary-matrix.md)；[离线R2](evidence/DU-03/dd18ea7/review-r2-closure.md)；[真实计数/缓存](evidence/DU-03/5161caa/real-s1.md) | [HC-02 通过](evidence/DU-02/6c39261/human.md)；[HC-03累计通过](evidence/DU-03/ddb0034/human.md) | 通过（真实计数/缓存+HC-03） |
| [P3-R007](PRD.md#p3-r007) | [DU-03](../tasks/DU-03.md) | [P3-AT007](ACCEPTANCE.md#p3-at007) | tests/p3/test_du03*.py；web/e2e/du03.spec.ts | [DU-03离线矩阵](evidence/DU-03/dc81538/boundary-matrix.md)；[离线R2](evidence/DU-03/dd18ea7/review-r2-closure.md)；[真实S1](evidence/DU-03/5161caa/real-s1.md)；[真实S2 v6](evidence/DU-03/ddb0034/review.md) | [HC-03 通过](evidence/DU-03/ddb0034/human.md) | 通过（AI+HC-03） |
| [P3-R008](PRD.md#p3-r008) | [DU-03](../tasks/DU-03.md) | [P3-AT008](ACCEPTANCE.md#p3-at008) | tests/p3/test_du03*.py；web/e2e/du03.spec.ts | [DU-03离线矩阵](evidence/DU-03/dc81538/boundary-matrix.md)；[离线R2](evidence/DU-03/dd18ea7/review-r2-closure.md)；[真实失败修复](evidence/DU-03/eed9a37/real-failure.md)；[真实评估/选段与渲染修复](evidence/DU-03/d7755ff/summary.md)；[真实S1通过](evidence/DU-03/5161caa/review-s1.md) | [HC-03 通过](evidence/DU-03/ddb0034/human.md) | 通过（真实S1+HC-03） |
| [P3-R009](PRD.md#p3-r009) | [DU-03](../tasks/DU-03.md) | [P3-AT009](ACCEPTANCE.md#p3-at009) | tests/p3/test_du03*.py；web/e2e/du03.spec.ts | [DU-03离线矩阵](evidence/DU-03/dc81538/boundary-matrix.md)；[离线R2](evidence/DU-03/dd18ea7/review-r2-closure.md)；[真实ASR/字幕](evidence/DU-03/5161caa/review-s1.md) | [HC-03 通过](evidence/DU-03/ddb0034/human.md) | 通过（真实ASR 2成功1失败提示+HC-03听音） |
| [P3-R010](PRD.md#p3-r010) | [DU-03](../tasks/DU-03.md) | [P3-AT010](ACCEPTANCE.md#p3-at010) | tests/p3/test_du03*.py；web/e2e/du03.spec.ts | [DU-03离线矩阵](evidence/DU-03/dc81538/boundary-matrix.md)；[离线R2](evidence/DU-03/dd18ea7/review-r2-closure.md)；[真实同计划对照](evidence/DU-03/8eff7bc/review.md) | [HC-03 通过](evidence/DU-03/ddb0034/human.md) | 通过（对照+HC-03音画；收尾反馈保留） |
| [P3-R011](PRD.md#p3-r011) | [DU-03](../tasks/DU-03.md) | [P3-AT011](ACCEPTANCE.md#p3-at011) | tests/p3/test_du03*.py；web/e2e/du03.spec.ts | [DU-03离线矩阵](evidence/DU-03/dc81538/boundary-matrix.md)；[离线R2](evidence/DU-03/dd18ea7/review-r2-closure.md)；[真实渲染校验](evidence/DU-03/d7755ff/review.md)；[真实S1](evidence/DU-03/5161caa/review-s1.md) | [HC-03 通过](evidence/DU-03/ddb0034/human.md) | 通过（AI+HC-03） |
| [P3-R012](PRD.md#p3-r012) | [DU-03](../tasks/DU-03.md) | [P3-AT012](ACCEPTANCE.md#p3-at012) | tests/p3/test_du03*.py；web/e2e/du03.spec.ts | [DU-03离线矩阵](evidence/DU-03/dc81538/boundary-matrix.md)；[离线R2](evidence/DU-03/dd18ea7/review-r2-closure.md)；[累计E2E](evidence/DU-03/651b6ba/review.md)；[CI时序修复与独立Review](evidence/DU-03/57fc976/review.md) | [HC-03 通过](evidence/DU-03/ddb0034/human.md) | 通过（本地/远端CI+HC-03） |
| [P3-R013](PRD.md#p3-r013) | [DU-03](../tasks/DU-03.md) | [P3-AT013](ACCEPTANCE.md#p3-at013) | tests/p3/test_du03*.py；web/e2e/du03.spec.ts | [DU-03离线矩阵](evidence/DU-03/dc81538/boundary-matrix.md)；[离线R2](evidence/DU-03/dd18ea7/review-r2-closure.md)；[历史真实S2失败](evidence/DU-03/c74a3d9/review.md)；[S2 v6结构与事实通过](evidence/DU-03/ddb0034/review.md) | [HC-03 通过](evidence/DU-03/ddb0034/human.md) | 通过（AI+HC-03；S2精度残留保留） |
| [P3-R014](PRD.md#p3-r014) | [DU-03](../tasks/DU-03.md) | [P3-AT014](ACCEPTANCE.md#p3-at014) | tests/p3/test_du03*.py；web/e2e/du03.spec.ts | [DU-03离线矩阵](evidence/DU-03/dc81538/boundary-matrix.md)；[离线R2](evidence/DU-03/dd18ea7/review-r2-closure.md)；[真实Artifact保留](evidence/DU-03/5161caa/review-s1.md) | [HC-03 通过](evidence/DU-03/ddb0034/human.md) | 通过（HC-03未批准36秒重评后旧成片保留） |
| [P3-R015](PRD.md#p3-r015) | [DU-03](../tasks/DU-03.md) | [P3-AT015](ACCEPTANCE.md#p3-at015) | tests/p3/test_du03*.py；web/e2e/du03.spec.ts | [DU-03离线矩阵](evidence/DU-03/dc81538/boundary-matrix.md)；[离线R2](evidence/DU-03/dd18ea7/review-r2-closure.md)；[原子并发关闭](evidence/DU-03/8eff7bc/review.md) | [HC-03 通过](evidence/DU-03/ddb0034/human.md) | 通过（AI+HC-03） |
| [P3-R016](PRD.md#p3-r016) | [DU-04](../tasks/DU-04.md) | [P3-AT016](ACCEPTANCE.md#p3-at016) | tests/p3/test_du04*.py；web/e2e/du04.spec.ts | [独立R2](evidence/DU-04/flash-experiment/review-r2.md) | [HC-04延期、未通过](evidence/DU-04/flash-experiment/human.md) | IR/迁移技术通过；Agent同revision子项在有条件提前开发的DU-05累计验证 |
| [P3-R017](PRD.md#p3-r017) | [DU-04](../tasks/DU-04.md) | [P3-AT017](ACCEPTANCE.md#p3-at017) | tests/p3/test_du04*.py；web/e2e/du04.spec.ts | [独立R2](evidence/DU-04/flash-experiment/review-r2.md) | [HC-04延期、未通过](evidence/DU-04/flash-experiment/human.md) | GUI逐项编辑真实导出技术通过；人审保留待补验 |
| [P3-R018](PRD.md#p3-r018) | [DU-04](../tasks/DU-04.md) | [P3-AT018](ACCEPTANCE.md#p3-at018) | tests/p3/test_du04*.py；tests/p3/test_du05_recovery*.py；web/e2e/du05-recovery.spec.ts | [DU04独立R2](evidence/DU-04/flash-experiment/review-r2.md)；[F01修复](evidence/DU-05/review-r2-fixes/summary.md)；[F02修复](evidence/DU-05/review-f02-fixes-20261216/summary.md) | [HC-04延期、未通过](evidence/DU-04/flash-experiment/human.md) | F02新候选linked移动/裁切/删除、旧独立音频PCM及手改语义Developer实测通过；待独立复审，长根L01/正式ASR未通过 |
| [P3-R019](PRD.md#p3-r019) | [DU-04](../tasks/DU-04.md) | [P3-AT019](ACCEPTANCE.md#p3-at019) | TimelinePreview/Editor/WorkspacePage.test.tsx；web/e2e/du04*.spec.ts | [独立R2](evidence/DU-04/flash-experiment/review-r2.md) | [HC-04延期、未通过](evidence/DU-04/flash-experiment/human.md) | 即时预览/实际PCM增益/代理技术通过；保留代理删除窄窗口Low延迟回收 |
| [P3-R020](PRD.md#p3-r020) | [DU-05](../tasks/DU-05.md) | [P3-AT020](ACCEPTANCE.md#p3-at020) | tests/p3/test_du05*.py；AgentAssistant/TimelineEditor/WorkspacePage.du05测试；web/e2e/du05.spec.ts | [Developer实现](evidence/DU-05/implementation/summary.md)；[独立R1](evidence/DU-05/review-r1-resumed/review.md)；[R1修复证据](evidence/DU-05/review-fixes/summary.md) | HC-05 延期未通过 | 同引擎/allowlist工程定向通过；R1修复完成待R2，正式模型阻塞，未验收 |
| [P3-R021](PRD.md#p3-r021) | [DU-05](../tasks/DU-05.md) | [P3-AT021](ACCEPTANCE.md#p3-at021) | tests/p3/test_du05*.py；web/e2e/du05.spec.ts | [Developer实现](evidence/DU-05/implementation/summary.md)；[独立R1](evidence/DU-05/review-r1-resumed/review.md)；[R1修复证据](evidence/DU-05/review-fixes/summary.md) | HC-05 延期未通过 | 正常原子批次/回滚通过；R1-E8逐字段上限8000与21冲突全批准已修待R2，未验收 |
| [P3-R022](PRD.md#p3-r022) | [DU-05](../tasks/DU-05.md) | [P3-AT022](ACCEPTANCE.md#p3-at022) | tests/p3/test_du05*.py；TimelineEditor.du05测试；web/e2e/du05-recovery.spec.ts | [独立R1](evidence/DU-05/review-r1-resumed/review.md)；[F01修复](evidence/DU-05/review-r2-fixes/summary.md)；[F02修复](evidence/DU-05/review-f02-fixes-20261216/summary.md) | HC-05 延期未通过 | 新独立R2对4180285不通过；新候选6812971恢复/历史/undo/原子回滚及E2E Developer通过，待复审，长根L01未关闭 |
| [P3-R023](PRD.md#p3-r023) | [DU-05](../tasks/DU-05.md) | [P3-AT023](ACCEPTANCE.md#p3-at023) | tests/p3/test_du05*.py；WorkspacePage.du05测试；web/e2e/du05.spec.ts | [Developer实现](evidence/DU-05/implementation/summary.md)；[独立R1](evidence/DU-05/review-r1-resumed/review.md)；[R1修复证据](evidence/DU-05/review-fixes/summary.md) | HC-05 延期未通过 | R1-E1项目CAS/E7显式读事务快照与前端终态防护已修待R2，未验收 |
| [P3-R024](PRD.md#p3-r024) | [DU-05](../tasks/DU-05.md) | [P3-AT024](ACCEPTANCE.md#p3-at024) | tests/p3/test_du05*.py；AgentAssistant.du05测试；web/e2e/du05.spec.ts | [Developer实现](evidence/DU-05/implementation/summary.md)；[独立R1](evidence/DU-05/review-r1-resumed/review.md)；[R1修复证据](evidence/DU-05/review-fixes/summary.md) | HC-05 延期未通过 | R1-E2循环时长保护/E5待批原子复核/E8授权上限已修待R2，未验收 |
| [P3-R025](PRD.md#p3-r025) | [DU-05](../tasks/DU-05.md) | [P3-AT025](ACCEPTANCE.md#p3-at025) | tests/p3/test_du05*.py；AgentAssistant/WorkspacePage.du05测试；web/e2e/du05.spec.ts | [Developer实现](evidence/DU-05/implementation/summary.md)；[独立R1](evidence/DU-05/review-r1-resumed/review.md)；[R1修复证据](evidence/DU-05/review-fixes/summary.md) | HC-05 延期未通过 | 上下文工程定向通过；R1整体退修项已修待R2，正式模型/人类仍未验收 |
| [P3-R026](PRD.md#p3-r026) | [DU-06](../tasks/DU-06.md) | [P3-AT026](ACCEPTANCE.md#p3-at026) | tests/p3/test_du06_contract.py、test_du06.py；EffectsInspector/effects单元；web/e2e/du06.spec.ts | [契约/实测/首失败](evidence/DU-06/implementation/summary.md) | HC06延期未通过 | Developer实现/D2/D3验证中；R06待独立审查，正式Qwen阻塞 |
| [P3-R027](PRD.md#p3-r027) | [DU-06](../tasks/DU-06.md) | [P3-AT027](ACCEPTANCE.md#p3-at027) | tests/p3/test_du06_media.py、test_du06_boundaries.py、test_du06.py；web/e2e/du06.spec.ts | [契约/实测/首失败](evidence/DU-06/implementation/summary.md) | HC06延期未通过 | Developer实现/D2/D3验证中；R06待独立审查，正式Qwen阻塞 |
| [P3-R028](PRD.md#p3-r028) | [DU-06](../tasks/DU-06.md) | [P3-AT028](ACCEPTANCE.md#p3-at028) | tests/p3/test_du06_media.py、test_du06_contract.py；web/src/effects.test.ts；web/e2e/du06.spec.ts | [契约/实测/首失败](evidence/DU-06/implementation/summary.md) | HC06延期未通过 | Developer实现/D2/D3验证中；R06待独立审查，正式Qwen阻塞 |
| [P3-R029](PRD.md#p3-r029) | [DU-06](../tasks/DU-06.md) | [P3-AT029](ACCEPTANCE.md#p3-at029) | tests/p3/test_du06_boundaries.py、test_du06.py；RenderedPreview单元；web/e2e/du06.spec.ts | [契约/实测/首失败](evidence/DU-06/implementation/summary.md) | HC06延期未通过 | Developer实现/D2/D3验证中；R06待独立审查，正式Qwen阻塞 |
| [P3-R030](PRD.md#p3-r030) | [DU-07](../tasks/DU-07.md) | [P3-AT030](ACCEPTANCE.md#p3-at030) | tests/p3/test_du07.py、test_du07_r030_review_fixes.py；web/e2e/du07.spec.ts | [R030修复证据](evidence/DU-07/r030-review-fixes-20261216/summary.md)；独立R2 `2103d56`；[HC07最终退修](evidence/DU-07/hc07-layout-retry-20261217/summary.md) | [HC-07通过](https://github.com/Lihaoyang-Young/AIclip/pull/29#issuecomment-7811281592) | PR29 `b9a3361`独立R2/R3、完整CI `50083827441`及真实听感通过；已合并main `f0ca94b` |
| [P3-R031](PRD.md#p3-r031) | [DU-07](../tasks/DU-07.md) | [P3-AT031](ACCEPTANCE.md#p3-at031) | tests/p3/test_du07_r031.py；NormalizationConsent单元；web/e2e/du07-r031.spec.ts、du07-hc07.spec.ts | [R031实现证据](evidence/DU-07/r031-20261216/implementation/summary.md)；独立R2 `091067a`；[AAC/UI修复](evidence/DU-07/hc07-aac-consent-20261217/summary.md)；[失败恢复/宽屏导出](evidence/DU-07/hc07-layout-retry-20261217/summary.md) | [HC-07通过](https://github.com/Lihaoyang-Young/AIclip/pull/29#issuecomment-7811281592) | 动态preview/export、分别授权、宽窄窗口、直接重试、真实听感与旧成片保护均通过；保留环境边界不扩展到服务器/第三阶段 |
| [P3-R032](PRD.md#p3-r032) | [DU-08](../tasks/DU-08.md) | [P3-AT032](ACCEPTANCE.md#p3-at032) | tests/p3/test_du08.py；web/e2e/du08.spec.ts | [原实现](evidence/DU-08/local-20261216/implementation/summary.md)；原独立R2 `8e930cd`；[main整合证据](evidence/DU-08/main-integration-20261217/summary.md) | [HC-08通过](https://github.com/Lihaoyang-Young/AIclip/pull/27#issuecomment-7826797248) | 验收`49b7a75`；CI `50129718074`通过，PR27合并main `067ed58`后CI `50200711449`通过 |
| [P3-R033](PRD.md#p3-r033) | [DU-08](../tasks/DU-08.md) | [P3-AT033](ACCEPTANCE.md#p3-at033) | tests/p3/test_du08.py；web/e2e/du08.spec.ts | [原实现](evidence/DU-08/local-20261216/implementation/summary.md)；原独立R2 `8e930cd`；[main整合证据](evidence/DU-08/main-integration-20261217/summary.md) | [HC-08通过](https://github.com/Lihaoyang-Young/AIclip/pull/27#issuecomment-7826797248) | 验收`49b7a75`；CI `50129718074`通过，PR27合并main `067ed58`后CI `50200711449`通过 |
| [P3-R034](PRD.md#p3-r034) | [DU-08](../tasks/DU-08.md) | [P3-AT034](ACCEPTANCE.md#p3-at034) | tests/p3/test_du08.py；web/e2e/du08.spec.ts | [原实现](evidence/DU-08/local-20261216/implementation/summary.md)；原独立R2 `8e930cd`；[main整合证据](evidence/DU-08/main-integration-20261217/summary.md) | [HC-08通过](https://github.com/Lihaoyang-Young/AIclip/pull/27#issuecomment-7826797248) | 验收`49b7a75`；CI `50129718074`通过，PR27合并main `067ed58`后CI `50200711449`通过 |
| [P3-R035](PRD.md#p3-r035) | [DU-09](../tasks/DU-09.md) | [P3-AT035](ACCEPTANCE.md#p3-at035) | tests/p3/test_du09.py；web/src/components/PlanningPanel.test.tsx；web/e2e/du09.spec.ts | [正式验证](evidence/DU-09/formal-verified-20261215/summary.md)；[独立复核](evidence/DU-09/formal-verified-20261215/review.md)；[联动修复](evidence/DU-09/hc09-progress-fix/summary.md) | [HC-09首次暂不通过](evidence/DU-09/formal-verified-20261215/human.md) | 旧技术检查保留；HC09进度联动修复后同关复验，未标DU通过 |
| [P3-R036](PRD.md#p3-r036) | [DU-09](../tasks/DU-09.md) | [P3-AT036](ACCEPTANCE.md#p3-at036) | tests/p3/test_du09.py；web/src/components/PlanningPanel.test.tsx；web/e2e/du09.spec.ts | [正式验证](evidence/DU-09/formal-verified-20261215/summary.md)；[独立复核](evidence/DU-09/formal-verified-20261215/review.md)；[联动修复](evidence/DU-09/hc09-progress-fix/summary.md) | [HC-09首次暂不通过](evidence/DU-09/formal-verified-20261215/human.md) | 旧技术检查保留；HC09进度联动修复后同关复验，未标DU通过 |
| [P3-R037](PRD.md#p3-r037) | [DU-09](../tasks/DU-09.md) | [P3-AT037](ACCEPTANCE.md#p3-at037) | tests/p3/test_du09.py；web/src/api/shooting.test.ts；web/src/components/PlanningPanel.test.tsx；web/e2e/du09.spec.ts | [正式验证](evidence/DU-09/formal-verified-20261215/summary.md)；[独立复核](evidence/DU-09/formal-verified-20261215/review.md)；[联动修复](evidence/DU-09/hc09-progress-fix/summary.md)；[版本续修](evidence/DU-09/hc09-progress-fix/continuation.txt) | [HC-09首次暂不通过](evidence/DU-09/formal-verified-20261215/human.md) | 工作区195后端/47前端/18浏览器通过，含真实409恢复；远端CI待核验，未标DU通过 |
| [P3-R038](PRD.md#p3-r038) | [DU-09](../tasks/DU-09.md) | [P3-AT038](ACCEPTANCE.md#p3-at038) | tests/p3/test_du09.py；web/src/components/PlanningPanel.test.tsx；web/e2e/du09.spec.ts | [正式验证](evidence/DU-09/formal-verified-20261215/summary.md)；[独立复核](evidence/DU-09/formal-verified-20261215/review.md)；[联动修复](evidence/DU-09/hc09-progress-fix/summary.md) | [HC-09首次暂不通过](evidence/DU-09/formal-verified-20261215/human.md) | 旧技术检查保留；HC09进度联动修复后同关复验，未标DU通过 |
| [P3-R039](PRD.md#p3-r039) | [DU-10](../tasks/DU-10.md) | [P3-AT039](ACCEPTANCE.md#p3-at039) | tests/p3/test_du10*.py；web/e2e/du10.spec.ts | [评论与证据核对](evidence/PR27_PR28_HANDOFF_20261218.md) | HC-10未签 | PR28已合并；S2缺口/补拍有真实技术记录和目检通过，但前后证据包及缓存复用明细仍待补齐 |
| [P3-R040](PRD.md#p3-r040) | [DU-10](../tasks/DU-10.md) | [P3-AT040](ACCEPTANCE.md#p3-at040) | tests/p3/test_du10*.py；web/e2e/du10.spec.ts | [素材与Skill证据](evidence/DU-10/materials-20261216/summary.md) | HC-10未签 | 实现及历史独立技术复核保留；当前合并状态不代替完整场景/人审 |
| [P3-R041](PRD.md#p3-r041) | [DU-10](../tasks/DU-10.md) | [P3-AT041](ACCEPTANCE.md#p3-at041) | tests/p3/test_du10*.py；web/e2e/du10.spec.ts | [评论与范围核对](evidence/PR27_PR28_HANDOFF_20261218.md) | HC-10未签 | 校园S1/S2/篮球目检通过；口播正式验收及三段成片独立内容复核未关闭，不删减AT041 |
| [P3-R042](PRD.md#p3-r042) | [DU-10](../tasks/DU-10.md) | [P3-AT042](ACCEPTANCE.md#p3-at042) | tests/p3/test_du10*.py；web/e2e/du10.spec.ts | [素材与Skill证据](evidence/DU-10/materials-20261216/summary.md) | HC-10未签 | 质量知识实现与历史技术证据保留；完整正式验收未完成 |
| [P3-R043](PRD.md#p3-r043) | [DU-11](../tasks/DU-11.md) | [P3-AT043](ACCEPTANCE.md#p3-at043) | tests/p3/test_du11.py；web/e2e/du11.spec.ts | [D1/D2证据](evidence/DU-11/baseline-20261218/summary.md) | HC-11未执行 | [R2 四项复测](evidence/DU-11/r2-20261219/review.md)通过；AT048 真实文生 3/4，完整复核待签 |
| [P3-R044](PRD.md#p3-r044) | [DU-11](../tasks/DU-11.md) | [P3-AT044](ACCEPTANCE.md#p3-at044) | tests/p3/test_du11.py；web/e2e/du11.spec.ts | [D1/D2证据](evidence/DU-11/baseline-20261218/summary.md) | HC-11未执行 | [R2 四项复测](evidence/DU-11/r2-20261219/review.md)通过；AT048 真实文生 3/4，完整复核待签 |
| [P3-R045](PRD.md#p3-r045) | [DU-11](../tasks/DU-11.md) | [P3-AT045](ACCEPTANCE.md#p3-at045) | tests/p3/test_du11.py；web/e2e/du11.spec.ts | [D1/D2证据](evidence/DU-11/baseline-20261218/summary.md) | HC-11未执行 | [R2 四项复测](evidence/DU-11/r2-20261219/review.md)通过；AT048 真实文生 3/4，完整复核待签 |
| [P3-R046](PRD.md#p3-r046) | [DU-11](../tasks/DU-11.md) | [P3-AT046](ACCEPTANCE.md#p3-at046) | tests/p3/test_du11.py；web/e2e/du11.spec.ts | [D1/D2证据](evidence/DU-11/baseline-20261218/summary.md) | HC-11未执行 | [R2 四项复测](evidence/DU-11/r2-20261219/review.md)通过；AT048 真实文生 3/4，完整复核待签 |
| [P3-R047](PRD.md#p3-r047) | [DU-11](../tasks/DU-11.md) | [P3-AT047](ACCEPTANCE.md#p3-at047) | tests/p3/test_du11.py；web/e2e/du11.spec.ts | [D1/D2证据](evidence/DU-11/baseline-20261218/summary.md) | HC-11未执行 | [R2 四项复测](evidence/DU-11/r2-20261219/review.md)通过；AT048 真实文生 3/4，完整复核待签 |
| [P3-R048](PRD.md#p3-r048) | [DU-11](../tasks/DU-11.md) | [P3-AT048](ACCEPTANCE.md#p3-at048) | tests/p3/test_du11.py；web/e2e/du11.spec.ts | [D1/D2证据](evidence/DU-11/baseline-20261218/summary.md) | HC-11未执行 | [R2 四项复测](evidence/DU-11/r2-20261219/review.md)通过；AT048 真实文生 3/4，完整复核待签 |
| [P3-R049](PRD.md#p3-r049) | [DU-11](../tasks/DU-11.md) | [P3-AT049](ACCEPTANCE.md#p3-at049) | tests/p3/test_du11.py；web/e2e/du11.spec.ts | [D1/D2证据](evidence/DU-11/baseline-20261218/summary.md) | HC-11未执行 | [R2 四项复测](evidence/DU-11/r2-20261219/review.md)通过；AT048 真实文生 3/4，完整复核待签 |
| [P3-R050](PRD.md#p3-r050) | [DU-12](../tasks/DU-12.md) | [P3-AT050](ACCEPTANCE.md#p3-at050) | tests/p3/test_du12.py；涉及GUI配e2e/du12.spec.ts | 待记录 | HC-12 未执行 | 未实现/未执行 |
| [P3-R051](PRD.md#p3-r051) | [DU-12](../tasks/DU-12.md) | [P3-AT051](ACCEPTANCE.md#p3-at051) | tests/p3/test_du12.py；涉及GUI配e2e/du12.spec.ts | 待记录 | HC-12 未执行 | 未实现/未执行 |
| [P3-R052](PRD.md#p3-r052) | [DU-12](../tasks/DU-12.md) | [P3-AT052](ACCEPTANCE.md#p3-at052) | tests/p3/test_du12.py；涉及GUI配e2e/du12.spec.ts | 待记录 | HC-12 未执行 | 未实现/未执行 |
| [P3-R053](PRD.md#p3-r053) | [DU-12](../tasks/DU-12.md) | [P3-AT053](ACCEPTANCE.md#p3-at053) | tests/p3/test_du12.py；涉及GUI配e2e/du12.spec.ts | 待记录 | HC-12 未执行 | 未实现/未执行 |
| [P3-R054](PRD.md#p3-r054) | [DU-12](../tasks/DU-12.md) | [P3-AT054](ACCEPTANCE.md#p3-at054) | tests/p3/test_du12.py；涉及GUI配e2e/du12.spec.ts | 待记录 | HC-12 未执行 | 未实现/未执行 |
| [P3-R055](PRD.md#p3-r055) | [DU-13](../tasks/DU-13.md) | [P3-AT055](ACCEPTANCE.md#p3-at055) | tests/p3/test_du13.py；涉及GUI配e2e/du13.spec.ts | 待记录 | HC-13 未执行 | 未实现/未执行 |
| [P3-R056](PRD.md#p3-r056) | [DU-13](../tasks/DU-13.md) | [P3-AT056](ACCEPTANCE.md#p3-at056) | tests/p3/test_du13.py；涉及GUI配e2e/du13.spec.ts | 待记录 | HC-13 未执行 | 未实现/未执行 |
| [P3-R057](PRD.md#p3-r057) | [DU-13](../tasks/DU-13.md) | [P3-AT057](ACCEPTANCE.md#p3-at057) | tests/p3/test_du13.py；涉及GUI配e2e/du13.spec.ts | 待记录 | HC-13 未执行 | 未实现/未执行 |
| [P3-R058](PRD.md#p3-r058) | [DU-13](../tasks/DU-13.md) | [P3-AT058](ACCEPTANCE.md#p3-at058) | tests/p3/test_du13.py；涉及GUI配e2e/du13.spec.ts | 待记录 | HC-13 未执行 | 未实现/未执行 |
| [P3-R059](PRD.md#p3-r059) | [DU-14](../tasks/DU-14.md) | [P3-AT059](ACCEPTANCE.md#p3-at059) | tests/p3/test_du14.py；涉及GUI配e2e/du14.spec.ts | 待记录 | HC-14 未执行 | 未实现/未执行 |
| [P3-R060](PRD.md#p3-r060) | [DU-14](../tasks/DU-14.md) | [P3-AT060](ACCEPTANCE.md#p3-at060) | tests/p3/test_du14.py；涉及GUI配e2e/du14.spec.ts | 待记录 | HC-14 未执行 | 未实现/未执行 |
| [P3-R061](PRD.md#p3-r061) | [DU-14](../tasks/DU-14.md) | [P3-AT061](ACCEPTANCE.md#p3-at061) | tests/p3/test_du14.py；涉及GUI配e2e/du14.spec.ts | 待记录 | HC-14 未执行 | 未实现/未执行 |
| [P3-R062](PRD.md#p3-r062) | [DU-14](../tasks/DU-14.md) | [P3-AT062](ACCEPTANCE.md#p3-at062) | tests/p3/test_du14.py；涉及GUI配e2e/du14.spec.ts | 待记录 | HC-14 未执行 | 未实现/未执行 |

## 第二阶段回归映射

| 历史需求 | P3覆盖ID | 原用例 | 历史结论 | 新架构复验 |
| --- | --- | --- | --- | --- |
| [P2-R01](../history/phase2/docs/PRD.md) | P3-R007 | [AT-01、11](../history/phase2/docs/ACCEPTANCE.md) | 通过 | DU-03及DU-14待执行 |
| [P2-R02](../history/phase2/docs/PRD.md) | P3-R008 | [AT-02、11、12](../history/phase2/docs/ACCEPTANCE.md) | 通过 | DU-03及DU-14待执行 |
| [P2-R03](../history/phase2/docs/PRD.md) | P3-R009 | [AT-03](../history/phase2/docs/ACCEPTANCE.md) | 通过；重跑字幕波动 | DU-03及DU-14待执行 |
| [P2-R04](../history/phase2/docs/PRD.md) | P3-R010 | [AT-04](../history/phase2/docs/ACCEPTANCE.md) | 通过 | DU-03及DU-14待执行 |
| [P2-R05](../history/phase2/docs/PRD.md) | P3-R040 | [AT-05、10](../history/phase2/docs/ACCEPTANCE.md) | 降级（校园复用通过） | DU-10及DU-14待执行 |
| [P2-R06](../history/phase2/docs/PRD.md) | P3-R011 | [AT-06、11](../history/phase2/docs/ACCEPTANCE.md) | 通过 | DU-03及DU-14待执行 |
| [P2-R07](../history/phase2/docs/PRD.md) | P3-R012 | [AT-07、11](../history/phase2/docs/ACCEPTANCE.md) | 通过 | DU-03及DU-14待执行 |
| [P2-R08](../history/phase2/docs/PRD.md) | P3-R013 | [AT-08、12](../history/phase2/docs/ACCEPTANCE.md) | 通过 | DU-03及DU-14待执行 |
| [P2-R09](../history/phase2/docs/PRD.md) | P3-R014 | [AT-09、11、12](../history/phase2/docs/ACCEPTANCE.md) | 通过 | DU-03及DU-14待执行 |
| [P2-R10](../history/phase2/docs/PRD.md) | P3-R041 | [AT-10](../history/phase2/docs/ACCEPTANCE.md) | 口播句尾/篮球动作边界降级 | DU-10及DU-14待执行 |

注意：上表P3映射与PRD核对，ID变更只能追加版本说明，禁止按行号自动复用旧ID。历史原证据保存在history/phase2，未重新下载历史视频或核对其内容。

## 变更和状态字段

实现状态：未实现/进行中/已实现；验证：未执行/通过/失败/阻塞/待人工；DU完成还需HC通过。每次记录包含commit、环境、样例、命令、预期/实际值、测试失败与skip、原始日志和产物hash。只有关联的全部必要用例及人工项满足才写通过。一个用例可引用一次完整运行证据，但不得复制一份开发者总结当独立Reviewer证据。
