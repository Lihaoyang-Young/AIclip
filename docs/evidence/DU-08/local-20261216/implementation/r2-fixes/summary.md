# DU-08 R2修复证据：SPEED01 / AGENT01 / BOUND01

状态：Developer修复与本地累计完成，待原Reviewer R2；不自行签DU08/AT032～034/HC08。

## 固定对象

- 原退修产品/测试`46646c2`、证据`31dbaa4`；独立Review `c322bfbba7ee512c8fcb730b84aeca463578a261`。
- **R2固定产品/正式测试：`12f8dddc0dd4ec5a90b9524035762518ee0f7561`**。
- 仅修改`server/timeline.py`、`server/timeline_models.py`和`tests/p3/test_du08.py`；未改前端、OpenAPI、DSP两模块/4正式tests、原Reviewer证据或旧失败。

## 原反例与修复

1. **SPEED01**：在原代码原样复跑Reviewer `current_then_linked`等3反例，`first-red-reviewer-01.log/xml`为**3 failed/6.36s**；音频fade 1s/1s被错改为2s/2s。修复为循环内保存每个`item.playback_rate`，按对象自身old→new调用`retime_effects`，不再统一使用入口视频旧速率。
2. **AGENT01**：同一首红中Job `failed/internal_error`。`_clip_field("playback_rate")`现在返回`model_dump(mode="json")`，冲突old/new和digest均JSON-safe。新增真实loopback Agent回归：waiting_approval、精确duration_us+playback_rate冲突、old/new字典、少grant 409、正确grant单次批准、音频自身fade不变。
3. **BOUND01**：范围校验改为`4*num >= den and num <= 4*den`整数比较；精确4和0.25接受，大整数±1越界拒绝。

`reviewer-green-02.log/xml`：原3反例未修改，修复后**3 passed/5.19s**；原始records分别保存在first-red-records与reviewer-green-records。

## 正式回归

- `formal-new-01.log/xml`：新增2项**passed/4.24s**：
  - current 2x造成视频/音频分歧后linked 1x，音频fade与volume关键帧保持自身时钟；
  - 受保护playback_rate的Agent精确审批/错误scope/单次提交；
  - 另有精确有理数边界测试。
- `cumulative-final-107.log/xml`：同一DU04～08受影响套件，**107 passed/383.16s**（原105＋新增2），无skip；R03122/R0305和DU05授权累计在内。
- `e2e-du08-final.log`：官方DU08 Chromium/Worker/FFmpeg **1 passed/38.8s**，新合成preview/final仍105帧/168000样本，V2行高与导出下载通过。
- 本轮未改web/OpenAPI，前端107与先前E2E5为上一固定候选历史证据；未冒称本轮重新执行。独立Reviewer R2需自行决定必要复跑。

## 保留边界

未跑全仓根、DSP245、其它E2E、真实2h/盘满、服务器/POSIX/UNC、真实Provider/ASR或人类听感/HC08。原Review通过的五转场、全部预设、透明多层、媒体/GUI结论仍需Reviewer结合修复diff确认；本Developer绿不替代独立R2。
