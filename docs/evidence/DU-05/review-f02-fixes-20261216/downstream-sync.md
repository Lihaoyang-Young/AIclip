# DU06及下游同步（不是独立验收）

- 用户指定DU06候选 `c4460b32efe9f391e727fa4502aeac19ab5fe49b`。
- 只读核对其为最新固定DU06归档 `72871b1ec7750cfc270d4466b6a557a40cc5f694` 的祖先。
- 新建 `AIclip-recovery-du06-f02sync-20261216` /
  `fix/phase3-du06-f02sync-20261216`，从`72871b1`建立，未写原DU06/Reviewer现场。
- cherry-pick本轮固定产品 `98c22da57ee9c9a0b468cb256a5149ad5b48cf80`，
  整合产品SHA `7958e23e53672fbd93a7a61f956b35c96a6f05e8`，无冲突、工作区clean。
- 同步正式E2E取帧参数/可见revision校验修正`6812971b67794c55e6bf88ecc4ab6b7a8aeccc74`，
  **最终整合候选`977171fe142f1fe6587c655de1b442bd530bbabe`**，clean、未push。
- 在该新worktree实际运行原DU06全部5文件＋F01/F02恢复：
  **63 passed，1 warning，228.61s**，原始输出`du06-sync-targeted-final.log`。
  Python仍为原DU05绝对venv路径，运行时为全新短TEMP/TMP `f02-du06-sync-20261216-a`。
  该整合候选未重跑DU06完整root/web/E2E，不拿DU05完整结果冒充DU06实跑，
  不自签DU06 Review/HC或合并发布。
- 主会话应将这个新固定候选作为DU06后续Review/合入输入；其后继DU07/08不得仅合并旧`c4460`，
  必须保留本修复祖先/内容并重跑各自累计回归。现有DU07模块并未被冒称修改/验收。
- 所有本地分支均未push、未合并到主线、未对外部署。
