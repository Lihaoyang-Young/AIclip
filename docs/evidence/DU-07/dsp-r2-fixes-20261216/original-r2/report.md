# DU07 DSP 模块独立 R2 — 退修

## 结论与固定对象

**模块 R2 不通过，退修；不签 DU07 / R07 / R030 / R031 / AT030 / AT031 / HC07。**

原 R001/R002 的指定反例在 v2 契约下得到实质修复，R003 数值错误已关闭；但独立新增检查发现 **DSP-R004 / R006 两个 High 数据保护阻断**和 **DSP-R005 Medium 引用完整性缺陷**。证据打包还存在单独的 E001（7 处缺链接）。不能以 154 绿替代这些不变量。

- 待审分支 `fix/phase3-du07-dsp-review-20261216`，固定 HEAD **65f0d13964da3d8d6f7d8a6daac2ebfff400705b**。
- 固定产品/正式测试 **d7b6123b649088c85ee61be553bb4396b7ce45b4**；到 65f0d13 的 `server/tests/contracts/web` diff 为空。
- R1 基线 **f3492b6af78f26bc59a1a1865d587ee0c8009c3c**；D1 旧契约 3032358，原产品 be719296。
- 新隔离 worktree：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-recovery-du07-r2review-20261216`。
- 新分支：`review/phase3-du07-dsp-r2-20261216`，创建前核对 ref/目录不存在，没有覆盖已有目录。
- 仅新增本目录与新 `runtime/dsp-review-r2-20261216/`；原 R1、修复 worktree、产品、正式测试、共享文档未写入。未 commit/push、未派代理/恢复旧 fork、未开端口/E2E、未读 Key/.env/私有媒体、未调用 Provider/付费 ASR、未操作 DU09/10/PR/公网。
- Python 使用原 DU05 venv 的绝对路径，cwd 为新 worktree；Python 3.13.14 / pytest 9.2.0 / Windows，FFmpeg/FFprobe `2026-10-22-git-bf0e831606-full_build-www.gyan.dev`。无安装/新依赖。所有耗时 shell 顺序执行，未并发启动多组测试。

已读 AGENTS/PROJECT_PLAN/ROADMAP/tasks DU07、PRD R030/031、AT030/031/G01–08、ARCHITECTURE、旧 D1 与 v2 契约、完整生产/测试 diff、新 mux 102 行、新严格回归 726 行、正式测试 10 行迁移、Reviewer adapter/原脚本、修复首红/完整最终 XML/日志、最终审计和文本归档 hash。最后已人类通过仍是 HC03；本次不启动任何产品 DU。

## 本 Reviewer 实际执行

| 运行 | 结果 | 原始证据 |
| --- | --- | --- |
| 正式42 + 严格81 + 原Reviewer等强迁移33项 | **154 passed / 2 skipped，567.04s** | `suite-01.log/XML` |
| 新增独立首轮21项 | **7 failed / 14 passed，35.97s** | `extra-01.log/XML`、`extra-01-records/` |
| 重复全部21项 + 真实旧AAC碰撞补验 | **8 failed / 14 passed，35.75s** | `extra-02.log/XML`、`extra-02-records/` |
| 固定 HEAD 文档检查 | **exit 1，7 处缺链接** | `docs-check-fixed-01.log` |
| 原始/本次证据审计 | 564 归档文件 hash 相符，520 旧 JSON 严格解析，原两脚本逐字节相同 | `audit-r2.json/log`；更新计数解释见 `audit-r2-02.json/log` |

未删除/放宽首红断言；第二轮新增可解码旧 AAC 反例，并把记录输出切换到新目录，不覆盖第一轮 JSON/日志。2256 条子进程记录包含 fixture 与 followup 的重复采集，**不是 2256 个独立进程**；所有已记录 rc 非空。正式42中含6项纯函数，不能称42项全部真实FFmpeg。

## 原发现逐 ID R2 结论

### DSP-R001 — 指定缺陷修复确认；整体旧文件保护仍被新 R006 阻断

v2 内部 schema `du07.audio_dsp.v2` 将逻辑输出名变为 hint，返回不可变版本文件对和单一 reference。生产差异只有 DSP 内部模块；`production-callers.log` 确认当前没有 Renderer/service/web 生产调用方需要改造。

- 两个媒体 move 只是准备；**唯一 commit 是 `audio_dsp.py:2147` reference 的一次 replace**。之前任一成员失败不会改变可消费的旧 reference；不是给旧方案加两个 backup/replace 冒充事务。
- 实际第一/第二 **新目的地** deny-delete handle、旧 reference 锁/只读、旧不可变媒体和 legacy 文件被读句柄持有、取消准备/commit 前/commit 后，均亲自跑过。adapter I01/I02 并非仅把“不再碰旧锁”当作修复，它强制锁住新版本第二文件，要求 previous reference **及两成员 hash**不变。
- 真实子进程 `os._exit(91)` 在 first/second member、commit 前/后退出；重新解析得到完整旧 pair 或完整新 pair，旧文件 hash 保留。重启不删除 orphan，quota 含历史/orphan，后续成功可继续使用旧路径。
- 最后取消检查在 commit 前；原 I03 的“第一个 replace 后取消必须失败”对 v2 已不适用：如果 reference 已原子切换则成功赢。adapter 拆成3个时间点，**是明确线性化语义，不是默默弱化保护**。本 Reviewer 另加实际 deadline 前/后两例，同样前失败旧文件保留、后成功新引用与旧历史共存。
- 独立 reader 线程并发3次 writer，在单次 resolver 取 pair 后检查同 version 父目录和 hash，未观察到混对或失效历史。短暂 reader 持 reference 的 Windows deny-delete 可能令 writer 安全失败，不能据此要求所有并发写都必成功。

**边界**：本地支持原子 replace 的文件系统上的 process-crash 一致性；没有运行断电、网络文件系统、UNC、磁盘控制器缓存/任意重启耐久性。没有 fsync 最终引用父目录的 Windows 断电承诺。刻意 crash 遗留4个 staging 目录保留在本次 runtime 并计入清单，不误写成“全目录无残留”。

### DSP-R002 — 指定身份/预算缺陷修复确认；新 R004 仍违反源只读

- 所有正式 normalization 阶段消费同一个私有 source snapshot；输入/descriptor identity、size/mtime、全量有界 SHA 与 snapshot SHA 在冻结和最终发布前复核。
- 原 I06 精确 **measure_input 返回后**同长换源、原 I07 精确 **render_attempt_1 前**1s→30s 换源实际发生；结果均 `input_changed`，旧 reference/两媒体不变，修订后的全 workdir 预算不超额。
- 同内容新 inode、同长不同内容、原位修改且复原 mtime、grow/truncate/silence、snapshot 期间和真实 render child 存活时 mutation 均实际跑过。不是换一组“更早未触发 swap”的绿例替代原反例。
- 最终 verify + reference 切换期间的 Windows `CreateFileW(GENERIC_READ, FILE_SHARE_READ)` 实际拒绝原位写及删除/替换，原始 OS 错误已保留。故障 hook 将拒绝抛回 publisher，会安全失败；这一用例证实 fence 真实生效，不代表所有被阻止写的业务都必须回报失败。
- `_write_checked` 每次扩展写前检查全 workdir 字节、剩余磁盘、deadline/cancel、该文件 cap。snapshot、PCM、AAC、引用写走同一个门；历史/orphan/source/当前 reference 计入占用，不止采样后 stat。真实 oversize PCM filter 和超样本 AAC 编码源均拒绝，不以截短数据假成功。
- 全局/expected 样本限流在规范扫描刚越界停止（缩小全局常量的10s样例证明位置；不是2h实测）。source先复制受到初始字节数/8GiB硬cap/quota限制；该复制不是根据不可信时长无限写盘。
- 预算变为 `source_bytes + 128 + 8*N + max(4096,ceil(.75*N)) + 65536 + 16384` 是纳入 snapshot/reference 的必要等强迁移；staging最多3文件而非2。原正式测试只改相应计数/准确预算，额外增加 single-resolve/member 同父目录断言，响度/真峰值/六轮/样本门槛未降。

**POSIX 限制**：代码和 v2 契约明确只有 advisory workdir lock，不能 fence 不合作 POSIX writer 的最终 path replacement；本次无 Linux/macOS 运行。未来 Linux 产品部署必须单独落实 source-writer 协调/不可变存储，不能把 Windows 结果当作 POSIX 保证。即使 mutation 在最终核验后发生，实际处理 bytes 仍来自 snapshot，二者语义需分别看待。

### DSP-R003 — 关闭（同固定产品提交）

原3入口及新增6入口×巨大正/负整数、bool、NaN、±Inf和边界均通过；`float(value)` OverflowError 已统一包装为现有 `AudioDspValidationError`。未放宽类型/有限值/范围，未发现裸 OverflowError 回归。

## 新发现（均未修复）

### DSP-R004 — High / 阻断：Windows lock 文件接管会删除已有源/文件

- **位置**：`server/audio_dsp.py:1464–1485`，尤其 `:1473,1479–1480`；`normalize_audio:2224` 进入 guard。
- **原因**：固定路径 `workdir/.audio.lock` 使用 **OPEN_ALWAYS（4）+ DELETE_ON_CLOSE**，没有检查它是否为本模块拥有的新 lock 文件、是否为输入/逻辑旧目标/已有用户文件。锁关闭即删除这个已有路径。
- **复现**：`test_extra.py::test_source_named_lock_is_never_deleted`，在合法 workdir 内用 Python wave 写一个可解码1s合成 WAV，文件名 `.audio.lock`，正常传给 `normalize_audio`。没有 mock、竞态、软链接或提权。
- **原始值**：两轮均 `error="media_unreadable"`，`exists_after=false`。源 SHA 原为 `8e8b2d404928267316819964b8ba4fd3443def388e333aaaf036b91b0b947392`，调用后源路径不存在，`source_sha_after=null`。
- **对照**：source另放合法普通路径，workdir预存 `.audio.lock` 字节文件；调用返回 **target_met**，但 `original_file_exists=false / original_file_kept=false`。两轮都发生，见 `R2-lock-name-source.json` / `R2-lock-name-existing.json`。
- **影响**：源只读/原片不得损坏是硬约束；这是函数自身删除输入，不是外部故障注入造成的数据变化。默认文件名路径不触发，但这些是目前 API 接受的路径，契约未声明可删除已有同名文件。
- **修复要求**：使用严格拥有的锁命名空间和排他新建/验证所有权；输入、logical hints、manifest、私有锁/版本目录间别名冲突在进入任何有副作用的 guard 前拒绝。已有未知文件绝不能因 guard finally 被删。补成功/失败/取消及输入同名的保留回归，不能只在调用方口头约定“别这么命名”。
- **状态**：两轮独立复现，未在 Reviewer worktree 修复。

### DSP-R005 — Medium：resolver 接受错误 hash/不完整 schema/同长损坏媒体

- **位置**：`server/audio_dsp.py:2071–2096`，只验证 version 格式、固定路径、文件存在和 `bytes`；没有校验 `sha256` 或 samples/input digest 类型。
- **复现**：先真实 normalization 成功，再独立修改 reviewer 自有 manifest 或媒体：(1) PCM hash全零，(2)删 AAC hash，(3)媒体头改为 `DEAD`但长度不变，(4)`samples=false`。
- **原始值**：四项两轮均 `error=null`、`accepted_pair=["pcm.wav","aac.m4a"]`；损坏 WAV 的实际 hash已不同，但仍返回它作为 pair。记录在 `extra-0[12]-records/R2-resolver-*.json`。
- **影响**：不是发布前 hash 重查的反例（那个门确实存在）；缺陷在**读取/恢复**：同尺寸损坏或坏引用不会 fail closed。内部路径当前未连产品 API，不能把这说成已有跨用户/远程攻击；也不能把 resolver 的存在当坏 hash/篡改引用验证通过。
- **修复要求**：严格验证完整版本化 manifest（拒bool/非有限/缺字段/无效样本/hash），并在受控资源/取消预算内核对所返回成员 digest；明确 immutable 存储保障，避免仅凭字节数认定可消费。补同长损坏/错 hash/字段缺失/坏 sample 回归。
- **状态**：4个失败断言对应1个完整性缺陷，不虚增4个发现。

### DSP-R006 — High / 阻断（合法但碰撞的 logical hints）：reference 覆盖旧 AAC hint

- **位置**：`audio_dsp.py:2189–2194` 的参数校验、`:2108` 派生 reference、`:2147` replace。只检查 PCM/AAC彼此不同，不检查 AAC hint是否等于 PCM派生 reference。
- **复现**：`output_pcm_path=work/logical.wav`，`output_aac_path=work/logical.wav.pair.json`，预先在合法 AAC hint存旧文件。调用 target_met 后它被 JSON manifest 覆盖，违反 v2 “logical naming hints NEVER overwritten”。
- **增强复测**：不是仅旧字节标记。第二轮把上一次**真实生成、完整解码通过的 M4A**复制到碰撞 hint，ffmpeg 自动识别并完整解码成功，然后正常调用 DSP。
- **原始值**：`R2-valid-aac-reference-alias.json`：旧AAC SHA `3cf39b795b5ae6ccabae24660da8d68ddd25a6799eb12452bb83be46b73e6b6b`；调用 `status="target_met"` 后变为 reference SHA `0076c2b7e6eb92ff0900ee3da1806f602107e0e1233a71b11861da1dce26b53e`；`previous_valid_aac_kept=false`。其它无关 reference 保留，问题只在合法碰撞 namespace。
- **影响/前提**：默认 normalized.wav/normalized.m4a不受此例影响；没有生产调用方或公开客户端路径入口。但当前 typed内部接口接受这些参数，不能在保留所有旧文件的强承诺下签通过。
- **修复要求**：集中计算并验证 input/hints/reference/lock/version 所有保留名称和别名，碰撞时任何写入前拒绝，或把 reference 移到不会与 hints同名且可证明排他的命名空间；旧实际AAC字节必须保持不变。
- **状态**：marker首轮、marker重复、真实AAC补验均已复现；未修复。

## 证据打包观察 E001（Medium，独立于模块代码）

当前固定 **65f0d13 自身没有通过文档检查**。我实际在本 worktree执行 `scripts/check_phase3.py`，结果54历史blob、62需求、14DU，**7处缺链接、exit1**（与主会话报告一致）：

- `original-review-readonly-copy/summary.md` 缺 `commands.log`、`original-audit.json`；
- `original-summary.md` 缺 `report.md`、`formal-02.log`、`independent-01.log`、`followup-01.log`、`original-audit.json`。

这是复制原 Markdown 时缺上下文，不是测量伪造。主 archive 后续仅补上下文附件；我**只读核对** `dsp-review-context-attachments-01.json` 中7项均与其固定源提交 `257421d...` 的 Git blob逐字节/hash相同，这7个附件在当前待审 worktree仍不存在。主会话报告其第二次文档检查已通过；本次不把那个不同上下文的成功归给65f0d13。没有拷入附件/修改原 Markdown 来掩盖此差异。

后续由主会话单独固定 docs-only 打包提交，再复核链接/附件 provenance。E001 和原R001–3代码结果分别记录；新R004–6亦不能由 docs-only 提交关闭。

## 新 mux 与媒体检查

`audio_dsp_mux.py` 采用 native FFmpeg AAC-LC/192k ADTS 编码，私有 packager去ADTS头、写有界payload和sample-size索引、64bit mdat、末尾moov、1024帧priming edit与精确末packet duration。

独立检查不只信自有 ffprobe字段：对 **N=1,1023,1024,1025,19199,19200,48001** 帧，用独立 ISO box walker解析 ftyp/mdat/moov长度、嵌套边界、stsz/mdat字节和、stco payload offset、stts数量/累计时长、elst priming/输出长度、mdhd时间基。每个自写M4A均自动探测后严格完整解码，和同源/同native AAC编码器经FFmpeg原生ipod mux的结果 **逐字节 float32 PCM相同、长度严格8*N**。7项两轮通过。

其余采样率/mono/stereo、短静音和可听短段、1/30/120/180s、真实动态与高频失败门通过完整正式/迁移集合亲测。非法AAC包/超packet数通过严格新增回归拒绝。不是某套任意外来ADTS的通用mux器；未验证其它编码器profile、浏览器/硬件播放器/Media Foundation/网络渐进播放兼容性，不签产品播放器兼容。moov位于mdat后也不意味着已验证网络首播体验。

## 实际资源/清理

以下来自**本 Reviewer** `suite-01-records/resources-*`，非复制 Developer 的576.77s结果：

| 输入 | 单次DSP墙钟s | 新增预算B | 观测全workdir峰值B | 同时父+子采样RSS峰值B |
| --- | ---: | ---: | ---: | ---: |
| 1s | 1.306 | 886140 | 785257 | 150622208 |
| 30s | 12.454 | 24202140 | 23758074 | 173256704 |
| 180s | 66.819 | 144802140 | 142586029 | 175280128 |

三例PCM独立重测 -15.95 LUFS / -15.26 dBTP；AAC -15.95 / -15.18，精确48k样本，门槛保持PCM±0.3/TP≤-1.4、AAC±0.5/TP≤-1.0。同时处理子进程≤2，snapshot+当前PCM/AAC staging≤3。原120s reviewer resource也已亲自跑过。RSS仅采样、含pytest基线，不是全OS绝对峰值，不外推2h。

实际大日志子进程>3MiB stderr、>3MiB stdout已亲测：stderr尾部限64KiB并保留尾标志，stdout超64KiB fail closed；有界排水/队列正常退出，无需根据tag未爆来推断。双流比较取消/timeout、真实render取消、OS锁/只读/受控低盘、硬PCM/AAC上限、进程guard死后释放均通过本次完整集合；不能扩展为任意后代进程树的强杀保证。

当前新runtime清单 **698文件/591828530 B**，仅合成媒体/标记/故障产物；原旧runtime媒体未重哈希。520个旧JSON严格解析，564归档hash符合28原样+536文本LF归一化审计，旧两个Reviewer脚本与R1原件字节相同。生成后的新R2报告不改旧首红。具体命令/全部原始子进程argv、pid、rc、fact、采样见本目录清单。

## 未运行/边界与下一步

symlink两例仍为本机1314权限skip，未提权/建junction替代；没有实际动态软链接/父目录逃逸通过结论。POSIX/UNC/网络FS/断电/真实2h/实际填满磁盘/其它FFmpeg/真实私有或人声音乐听感都未运行。高频sample limiter仍只能安全失败，不给普适true-peak保证。

owner/project/受保护属性/一次性授权/GUI/ducking/J-L Cut/IR/预览/Job/Artifact/产品累计回归/AT/HC均未验收；`allow_dynamic`仍只是模块能力门。无原片API/多用户漏洞结论。当前全产品G02/G03/G05/G08未运行，G04的原片/旧文件保护有新阻断，G07固定证据包还有E001；不能宣布DU07通过。

请 Developer 在独立修复工作区处理 R004–R006，主会话另处理E001打包，再提供新的固定产品/证据 SHA。Reviewer不在这里改产品，不用现有154绿自签R2。后续针对同一新固定提交重新验证本目录首红和受影响累计集合。
