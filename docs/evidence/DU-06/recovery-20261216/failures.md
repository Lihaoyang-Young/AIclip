# 首失败与修复链（不覆盖原始运行产物）

1. 原 DU06 `implementation/e2e-full-20261216-021947.log` 的 r4→r5 失败，
   在新现场 `raw/e2e-first.txt` 原样复现。截图/trace 确认不是模型慢，
   而是正确进入 `waiting_approval`，冲突精确为手动转场的
   `visual_opacity_policy`。E2E 增加未批准不推进、唯一冲突、GUI逐字段批准、
   一次消费断言；不删保护、不放宽断言、不增加超时。
2. 新增 workspace 并发测试先红 `raw/recovery-workspace-red.txt`：
   `effect_registry` 缺失。补回完整 Registry 与同事务 preview 集合后，
   自写 hook 又因误从 command response 取 `timeline_ref` 触发500；
   `raw/recovery-workspace-trace.txt` 明确定位为 **KeyError**，改为读取已取得的
   workspace ref，保留 ref/hash 全等校验。`raw/root-first.txt` 为
   280 passed/1 failed/9 subtests，失败同此测试，不能拿该次结果计全绿。
   源文件后改导致旧进程 traceback 展示新行文本，不改变其实际加载的代码。
   后续测试强化为独立线程执行发布（75c078f），
   `raw/recovery-workspace-final.txt` 1 passed。**没有证据把这次500归为
   生产 SQLite 写锁缺陷**；先前进度说明中的锁归因是推测，不作结论。
3. `raw/targeted-first.txt` 为空：后台命令遭宿主120s上限中止（143），
   不计测试通过。以后加长宿主运行预算，不改变产品/测试断言 timeout。
4. `raw/targeted-second.txt`：52 passed/1 failed（上述 hook）；
   后续 `raw/targeted-final.txt` 53 passed（中途测试文件加强后不作为最终冻结证据）；
   `raw/targeted-frozen.txt` 是固定47c2a74的53 passed。
5. `raw/e2e-full-first.txt`：19 passed/2 failed。
   DU06第二次Agent提交后API已r8但UI尚r7时立即点undo，真实返回409；
   trace确认服务端正确保留新状态，E2E须等可见toolbar与Agent结果r8再点undo，
   原 r9/时长/整批撤销断言不变。修复后DU06 GUI三次重复均通过。
   另一个四阶段导航首败继续独立定位，没有用“偶发/并发”将其关闭。
6. `raw/e2e-repro-three.txt`：5 passed/1 failed（导航）；
   `raw/e2e-full-final.txt` 虽21 passed，仍不足以关闭导航首败。
   47c2a74尝试排队保留锁期间导航意图，`raw/e2e-navigation-ten.txt` 仍
   9 passed/1 failed，因此该尝试**未有效修复**，随后删除，不保留额外排队框架。
7. 确定性扩大既有WorkspacePage初始化用例：项目壳已出现而首个workspace延迟，
   要求导航持续disabled直到workspace、Timeline及刷新均完成。
   `raw/navigation-gap-red.txt` 精确红在按钮尚enabled（1 failed/5仅筛选未运行）；
   根因是初次workspace到达前有短暂enabled窗口，随后Timeline初始化禁用按钮，
   可在pointer-down与click之间丢点击，单纯handler排队无法接住未发出的click。
   最小修复是 `controlsDisabled` 包含 `!workflow`，既有初始化锁/CAS均保留；
   `raw/navigation-gap-green.txt` 1 passed/5筛选未运行。正式全量结果看最终日志，
   不把筛选skip误算累计通过。
8. `git diff --cached --check` 指出继承的DU05原始日志CRLF/尾空白；
   `raw/merge-whitespace-inherited.txt`保留原输出，不为格式化而改写历史证据。
   排除只读证据目录后的产品/活动文档diff检查通过。
   一次尝试整体stage浏览器产物触发Git Windows `Filename too long`
   （合成mp4附件长路径），没有改Git全局设置、没有删除产物或改storage.py。
   原始浏览器目录本地保留，short-path截图/error-context与哈希清单入库；
   真实媒体/trace仍可按本地清单复核。这不是上游上传长路径产品修复。

首败媒体/trace位置及哈希见 [first-failure-artifacts](first-failure-artifacts.json)，
归档短路径副本在 `screenshots/`。原实现日志、上游R1/R2证据均原样保留。
E6 High F01与上传长路径问题仍待主会话各自固定修复SHA集成。
