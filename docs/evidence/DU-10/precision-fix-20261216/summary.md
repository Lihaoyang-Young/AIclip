# DU10 篮球真实响应边界精度修复

2026-12-16，基线 HEAD c3551d6176f7ffb650727ac59db13c73c8974fdd 上的工作区增量；未提交或发布。

用户在普通终端运行的私有证据位于 `outputs/du10-real-20261216T133358Z/basketball/`。规划成功，两个工作目录均有真实模型响应及 usage。第二个候选 end_us=5047000，SQLite 原片范围终点为5046708，相差292微秒。直接用原始响应重放 `MatchingService._valid` 得到 matching_range_invalid/422；ServiceError 继承 RuntimeError，被匹配逻辑包装为 matching_provider_failed/502。这里的502来自本地校验，不是模型服务返回的HTTP502。较早规划阶段失败记录保留，不与本次混为一谈。

根因：请求中两个原片时长描述使用三位小数，5.046708秒被显示为5.047秒，缺少权威整数微秒上限。修改为六位小数，同时向匹配模型提供数据库中的精确 start_us/end_us 和唯一资产ID，明确禁止把终点四舍五入到毫秒。校验、事务、缓存和计费控制逻辑不变；不夹取越界结果、不自动重试、不改原始证据。

验证：三个新增回归覆盖请求的非零起点及微秒终点、匹配请求的权威区间、1微秒及292微秒越界仍拒绝。独立Reviewer运行三个新增测试，3 passed，无阻断发现，见 [review.md](review.md)。相关回归最终40 passed，含既有真实FFmpeg测试，见 [tests.log](tests.log)。

首次回归为38 passed、2 failed：旧提示词测试仍断言三位小数，已按新精度更新具体期望；系统临时目录中的真实渲染失败。使用仓库内专用临时目录复跑相同40项全部通过，未放宽断言或跳过测试；未确认系统临时目录失败的根因。

最终命令（项目 .venv，FFmpeg已加入PATH）：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_analyzer.py tests/p3/test_du10.py tests/p3/test_du10_acceptance_tools.py -q --basetemp outputs/du10-temp/precision-fix-20261216
```

本轮未调用真实模型；修复后的真实输出、动作完整性、总时长、成片及口播听审仍待验证。提示词修复不保证模型必然遵守约束，HC-10不签通过。用户可用原入口创建新目录重新复验，原失败证据保留。
