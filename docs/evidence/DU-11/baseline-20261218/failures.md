# DU11 首败与修复记录

## 后端测试先行首红

- `first-red.log`：首次收集 `tests/p3/test_du11.py`，因`server.generation_provider`尚不存在而失败（1 collection error）。随后才实现Provider/Service。
- `implementation-first-red.log`：首版实现实测 **3 failed / 3 passed**。失败分别是测试幂等键长度不符合Schema、建议任务误拆JobService二元返回值、候选Asset SQL占位数量不符。修正测试夹具拼写、服务返回接线和SQL后，不放宽产品断言；DU11随后9项通过。

## 浏览器环境首败

1. 首个E2E启动使用系统Python，API在`max_body_size`现有扩展处退出。原始API trace见`raw/e2e-api-system-python-first.log`；改用项目锁定`.venv`，不修改产品绕过。
2. 第二次API已正常启动，但健康检查等待自定义端口，而旧runner硬编码18002/15173。原始日志见`raw/e2e-api-port-mismatch-second.log`；runner改为读取与global-setup相同的端口环境变量。
3. 首轮带候选操作视口断言的运行失败：`采用并插入当前Timeline`的viewport ratio为0。调试实测其bounding top为605.47、工作区可视底约594，确认被内部滚动容器裁切。没有删除断言或添加测试代滚；产品改为自动定位审核操作区，调整候选次序后同一断言通过。后续重跑覆盖了Playwright同路径失败trace，故此处保留实测数值与失败原因，不声称保留已不存在的原始trace。

## 累计回归首败

- 受影响后端首轮 **2 failed / 62 passed**：封闭OpenAPI路由集合未登记DU11新增端点；并发测试在与完整Web构建并行的高负载下观察到analysis最大值1。路由集合显式补全新API后通过；并发用例在不改断言的情况下隔离复跑通过。
- 完整Web首轮 **2 failed / 135 passed**：旧测试环境未实现新生成GET端点，新增面板因此产生alert。补齐App/WorkspacePage测试契约夹具后，原“无alert”断言不变，完整Web 23文件/137测试通过。

## 全仓首次超时

首次全仓命令在600秒被监视器SIGTERM，约46%，且横跨开发编辑，不作为固定候选结论。原输出保留为`pytest-full-initial-timeout.log`。固定`c71f46c`、停止产品编辑后的完整复跑为775 passed/3 skipped/0 failed，897.62s；该超时不计入产品失败，也不被删除。

以上失败不视为产品正式验收；最终状态以对应后续原始日志和独立Reviewer为准。
