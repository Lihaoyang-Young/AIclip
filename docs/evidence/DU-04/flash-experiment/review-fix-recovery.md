# R04-R1-F01/F06 Developer 修复

目标：独立Reviewer对`4f767a3`提出的R1阻断与错误契约问题；本报告不是独立复审结论。

## F01：取消/冲突后仍能恢复旧字幕

新增显式`POST /api/projects/{id}/subtitle-recovery-jobs`。请求绑定当前`timeline_id`、`expected_revision`与新幂等键，服务端复核项目归属、CSRF、旧计划开剪批准、pending状态与当前IR。新任务冻结当前IR，不重放旧任务的陈旧输入，也不改变原批准重放的幂等性。活动输入去重与同键重放返回200，新任务202。

恢复时保留已有手改字幕和其他轨，新增识别字幕后CAS保存正式新revision，再创建冻结IR渲染。旧失败/取消任务与旧成片均保留；旧输入失败不会再覆盖新任务指针。字幕提交事务内额外检查当前lease/fencing与cancel_requested，避免取消/租约失效后发布。

界面提供“恢复旧计划字幕”，要求先确认开剪；不会自动发起识别。旧字幕未恢复前仍明确阻止直接导出，不以静默跳过原已请求字幕来解锁。

回归`tests/p3/test_du04_review_recovery.py`覆盖手改前/ASR中冲突、排队前/ASR中取消后重新恢复、已有手改字幕保留、重复请求/活动输入去重、恢复后真实FFmpeg导出与完整解码、CSRF/匿名/他人/未批准/陈旧revision拒绝。原有“提交后中断重试不再次ASR”仍在`test_du04_legacy_subtitles.py`。

首轮实际运行（10项）通过，见[review-fix-recovery-first.txt](review-fix-recovery-first.txt)。修复前失败来自独立Reviewer原始探针与[原R1报告](review-r1-backend.md)，未改写这些记录。

## F06：实际错误响应与OpenAPI一致

新增`TimelineErrorResponse`：保留严格错误字段，`current_revision`可选（版本冲突携带，锁/幂等等错误未必有版本）。Timeline读取/命令/导出/字幕恢复统一声明此409与413错误；未将非版本冲突伪造为某个revision。机器契约与生成前端类型同步；精确路由集合新增字幕恢复路由，未改成包含性断言。

回归直接用对应Pydantic模型验证实际幂等409、陈旧版本409、资源413，并核对OpenAPI中的响应模型和声明；原始错误门槛不放宽。

## 边界

本轮ASR仅loopback受控测试，未调用付费模型。实际Provider费用未知。仍需全部累计回归及同一独立Reviewer复审，不能据Developer报告进入HC-04。
