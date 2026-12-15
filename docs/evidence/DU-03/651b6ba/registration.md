# 注册人数上限移除与 v6 入口恢复

用户2026-12-15明确指令：“把最多10人这个限制去掉吧”。这是原R18人数部分的显式需求变更；其他SQLite、本地媒体、安全和并发要求不变。

## 实际触发

旧 `runtime/du03-real` 已有10个测试账号。v6首次运行注册返回429 `registration_limit_reached`，页面显示“注册人数已达10人上限”；未创建项目、未调用模型，原始日志/截图在 `raw/v6-registration-limit/`。

用户另提到测试账号“好像…可以清除”，但没有明确不可逆删除范围；本次没有删除账号、项目、媒体或数据库，也没有切换数据目录。

## 实现与契约

- 删除AuthService注册前count/quota检查和Settings.registration_limit字段。
- 保留同规范用户名检查+SQLite唯一索引，均在同一BEGIN IMMEDIATE；密码Argon2、会话/CSRF、退出撤销和认证失败节流不变。
- PRD R003改为“注册登录与并发唯一性”，AT003改为已有10账号时不同新用户可并发成功、同规范用户名仅一个成功；ARCHITECTURE/DEPLOYMENT/README/DU-02/DU-14同步。
- 原HC-02只证明旧契约，不冒充新行为已人审；HC-03仍待执行。

## 实测

新回归在旧代码已有10账号时两个新注册均429；修复后两个不同新用户均201、总数12，同名竞争仍201/409且仅1条。相关认证3项通过；全量159项+9子测试、0 skip，前端28/build、OpenAPI和文档检查通过。当前E2E及独立Review见本目录raw/review（完成后）。

独立Review已最终通过，RL-1/RL-2均关闭，见 `review.md`。API/Worker需加载651b6ba；v6 prompt代码1123b9d已包含于当前提交。无需清理或换目录。
