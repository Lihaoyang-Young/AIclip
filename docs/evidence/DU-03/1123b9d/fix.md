# DU-03 prompt v6 修复记录

目标产品 `1123b9d4f60283627730a9dde4320b90731c4e45`；仅默认prompt和测试断言变化。

v5真实失败根因：纯缺口source_ids=[]却携带非空evidence，被现有反虚构校验拒绝。v6明确evidence必须为空，缺口说明只能放action/purpose/fallback；混合节点evidence仍只写引用素材的实际内容。没有放宽解析器。

新增断言在v5实际失败于 `evidence必须为空`，raw保留。修复后定向4/4通过；全量159项+9子测试、0 skip，211.91秒；前端28/build通过。当前E2E见raw。独立预审已通过，见 `review.md`；真实v6需API/Worker重启。
