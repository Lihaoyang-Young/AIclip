# 暂挂交接

本轮按用户最新并发指令暂停。已启动命令全部自然结束；未强杀、未覆盖、
未删除任何首红或原始产物。当前 session 不再开新耗时任务。

## 证据范围

- 产品固定 SHA：`67ee8f35e29da436a67094d31e7ecf992527cf24`
- 产品实际 SHA：`710d8b0da12f1f4a7d04d9489d38a568830fec39`
- 审查 cwd：本独立 r2 worktree
- Python：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du05\.venv\Scripts\python.exe`
- 原 R1 worktree：只读，未修改
- 产品/正式 tests/web/contracts：本 worktree 未修改

## 首红和后续结果

`old-unicode-01` 运行原 Reviewer 的真实 238/288/136 反例，2 passed。  
`independent-r2-01` 首次新增专项 72 passed / 2 failed；两个失败均发生在
进入 storage 前的 Windows long cwd `chdir`，WinError 206。  
`independent-r2-02` 使用仅修正 cwd 长度的独立 fixture，73 passed / 1 failed；
剩余失败位于 Reviewer 新增的 immutable return equality：
实际 extended prefix Path 与 `target.resolve()` 返回的普通 Path 比较失败。
该失败的契约归属未裁定，原始文件、首红、首次 XML/JSON 均保留。

`r1-unchanged-01` 按字节不变的旧 Reviewer 文件 59 passed / 1 failed；
该一项正是旧 SR-STOR-02 equality assertion，不能被新 contract 删除。
`unicode-formal-01` 17 passed；`storage-01` 37 passed / 3 skipped；
`du02-01` 13 passed；`official-01` 2 passed；`du03-01` 49 passed。

## 待接续判断

1. 解释 immutable 长 cwd 下 `AtomicFileStore(Path("."))` 返回 prefix 的
   合法性，并用不改变产品的最小独立断言确认“外部逻辑返回不泄漏 prefix”
   的边界。不能只把失败改成 pass。
2. 逐条在新 report/summary 中关闭或保留 SR-STOR-01/02。
3. 保持 LP-01～04 和 34 长根失败为独立未关闭，不做全链路签字。
4. 最终只写新证据目录，不提交、不 push、不改正式文件。

`r2_plugin.py` 会在 pytest session start 校验 worktree SHA 和实际 imported
`server/storage.py`，避免误测旧 R1 checkout。`input-audit.json` 已核对原 R1
证据 hashes、Developer 最终 XML/JSON 及固定产品 blob；`scope-hash-check.json`
记录了 Developer scope hash 与实际固定文件 hash 的差异。
