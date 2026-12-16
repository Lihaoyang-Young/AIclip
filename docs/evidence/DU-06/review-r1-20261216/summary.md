# DU06 R1 独立审查：暂停交接，未通过签字

用户要求按总并发上限暂停，复用本 Reviewer session 续审；不另建 Reviewer。
本次只写新证据，未改产品、正式测试、依赖锁或共享文档，未提交、push 或派子代理。

## 固定候选与隔离现场

- HEAD：`72871b1ec7750cfc270d4466b6a557a40cc5f694`。
- 产品：`c4460b32efe9f391e727fa4502aeac19ab5fe49b`。
- 分支：`review/phase3-du06-r1-20261216`。
- cwd：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-recovery-du06-review-20261216`。
- 新建前目标目录不存在、目标分支不存在；从指定 SHA 新建独立 worktree，未覆盖旧现场。
- `4180285ed15f71de72684827aa22ce0e1317ad76` 祖先检查 exit 0。
- 产品至 HEAD 的 `server/tests/web/contracts` diff 为空。
- 恢复 merge `e56736d97a2e762af8569767d5fb4ef4e30d584d` 双亲已实际核对：
  `f2f187056889ee8fed1e712dd99b5c668bb487fd`、`5fbdd26774ea6bf8f42df3e1059464762c1ad30e`。
- 初始工作树 clean；后续新增仅本目录证据与新 runtime/安装和构建派生产物。
- Python：复用原 DU05 `.venv\Scripts\python.exe` 绝对路径，cwd 始终为本 worktree。

## 已实际执行

1. `npm ci --prefix web`：exit 0；134 packages，audit 0 vulnerabilities，未改锁文件。
2. `npm run check --prefix web`：**exit 1**。
   typecheck 通过；Vitest **90 passed / 1 failed，16 文件中 1 failed**；
   失败 `WorkspacePage.test.tsx:199` 等不到“重试工作流”按钮。
   check 的 build 阶段因串行短路未执行。首失败原文保留，不能按 Developer 的 91 green 替代。
3. 根目录全量 `python -m pytest -q --junitxml=.../raw/root-first.xml` 已安全结束：
   **exit 0，295 passed / 9 subtests passed / 1 warning，664.78s，无 skip**。
   未与 E2E 并发；本轮未启动 E2E。
   首轮结果见 `raw/root-first.txt`、XML 与 meta；初稿之后由自动完成通知补记，
   没有重跑或覆盖首轮输出。警告为 Starlette TestClient/httpx 弃用提示。

命令原始输出、起止 UTC/cwd/exit 等位于 `raw/`。根测试没有增加产品/用例超时，
没有修改断言、跳过或删除失败。首次 pytest 未额外设置短路径 basetemp，
不能用其结果宣称长根存储缺陷已修。

## 已阅读与 D1 进度

读取 AGENTS、PROJECT_PLAN、ROADMAP、DU06 任务、PRD R018/R020–029、
AT026–029/G01–08、RTM 对应项、ARCHITECTURE；
原 implementation contract 与 recovery summary/plan/failures/integration；
检查部分原 raw（特别 root-frozen 首红与 proxy diagnostic 参数）。
检查 effects/preview、Timeline 候选/转场/保护与渲染相关实现、前端效果与预览、
DU06 正式边界/媒体/恢复测试。**D1 尚不完整**：
完整产品/测试 diff 已保存为 `raw/full-product-test.diff`，但尚未逐行完成全部审读；
原 samples/screenshots/raw 全部原始产物亦尚未逐项完成媒体复核。

原历史现场保全只读，本候选、本 Reviewer 运行、Developer 历史结果严格分开。
Developer 声称的 295/67/web91/E2E21/导航20/OpenAPI29 不计作本 Reviewer 结果；
本 Reviewer 独立根全量的 295+9 单独以上述首轮日志为依据。

## 首失败与新旧发现分开

- **R06-R1-OBS01，Medium，G02 工程门槛阻断观察**：
  当前候选独立 web check 首轮失败，位置
  `web/src/pages/WorkspacePage.test.tsx:199`。
  复现命令为原样 `npm run check --prefix web`；
  实际影响是累计 stale-response 回归未全绿，且该次 check 未执行 build。
  尚未独立重复/归因，**不能推断实际产品 stale fencing 已坏，也不能归因为纯环境**。
  无修复验证，暂停后待查，首失败日志不覆盖。
- 历史 `root-frozen` **280 passed / 1 failed / 9 subtests**：
  DU04 损坏 proxy cache 四并发中一次 500；只开 exceptions 的诊断 1 passed
  不关闭此问题。本轮根全量中的该用例通过，但尚未额外重复精确复现/抓 trace，
  不能用本轮绿关闭历史间歇性 500，保留开放。
- **继承依赖 DU05-R2-F02 / High**：
  主会话通知独立 DU05 R2 对 4180285 不通过。
  已只读其 `finding-F02.md`：合法 current-only replace 产生 null-group 视频，
  恢复字幕后 linked move/delete 留下源字幕，VTT 0–0.9s 可落黑场；
  原 A 独立音频不动是正确语义。
  本候选包含 4180285，**本 Reviewer 尚未在 DU06 独立复现，不能把继承报告当本轮实测**。
  原 F01 六变体通过不等于 E6 整体关闭。
  报告来源：
  `C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-recovery-du05-r2review-20261216\docs\evidence\DU-05\review-r2-resumed-20261216\`。
  Developer 正另隔离修复，当前候选 SHA 不跟随变化。
- c7a01 长路径部分候选、67ee8f3 Unicode 小增量均未整合本候选；
  不混用其结论，不宣称短 tmp 绿代表长根已修。

## 未执行清单（后续必须接续）

- 完成 D1 全 diff/原始 samples/screenshots/媒体证据阅读。
- OpenAPI 真实 app 对比、生成 TS 精确字节对比、docs 检查。
- web 首红定位/独立重复与完整 check/build。
- 全量正式 Chromium E2E；先核对无监听，使用 Web15673/API18602/Provider19691，
  复用配置 `AICLIP_E2E_WEB_PORT/API_PORT/PROVIDER_PORT`，
  `reuseExistingServer=false`；Python PATH 指向批准的 DU05 venv。
  本轮尚未启动这些端口，无本 Reviewer E2E server 待清理。
  15173/18002/19091 留给 DU05 R2，18004 不碰，不杀陌生进程。
- 独立额外真实 FFmpeg 样例：5+6−1=10s、全部五种转场与短片，
  原声/字幕/独立轨坐标；八种画面属性与音量三种曲线/裁切子域，
  实际 RGB/PCM/mono/stereo/采样数/完整 decode 与 hash；
  640×360 与 1280×720 各 300 帧、浏览器固定帧近似差异。
- 独立坏 JSON 非有限/bool/未知 effect/权限/整批回滚/预检无写入；
  物理等价保护绕过与授权 exact scope/摘要/候选绑定/单次消费。
- 41 属性、41000 grants 与真实总 Clip 限制、可用 scope/body 限制同步。
- preview 缓存/失效/权限/重启/租约/cancel/ref/revision fencing/损坏；
  Workspace 显式单读快照完整字段、正式 last_success 不变；
  草稿/陈旧回包/初始导航锁额外负向。
- 历史 F01 混合效果/关键帧/转场 undo 保护及缺覆盖 pending 导出阻断；
  在当前 DU06 候选实测 F02 影响（继承依赖与新缺陷分开）。
- 精确 proxy 并发损坏 cache 500 复现与异常 trace，首失败唯一名保留。

## 当前结论与限制

**R1 未完成，无通过结论。** R026–029 与累计 R018/R020–025 均不能签整体验收通过。
G02 本轮实测有首红；G06 仍在审；G03 正式模型、G08 人类结论缺失不以工程测试替代。
没有访问旧 `.env`/密钥/私有媒体、没有付费 Qwen/ASR 或公网部署。
正式模型/费用未知、HC04–08 延期未通过，独立 R06 不代签 HC 或阶段完成。
