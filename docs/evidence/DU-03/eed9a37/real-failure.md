# DU-03 首次真实 Provider 失败与修复

状态：**首次真实 Qwen 请求已执行并被契约拒绝；修复及离线复审工具已完成，真实 S1/S2/ASR 尚未通过。**

## 运行边界

- 第一次页面驱动 `s1-20261215-01` 仅完成注册、项目和三素材上传/hash/Range；Playwright 的协作模式标签定位失败，未创建 Job、未调用模型。原始日志 `raw/s1-attempt-01-console.log`。
- 第二次 `s1-20261215-02` 产品代码为 `c888fc9d5382156acdf7c64b08b88950ab5661e5`，使用真实 Chromium 页面、正式 API/Worker 和冻结 S1 三素材。上传内容与既有清单的完整 SHA-256 一致。
- 实际 Job `8f48a9f5a7544c50af4836bdac08ce2d`；模型 `qwen3.8-omni-flash`；端点 `https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions`。未读取或记录 Key，无 loopback Provider。

## 真实结果

- `provider_started` 与 `provider_completed` 各一次；`analysis_meta.json` 实测 64.528 秒，prompt_source=custom，usage：prompt 10651、completion 4258、total 14909 tokens，其中 video 9606、audio 566、reasoning 3548。
- 请求ID未持久化，记为未知；实际费用未知，不能填0。原始用量 `raw/s1-real-analysis-meta.json`。
- 模型响应确实描述了 venue/match/result 画面，但 step.node 分别为 `venue_setup`、`match`、`result`，不是冻结 Skill 的 `开场交代`、`活动经过`、`结果或收尾`。`parse_creation` 合法拒绝，Job=failed/invalid_assessment，无计划、缓存、Artifact 或 ASR。响应原文与失败工作区在 raw。
- 这次内容不能作为通过的计划，也不能凭描述认定叙事质量通过。

## 修复

产品提交 `5fd55debedc3a743bc1a382db78e266649b01ea3`：完整保留 custom prompt，同时始终发送用户目标、合法节点枚举及“不得翻译或改写”。默认路径也保留 Skill 指引、目标和精确枚举。缓存材料使用同一完整 prompt，因此自然失效，无额外绕过。

新增测试先失败于实际 Provider payload 缺少目标/节点，再在修复后通过；原始失败 `raw/custom-prompt-regression-before-fix.txt`。全量154项+9子测试见 raw。随后 Reviewer 签署产品修复，但发现验收工具R3-F1～F3；工具修复目标为 `eed9a3789abd070bce601a58fe5d1ce207a5dc50`，见 `review-r3.md`、`fix-r3.md`。
