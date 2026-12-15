# prompt v2 预运行独立审查（承接0c4aba7）

Reviewer：`ses_d8aa6a497ffeFZPK39XnzctKXO`。目标产品 `0c4aba7339dafe7d09367169be2a53963fc34ddb`、冻结文档 `86befe40517a9d166b33e73689ba8ae8a052371b`。未编辑/push、未读Key、未调用真实Provider。

**结论：代码和冻结v2可在API/Worker重启后进入真实S2；不提前签事实质量、DU或HC。**

Reviewer独立重建默认v2文本并得到完整SHA-256 `31b911a0a847fc18c57367fa0ce36b9105709b83583bcbc8adf2e02c07715637`，与冻结JSON/文档/artifacts一致；确认六类事实约束完整，默认cache key改变，自定义S1文本/hash和cache key不变，无外部Schema变化。

本地Provider独立实测：默认assessment=`preset`、自定义assessment=`custom`、即使自定义评估后的服务端selection也为`preset`；活跃同输入新键顺序重放无revision/对话/Provider新增，完成后同输入会新建缓存Job且0调用。Reviewer运行定向3项3 passed，缓存/选段6项6 passed，analyzer prompt 3项3 passed；未把Developer全量/E2E冒称为亲自运行。

## R4-RACE-1 低（随后由8eff7bc处理）

真正同时的首次两个不同新键仍可能在活跃Job出现前通过预检，产生 `[201,409]`；只有一个Job、0 Provider调用。非v2事实验收阻断，但建议同事务化。该发现由8eff7bc的原子事务修复和本目录review关闭，不隐藏遗留项。
