# c7a01 Storage independent review

- [summary.md](summary.md)：固定 SHA、结论、实测计数和限制。
- [report.md](report.md)：逐项检查、两个新发现、兼容和既有剩余项分离。
- [human.md](human.md)：延期、未通过，不签 DU-05/R2。
- `commands.log`：工作目录、Python、命令索引及首次 collector 错误。
- `runs-01.json` / `runs-02.json`：独立运行索引。
- `independent-01.{json,log,xml}`：59 pass / 1 fail；长 relative 文档契约。
- `unicode-01.{json,log,xml}`：两个真实 Unicode NTFS 反例，2 fail。
- `storage-short-01.{json,log,xml}`：37 pass / 3 skip。
- `official-equal-length-01.{json,log,xml}`：2 pass，basetemp 116。
- `du03-short-01.{json,log,xml}`：49 pass，不是长根全量。
- `residual-deeper-official-01.{json,log,xml}`：2 fail，basetemp 142。
- `residual-backup-01.{json,log,xml}`：1 fail，SQLite backup，basetemp 116。
- `source-audit.json`：固定 Developer 证据 hashes、报告摘录，非 Reviewer 运行。
- `verification-01.json`：新真实媒体与 DB 对照、Unicode 旧文件、43 节点重算。
- `sha256-final.json`：最终证据文件清单；`sha256-01.json` 为补充文档前快照。
- `test_independent_storage.py` / `test_unicode_storage.py`：Reviewer 专项；
  位于新证据目录，不修改正式 tests。
- `run_review.py` / `run_remaining.py` / `collect_review.py`：实际运行与采集脚本。

运行脚本使用 exclusive `x` 创建原始日志/报告，不覆盖旧输出。
再次复现请使用新报告名和新 basetemp（或新证据目录），不要直接重跑覆盖本批。
可直接用原绝对 Python `-m pytest <专项文件> --basetemp=<fresh path>`
复现，cwd 必须为固定 c7a01 独立检出。

真实原料/输出均为 FFmpeg 合成测试媒体；不嵌入视频/Base64、密钥或私有数据。
原始媒体保留在每个运行 JSON 指定的全新 runtime，manifest 记录必要 hash。
