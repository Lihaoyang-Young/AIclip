# DU-07 DSP 内部模块独立工程审查（2026-12-16）

## 结论

**退修，不签内部模块工程通过；更不签 R-07 / R030 / R031 / AT030 / AT031 / HC-07 或 DU07 全产品通过。**

正式定向集合亲自复跑 **42 passed in 188.84s**（6 个纯函数测试、36 个真实 FFmpeg/FFprobe 向量/工程路径，并非 42 项都调用 FFmpeg）。新增独立集合 **5 failed / 13 passed / 2 skipped，77.59s**；关键反例重跑 **5 failed / 4 passed，11.43s**。不是仅采信 Developer 的 42 绿。五个失败断言归为下面三个新缺陷；其中取消提交窄窗是 R001 的附属观察，不额外虚增一个独立阻断。

最重要的阻断是：**第二个目标被实际文件锁占用时第一个已发布，失败破坏旧文件对；以及输入预检后变化导致错误来源签发和先超额写盘再拒绝。** 未修改产品、正式测试、共享文档；未提交或 push；未重启/恢复旧子会话、未派代理、未碰 DU09/10、未开端口/E2E、未调用 Provider/ASR、未读旧 `.env`/Key/私有媒体。

## 固定对象与独立性

- 被审固定分支：`feat/phase3-du07`，HEAD `f3492b6af78f26bc59a1a1865d587ee0c8009c3c`。
- 产品/测试提交：`be7192960035cc3a440ccc20b77c6c9e02ea432c`。
- D1 契约：`303235804562e0c8b343e12b35661bd5533ba404`。
- 本次差异基线：`659497f474beba3eaf870c6a4ad808170671e2c2`。
- 新隔离工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-recovery-du07-review-20261216`。
- 新分支：`review/phase3-du07-dsp-20261216`，从指定 HEAD 创建，未改 HEAD。创建前核对目录和分支均不存在。
- 旧 DU07 工作区未写入。仅本工作区 `docs/evidence/DU-07/dsp-review-20261216/` 和新 `runtime/dsp-review-20261216/` 有新增文件。
- 使用 DU05 venv 的 Python 绝对路径，cwd 始终为新工作区；未安装依赖。Python 3.13.14 / pytest 9.2.0 / Windows；FFmpeg、FFprobe `2026-10-22-git-bf0e831606-full_build-www.gyan.dev`。

读取了 AGENTS、PROJECT_PLAN、ROADMAP、tasks/DU-07、PRD R030/R031、ACCEPTANCE AT030/AT031/G01～08、ARCHITECTURE、RTM、旧 normalization-review 的八项风险、D1 契约/summary、生产模块和两个正式测试文件、首红/进展/最终日志、捕获脚本、两轮全部原始向量和命令。全差异存于 `full-baseline-target.diff`；`product-evidence-only.diff` 为产品提交之后的证据差异。产品提交到目标 HEAD 的 `server/` 和 `tests/` 差异为空。

持久文档最后明确人类通过的是 HC03；HC04～08 仍延期/未通过。本次遵照当前用户明确授权，仅审独立 DSP 模块，不据历史无人值守授权启动产品后续 DU。

## 新发现

### DSP-R001 — High / 阻断：成对发布非原子，第二次替换失败破坏上一成功文件对

- **位置**：`server/audio_dsp.py:1865–1873`（`_publish_pair`）、`:2106` / `:2505`（调用），以及 `:2521` 的失败清理；正式测试 `tests/p3/test_du07_dsp_normalize.py:927–1046` 没有覆盖发布的第二步失败。
- **复现**：`test_independent.py::test_locked_second_destination_preserves_both_previous_outputs`。生成 1s 合成 WAV，两个目标预先写入独立旧版本标记；用正常 Python `open("rb")` 持有 AAC 旧目标，Windows 实际拒绝其删除/替换；DSP/编码/复核全部真实执行，没有替换处理结果。
- **原始值**：`I01-second-output-lock.json` 与 `followup-records/I01-second-output-lock.json` 两次一致：`error="publish_failed"`、`pcm_unchanged=false`、`aac_unchanged=true`；PCM 已变为 **384092 B** 的新 WAV，AAC 仍是 **13 B** 的旧标记；staging 已清掉。对照锁住第一个 PCM 目标的 I02：两个旧目标均不变。
- **原因/影响**：两个 `os.replace` 只保证各自文件替换原子，不保证一对文件原子。第二步失败没有回滚，finally 又清除剩余 staging；公开契约“失败不覆盖旧目标”失效。即使未来外层 Artifact 未发布，这个内部模块也已破坏其明确承诺的旧输出。
- **附属取消观察**：I03 在第一个真实 replace 返回后设置取消位，第二个仍替换，最后返回 `target_met / outputs_published=true`，两个旧目标均改变。测试故意要求取消时不发布而失败。**此观察不单独证明所有提交点之后的取消都必须抢占成功提交**；合理实现可以定义不可取消的原子提交点，但目前没有成对原子点，也未声明这种线性化语义。不能用仅在发布前 `ctx.check()` 的测试声称提交全过程可取消。
- **修复要求**：用不可变版本文件对加单一原子清单/引用切换，或具有确定故障恢复语义的整组发布方案；不能仅再加一个 `check()` 或简单重命名备份就宣称 crash-atomic。旧成功文件/引用须在任一步失败时保持有效，明确取消提交点。补第二目标 sharing violation、磁盘/权限失败及提交窄窗的真实故障回归。
- **验证状态**：未修复；两次独立同提交复现，阻断未关闭。

### DSP-R002 — High / 阻断（输入可被并发修改时）：未固定输入身份，预检资源预算也可失效

- **位置**：`server/audio_dsp.py:1943–1974`（仅首次哈希/扫描）、`:1976–1990`（基于首次 N 的预算）、`:1252–1270`（之后按路径重新打开源，渲染没有样本/输出大小硬上限）、`:1314–1336` / `:2228`（写完才检查 quota）、`:1481–1514`（线性对照也重新读已变输入）。
- **身份复现**：I06 在真实 `measure_input` 完成后，把 reviewer 自己的另一个同长度合成源原子换到同一路径，再照常执行所有真实 DSP/测量/比较。
- **身份原始值**：`I06-input-identity-race.json`，旧/报告 SHA：
  `eb3761808fdf4147201d2165d0fc90e2a3f52c81b1c35e6e76464b8798f4c6be`；
  实际当前源 SHA：
  `db876980aa79b8963f5900d5c27d583f3f2286e72e962c89a81b3e6d28bc000a`。
  返回 **`status="target_met", published=true`**，输出来自替换后的 1kHz 信号，结果仍归因于旧 440Hz 源。完整 pytest 原始失败输出含实际两轮测量和比较值；不是把处理结果 mock 成功。
- **预算复现**：I07 在首次实际渲染前把 1s 已预检源换成 30s 合成源；固定 `expected_samples=48000`，quota **489786 B**（含旧目标）。真实 FFmpeg 先把完整 30s WAV 写入私有 staging。
- **预算原始值**：`I07-source-growth-quota.json`：写完后工作目录 **11520118 B**（约 quota 的 **23.52 倍**），此时才抛 `workdir_quota_exceeded`；旧目标保留、staging 清掉。第二次重复相同。这不是磁盘耗尽测试：仅用 11.52 MB 安全地证实硬预算并没有约束写入过程。
- **影响/适用前提**：输入哈希、样本预算、实际内容失去绑定，后续基于它的缓存/授权/资源诊断可能错误。若后续集成层确实独占、冻结并禁止所有写入/替换，可排除此竞态；**当前模块/契约只要求 trusted server path 和 isolated workdir，并未实现或证实不可变内容保证**。本测试是本地受控并发故障，不声称可从现有产品 API 利用、也不声称已存在跨用户漏洞。
- **修复要求**：明确并实施不可变输入句柄/快照/工作区写入排他机制；让所有阶段读取相同已验证内容，发布前核对来源身份。渲染/规范化过程必须有独立于源声明 N 的写入上限/超预算中断，实时检查磁盘/配额或可靠预留，不能仅在命令完成后 stat。输入变化需失败且不发布；不得以截断后冒充原 N 的成功替代拒绝。
- **验证状态**：未修复。稳定输入的前置 quota/低磁盘/样本不符测试仍通过；这些正例不能覆盖本反例。

### DSP-R003 — Medium：超大合法 JSON 整数造成未类型化 OverflowError

- **位置**：`server/audio_dsp.py:161–173`，`_finite_number` 在检查 finite/上下界前直接 `float(value)`；调用处包括 config、timeout 和 GainKeyframe。
- **复现**：I12 分别传入 `NormalizationConfig(target_i_lufs=10**1000)`、`_validate_timeout(10**1000)`、`GainKeyframe(0,10**1000)`。这是 1001 位 JSON 可表示整数，不是 NaN 或自定义对象。配置/关键帧两项为公开类型入口。
- **原始值**：三项均为 `OverflowError`、`code=null`、`message="int too large to convert to float"`，没有承诺的 `AudioDspValidationError`；两轮复现相同，见 I12 JSON。
- **影响**：违反严格有限输入和公开安全错误类型契约，未来仅捕获 `AudioDspError` 的 job/service 适配可能漏接为内部失败。未观察到文件写入、路径/密钥泄露或旧媒体破坏。
- **修复要求**：在转换前比较整数范围或捕获转换 OverflowError，统一转契约错误码；config/timeout/keyframe 等调用点补回归，不放宽 finite/类型约束。
- **验证状态**：未修复；不把它夸大为已集成产品漏洞。

## 实际通过与八项旧风险复核

| 旧风险 | 本次独立核对结果（仅模块） |
| --- | --- |
| NR01 动态授权 | 正式 R05：无许可时 0 轮/无 alimiter/不覆盖目标通过。`allow_dynamic` 只是内部能力门，不是 owner/project/revision/单次用户授权证明。后者未集成、未验收。 |
| NR02 格式误探测 | 正式 R03b 与所有定向集合通过；源码中 WAV 强制 demux，AAC/MOV 强制读取，真实编码失败注入转 unmet。不能据此覆盖发布失败 R001 或所有文件系统 OSError。 |
| NR03 平台 | 正式 R01b 及时 `no_progress_at_ceiling`；R10 第六轮成功；未为通过改门槛。 |
| NR04 sample limiter 真峰值 | 正式 R02b：3 轮 floor 后失败，PCM TP 超界绝不发布。属于**有意安全失败的能力限制**，不是本次新缺陷；不能宣称普适 true-peak。 |
| NR05 短音频 | 正式 0.1/0.25s 与新增 4800/19199 样本可听边界均独立 short-unmeasurable、不发布；19200 样本可测达标。新增 4800/12000 样本真静音旁路，target_met=false，PCM 规范哈希不变。 |
| NR06 fade / 刻意静音 | 正式 N05、R07 通过；R07 第六轮仍未达标而安全失败、静音统计保留。没有真实人声/音乐听感结论。 |
| NR07 资源 | PCM 统计/双流对比/哈希确为固定块，旧轮大文件删除。120s 真实资源实测见下；但 R002 与未硬限额的 stdout/stderr 使“所有资源真正硬有界”仍不能签。 |
| NR08 元数据/平台 | 显式 asc=0，模式不根据 loudnorm normalization_type 分支；Windows 当前工具链通过。没有跨 OS/跨 FFmpeg 版本结论。 |

补充实际工程检查：

- 双流比较同时启动的两个真实 FFmpeg 子进程分别在取消、超时注入后均退出（原始 PID/rc 见 I04 两份及 followup 两份 JSON），两个 stdout/stderr 线程全部结束，旧目标不变，无 staging 残留；没有仅在 version 阶段取消就宣称跨子进程通过。
- 60s 合成信号在真实 `render_attempt_1` 中定时取消，全部已创建子进程均有终止 rc，旧目标保留、staging 清掉（I05）。这不是 2h 取消验证。
- 新增 mono 22050 Hz 与 stereo 88200 Hz，均转成 48000/48000 精确 PCM/AAC 样本；mono PCM 两声道最大差 <1e-6；JSON 严格解析，无本地输入路径。正式集合另覆盖不同 LR、右侧零、反相、多采样率。
- FFmpeg 不在 PATH 时返回 `ffmpeg_unavailable`；off 在相同环境下 0 子进程且不改旧目标（I16）。正式集合也复核无动态许可、off、低 quota、低磁盘、编码失败和 expected_samples 不符时旧文件不变。
- 文件锁不是仅静态推测，实际第二目标 sharing violation 已触发 R001。符号链接两项因 OS `winerror=1314` 被拒绝创建，明确 skip；没有提权/绕过权限去创建 junction 替代，不签 symlink/parent-TOCTOU 通过。静态看路径只在开头 resolve，发布时不复核父目录；需要可创建 symlink 的受控环境补验，**目前不是已动态复现的额外漏洞**。

## 120s 合成信号资源实证

I14：单次 120s 440Hz 合成输入，**5760000 帧**，1 次线性处理成功，墙钟 **46.4309s**。监测器用 Windows `GetProcessMemoryInfo` 记录 1393 个样本；只观察本 pytest 进程及本调用实际产生的子进程，不碰其它 DU 进程。

| 项目 | 实测 |
| --- | --- |
| 预算估算 | 50465664 B |
| staging 观测峰值（独立采样与模块 stat 相同） | 48974166 B |
| 同时 staging 大文件峰值 | 2 |
| 同时 FFmpeg/FFprobe 子进程峰值 | 2（比较阶段双进程，非整流程只有一个进程） |
| pytest 父进程工作集峰值 | 89337856 B |
| 子进程合计工作集峰值 | 66367488 B |
| 同一时刻父+子合计峰值 | 153407488 B |
| 该调用创建进程 | 14，全部 rc=0 |

见 `I14-medium-resources.json`（结果/命令/资源）、`I14-resource-samples.json`（逐次观测）。RSS 是采样值，不是完整 OS 峰值，也包含 pytest 基线开销；单次线性样本不能证明动态六轮/任意媒体/2h 的全局上限。没有把 120s 实测外推写成 2h 验证。

### 有界性剩余静态观察，不冒充实测缺陷

`_CommandStream` 的 PCM 队列/块和 stderr 有明确限制；但 `server/audio_dsp.py:674–729` 的普通 `run_tool` 用 `communicate` 完整累计 stdout/stderr，**没有使用 65536 B 的硬 cap**。loudnorm 是 info 日志，媒体元数据/长时日志不应成为未经约束的增长面。I13（1MiB 合成 WAV tag）与 I15（前置 512KiB tag）在本机仅捕获 1854/1886 B 测量 stderr，**没有实测到超 cap/OOM，不能把这两例写成失败复现**。建议有界排水/只保留所需尾部 JSON并补高日志量测试；未证实“所有 buffer 固定有界”。

两小时上限/expected_samples 的内容扫描在 `:1957` 完成后才在 `:1967–1972` 拒绝。稳定输入扫描不写规范 PCM 大文件，预检长度不符/配额不足不会先耗尽 staging 磁盘，方向正确；但超长输入不能在扫描刚过上限即停止，会先浪费解码/逐样本 CPU。**实际 >2h 源未运行**；更重要的预检后变化反例 R002 已有低资源实证。

## 证据真实性与未运行范围

`audit_original.py` 严格解析两轮所有向量/命令并核对全部 attempt 边界和最终 PCM/AAC 检查，不只读取 summary：

- vector-02：25 向量、416 条命令；15 target_met、2 silence_or_below_gate、5 unmet、1 authorization_required、2 too_short。
- vector-01-script-arg-error：25 向量、335 条命令；四个动态样例的 capture 参数错误已保留，授权门按其输入拒绝，不能拿它证明产品 DSP 失败。
- 20 项原 hash 清单全部相符：9 项当前字节直接匹配，11 项按 LF→CRLF 后与 Developer 在 Windows 写入时的 hash/字节数匹配，见 `original-audit.json`；这是 Git 文本换行变换，不是测量造假。没有读取/重新哈希旧工作区 runtime 媒体，**不声称原媒体在本次被全部独立重新验 hash**；当前新合成媒体/真实 FFmpeg 执行另有本审查日志和结果。
- 实现前 first-red 保留为两项模块导入失败（不是虚构 DSP 数值先红）；正式 42 绿、本次新增失败均未删除/改宽断言。首轮 formal-01 后台执行提前结束（exit=1，XML 仅 16 个完成用例，原因未确定），不计全套通过；原日志/XML 保留。formal-02 前台完整重跑才计 42 passed。

明确未运行：产品 HTTP/UI/浏览器/E2E/端口、SQLite/归属/保护字段/锁/CAS/授权消费/undo、DU05/06 累计产品回归、真正 ducking/J-L Cut/转场/预览导出集成、付费 Provider/ASR、真实语音/音乐听感、人类 HC、2h 真实或合成整片、磁盘实际写满、Linux/macOS、另一 FFmpeg 版本、symlink 动态用例（2 skip）。单进程/双流取消已测，不据此保证任意后代进程树或强制杀 worker 的恢复。

因此 G01/G06/G07 本次仅覆盖模块对照与独立证据；G04 涉及的失败保留/预算仍有阻断；G02/G03/G05/G08 及 AT030/031 全产品路径不能通过。原已知 sample-limiter 覆盖限制、未集成和本次新缺陷分别登记，不把它们混为一个“42绿所以通过”。

## 后续复审要求

Developer 在另行授权的修复工作区处理 R001～R003，不在本 reviewer 工作区改产品。本报告不是修复建议的用户例行审批关卡。修复后固定一个明确提交，独立重跑正式集合及本目录红断言，验证未丢首次失败和旧成功文件，再给出同一目标提交的模块结论。产品接入还必须另走统一服务授权/保护/CAS/Job/Artifact/真实媒体/HC，不能以本报告替代。
