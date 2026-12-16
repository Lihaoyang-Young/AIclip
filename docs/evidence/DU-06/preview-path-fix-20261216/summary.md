# 持久preview深路径最小修复与收敛

## 固定对象

产品db0c88fd4ae0fd988d252dbf4a70a87c9daf0fde。相对4b5a8b5生产仅server/preview.py导入既有io_path并在恢复目录mkdir前适配；无Schema/API/前端/权限/算法修改。新增一项正式深普通data_dir>=340且含quote/bracket/semicolon的preview API回归，真实正式导出→preview→解码/640×360 RGB→正式artifact/旧输出不变→缓存复用。

本分支从f12b7f5隔离建立，避免改写当时运行中的4b5a8b5累计测试源码。旧累计结果不冒称新产品全量：

- 4b5a8b5默认TEMP/TMP累计380 passed/3 skipped＋9 subtests、729.59s（wall731.684s），冻结证据503572e9a824ee7875d261af64f17e70ce3f294d。
- db0c88f由单点I/O修复、Developer定向与原Reviewer独立原反例/真实媒体复查支持，不重复全量矩阵。

## Developer实际结果与首红

- `first-red.log/xml`：测试自身误从job result读取download_url，KeyError；保留，非产品失败。
- 改用正式artifact_id URL后的`product-red-02.log/xml`：未修产品**1 failed，8.73s**，长root正式导出成功，但preview failed；原产品首红保留。
- 修复mkdir后`green-01.log/xml`：preview已成功，测试错误调用硬编码720p的帧读取helper导致reshape失败；另两项通过。保留此测试设置错误，未放宽像素阈值。
- 显式读取640×360 raw RGB后的`green-02.log/xml`：**3 passed，13.23s，1 warning**（新preview API、深transform命令文件、原preview restart/cancel/lease/旧输出保护）。

## 独立结论

独立R3证据abdb791419112e0dd689f6628c885f0b221281d8固定db0c88f：原R2 probe逐字节复用且原断言不变，在普通data_dir359字符真实API执行opacity+crop、preview640×360/60帧/2s完整解码、正式效果与无效果导出、真实RGB变化成功；新正式preview和原恢复控制**2 passed，12.06s**。静态审计preview.py其余路径均经既有适配服务，原High R06-INT-R2-F01在本次范围关闭，无新阻断。

结合R1/R2/R3固定来源，现有Windows本地工程范围可收敛，不等于整体DU06/HC或第三阶段完成。旧OBS01与proxy并发500未归因、Low SR-CALLER-01、旧持久孤儿不猜迁移、正式模型/服务器/UNC/POSIX/main2d94641/Firefox-WebKit/2h/HC限制全部保留。未删除原失败，未把继承web91/E2E22或380累计冒充新SHA新运行。
