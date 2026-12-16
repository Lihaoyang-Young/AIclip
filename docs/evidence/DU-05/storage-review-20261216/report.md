# Storage Reviewer 报告 · 2026-12-16

## 身份、范围和决定

Reviewer 独立上下文，只审 `c7a01c49eb21ad1aa15df72a172f84c3ca83538e`
相对 `5fbdd26774ea6bf8f42df3e1059464762c1ad30e` 的完整
`server/storage.py` delta、新增测试及原始证据。检查关联调用方用于识别兼容
和未修边界，不把它们当作本次新增已修内容，不读目标之后的 WIP 产品。
独立检出分支/工作目录见 summary；创建前已核对无同名检出，不覆盖用户工作。
没有 subagent、提交、push、PR、合并或公网部署。

**工程决定：NOT APPROVED（SR-STOR-01 Medium 待修）。**
已证明核心 ASCII NTFS 修复有效，未发现通过 replace 覆盖 immutable、静态
root containment 越权、并发覆盖旧目标或内部适配遗漏 cleanup/stat/hash。
但尚不能无条件批准声称的通用 Windows 长路径支持。
SR-STOR-02 是 Low，不能夸大为公开返回泄漏。整个 DU-05/R2、长路径全链路、
UI/模型/部署与人类验收均不在本报告通过范围；HC 仍延期未通过。

## 阅读与证据核验

- 已读 AGENTS、docs/PROJECT_PLAN、ROADMAP、tasks/DU-05；
  PRD R004/R006/R007/R014、持久化硬约束、AT/G-01～08、
  ARCHITECTURE C-02/C-07 和 RTM 对应定义。
  持久文档中 HC-03 已通过，HC-04/05 未通过；当前仅执行明确授权的独立复核。
- 已读完整 storage delta、原文件及新 `test_storage_long_paths.py`。
  新 key 校验是本次唯一非 I/O 适配行为变化，见兼容结论。
- 已读 Developer 指定 INDEX/contract/design/summary/limitations、
  red-01（17 failures）、previous-43-comparison-02，
  默认、两次 official、storage、长根 DU-03/root 的原始日志/JUnit。
  `source-audit.json` 保存固定检出原始文件 hashes、测试计数和失败摘录。
  旧 `previous-43-comparison.json` 零旧节点版被明确作废，未用它证明通过。
- Developer root 原日志包含 243 passed / 34 failed / 3 skipped，
  另外 9 successful subtests；长根 DU-03 为 23 passed / 26 failed。
  旧 43 中 18 现通过、25 仍失败，另 9 当前失败，是历史/当前观察对比，
  不是相同根因的证明，也不是 Reviewer 自己重跑了整根。
- 原正式失败日志及旧 interrupted 记录只作证据；没有覆盖/重写。
  采集器第一次错误地假定旧 interrupted 日志已进入固定检出，因此遇到
  FileNotFoundError；随后仅改为读取原登记路径。不是产品测试失败或修复。

## 独立测试与环境

Windows，Python 3.13.14，原 DU-05 venv；未安装依赖/修改注册表/提升权限。
所有命令 cwd 为独立 worktree；`runs-01/02.json` 和各运行同名 JSON 记录
绝对 Python、完整 argv、临时根长度、固定 SHA、退出码、时长。
使用 UUID 新 runtime；短根在预批准 OpenCode 临时目录下新建，
长根在本 worktree runtime。未复用 pytest basetemp，未删第一次失败。
原正式测试未改断言。49 用例期间本地 fixture HTTP server 在预期断连分支
打印一次 ConnectionAbortedError，pytest 最终 49 passed；不是真实付费 Provider。

| 运行 | 实际结果 | 解释 |
| --- | --- | --- |
| independent-01 | 59 pass / 1 fail | 60 项 Reviewer 专项；失败为长 relative 文档契约 |
| unicode-01 | 2 fail | metadata / immutable 的独立有效 NTFS 反例 |
| storage-short-01 | 37 pass / 3 skip | 36 新存储项 + 原 DU-02 存储备份 |
| official-equal-length-01 | 2 pass | fresh basetemp 总长 116，和 Developer comparable official 一致 |
| du03-short-01 | 49 pass | 完整原 DU-03 两文件；不是长根整文件通过 |
| residual-deeper-official-01 | 2 fail | fresh basetemp 总长 142，和 Developer 更深失败 official 一致 |
| residual-backup-01 | 1 fail | fresh basetemp 总长 116，database.py:532 备份失败 |

前期进度提示误将 Developer 更深 official 原日志说成当时已独立复测；
来源更正见 summary。最终结论严格以本表对应的新原始运行作依据。

### 逐项结果

| 检查 | Reviewer 结论/依据 |
| --- | --- |
| drive / UNC / already prefixed / 幂等 helper | 真实 Windows path 语法向量通过；无网络 share |
| 247 / 248 / 249 / 259 / 260 / 301 边界 | drive、UNC 各 6 向量通过；UTF-16 反例失败，不能推广到所有 Unicode |
| relative 保持 | 短 relative helper、实际 metadata 相对返回通过；长 relative helper 失败 SR-STOR-02 |
| 不泄漏 prefix | unprefixed 长根两次 publish/resolve 原样逻辑返回通过，metadata 同理；显式 prefixed 输入仍保留自身 prefix 属兼容 |
| 真实长目标 + 长 staging | native fixture 独立创建/检查；目标 352 字符，pending 更长；成功不靠 mock |
| temp-only crossing | 原新增两项 metadata/immutable 通过，目标 <260、staging >260；未以缩短名称替代 |
| root containment | resolve + normalized comparison，拒绝外部真实 junction；内部 junction 正常发布 |
| key negatives | ..、空 segment、dot、NUL、ADS/drive、absolute、UNC、反斜杠、尾 slash 均在写前拒绝 |
| 同体同键竞态 | 原 2 线程及独立 4 线程真实 os.link；一创建，其余 False，无残留 pending |
| 异体同键竞态 | 独立 4 线程一赢家、3 个 immutable conflict，完整赢家 bytes 不被覆盖 |
| 故障保旧、清理 | 独立 mkdir/open/write/flush/fsync/read/final × 2；原 stream/type/hash/size/readback/link/replace；实际旧文件和目录枚举核对 |
| 内部 stat/hash/cleanup | target_io/temporary_io 一致，cache.hash_file 接收到已适配 Path；无本文件漏改 |
| 调用方 raw stat/hash/unlink | 未覆盖，见下节；没有把内部 helper 通过当全链路修复 |
| POSIX | 仅静态审查 return-original 和 directory fsync，非 POSIX 主机通过 |
| symlink | 两个实际 Windows 权限 skip，WinError 1314；未绕过 |
| 真实 UNC filesystem | 未测；syntax vector 不等价于 share 上 mkdir/link/权限 |
| 真实音视频 | 原正式 upload/probe/download + 完整两文件包含真实 FFmpeg 合成媒体；模型为本地 fixture |

### 新发现 SR-STOR-01 · Medium · 阻断本增量无条件批准

- **位置**：`server/storage.py:42`；失败边界为 `:67` 和 `:132`。
- **最小复现**：新 `test_unicode_storage.py` 两个参数。
  在新 tmp root 下构造 `U+1F3AC × 50` 与 ASCII padding 的合法目录，
  目标共 238 Python 字符 / 288 UTF-16 code units；该目录组件仅 136
  UTF-16 单元，远小于 NTFS 255。独立 prefixed 路径真实 mkdir、写、读旧文件均成功。
  调正式 `atomic_write_bytes(target, b"new")` 或 `AtomicFileStore.publish`
  则 `_io_path` 误认为 <248，未适配 parent。
- **实际值**：2 failed；两次均 `FileNotFoundError [WinError 3]`，
  traceback 在 `_io_path(target.parent).mkdir(...)`；原旧文件仍在，
  没有把它改写成成功。不是 NTFS 本体不支持，也未靠模拟 FS 返回成功。
- **影响**：包含 astral Unicode 的有效配置存储根在 Windows 上继续无法发布/
  原子更新。该漏判就在新增 helper；应与既有 SQLite/proxy/workflow 问题分开。
  基线同类长路径本来失败，这属于本次修复覆盖不完整，不声称基线曾支持。
- **修复要求**：按 Windows UTF-16 code units 而非 Python code points 判定
  248 门槛，或采用等价不会漏判的局部策略；保留短路径、prefix、UNC、
  relative 既定契约及所有故障语义。增补真实 astral-root/边界回归，
  包含 metadata、immutable、old-file/cleanup 检查。
- **修复验证**：未执行；本 Reviewer 不修改产品，须在新固定修复 SHA 重跑
  这两个反例和受影响既有回归，再独立复审。不能修改本报告目标为后续 WIP。

### 新发现 SR-STOR-02 · Low · helper 的长 relative 契约不一致

- **位置**：`server/storage.py:32-49`，新增测试文件仅覆盖短 relative 向量。
- **最小复现**：`Path("segment/" * 40 + "file")` 传 `_io_path`。
- **实际值**：期望依据 docstring 保持 relative 原样，实得
  `\\?\C:\...\segment\...\file`，`independent-01` 的唯一失败。
- **影响**：私有 helper 的文档/用户指定向量未满足；短 relative 不受影响，
  metadata 返回逻辑路径已证明仍 relative，不能据此说公开路径泄漏或越权。
- **修复要求**：明确 relative 语义：若允许为长 I/O 内部绝对化，准确说明
  “短相对 operand 不变、长相对仅内部绝对化、返回不变”，并覆盖长 relative
  实际写入与返回；若坚持所有 relative operand 不变则相应调整实现。
  不应为了只绿 helper 测试而牺牲真实相对长路径 I/O。
- **修复验证**：未执行，Low 不替代 SR-STOR-01 修复要求。

## key 严格化与已有兼容

固定基线 `PurePosixPath` 会吞掉 `.`、重复斜杠、内部 `./` 和尾 `/`；
新实现先检查 raw split，拒绝这些本已被 clean-relative 契约禁止的输入。
Reviewer 在内存加载固定基线模块作比较，四个 previously accepted /
now rejected 具体结果保存在 independent log；干净媒体、配乐、导出、字幕、
proxy 路径解析前后相同。
固定 `assets.py:381/578`、`artifacts.py:128` 生成 project UUID/hash 的干净
POSIX key，未见这些正式调用链受影响。没有查用户私有生产数据库；如外部
非契约旧库存在 malformed key，仍需迁移，不声称证明所有现存私有 key。
不改 DB schema、依赖或目标布局，未要求清空历史。

## 必须与本增量分开的已知剩余项

1. **既有 High，SQLite backup（STORAGE-LP-01）**：
   独立原用例在长根重现 `database.py:532 sqlite3.connect(temporary)` 失败，
   `MigrationError`；短根同原用例通过。该文件相对基线未改，
   失败发生在本 storage 检查之前，不能说 storage 本体失败。
2. **既有 High，raw media/consumer 边界（STORAGE-LP-04）**：
   深根真实正式音频用例上传后下载 410，视频 assessment failed；
   等长较浅根两例通过。另独立 351 字符文件由 store 成功发布，
   native bytes 可读而 raw Path.read_bytes 抛 FileNotFoundError。
   `assets.py:749-755` / `artifacts.py:284-289` 仍 raw is_file/stat/hash；
   `assets.py:459-461` / `artifacts.py:233` 仍 raw rollback unlink，
   recovery 中也有 raw stat/unlink。内部 helper 没有自动修复这些调用方；
   清理边界这里做静态发现，未独立注入该深根 API DB rollback，不能冒称已验证。
3. **既有 High，workflow/proxy（STORAGE-LP-02/03）**：
   原固定 raw root 报告仍有 25 个旧 workflow failure 和 6 个 proxy failure；
   已读取每节点断言/错误，不能把通用 internal_error 统一归因为 pending open，
   或因为深根媒体例子就说每个 workflow/proxy 都已定位。
   Reviewer 没有机械重复约 9 分钟全量，也没有逐个独立复测所有剩余节点。
   `assets.py:519/589/590/620/650` 等 lock/staging/stat/cleanup 尚 raw，
   需要后续正式修复及按调用链验证，不在此签通过。

### 真实媒体/旧日志的独立采集实值

`verification-01.json` 在所有测试结束后只读采集新 runtime 和原登记证据：

- 等长 official 的视频路径 242 字符、音频路径 241 字符，raw/native 都存在。
  深根视频路径 268 字符、音频路径 267 字符，**native 存在但 raw is_file 为
  false**。四个文件的 native size/SHA-256 均与实际 SQLite asset 行一致。
- MP4 实值为 12,430 bytes，H.264 320×180、30fps、AAC 48kHz，1 秒；
  WAV 为 96,078 bytes、PCM 16-bit mono 48kHz，1 秒。两组各自完整 SHA-256
  在 JSON，均为合成测试媒体。证明深根失败不是 store 未落盘或字节损坏，
  但不能据两个媒体例子归因所有其他 workflow/proxy 失败。
- Unicode 两个反例结束后，native 重新枚举均仅有旧 `asset.dat`，内容 `old`。
- 对原登记 interrupted raw log 重新解析得到 43 个旧节点；旧 log hash 和
  当前 root XML hash 均与 Developer 记录逐字节匹配，重新数得 18 passed /
  25 failed / 9 additional failed。此为独立证据重算，不是独立根测试通过。

## 通用门槛与退出

G-01：增量可定位，原测试无删除/放宽；两个新发现如实保留。
G-04/G-05：仅本范围上述存储/媒体权限/失败/幂等回归已有实际证据，
不能外推整个 DU。G-06：Reviewer 已独立运行，但 Medium 未修，故未通过。
G-07：新固定 SHA、命令、原始日志、JUnit、旧证据 hashes 均持久化；
Collector 自身首次路径假设错误已注明。G-02/G-03 的整个前后端/浏览器/
真实付费模型/完整创作纵向路径并未在本专审执行，不能代签。
G-08：人类 HC 延期未通过。

后续须修 SR-STOR-01，澄清 SR-STOR-02，保留本次原始失败，绑定新固定 SHA
复审；全链路由后续 Developer 修复其余调用方后重跑相关/累计全量并独立
复核。不得以本次 37/49/2 的局部绿消除已知 34 failed 或签 DU-05/R2。
