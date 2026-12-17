# DU10 complete-events 管线独立复核

2026-12-16（Asia/Shanghai）。Reviewer 为独立上下文的 `review_du10_precision`，目标是本地工作区的 `complete-events-v1` 增量；未修改产品代码、未读取密钥、未调用真实 Provider。此报告不签署 DU10 或 HC-10 通过。

## 审查范围

读取了 DU10 任务、AT039～042 及当前实现，审查 `server/matching_events.py`、`server/matching.py`、匹配模型、Core 观察请求、验收脚本、相关测试。静态检查了前端提示及 E2E Provider；本 Reviewer 未独立执行浏览器或 OpenAPI 生成。

已核对历史真实 `outputs/du10-real-20261216T134235Z/basketball/` 的六份模型响应和标注，确认其失败源于重复选用 b1、截断 b1 结果、遗漏 b3。该原始输出没有被本轮模型请求或标注反向修正。

## 发现与修复复核

- **RV10-EVENT-DEP-01（阻断，已关闭）**：完整解满足前置句，但清除歧义前置选择后仍保留依赖它的必拍句。独立离线复现：可选前置行有 `[0,100]`/`[0,150]` 两个同等候选，必拍后句 `[200,300]` 依赖 `[0,100]`；旧实现清空前置行却保留后句。最终实现按播放顺序清理失去上下文的自动选择，导出入口再次校验；精确复现测试通过。
- **Provider 缓存命中配置边界（已关闭）**：观察缓存命中不得使后续文字调用绕过关闭 loopback 或缺失密钥。最终实现每次真实文字调用前重新校验；关闭 loopback 后未执行文字调用的测试通过。
- **调用契约和计数（已关闭）**：文字请求显式指定 text modalities 和 usage；空观察跳过文字调用；补拍核对依据真实新资产/分镜轨迹，旧资产配对命中，不能强制空观察也产生文字费用。
- **依赖与不重复（已关闭）**：为有依赖的完整事件提供原生区间和含上下文的完整候选。全局分配可利用此前镜头已播放的依赖，也可为单独后句采用完整上下文；未知或不完整观察不会升级为 supported。

未发现最终目标实现中的剩余阻断问题。观察是否真实、动作阶段是否识别正确仍需真实媒体验收，不能由 Schema 或离线测试证明。

## 独立执行结果

命令（FFmpeg 工具目录加入当前进程 PATH）：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/p3/test_du10_events.py tests/p3/test_du10.py tests/p3/test_du10_acceptance_tools.py tests/test_analyzer.py -q --basetemp outputs/du10-review-events-final-temp
```

结果：**56 passed，1 warning，12.14s**。警告为现有 Starlette/httpx 弃用提示。包括真实 FFmpeg 导出、观察/配对缓存计数、语义编辑不重读视频、补拍只分析新资产、未知事件拒绝、区间边界、依赖、全局替代与并列、人工区间/缺口保护、冲突恢复和验收诊断。

对历史真实数据库以 SQLite `mode=ro` 读取，当前 `MatchingService.get` 返回 `stale=True`，确认旧目标驱动匹配不能作为新管线的新鲜结果使用。

中间累计运行曾出现一次 FFmpeg Job 未成功，随后该项单独运行和最终累计均通过；另一次中间运行与 Developer 正在更新依赖实现重叠，旧断言失败，最终已通过。中间结果保留在会话工具记录，不能将其写成从未失败。

## 尚未覆盖

本 Reviewer 未执行新版真实模型调用、校园/口播/篮球成片内容复核、口播听审、远端 CI 或 HC-10。独立结论仅为当前增量离线复核通过、可继续真实验收。
