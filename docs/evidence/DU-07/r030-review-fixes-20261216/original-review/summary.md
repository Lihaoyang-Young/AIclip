# DU-07 R030 产品切片独立复核摘要

**结论：退修，不签 R030 产品切片；不签完整 DU07/R031/AT030/AT031/HC07。**

- 待审证据 HEAD：`57834c2a88e766c828a10d76cfea049188175a37`
- 固定产品/正式测试：`b795f981b4bfaabf66132a4c2a4c0d72882c16c1`（证据HEAD到产品diff空；DSP2模块+4正式tests相对基线5f58158零差异，未重跑DSP245）
- 新隔离 reviewer worktree：`AIclip-du07-r030-review-20261216`，分支 `review/phase3-du07-r030-20261216`
- 实际执行：后端受影响定向 **66 passed，158.81s**；Web **17 files / 95 tests passed + typecheck/build**；官方真实 **E2E 1 passed，34.2s（test10.5s）**；自有独立测试最终 `independent-04` **2 passed / 1 failed，14.94s**（前次脚本/帧量化预期错误与全部首失败保留）；OpenAPI29/docs通过。真实 FFmpeg 五秒产物独立审计见 P001。

## 阻断与发现

| ID | 严重度 | 结论 |
| --- | --- | --- |
| R030-P001 | High / 阻断 | 真实官方E2E的preview/export有一份AAC原始解码少239样本：Developer原证据preview239761/final240000，本Reviewer独立E2E反转preview240000/final239761。两次容器均5.000000s/150帧/audio duration_ts240000，异常包第211处PTS 215040→216303差1263、末包discard_padding879而非640。官方E2E允许≤1024差且只比公共前缀、跨淡化测试允许≥192000-2048，掩盖精确样本/连续性缺陷。本例缺段位于静音尾，未夸称可听丢词；但非确定性违反D1精确样本并会在音频延续到该处时有缺口风险。 |
| R030-P002 | Medium | `/api/effects` 仍声明fade_in/fade_out `preview:"immediate"`、`renderer:"ffmpeg-du06"`、仅`test_du06.py`；前端将audio fade标为近似/“渲染预览”。已有API声明与产品实际行为不一致，独立GET实测。 |
| R030-P003 | Low / UI边界 | GUI淡入淡出按钮按片段首尾锚定；外部API已有非边界start_us fade时，UI只显示时长，未改值点击保存也会静默把start重新锚定到首/尾。D1明确GUI首尾语义，不单独阻断，但需说明或保留原start。静态复算。 |

其余核心通过：真实fade×关键帧、loop/静音/混采/过载、DU04/05/06保护/预览回归；自有不等长立体声交叉淡化0.75s线性权重/接缝/尾段/独立字幕实测通过；深普通data root365字符 crop/opacity/fade 预览/导出均精确96000样本通过；stale409/越权404/坏批次回滚通过；官方GUI真实上传→J/L→fade→已有重叠交叉淡化→低清预览/导出/撤销流程通过。未启用R031归一化/ducking产品接入。

未运行：人耳听感、HC、真实Qwen/ASR、全仓/22全E2E、main2d94641、POSIX/UNC/服务器、2h、播放器/硬件全兼容；仅loopback工程测试与合成媒体。完整定位/复现/影响/修复要求见 [report.md](report.md)。
