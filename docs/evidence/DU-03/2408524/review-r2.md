# DU-03 独立 Reviewer R2 针对复查

目标：`2408524d876b5b23dcfcc65f97712d396bf6f4c8`；R1目标 `bc7ca84c40c612651ae60b1da8377e414ca59e66`。Reviewer仍为独立会话 `ses_d8aa6a497ffeFZPK39XnzctKXO`（官方Flash max）。

**结论：R2不签通过。** R1 F1～F6及F7原始新计划场景均独立关闭，但新增一个中等问题和一个低时序问题。真实Qwen/ASR和HC-03未执行，整体DU仍阻塞。

## 原发现关闭证据

- F1：custom marker进入真实Provider message；空白走默认规则，重复空白缓存命中且不新增调用。
- F2：same/fade/mode/fade+fine第二次selection均cached=true、provider_calls=0；真实goal变化仍正确miss并各新增调用。
- F3：完整项目两项批准、文档、Job、事件、缓存、媒体和Artifact在204后全部清理，源文件保留。
- F4：旧selection均cancelled/superseded，仅新selection waiting；但assessment存在R2-N1。
- F5：旧媒体/暂存清理，committed和recent保留；299秒宽限内保留、301秒清理。
- F6：真实6秒FFmpeg render执行中API取消，最终cancelled/任务已取消；旧ready/current及hash下载不变，无新半成品。
- F7：新creation/edit发布后旧批准均stale_plan，当前批准幂等200且不新增Job；替代评估pending窗口仍有R2-N2。

## 新发现

### R2-N1 中：旧waiting assessment未取代，A→B→A状态不一致

位置：`AnalysisService.create_assessment`只传selection/render supersede；`JobService.create`活跃input提前返回。

Reviewer实测：A waiting后提交并执行B，两个assessment同时waiting，当前为plan B；再以新key提交A，返回旧A `200 created=False`，但workspace goal/plan仍为B，conversation却记录A/B/A。旧等待任务污染活跃状态，回切目标未形成可识别的新当前版本。影响P3-R012/R014/R015。

修复要求：新assessment取代旧waiting assessment；A→B→A必须创建新的当前Job/计划（缓存可命中），旧A/B均为cancelled，当前plan/goal/Job一致。

### R2-N2 低：替代评估pending时旧批准仍落到idempotency_conflict

位置：`PlanService.approve` existing分支只核对仍保留的旧creation_plan_ref，未检查workflow_stage/current generation。

Reviewer实测：旧creation已批准，替代评估queued但未运行；重放旧批准得到409 idempotency_conflict而非stale_plan。安全目前仍依赖下游Job键碰撞。

修复要求：replacement assessment pending/running（workflow_stage=assess）时，既有批准也须在入队前明确stale_plan；新计划发布后的原F7路径保持。

## Reviewer实际运行

- 全量Python：**151 passed + 9 subtests，0 skip**，130.98秒，`raw/review-du03-r2-pytest.txt`。
- 前端：typecheck、28/28、build通过，`raw/review-du03-r2-web-check.txt`。
- 真实E2E：**12 passed**，32.6秒，`raw/review-du03-r2-e2e.txt`。
- 独立临时目录脚本覆盖F1～F7及两个新时序。媒体帧/FFT未在本轮重复手工测量，因为相关diff未变；完整媒体测试和真实E2E已重跑，F6另做真实取消。

## 阻塞

未读Key、未调用真实Qwen/ASR、未执行真实S1/S2、Firefox/WebKit或HC-03。Developer需回本DU修复N1/N2并再次针对固定提交复审；本记录不允许进入HC或宣布完成。
