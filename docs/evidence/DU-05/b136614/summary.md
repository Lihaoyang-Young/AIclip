# DU-05 开工基线（2026-12-16）

状态：D-05-1基线/契约与Developer实现/本地验证见 `docs/evidence/DU-05/implementation/`；本文件记录开工环境与b136614累计基线，不把基线或Developer测试当验收通过。R-05、HC-05均未执行，HC-04仍延期未通过，不是验收候选。

## 人类授权与隔离

- 用户明确“ok，标记hc04延期，然后继续后面的开发”。依据为[HC-04延期/DU-05有条件开工决定](../../HC04_DEFERRED_DU05_CONDITIONAL_20261216.md)。
- HC-04仍为延期、未执行、未通过；最后实际通过的人类关卡仍是HC-03。不能用本次进入顺序例外代签验收。
- [PR #23](https://github.com/Lihaoyang-Young/AIclip/pull/23)正文已加延期通知，并发布[可追溯评论](https://github.com/Lihaoyang-Young/AIclip/pull/23#issuecomment-7741318197)；PR保持OPEN、未合并。
- DU-05工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du05`；本地分支`feat/phase3-du05`。
- 进入HEAD：`b136614e26bdeb34cef17e5ba4b14fe5a8ea45a4`（延期计划与DU-05进入条件）；工作区创建时clean，无既有用户改动。环境初始化后仅新增本目录证据，`.venv`/依赖均不入版本。
- 产品父基线：DU-04独立技术通过`ad24d2f6a7229a8e7b8a13cf393015c8c3c65fa7`；后续到b136614仅文档/证据，非产品变化。`origin/main`核对仍为`1e1d601`，并非已经合入DU-04。
- DU-05不push、不建产品PR、不合并；不修改DU-04受审产品或DU-09现场。

## 环境与实际检查

新DU-05目录实装Python 3.13.14 venv、锁定requirements；Node 24.22.1、npm 11.19.1，`npm ci`安装134 packages、报告0 vulnerabilities。安装首次命令运行超过120秒移至后台，随后成功完成（exit 0），未把超时误记成失败或重复安装。

- `raw/environment-pip-install.txt`：实际锁定依赖安装日志，成功。
- `raw/environment-npm-ci.txt`：实际npm ci日志，成功。
- 初始化时`export_openapi.py --check`：23 paths一致；`check_phase3.py`：54历史blob、62映射、14 DU、848活动链接通过。它们仅验证当前父基线，不代表DU-05功能通过。

## 累计基线复验策略

为避免Developer开始修改DU-05代码时污染“开工基线”结果，主会话在保持b136614产品未变的DU-04检出执行基线，输出写入本目录。后端使用新DU-05 venv，前端先比对两检出的package-lock SHA-256一致。两份产品代码初始都等于已审查DU-04；DU-04目录只执行测试/构建，不做产品修改。

- `raw/baseline-pytest.txt`：实际完成 **213 passed、1 failed、9 subtests passed（433.59秒）**。首轮失败为 `tests/p3/test_du03_workflow.py::test_analysis_cache_restart_and_semantic_invalidation_matrix`，其中 `cache-prompt-change` 的本地loopback assessment约21.5秒后 `failed/provider_timeout`；前两轮缓存/媒体变化计数正常。失败原始输出与首失败保留，不改断言/超时/测试，不能写为整个基线全绿，也不能未经证据归为flaky。
- `raw/baseline-cache-repeat-1.txt`、`baseline-cache-repeat-2.txt`、`baseline-cache-repeat-3.txt`：主会话在同一未改b136614代码/同一DU-05 venv上对上述用例定向连续复跑 **3/3 passed（14.26s/12.92s/12.29s）**；只记定向3次通过，首轮全量失败根因未定，不能把全量基线改记通过。
- `raw/baseline-web-check.txt`：在未改DU-04/DU-05依赖（先比对package-lock SHA-256一致）的b136614检出上实际完成 **65 tests passed、typecheck通过、build通过**；仅为进入基线，不代替DU-05改动后的累计回归。
- 既有独立R2的214后端+9子测试、65前端、18 E2E属于DU-04历史技术证据；新DU-05改动必须重新累计验证。

## Developer协作与范围

沿用用户试用DeepSeek V4.1 Flash开发子智能体的方式。当前主Developer协作会话`ses_d8586aa8bffeVS2QeSIBOEmiMU`使用清单确认的官方`deepseek/deepseek-flash#max`，负责R020～025的实际实现、测试、OpenAPI/前端同步和实现证据；它不是独立Reviewer，不得自签R-05。

主会话保留本`b136614/`目录的环境/基线证据和外部交接，避免同时编辑产品或提交运行中日志。Developer使用`docs/evidence/DU-05/implementation/`记录契约、首次失败、修复和实际输出。

实现目标：GUI/Agent同一命令服务、完整Agent批次一次提交/回滚、undo/redo新revision、自动保存/409草稿、属性级手改保护/具体范围批准、可见可移除上下文、模型调用不持有DB写锁、陈旧结果不覆盖手改、真实FFmpeg累计回归。

## 未授权/未验证

本次没有新的付费Qwen/ASR调用授权或新Provider环境；不读取旧Key，不把开发用DeepSeek替换产品主模型。loopback只能作为可复现工程边界，不能替代最终真实模型任务验收；缺Provider时标阻塞并继续事务、GUI和FFmpeg等独立工作。R-05/HC-05与HC-04补验状态必须分别记录。
