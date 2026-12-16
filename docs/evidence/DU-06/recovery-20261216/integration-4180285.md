# 新下游基线整合（Developer，不代签独立R2）

收到主会话明确通知后，先将本分支修改与首失败证据保存为
`7c1b27a`，再 `git merge --no-commit 4180285ed15f71de72684827aa22ce0e1317ad76`。
只在本恢复worktree工作，没有读取或改写待审worktree。

上游归档4180285对应产品 `b8a51fd450df7bd97d8dbb7be87d55b16ccfa594`。
相对5fbdd26，本次产品增量仅 `timeline.py`、`timeline_subtitles.py`、
新 `timeline_recovery.py` 和14项 `test_du05_recovery_mapping.py`。
已完整只读上游 `contract-d1.md`、`summary.md` 与产品diff。
唯一文本冲突是 `docs/ARCHITECTURE.md` 的同一新增章节位置：
逐段保留整个DU06扩展，再保留F01源坐标投影契约，没有ours/theirs整文件覆盖。
产品文件自动合并后核对：效果/关键帧/转场保护、Registry、preview及E7 reader均未删除。
新投影使用每历史Timeline的深拷贝、各视频实例/Asset/源区间/位置/速率；
未覆盖显式pending，保留手写、改字、改时、删除及undo语义。

整合固定提交：`c4460b32efe9f391e727fa4502aeac19ab5fe49b`，
第二父为4180285。随后新增的本目录文档/证据不改变该产品代码。
整合后定向、根全量、web check、官方E2E、OpenAPI/文档独立重跑，
命令/UTC/SHA/exit在 `raw/*-f01-integrated.meta.json`；
实际最终结论以summary为准，不把上游Developer绿色当本次累计绿色。

独立R2正在主会话安排的新Reviewer内执行，**尚无通过结论**；
F01现在是“候选已整合/待独立复审”，不是“原错误仍未拿到修复SHA”，也不签关闭。
HC04–08仍延期未通过，正式模型/人类/部署验收不变。

## 没有整合或抢修的共享边界

- storage候选c7a01仅部分修复，主会话明确长路径全量仍34 failed；
  本轮不整合该未完成候选，不修改storage/database/proxy，不重复其Developer工作。
- `raw/root-frozen.txt`在418整合前真实280 passed/1 failed/9 subtests：
  唯一失败是DU04代理损坏缓存四并发请求出现一次500。原报告/XML保留；
  不能从该JSON 500推定其一定是长路径。
  仅只读诊断开启TestClient exception，`raw/proxy-readonly-diagnostic.txt`
  单独1 passed，**未复现不等于修复/关闭**，无产品代码变动。
- `raw/e2e-full-ui-final.txt`是20 passed/1 failed，DU04最后move刚点保存时，
  测试先读取r14，而导出按钮等待保存结束后正确导出r15，原严格等值断言失败。
  新增“0.250秒位置已出现在GUI”的精确确认后才冻结导出期望，不延长timeout，
  不放宽revision、成片hash、FFprobe或解码断言；此次变动与F01整合一起在新SHA重跑。
- 导航初始化修复已经20次重复通过；早先排队尝试9/10失败仍原样保留，
  最终只保留从首个workspace前就持续disabled的最小修复和确定性红→绿断言。
