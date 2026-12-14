# DU-02 · HC-02 人类验收记录

本DU唯一常规Human Checkpoint。当前结论：**通过（2026-12-14）**。允许进入DU-03；PR合并仍需另行授权。

- 验收代码提交：`e5a49406592aaf83ef0d15613555eb0a5d49f98f`；通过时PR HEAD：`022e044f7b2448ea10e8fc4378e919a2cdbe2638`。
- 入口：`http://127.0.0.1:5173`；API `http://127.0.0.1:8000`；持久目录 `runtime/du02`。
- 样例：新注册本机测试账号，分别创建“创意项目”和“素材项目”；不需要真实素材或模型。
- Developer与独立Reviewer证据：`summary.md`、`review.md`、`review-max.md`。
- 人类验收者：组员 `yi-1127` 组织审核机复验并回填用户实际体验；时间 `2026-12-14T06:22:15Z`（Asia/Shanghai 2026-12-14 14:22:15）。
- 明确结论原文：**“HC-02 通过：审核方本机复验与用户人工体验完成”**；用户已明确回复“确认通过，反馈吧”。
- 可追溯记录：[PR #19 HC-02回复](https://github.com/Lihaoyang-Young/AIclip/pull/19#issuecomment-7689665095)；原始API响应保存为 `raw/hc02-comment.json`。

## 实际体验步骤与结果

1. 注册、退出后重新登录正常。
2. 分别从创意与已有素材入口创建两个项目，均能打开。
3. 重命名、切换阶段、刷新后名称和阶段保留正常。
4. 审核方实际停止并重新启动本轮Uvicorn，使用同一持久数据目录；用户确认重启后项目保留正常。
5. 删除一个测试项目后，另一个项目仍正常，名称、阶段与访问未受影响。
6. 用户对末轮检查明确反馈：**“正常，没有困惑”**；本轮未报告交互阻断或困惑。

## 审核机独立复验

- 在独立detached worktree固定通过时HEAD，新建Python环境按锁文件安装，并执行 `npm ci`。
- Python全量：**100 passed、9 subtests passed、0 skipped**，85.94秒；1项Starlette/httpx弃用警告。
- 前端类型检查、**22项组件测试**和生产构建通过。
- 真实FastAPI/SQLite/Chromium E2E：**8 passed**，47.8秒。
- OpenAPI paths=8；pip check无依赖冲突；本机首页HTTP 200，Vite代理health=ok、meta=DU-02。
- 同HEAD远端CI [run 49223446420](https://github.com/Lihaoyang-Young/AIclip/actions/runs/49223446420) SUCCESS。

## H02-01 验收环境反馈与收口

- 严重度：低/新干净检出环境，不影响已通过的产品交互、权限或数据结论。
- 首次历史检查因审核机缺少本地 `phase2-final-20261208` Tag退出；按固定SHA `7bdbd350568eac7f90bbe74253e5bc8818bc9aea` 创建本地注释Tag后继续。该Tag本来就按设计不推送，CI已有固定SHA重建逻辑。
- 随后发现Windows `core.autocrlf=true` 将7个未指定EOL的历史文件检出为CRLF，原始Git blob检查失败。审核方仅在临时工作树恢复当前HEAD原始历史blob，未放宽断言或修改业务代码。
- Developer独立复现：修复前恰好7个历史文件为CRLF，`check_phase3.py` 退出1；见 `raw/hc02-autocrlf-before.log`。
- 修复：`.gitattributes` 增加 `history/** -text`，历史快照跨平台保留原始字节；README补充不可改写约定。
- 验证：带 `core.autocrlf=true` 的临时工作树应用新属性后CRLF为0，54历史blob、62需求/用例、14DU、642链接全部通过；见 `raw/hc02-autocrlf-after.log`。最终提交另以干净工作树和远端CI复核。
- 此项是验收环境/归档属性修复，不改变产品UI、交互、API或数据，不重开HC-02。

## 通过边界

本次通过仅针对DU-02账号、项目与持久化体验。AT-004～006的真实素材/Range/Job/下载权限、真实运行任务停止/删除/晚回包，以及真实分析调用计数和失效仍由DU-03补验；相关聚合项不得提前标完整通过。

本轮没有调用真实模型或Provider，没有验收上传、AI、Timeline编辑或成片质量；浏览器范围仍为Chromium，Firefox/WebKit未验证。HC-02不替代第二阶段质量Issue结论。
