# DU05-R2-F01 恢复修复 · Developer 证据

基线 `5fbdd26774ea6bf8f42df3e1059464762c1ad30e`；
产品固定提交 `b8a51fd450df7bd97d8dbb7be87d55b16ccfa594`，后续仅归档文档/证据及媒体审计脚本。
分支 `fix/phase3-du05-recovery-20261216`，独立目录 `AIclip-recovery-du05-20261216`。
旧主工作区及既有修复现场只读。未push/合并/部署；R2待独立复审，HC04～08延期未通过，DU05未完成。

## 首红与实现

- 原Reviewer脚本仅改输出runtime根；首红 `repro-first-red.log` / `rebase-first-red.json`。
- 强断言首红 `pytest-first-red.log`：6 failed/1 passed，覆盖move/trim/replace/delete undo/redo/同源多实例。
- [D1](contract-d1.md)先于修复：每个历史实例按自身Asset/源区间/位置映射，
  缺覆盖显式pending可恢复，独立手改/删除字幕和undo语义保留。
- 新`server/timeline_recovery.py`保存源字幕/真实成功chunk覆盖，
  恢复/历史投影共用；恢复仍为非undo系统基线，immutable历史副本/收据/授权失效/CAS原子提交。
- 新增14个强回归，真实HTTP loopback/SQLite/FFmpeg验证，并保留volume-only、混合Agent/授权、
  重启、旧成片等原回归。没有付费模型、旧Key或私有媒体。
- 中间新增time-edit测试请求少了必需text得到422，`pytest-targeted-2.log`原样保留；
  已纠正请求，不放宽断言。首轮根回归因后台120秒上限中断，另存原始日志后以1800秒重跑。

## 最终结果

以本目录最终原始日志、media-index/results为准：

- `pytest-fixed-sha.log`：产品固定SHA上新增14项通过（94.67s）。
- `pytest-targeted-final.log`：DU05全部文件+旧字幕恢复累计45项通过（178.10s）；
  `pytest-rate-rounding.log`另验证微秒奇数边界/速率2的确定性取整，不删失败断言。
- `repro-final.log`/`rebase-variants.json`：原Reviewer六变体实际重跑；
  move无黑尾、redo删除无孤儿，trim/replace/delete undo缺历史覆盖如实pending，
  不再用所有变体可导出掩盖缺字幕。
- `media-index.json`/`results/*.json`：7种映射变体完整IR、真实720p30导出/解码、
  时长实测、VTT、色卡帧RGB/黑场检查、ASR调用数与输出SHA256。
  缺覆盖时先409，再显式恢复补齐后真导出；合成媒体保留于独立runtime，不提交二进制。
- 首次完整长路径根回归 `pytest-root-final.log`：**141 failed、114 passed、9 subtests passed**，
  原始trace完整保留。单独首失败`pytest-root-first-failure.log`为SQLite备份
  `OperationalError: unable to open database file`；仅换较短独立basetemp后同一测试
  `pytest-short-path-diagnostic.log`实际1 passed。未修改数据库/上传实现，也不替主会话断定原43个500根因。
- 同一产品代码使用较短独立目录
  `C:\Users\lpp\AppData\Local\Temp\opencode\r5c-20261216-a`完整根回归：
  **255 passed、9 subtests passed、1 warning，637.39s**，原始输出
  `pytest-root-short-final.log`。只改测试运行目录，未修改上传/数据库实现；
  这是本轮环境对照，不替主会话断定原43个上传500的根因。
- `media-index-root.json`/`root-results/*.json`补存固定产品SHA根回归的7种实际导出/IR，
  原先定向媒体审计文件保持不变。

前端未改，本目录自己的npm ci后check实际通过：
typecheck、13文件81测试、build。未运行E2E，不占用15173/18002/19091。
全部运行命令见[commands.log](commands.log)；审查状态见[review.md](review.md)，HC见[human.md](human.md)。

**交接：**主会话对产品SHA及归档HEAD核对后自行决定分支存档；本轮不push。
独立Reviewer应重新读取原R2发现与首红、`5fbdd26..b8a51fd`产品diff、
本目录实际日志及独立runtime媒体，重点复测缺历史覆盖的显式恢复和字幕手改/删除undo，
不要把Developer绿色当R2签核。没有正式付费Qwen/ASR、人类创作质量或部署验收。
