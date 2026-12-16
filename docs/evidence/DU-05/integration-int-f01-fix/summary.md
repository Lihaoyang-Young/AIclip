# DU05-INT-F01 最小修复

## 固定基线与范围

原集成产品8aa8205、证据39ed2cc默认根337/3skip＋9通过，但独立Reviewer证据4c7cdf61d6a2fe8bcb7defaee6d74b30d1f728c8发现High DU05-INT-F01：深普通data_dir下`timeline_subtitles.py`恢复目录创建及metadata读取未适配原生I/O，ASR前internal_error。不能用默认根绿色抵消。

修复产品：`e2d3c650d663caac8c60938d89435ec1dc2ec709`。生产改动仅`server/timeline_subtitles.py`：导入既有`core.filesystem.io_path`，在mkdir和transcription_meta.json读取前适配；directory仍以逻辑路径传给现有transcription，不改变公开返回/Schema/DDL/事务/字幕映射/保护/前端，不修范围外Low。

新增正式回归`tests/p3/test_du05_recovery_long_paths.py`两项：将普通未加prefix data_dir扩至至少348字符，重用既有F02真实媒体强断言（恢复→linked move/delete→完整解码/RGB/VTT/PCM旧音频不变→undo/redo/不可变历史），并确认深root保持逻辑形式、metadata真实存在可读。输出观察使用原生路径，不偷偷把传给create_app的root转换成native。仅Windows执行，POSIX如实skip。

## Developer实际执行

- `first-red.log/xml`：新两项在未修产品上**2 failed，12.35s**，均timeline_subtitles failed；保留原始失败。
- 三处最小生产行调整后`targeted-green-01.log/xml`：同样两项**2 passed，26.29s**，未删/弱化断言。
- 冻结产品e2d3c65后一次受影响定向集（新2＋原F02 9＋历史投影14＋legacy4＋review_recovery6）实际**35 passed，1 warning，218.16s（wall219.682s），exit0**。命令/原始log/XML/默认TEMP/TMP/产品绑定见`affected-01.*`。未跑第二次全量。
- 原8aa8205累计337/3skip＋9是修复前的独立来源证据，不冒充新产品全量验证。

## 限制与复审

需原独立Reviewer在新固定件复测原深根反例并给结论，不由Developer代签。未新增功能/依赖/大框架，未重复三根全量/GUI，主模型/付费ASR/服务器/HC、main 2d94641整合仍未完成；旧孤儿不猜迁移、SR-CALLER-01 Low保留。
