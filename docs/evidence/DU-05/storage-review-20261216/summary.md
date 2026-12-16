# 固定 c7a01 Storage 独立复核摘要

**结论：暂不批准该 storage 增量。** 发现一个需修复的 Medium 问题
`SR-STOR-01`（UTF-16 长度阈值），以及一个 Low 契约/文档问题
`SR-STOR-02`（长相对路径转换）。这不是 DU-05/R2 或全链路签字。

- 基线：`5fbdd26774ea6bf8f42df3e1059464762c1ad30e`
- 唯一待审产品：`c7a01c49eb21ad1aa15df72a172f84c3ca83538e`
- 分支：`review/phase3-storage-longpaths-20261216`
- 独立 worktree：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-recovery-storage-review-20261216`
- Python：原 `AIclip-phase3-du05\.venv\Scripts\python.exe`，所有 pytest cwd
  均为上述独立 worktree。未读取 Developer 后续 WIP 作为产品，未更改产品、
  共享测试或共享文档，未提交/push/派代理。

## Reviewer 自己的实测

| 原始日志前缀 | 结果 | 范围 |
| --- | --- | --- |
| `independent-01` | 59 passed / 1 failed | 独立边界、真实 NTFS、故障、四线程竞态、junction、兼容；失败为 SR-STOR-02 |
| `unicode-01` | 2 failed | 真实有效 NTFS 根；两种写接口均重现 SR-STOR-01 |
| `storage-short-01` | 37 passed / 3 skipped | 原新增 storage 全文件 + DU-02 原存储/备份用例 |
| `official-equal-length-01` | 2 passed | 原正式音频上传/下载、视频上传/assessment；basetemp 总长 116 |
| `du03-short-01` | 49 passed | 原 DU-03 两文件，真实合成媒体/FFmpeg，本地 fixture 模型 |
| `residual-deeper-official-01` | 2 failed | basetemp 总长 142：音频 GET 410、视频 assessment failed |
| `residual-backup-01` | 1 failed | basetemp 总长 116：SQLite 一致备份失败，未进入存储检查 |

**更正过程提示中的来源混淆：**早先提到的两个长根正式失败，当时读到的是
Developer 原始日志，不是已经完成的 Reviewer 等长运行。Reviewer 的等长运行
实际 **2 passed**；随后 Reviewer 才另跑更深根并独立重现 **2 failed**。
本表、JSON、JUnit 和 report 按各自真实运行区分，不混用。

### SR-STOR-01 · Medium · 阻止无条件批准 storage 增量

`server/storage.py:42` 用 Python `len(value)` 判断 Windows 的 248 边界。
有效 astral Unicode 路径可小于 248 Python 字符，却大于 260 UTF-16 code units。
实测目标 238 字符 / 288 UTF-16 单元，单组件仅 136 单元；
独立 extended 路径真实创建/读写成功，但正式 metadata/publish 均在
`storage.py:67/132` mkdir 抛 `FileNotFoundError [WinError 3]`。
不是 NTFS 单组件超限，也不是数据库/proxy/workflow 残留。
修复应使用 Windows 实际 UTF-16 长度判定并添加真实回归，在新固定提交复审。

### SR-STOR-02 · Low

`storage.py:32-49` 声称 relative 不变，但长相对路径会变成带 prefix 的绝对路径。
短相对 operand 和 metadata 的相对返回已通过。内部适配本身不等于公开返回
泄漏；应澄清正确契约或调整实现，并增加长相对路径向量/真实写入测试。

## 已验证与未验证的边界

ASCII 长路径目标 352 字符，真实 staging/目标均超过 260；
普通逻辑返回不含 prefix。已有 prefix、drive/UNC 语法、247/248/249 等阈值、
非法 key、真实内外 junction、同体同键仅一创建、异体不可覆盖、故障保旧与
清理通过。strict key 增量拒绝之前被规范化掉的 `.`/空 segment；
固定调用方生成干净 UUID/hash key，未发现需迁移的有效 key。

3 个 skip：两例 symlink 权限 WinError 1314；一例真 POSIX 主机。
真实 UNC share 未测；POSIX 只静态读码，不能冒称主机通过。
本地 fixture 模型不是付费真实 Qwen/ASR 验收。未用私有媒体、旧 `.env`、
18004/E2E 端口、依赖安装、远端或公网服务。

整根 34 failed、长根 DU-03 26 failed 和旧 43 对比属于已核验的 Developer
原始证据，不是 Reviewer 重跑整根的结果。已知 database backup、raw media
consumer、proxy/workflow 剩余长根问题仍需后续修复、累计全量和独立复审。
**HC-04/05 延期、未通过；不得据局部绿宣称 DU-05 或长路径产品通过。**

详见 [report.md](report.md)、每次运行 `.json/.log/.xml`、
`source-audit.json`，以及证据采集器输出。

`verification-01.json` 独立确认深根视频/音频真实文件仍在、hash/size 与 DB
一致（268/267 字符，native true、raw false）；Unicode 失败后的旧文件均为
`old` 且无 staging；原 43 节点对比的 hash 和 18/25/9 计数重新核对一致。
最终文件清单以 `sha256-final.json` 为准，`sha256-01.json` 是文档补充前快照。
