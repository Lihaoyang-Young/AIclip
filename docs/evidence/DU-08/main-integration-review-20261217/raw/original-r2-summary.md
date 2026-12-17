# DU08 R2 独立复查摘要

**结论：原 DU08-SPEED01/AGENT01（Medium）与 BOUND01（Low）全部关闭，无新阻断；签固定 DU08 工程范围（产品/正式测试 `12f8dddc0dd4ec5a90b9524035762518ee0f7561`，证据 HEAD `a047fbd0818cd525036271c9cc0486cef5c65605`）。不签 HC08/听感/真实 provider/服务器/第三阶段。**

- 原退修产品/证据 `46646c2`/`31dbaa4`；原 Review 证据 `c322bfbba7ee512c8fcb730b84aeca463578a261`（只读）。
- Reviewer 隔离树 `AIclip-du08-r2review-20261216` / 分支 `review/phase3-du08-r2-20261216`，从 `a047fbd` 新建；`12f8ddd..a047fbd` product/tests diff0；`46646c2..a047fbd` web/contracts diff0；DSP两模块+4正式tests相对`4683d90`零差异。

## 原发现关闭

| ID | 状态 | 独立证据关键值 |
| --- | --- | --- |
| DU08-SPEED01 Medium | **Closed** | 原反例3项中通过：current2x→linked1x 后 audio 1x/4s/fade1s 不变。独立扩展：video old2→new0.5倍率×4（fade2s, rotate times0/4/8s, values0/90/180, smoothstep保持）；audio old1→new0.5倍率×2（fade2s, volume times0/4/8s, values1/.5/1, interpolation保持）；源字幕按0.5x start1s/dur2s/source0.5–1.5s，独立字幕不动；current-only不改audio保护/效果。 |
| DU08-AGENT01 Medium | **Closed** | 原反例Job `waiting_approval`。独立扩展：精确冲突仅 `duration_us`(2m→4m) 与 `playback_rate`(old `{num:2,den:1}`→new `{num:1,den:1}`) 字典，digests实算一致；缺/少/多/错clip grants全部409且0文档/无revision变化；正确grant 201、Job succeeded、timeline rev4→5、project7→8、2授权+2消费、幂等重放200 created=false不再消费；audio effects完全不变；全部119 clip/global保护字段JSON-safe无异常；原保护/effective/z_order回归1 passed。 |
| DU08-BOUND01 Low | **Closed** | 原反例大整数>4/<0.25拒绝。扩展：模型接受精确4、1/4及10^20缩放精确边界/略内，拒绝±1越界/5/0.2；真实API 4x成功dur500000、1/4成功dur8000000，4个越界全部422且revision不变；Registry min/max仍0.25/4。 |

## 实际独立运行

| 检查 | 结果 |
| --- | --- |
| 原 R1 三反例（原文件SHA一致） | **3 passed，6.86s** |
| 新正式 2 项 | **2 passed，4.42s** |
| DU08 正式 8 项全量 | **8 passed，44.01s** |
| R030 strict 5 + R031 selected 5 | **10 passed，58.26s** |
| Reviewer R2 独立扩展3探针 | **3 passed，7.22s**（首跑extra-01为审计循环全局字段假设，保留后extra-02通过） |
| 原保护/effective/z_order回归 | **1 passed，13.40s** |
| 官方 DU08 E2E（15909/18909/19909，reuse=false） | **1 passed，38.9s（test15.0s）**；端口前后0 |
| 独立媒体/截图审计 | 通过；preview/final均105帧/3.5s、168000样本、166包、末discard960、全长PCM差0.0；preview SHA `eb0fdd4c...`/final `38129ca6...`；截图SHA `fd05300e...`已实际打开查看V1/V2相邻可见/顶栏渲染预览 |
| OpenAPI/docs | paths=31一致；54/62/14DU/1039链接通过 |
| Web/contracts | diff为空；**未重跑Web 107** |

## 未运行/限制

不签HC08/听感/真实Qwen/ASR/付费Provider/服务器/POSIX/UNC/跨账号/真实2h/盘满/断电/全播放器；未跑Web107、DSP245、正式DSP tests、全仓根、其它E2E。详见 [original R2 report](original-r2-report.md)。
