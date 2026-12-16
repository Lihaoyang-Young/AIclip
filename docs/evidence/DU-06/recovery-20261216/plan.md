# DU06 接管恢复与冻结契约（2026-12-16）

后续状态：已保存自身修改后语义合入主会话给出的4180285候选，
固定产品c4460b32efe9f391e727fa4502aeac19ab5fe49b；根295+9、定向67、
web91/check、官方E2E21均有同SHA原始日志。以下D1旧诊断不代替
[最新汇总](summary.md)与[整合记录](integration-4180285.md)；
F01独立R2仍待结论，storage部分候选未整合，共享代理500观察不因新根绿而关闭。

这是新的 Developer 接管，不恢复旧子会话、不派子代理、不代签 Reviewer。
最后通过人类关卡为 HC03；用户明确允许 DU05–08 工程先行，HC04–08 延期不等于通过。
无 push、PR、公网部署、DU09/10、旧 .env/Key/私有媒体或新增付费模型调用。

## 恢复边界

- 原现场 `AIclip-phase3-du06` 只读：HEAD
  `f2f187056889ee8fed1e712dd99b5c668bb487fd`，产品来源 `f695650`，
  MERGE_HEAD `5fbdd26774ea6bf8f42df3e1059464762c1ad30e`。
- 在任何新 worktree 创建/合并前，独立目录
  `C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-recovery-evidence-du06-20261216`
  保存 HEAD/status/index、普通/cached/combined/HEAD binary diff 和 142 个显式变更路径的精确字节。
  `source-manifest.json` 有 before/after SHA256、长度、snapshot hash；全部一致，stable=true。
  不扫描/复制忽略的秘密、依赖、runtime 或媒体目录；无未跟踪文件待迁移。
- 新 worktree `AIclip-recovery-du06-20261216`、本地分支
  `feat/phase3-du06-recovery-20261216` 从上述 HEAD 建立；
  `git merge --no-commit 5fbdd26774ea6bf8f42df3e1059464762c1ad30e`
  重现六个冲突，然后仅按 manifest 从独立快照逐文件校验/复制，不覆盖未变文件。
  六份原现场工作文件已含两侧手工语义（无文本冲突标记）；本次逐段核对后明确 stage，
  没有使用整文件 ours/theirs。`server/workspace.py` 原 AM 局部状态也按精确字节保留后扩展。
- 原目录未写入/提交；所有产品与证据后续写入只在新现场。Python 沿用原锁定解释器，
  禁止写 bytecode；web 在新现场实际 `npm ci`，不复制 node_modules、不建/安装新 venv。

## 合并后不能丢失的契约

E1 项目 CAS 与幂等优先、E2 loop 独立 duration、E5 待批准原子 fencing、
E7 显式 `Database.read_snapshot`/WorkspaceReader/前端有界同步均保留；
E8 仍 exact scope、单次消费、50 命令上限不变，DU06 扩至全部 41 受保护属性，
因此 grants 上限精确为 `1000 × 41 = 41000`，端点超限 413，生成契约同步。
不是把授权改成通配符。

工作区补回 `effect_registry`（完整 RegistryResponse）与独立
`preview_artifacts`（仅 ready preview，current=false，不混入正式 artifacts），
预览行、Job、Timeline 在同一个显式读事务中读取。属性面板优先使用该 Registry，
旧调用方缺省字段保持兼容；低清组件仍独立轮询并按项目/id/revision fencing。
新增并发测试要求预览发布穿插在 Timeline 读取后时，旧快照仍看 queued/无 Artifact，
下一快照同时看到 succeeded/preview，且正式 last_success 不变。

## 首失败与修复纪律

原 `implementation/e2e-full-20261216-021947.log` 的唯一失败先在新现场原样复现，
新截图/trace 在 `e2e-first/`。实际是手动转场保护投影
`visual_opacity_policy` 阻止 Agent 未获批准的 opacity 曲线写入；revision 正确保持 4。
修复 E2E 流程：精确断言唯一冲突、未批准不推进、用户可见逐字段批准、单次消费后 r5、
真实低清/正式导出/一次 undo；不删除保护、不放宽断言、不延长 timeout。

新增 workspace 测试先红（字段缺失）；第二轮自写测试误从 command response
取 `timeline_ref` 导致 hook KeyError/500，诊断开启 TestClient exception 后明确定位，
改为从之前 workspace 的 ref 比较，仍保持 ref/hash 全等断言，不归咎并发或存储。
全部首红原日志保留。第一次后台定向运行被 120s 宿主时限中止、日志为空，
不计产品通过；后续运行加长的是宿主命令执行预算，不改变产品或断言超时。

## 未关闭的共享问题与后续固定 SHA 集成点

1. **DU05-R2-F01 / High（E6）仍开放**：主 DU05 worktree 的
   `docs/evidence/DU-05/review-r2-interrupted/findings-early.md` 已只读核对。
   当前历史 rebase 复制 cue 不按各历史 parent/source/range/position 映射；
   move/trim/replace/delete/redo 有错位或缺失，volume-only 通过不能签关闭。
   主会话另分支修复；本次不抢修 `timeline.py` 的 E6 行为，后续必须整合其固定 SHA 并回归媒体/VTT。
2. **Windows 长路径上传 500 仍开放**：主会话已在固定 5fbdd26 复现 DU03 音视频上传：
   默认 tmp_path 两项通过、长 basetemp 两项 500，trace 指向
   `AtomicFileStore.publish` 的 target-name + pending + uuid 临时路径超 260。
   本分支不改 `server/storage.py`；默认较短 tmp_path 回归不能冒充长路径修复。
   旧 43 失败是否均同因仍待其原路径精确复测。等待主会话修复固定 SHA 后整合。
3. R06 独立 Reviewer、正式 Qwen/ASR、目标服务器和人类创作质量验收未执行/阻塞；
   本地真实 HTTP loopback 与 FFmpeg 只作工程证据，不是 DU06/HC06 通过。

## 本轮运行冻结

保留原 DU06 contract 的全部数值门槛、RGB 容差 12、300 帧/10s、
720p 正式与 640×360 preview、逐样本 PCM 与左右声道、线性/阶跃/smoothstep、
字幕最多一帧，以及权限/CAS/幂等/缓存/lease/undo 回归。
执行新增 review 测试与全部 DU06 定向、根全量、web check、OpenAPI/生成类型/文档、
官方 E2E 全量。E2E 默认配置不变，本轮统一覆盖 Web15673/API18602/Provider19691，
先检查监听、不复用服务、不杀其他进程、不碰用户18004。
每个最终运行记录 cwd、实际命令、UTC 起止、exit 与原始输出；成功/失败/中断区分。
