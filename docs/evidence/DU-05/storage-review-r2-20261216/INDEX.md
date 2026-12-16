# Storage R2 independent review handoff

固定产品提交：`67ee8f35e29da436a67094d31e7ecf992527cf24`  
产品提交（相对本轮证据）：`710d8b0da12f1f4a7d04d9489d38a568830fec39`  
审查分支：`review/phase3-storage-longpaths-r2-20261216`  
worktree：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-recovery-storage-r2review-20261216`

本轮是独立 Storage 增量复审，未审 DU-05/R2、HC、全长路径全链路或
Developer 后续 WIP。原 R1 worktree 和原红文件保持不动。没有修改产品、
正式测试或共享文档，没有提交、push、代理、E2E 端口或付费 Provider。

## 当前状态

**暂挂，不能签 Storage 增量通过。** 用户要求降低总并发后，本 session 不再
启动新的耗时检查。`SR-STOR-01` 和 `SR-STOR-02` 仍保持未关闭，等待后续
低并发接续；不因暂挂改变状态。

## 已完成的实际运行

- `old-unicode-01`：原 Reviewer 的 2 个 238 Python 字符 / 288 UTF-16
  单元 / 136 单元组件反例，在新固定 SHA 上 **2 passed**。
- `storage-01`：原 storage 选择 + DU-02 backup 回归，**37 passed / 3
  skipped**。两个 Windows symlink 因 WinError 1314，POSIX 分支因主机是
  Windows；没有提权或绕过。
- `independent-r2-01`：新独立专项 **72 passed / 2 failed**。失败发生在
  `monkeypatch.chdir(native(root))`，Windows 对超过 260 UTF-16 单元 cwd
  返回 WinError 206，尚未调用 storage。
- `r1-unchanged-01`：原独立 R1 专项按原文件运行，**59 passed / 1 failed**；
  原 SR-STOR-02 的旧长 relative equality 断言保持红，未改写或冒称通过。
- `unicode-formal-01`：正式新增 Unicode 测试，**17 passed**。
- `du02-01`：DU-02 全文件，**13 passed**。
- `official-01`：两个正式 upload/assessment 用例，**2 passed**，basetemp
  目标长度 116。
- `du03-01`：DU-03 两个文件，**49 passed**。
- `independent-r2-02`：仅修正 Reviewer 自有 cwd fixture 后重跑，**73 passed
  / 1 failed**。失败在 Reviewer 新断言把 immutable 返回强行与
  `target.resolve()` 的无 prefix 形式比较；实际返回为 extended prefix
  Path。该结果尚未裁定为产品缺陷或测试缺陷，保留待接续。

这些选择有重叠，不能相加为 distinct 总数。没有运行整根 pytest、34
长根失败集合、原 60 项以外的全量长根 workflow/proxy、真实 UNC share、
真实 POSIX、E2E、部署、付费模型或人类 HC。

## 当前技术结论

SR-STOR-01 的核心反例已经在固定 `67ee8f3` 上通过：238 字符、288 UTF-16
单元、136 单元组件的真实 NTFS metadata 与 immutable 两项均成功；保留旧文件、
幂等、冲突和清理也通过。新增 UTF-16 247/248/249/259/260/301 drive/UNC
语法向量、BMP/astral/surrogatepass、已有 prefix、未创建 Unicode 父目录和
长 relative 实际 I/O 均通过。

SR-STOR-02 的旧断言依据已被新 contract-delta 明确改为：短 absolute form
保持 operand；长 relative 只在内部绝对化；逻辑返回保持调用者语义。原旧
断言仍保留并且仍红。新专项已经实际验证 metadata relative 返回、immutable
逻辑返回、长 relative 真实读写、失败保旧和清理。immutable 在“长 cwd +
`AtomicFileStore(Path("."))`”场景的 prefix 形式仍需接续确认，不能以当前
73/1 直接关闭 SR-STOR-02。

开发者证据中 `scope.json` 声称的 `server/storage.py` SHA-256
`ba115799...` 与固定提交实际文件 SHA-256 `a6149b57...` 不一致；但固定
提交 blob 与产品提交 blob 相同，且本轮产品 guard 命中了固定 worktree。
这是证据 hash bookkeeping discrepancy，已保留在 `scope-hash-check.json`，
未把它静默改成通过。

LP-01 SQLite backup、LP-02/03 workflow/proxy、LP-04 raw consumer 仍是独立
未修问题；34 长根失败仍未关闭。不能用本轮局部绿色结果签整个 longpaths、
DU-05/R2 或 HC。

## 接续入口

接续时读取本 INDEX、`handoff.md`、`commands.log`、`runs.json`、每个运行的
JSON/XML/log、`input-audit.json`、`scope-hash-check.json` 和
`fixture-note.md`。不要覆盖已生成文件，也不要重跑已完成批次；只对
`independent-r2-02` 的 immutable 返回语义和 SR-STOR-02 做最小新命令。
