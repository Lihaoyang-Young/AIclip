# 用户明确恢复：串行执行

> 最新用户纠正：主会话除了协调也可以开发，并未要求所有任务全局串行，要求尽快推进。当前安排为主会话开发＋最多一个DeepSeek Flash独立复核，不新增多路子智能体；各自测试命令仍顺序执行、避免重复全量和端口冲突。主会话先隔离整合DU05现有F02/Storage候选，不改变Reviewer固定目标。下方“主会话必须空闲/全局单任务”是已被纠正的早期解释。

## 最新授权

用户在暂停完成后明确要求：“继续工作，由于今日gpt api额度已经消耗较多，不要再并发，可以调用deepseek flash子智能体作为代替”。

本指令取代此前暂停及主1＋后台3的调度安排。全部工作改为串行；同时最多一个执行任务，子智能体执行时主会话不另行开发、测试或审查，不启动其他子智能体。不恢复小时定时器。DeepSeek仅用于开发协作，不改变产品主模型或正式Provider调用授权。

## 恢复前实际核对

- 主分支：`feat/phase3-recovery-20261216@461d526a0e754c63d5fceca2cb2e689c53bc1409`，恢复前clean，远端一致。
- F02：`bfa5df14779224e3b2d897118943b1c982935745`，clean，远端一致；产品6812971仍待独立复审。
- Storage：`3f6494e521915cc5d7d3f8988b8a555f6d24d83e`，Developer工作区clean、远端一致。Reviewer工作区仅原未提交证据目录，不覆盖或清理。
- DU06同步：`977171fe142f1fe6587c655de1b442bd530bbabe`，clean。
- DSP暂停WIP：`d5cec27c1665fed445568cea017f9746da56e214`，clean、远端一致，仍未完整验证。
- 经Win32_Process按相关进程名及恢复目录过滤，未发现本轮相关测试/FFmpeg/Node进程；这不是全机器无进程声明。
- 查到可用协作模型：`deepseek/deepseek-flash`（DeepSeek V4.1 Flash 1214）。实际费用未知，不因目录标价宣称实际花费为0。

## main变化及边界

执行`git ls-remote`与`git fetch --no-tags origin main`，远端main已从上次记录的1e1d601移动到`2d9464107a7665b74891ed7f887747f521022a47`，包含PR #22（DU09）与PR #23（DU04）合并及workspace快照修复。检查了提交列表和diff统计：401 files changed，54544 insertions，1314 deletions。

仅更新远端跟踪引用，未合并、重置或改写任何候选，不把PR合并当HC通过。DU09仍由其他组员负责，不写其现场。后续集成须保留main现有规划与快照防陈旧逻辑，逐文件处理并累计回归，不能整文件覆盖或静默换基线。

## 串行队列

1. 接续原Storage独立Reviewer会话`ses_d83427498ffe8xl0JOxNRUmNfQ`，改用DeepSeek Flash。固定3f6494e，先读原暂停交接；保留更深组partial，不重跑旧controller，使用新label/basetemp补第三根及Unicode/返回契约、独立调用链、旧43/34重算。原默认/等长结果不可归为新模型本次运行。
2. 第一项结束后才启动F02固定bfa5df1/6812971独立复审；不得把Developer结果代签。
3. 根据发现修复、集成DU05并累计验证，再按依赖接续DU06～08；DSP、DU06其他会话现在不恢复。发现阻断不跳过，不削减要求。

HC04～08仍延期未通过；无新付费Qwen/ASR、服务器或公网部署授权，不操作DU09/10。历史暂停快照与全部首红原样保留。
