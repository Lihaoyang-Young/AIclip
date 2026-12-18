# F02 Developer修复：独立复审尚未执行

基线 `4180285ed15f71de72684827aa22ce0e1317ad76`；
产品修复 `98c22da57ee9c9a0b468cb256a5149ad5b48cf80`；
最终产品/正式测试候选 **`6812971b67794c55e6bf88ecc4ab6b7a8aeccc74`**。
后二者间只修正新E2E的FFmpeg `0.2`时间参数、增加可见revision断言和成功截图，不改服务端。
工作区 `AIclip-recovery-du05-f02fix-20261216`，分支 `fix/phase3-du05-f02-20261216`。
原修复/Reviewer现场只读，无子代理、push、PR合并、部署、付费模型/旧Key/私有媒体。

新独立R2明确不通过：F01原六例通过，不代表E6/F01整体关闭；
F02 High、长根累计L01仍是原候选未关闭问题。[完整原R2](review-original.md)原样复制，
[F02原发现](finding-F02-original.md)、首红与所有中间失败均保留。

## D1与最小产品改动

[冻结D1](contract-d1.md)：新源cue实际创建且父视频为null组时，只规范化该视频及该cue
到专有新组；ID稳定派生并避让所有已用组。仅`server/timeline_recovery.py`新增14行，
不重新绑定旧A音频，不将所有null、同Asset或同源区间视作一组，不添加dict/Schema字段或DDL。
原F01历史投影、缺覆盖pending、手改/删除、undo/redo、不可变收据、授权失效、CAS、
原子回滚与旧成片路径保持原契约。已完成恢复的旧孤儿数据不被无证据猜测迁移。

## 最终实际运行（Developer，不是独立签核）

- 原脚本首红 `original-first-red.log`，exit1；保存`detached-first-red.json`/
  `independent-first-red.json`，原输出目录未覆盖。
- 强断言首红 `pytest-first-red.log`；修正测试自身陈旧revision请求后，
  `pytest-red-corrected-requests.log`实际5 failed/2 passed。未删断言。
- 首绿尝试 `pytest-green-1.log` 20 passed/1 failed：删除最后视频的导出422符合既有契约，
  因此新增独立保留视频以实际验证删除后黑场/非目标字幕/VTT，不放宽原映射或PCM断言。
- 新增最终9项 `pytest-green-2.log`：9 passed，68.25s。
- 此前平行定向控制台报告60 passed/263.35s，但抓取其副本时后续串行重跑已截断日志，
  `targeted-parallel-first.log`是空文件，不作为有效原始运行证据；此证据缺口如实保留。
- 原F02脚本 `f02-final.log`、`f02-final-2.log`保留自身重复runtime目录的FileExistsError；
  唯一新runtime后`f02-final-3.log`实际exit0，linked move VTT1～1.9s、linked删除无原cue。
  原F01六变体 `f01-final.log`实际exit0。
- `media-targeted-1.log`/`media-index.json`/`targeted-ir`：8份真实导出解码/时长/帧RGB/
  PCM/IR审计；测试中旧音频逐字段及0.1～0.8s PCM RMSE<0.0002、RMS>0.05均通过。
- npm ci/check通过（81 tests、typecheck/build），OpenAPI26 paths一致、生成TS字节一致。
- 完整根`pytest -q`使用独立短TEMP/TMP（未删/改测试/断言）：
  **264 passed＋9 subtests passed、1 warning，659.46s**，`root-default-1.log`。
  同一进程随后定向实际 **60 passed，232.83s**（`targeted-final-1.log`）；
  此最终串行日志完整；不以控制台数字冒充缺失的此前平行完整日志。
- 新正式F02 Chromium E2E第一次在取帧调用把`-ss .2`交给FFmpeg被拒绝，4项中3过1失败，
  `e2e-affected-1.log/json`和runtime失败产物保留；改为规范`0.2`，不放宽RGB/VTT/音频断言。
  第二次后台原生命令在4测试启动后exit1、未产出完整结果，原因未确定，
  `e2e-affected-2.log`及不完整产物另存，不当作通过。
- 前台等价`npx playwright test`真实重跑：受影响4项通过（1.8m，
  `e2e-affected-3.log/json`）；**官方完整20项通过、0 skip/0 flaky/0 unexpected，
  166.724s**（`e2e-full-final.log/json`）。无增加既有超时/重试、无修改产品前端。
  真实GUI执行恢复→linked移动→导出/VTT/整帧黑场→linked删除→undo/redo→重开，
  旧音频与另一视频实例保持；见[F02截图](f02-browser.png)、`f02-browser-states.json`。
- 根结束后才运行E2E，前后均检查15173/18002/19091无其他监听。
  `ports-before-affected*.json`/`ports-after-full-final.json`保留用户18004 PID32452，
  无杀陌生进程，未使用DU06 R1的15673/18602/19691。
- 最终`web-check-final.log`：13文件81 tests、typecheck、build通过；
  OpenAPI26 paths与生成TS字节一致，正式Schema/DDL/产品前端无改动。
- 根样例另外实际审计8份导出，`root-media-index.json`/`root-ir`与
  `media-root-final.log`含720p30 H264/AAC、完整解码、时长、帧RGB、PCM、输出hash；
  与定向8份媒体/IR及原F02脚本独立输出分开登记。
- 另写Developer三null实例独立实验`extra_pcm.py`（非Reviewer）：先真实导出基线，
  再linked移动/删除首实例；**7个无关Clip逐字段不变**，三音频窗口分别核对，
  两次导出的3个PCM RMSE均为**0.0**（预先冻结上限0.0002），RMS>0.05；
  0.2s黑场、1.2s蓝/2.2s绿、完整解码及ASR2次通过，见`extra-pcm.log/json`。
- Playwright报告的内嵌二进制已无损落盘为PNG/JSON文件，分享报告只改attachment body为文件路径，
  不改任何结果/失败/时长。原始字节报告另存本worktree `runtime/f02-byte-exact-reports`，
  原sha/计数及附件sha见`report-materialization.json`，不提交长Base64或视频二进制。

## 限制与交接

长路径原141 failed/114 passed＋9子测试仍未关闭，原日志保持在既有证据，
本轮不改storage/database/proxy，也不拿短路径绿色抵消该红。
R2由主会话另派独立Reviewer；HC04～08、正式Qwen/ASR、服务器/创作质量验收均未通过。
DU06已在新隔离候选实际同步本产品，详见[下游同步](downstream-sync.md)，不遗忘后继整合。
该候选977171f实际DU06全部文件＋F01/F02恢复63 passed；不冒称DU06全量或独立Review通过。
