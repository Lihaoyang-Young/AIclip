# 第三阶段需求追踪矩阵

**本地07/08工程检查点：**DU07 DSP/R030/R031分别独立通过，组合累计回归完成，待唯一HC07。DU08固定12f8ddd/a047fbd经原Reviewer R2 8e930cd通过，SPEED01/AGENT01/BOUND01全关闭且无新阻断，待唯一HC08；这不等于听感、真实Provider/服务器、最新main整合或第三阶段完成。人工入口[HC07](evidence/DU-07/HC07_LOCAL_20261216.md)/[HC08](evidence/DU-08/HC08_LOCAL_20261216.md)，均未签。

最新R030独立R2 2103d56通过固定efe004b，P001～003关闭（有效45项分两次、web97/check、严格E2E1和真实完整PCM/packet/0延迟）；仅最短产品切片范围，非完整AT/DU07/HC。R031仅最小接入D1中、未开启产品处理，详见[恢复记录](evidence/RECOVERY_20261216.md)。

最新R030修复efe004b/4683d90已冻结，Developer精确PCM/packet、后端74/web97/E2E1通过，原Reviewer独立R2中；旧P001～003不由Developer自签关闭，AT/HC/R031仍未通过，来源见[恢复记录](evidence/RECOVERY_20261216.md)。

当前R030独立退修2b02d12：P001 High精确AAC样本/PTS端点异常、P002 Medium预览能力声明、P003 Low非边界fade重存；最小隔离修复中，不由原66/web95/E2E绿签AT030。DSP模块结论不回写，不外推产品通过，详见[恢复记录](evidence/RECOVERY_20261216.md)。

最新R030：产品b795f98/证据57834c2最短音频衔接Developer切片完成（后端66/web95/E2E1），独立产品复核中，不签AT030/听感/HC。R031产品避让/归一化仍未实现；DSP模块独立通过不替代产品验收。见[恢复记录](evidence/RECOVERY_20261216.md)。

最新DU07：独立DSP模块e7a6587对163a503亲自245过2skip，R004～R006/E001关闭，非整产品/AT031通过；产品基线cfb3862保持DU06字节并新增原DSP模块，8项冒烟过，正在最短R030纵向切片。R031完整授权/避让/归一化接入与HC仍未完成；主archive恢复记录区分模块与产品。

最新DU06收敛：db0c88f的R3 abdb791独立关闭深preview High，R2已关闭cwd High；正式preview两项与独立359字符全媒体控制通过，Developer3项通过；父4b5a8b5默认根380/3skip＋9通过。R026–029已有Windows本地工程范围可收敛，但OBS01/proxy未归因/Low/兼容/真实模型/main/HC仍未签。下方旧“退修/复核中”为历史，详见[恢复记录](evidence/RECOVERY_20261216.md)。

最新DU06：R1 f792ed4新增High R06-INT-R1-F01，深process cwd导致导出/预览失败，累计3failed/376passed/3skip＋9；最小修复4b5a8b5定向4项过，新累计/R2中。原短根R026–029媒体/web/E2E22证据保留但不抵消深路径阻断，详见[恢复记录](evidence/RECOVERY_20261216.md)。

当前增量：DU05固定e2d3c65工程收敛补充0152bf4已完成；DU06新隔离集成0fb26af继承修复，web91/check通过，原首红未归因、累计根与独立R06进行中，未签R026–029/HC通过。最新状态以[恢复记录](evidence/RECOVERY_20261216.md)为准，下方旧候选未修结论作为历史保留。

最新收敛增量：固定e2d3c65原High DU05-INT-F01独立复查关闭（fabcef8，12节点＋deep344真实媒体），Developer受影响35项通过（4cde044）。本轮已知集成工程阻断可收敛，不能外推正式模型/HC/main新整合通过；Low/兼容边界保留。下方“尚未关闭/复查中”系历史时点，完整证据关系见[恢复记录](evidence/RECOVERY_20261216.md)。

最新集成阻断：独立复核4c7cdf6发现High DU05-INT-F01，深普通data_dir旧字幕恢复在ASR前失败；最小修复e2d3c65两项先红后绿，受影响集与独立复查中。原默认根337绿色、Storage/F02各自固定件结论不被改写，但不抵消集成High，R018/R022相关恢复路径尚未签集成通过。见[恢复记录](evidence/RECOVERY_20261216.md)。

当前用户允许主会话开发＋一个DeepSeek Reviewer。Storage 3f6494e在Windows产品范围独立通过、保留新增Low；F02固定bfa5df1已独立关闭原High（证据c96861d），主会话集成8aa8205累计/最终复核待确认。下表旧R1退修项不得被误读为本次新发现，也不因两个候选分别通过自动签整个需求；详见[恢复记录](evidence/RECOVERY_20261216.md)。

最新Storage调用链增量：3f6494e/f40b7c6已归档，Developer同317-case三根314过/3skip＋9，旧43/34节点逐项过；原Reviewer正独立审完整调用链与fixture断言增量，未签SR/LP关闭。候选未包含F01/F02新产品或DU06效果，不能替代相应累计/AT/HC。见[调用链证据](evidence/DU-05/storage-callers-20261216/summary.md)与[恢复记录](evidence/RECOVERY_20261216.md)。

最新R018/R022累计状态：固定4180285独立R2不通过，新增F02 High（null-group父视频字幕联动），已隔离退修；R026～029候选72871b1独立根295＋9通过但前端首轮1失败、R1暂挂未完成。Storage67ee8f3复审也已暂挂、未关闭发现；以[恢复记录](evidence/RECOVERY_20261216.md)为当前增量，不把旧“复审中”当通过。

Storage相关持久化累计增量：原c7a01独立暂不批准，新Unicode候选67ee8f3已归档并独立R2中；仅局部Developer绿，34长根失败/LP-01～04仍未关闭，不改变任何HC或全链路验收状态。见[修复证据](evidence/DU-05/storage-long-paths-fixes-20261216/summary.md)与[恢复记录](evidence/RECOVERY_20261216.md)。

2026-12-16 API中断后最新增量见[恢复记录](evidence/RECOVERY_20261216.md)：R022的R2新增F01 High未关闭，R026～029已有独立产品候选但合并中断，R031仅内部DSP模块已归档并新启动独立复核；合并后累计/产品独立验收未完成。下表旧“未实现/R2未执行”等记录须结合该增量，不代表忽略已落地候选，也不代表已通过AT或HC。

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
| [P3-R018](PRD.md#p3-r018) | [DU-04](../tasks/DU-04.md) | [P3-AT018](ACCEPTANCE.md#p3-at018) | tests/p3/test_du04*.py；web/e2e/du04.spec.ts | [独立R2](evidence/DU-04/flash-experiment/review-r2.md) | [HC-04延期、未通过](evidence/DU-04/flash-experiment/human.md) | 字幕/音频/旧字幕恢复技术通过；旧ASR升级仅loopback边界验证 |
| [P3-R019](PRD.md#p3-r019) | [DU-04](../tasks/DU-04.md) | [P3-AT019](ACCEPTANCE.md#p3-at019) | TimelinePreview/Editor/WorkspacePage.test.tsx；web/e2e/du04*.spec.ts | [独立R2](evidence/DU-04/flash-experiment/review-r2.md) | [HC-04延期、未通过](evidence/DU-04/flash-experiment/human.md) | 即时预览/实际PCM增益/代理技术通过；保留代理删除窄窗口Low延迟回收 |
| [P3-R020](PRD.md#p3-r020) | [DU-05](../tasks/DU-05.md) | [P3-AT020](ACCEPTANCE.md#p3-at020) | tests/p3/test_du05*.py；AgentAssistant/TimelineEditor/WorkspacePage.du05测试；web/e2e/du05.spec.ts | [Developer实现](evidence/DU-05/implementation/summary.md)；[独立R1](evidence/DU-05/review-r1-resumed/review.md) | HC-05 延期未通过 | 同引擎/allowlist工程定向通过；整体R1退修，正式模型阻塞，未验收 |
| [P3-R021](PRD.md#p3-r021) | [DU-05](../tasks/DU-05.md) | [P3-AT021](ACCEPTANCE.md#p3-at021) | tests/p3/test_du05*.py；web/e2e/du05.spec.ts | [Developer实现](evidence/DU-05/implementation/summary.md)；[独立R1](evidence/DU-05/review-r1-resumed/review.md) | HC-05 延期未通过 | 正常原子批次/回滚通过；E8规模授权未关闭，R2未执行 |
| [P3-R022](PRD.md#p3-r022) | [DU-05](../tasks/DU-05.md) | [P3-AT022](ACCEPTANCE.md#p3-at022) | tests/p3/test_du05*.py及test_du05_recovery_mapping.py；web/e2e/du05.spec.ts | [R2中断发现](evidence/DU-05/review-r2-interrupted/INDEX.md)；[新修复候选](evidence/DU-05/review-r2-fixes/summary.md)；[恢复](evidence/RECOVERY_20261216.md) | HC-05 延期未通过 | F01新候选b8a51fd/4180285已归档，Developer14/45与短根255＋9；独立R2中，长根失败保留，未签关闭 |
| [P3-R023](PRD.md#p3-r023) | [DU-05](../tasks/DU-05.md) | [P3-AT023](ACCEPTANCE.md#p3-at023) | tests/p3/test_du05*.py；WorkspacePage.du05测试；web/e2e/du05.spec.ts | [Developer实现](evidence/DU-05/implementation/summary.md)；[独立R1](evidence/DU-05/review-r1-resumed/review.md) | HC-05 延期未通过 | R1不通过：E1项目CAS/E7混合读快照；未复现永久陈旧UI |
| [P3-R024](PRD.md#p3-r024) | [DU-05](../tasks/DU-05.md) | [P3-AT024](ACCEPTANCE.md#p3-at024) | tests/p3/test_du05*.py；AgentAssistant.du05测试；web/e2e/du05.spec.ts | [Developer实现](evidence/DU-05/implementation/summary.md)；[独立R1](evidence/DU-05/review-r1-resumed/review.md) | HC-05 延期未通过 | R1不通过：E2手改长度保护/E5待批竞态/E8授权规模，修复中 |
| [P3-R025](PRD.md#p3-r025) | [DU-05](../tasks/DU-05.md) | [P3-AT025](ACCEPTANCE.md#p3-at025) | tests/p3/test_du05*.py；AgentAssistant/WorkspacePage.du05测试；web/e2e/du05.spec.ts | [Developer实现](evidence/DU-05/implementation/summary.md)；[独立R1](evidence/DU-05/review-r1-resumed/review.md) | HC-05 延期未通过 | 上下文工程定向通过；整体R1退修，正式模型/人类仍未验收 |
| [P3-R026](PRD.md#p3-r026) | [DU-06](../tasks/DU-06.md) | [P3-AT026](ACCEPTANCE.md#p3-at026) | tests/p3/test_du06*.py；web/e2e/du06.spec.ts | [恢复与历史候选](evidence/RECOVERY_20261216.md) | HC-06 延期未通过 | Registry候选已实现；合并恢复中，最终累计/独立验收未完成 |
| [P3-R027](PRD.md#p3-r027) | [DU-06](../tasks/DU-06.md) | [P3-AT027](ACCEPTANCE.md#p3-at027) | tests/p3/test_du06*.py；web/e2e/du06.spec.ts | [恢复与历史候选](evidence/RECOVERY_20261216.md) | HC-06 延期未通过 | 基础转场候选有真实媒体历史结果；不是整合后AT通过 |
| [P3-R028](PRD.md#p3-r028) | [DU-06](../tasks/DU-06.md) | [P3-AT028](ACCEPTANCE.md#p3-at028) | tests/p3/test_du06*.py；web/e2e/du06.spec.ts | [恢复与历史候选](evidence/RECOVERY_20261216.md) | HC-06 延期未通过 | 动态画面/逐样本音量候选已实现；合并恢复与累计中，未签通过 |
| [P3-R029](PRD.md#p3-r029) | [DU-06](../tasks/DU-06.md) | [P3-AT029](ACCEPTANCE.md#p3-at029) | tests/p3/test_du06*.py；web/e2e/du06.spec.ts | [恢复与历史候选](evidence/RECOVERY_20261216.md) | HC-06 延期未通过 | 混合预览候选已实现；WorkspaceReader整合/最终累计/独立审查未完成 |
| [P3-R030](PRD.md#p3-r030) | [DU-07](../tasks/DU-07.md) | [P3-AT030](ACCEPTANCE.md#p3-at030) | tests/p3/test_du07.py；涉及GUI配e2e/du07.spec.ts | [前期契约/DSP可行性](evidence/DU-07/preflight/summary.md)，非产品验收 | HC-07 延期未通过 | 产品未实现/AT未执行；仅native音频时序/包络准备 |
| [P3-R031](PRD.md#p3-r031) | [DU-07](../tasks/DU-07.md) | [P3-AT031](ACCEPTANCE.md#p3-at031) | tests/p3/test_du07_dsp*.py；独立test_extra.py；完整产品待集成 | [R2退修](evidence/DU-07/dsp-review-r2-20261216/report.md)；[续修](evidence/RECOVERY_20261216.md) | HC-07 延期未通过 | 独立154过/2skip但新增8红；R004/R006 High、R005 Medium及E001未关闭，续修；产品集成/AT未完成 |
| [P3-R032](PRD.md#p3-r032) | [DU-08](../tasks/DU-08.md) | [P3-AT032](ACCEPTANCE.md#p3-at032) | tests/p3/test_du08.py；涉及GUI配e2e/du08.spec.ts | 待记录 | HC-08 未执行 | 未实现/未执行 |
| [P3-R033](PRD.md#p3-r033) | [DU-08](../tasks/DU-08.md) | [P3-AT033](ACCEPTANCE.md#p3-at033) | tests/p3/test_du08.py；涉及GUI配e2e/du08.spec.ts | 待记录 | HC-08 未执行 | 未实现/未执行 |
| [P3-R034](PRD.md#p3-r034) | [DU-08](../tasks/DU-08.md) | [P3-AT034](ACCEPTANCE.md#p3-at034) | tests/p3/test_du08.py；涉及GUI配e2e/du08.spec.ts | 待记录 | HC-08 未执行 | 未实现/未执行 |
| [P3-R035](PRD.md#p3-r035) | [DU-09](../tasks/DU-09.md) | [P3-AT035](ACCEPTANCE.md#p3-at035) | tests/p3/test_du09.py；涉及GUI配e2e/du09.spec.ts | 待负责组员记录 | HC-09 未执行 | 其他组员负责；进度待确认 |
| [P3-R036](PRD.md#p3-r036) | [DU-09](../tasks/DU-09.md) | [P3-AT036](ACCEPTANCE.md#p3-at036) | tests/p3/test_du09.py；涉及GUI配e2e/du09.spec.ts | 待负责组员记录 | HC-09 未执行 | 其他组员负责；进度待确认 |
| [P3-R037](PRD.md#p3-r037) | [DU-09](../tasks/DU-09.md) | [P3-AT037](ACCEPTANCE.md#p3-at037) | tests/p3/test_du09.py；涉及GUI配e2e/du09.spec.ts | 待负责组员记录 | HC-09 未执行 | 其他组员负责；进度待确认 |
| [P3-R038](PRD.md#p3-r038) | [DU-09](../tasks/DU-09.md) | [P3-AT038](ACCEPTANCE.md#p3-at038) | tests/p3/test_du09.py；涉及GUI配e2e/du09.spec.ts | 待负责组员记录 | HC-09 未执行 | 其他组员负责；进度待确认 |
| [P3-R039](PRD.md#p3-r039) | [DU-10](../tasks/DU-10.md) | [P3-AT039](ACCEPTANCE.md#p3-at039) | tests/p3/test_du10.py；涉及GUI配e2e/du10.spec.ts | 待记录 | HC-10 未执行 | 未实现/未执行 |
| [P3-R040](PRD.md#p3-r040) | [DU-10](../tasks/DU-10.md) | [P3-AT040](ACCEPTANCE.md#p3-at040) | tests/p3/test_du10.py；涉及GUI配e2e/du10.spec.ts | 待记录 | HC-10 未执行 | 未实现/未执行 |
| [P3-R041](PRD.md#p3-r041) | [DU-10](../tasks/DU-10.md) | [P3-AT041](ACCEPTANCE.md#p3-at041) | tests/p3/test_du10.py；涉及GUI配e2e/du10.spec.ts | 待记录 | HC-10 未执行 | 未实现/未执行 |
| [P3-R042](PRD.md#p3-r042) | [DU-10](../tasks/DU-10.md) | [P3-AT042](ACCEPTANCE.md#p3-at042) | tests/p3/test_du10.py；涉及GUI配e2e/du10.spec.ts | 待记录 | HC-10 未执行 | 未实现/未执行 |
| [P3-R043](PRD.md#p3-r043) | [DU-11](../tasks/DU-11.md) | [P3-AT043](ACCEPTANCE.md#p3-at043) | tests/p3/test_du11.py；涉及GUI配e2e/du11.spec.ts | 待记录 | HC-11 未执行 | 未实现/未执行 |
| [P3-R044](PRD.md#p3-r044) | [DU-11](../tasks/DU-11.md) | [P3-AT044](ACCEPTANCE.md#p3-at044) | tests/p3/test_du11.py；涉及GUI配e2e/du11.spec.ts | 待记录 | HC-11 未执行 | 未实现/未执行 |
| [P3-R045](PRD.md#p3-r045) | [DU-11](../tasks/DU-11.md) | [P3-AT045](ACCEPTANCE.md#p3-at045) | tests/p3/test_du11.py；涉及GUI配e2e/du11.spec.ts | 待记录 | HC-11 未执行 | 未实现/未执行 |
| [P3-R046](PRD.md#p3-r046) | [DU-11](../tasks/DU-11.md) | [P3-AT046](ACCEPTANCE.md#p3-at046) | tests/p3/test_du11.py；涉及GUI配e2e/du11.spec.ts | 待记录 | HC-11 未执行 | 未实现/未执行 |
| [P3-R047](PRD.md#p3-r047) | [DU-11](../tasks/DU-11.md) | [P3-AT047](ACCEPTANCE.md#p3-at047) | tests/p3/test_du11.py；涉及GUI配e2e/du11.spec.ts | 待记录 | HC-11 未执行 | 未实现/未执行 |
| [P3-R048](PRD.md#p3-r048) | [DU-11](../tasks/DU-11.md) | [P3-AT048](ACCEPTANCE.md#p3-at048) | tests/p3/test_du11.py；涉及GUI配e2e/du11.spec.ts | 待记录 | HC-11 未执行 | 未实现/未执行 |
| [P3-R049](PRD.md#p3-r049) | [DU-11](../tasks/DU-11.md) | [P3-AT049](ACCEPTANCE.md#p3-at049) | tests/p3/test_du11.py；涉及GUI配e2e/du11.spec.ts | 待记录 | HC-11 未执行 | 未实现/未执行 |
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
