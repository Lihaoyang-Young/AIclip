# DU-03 0c66254 汇总

- v5第一轮真实调用完成但invalid_assessment，17022 tokens；未进入第二轮。
- 根因是纯缺口source_ids=[]却携带非空evidence，现有反虚构校验拒绝。
- v6仅明确纯缺口evidence为空，完整重跑；HC-03未执行。
