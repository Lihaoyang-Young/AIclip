# R2 early blocker notice — fixed 65f0d13 / product d7b6123

独立重跑正式42 + 新81 + 原Reviewer迁移31/2skip：154 passed / 2 skipped，567.04s。
仍不能签模块R2通过：新增独立21项出现7 failed / 14 passed，35.97s。

- **DSP-R004 High**：`audio_dsp.py:1464–1483` Windows workdir guard 用 OPEN_ALWAYS
  和 DELETE_ON_CLOSE 接管现有 `.audio.lock`。把一个真实1s合成源放在
  `workdir/.audio.lock` 后正常调用，返回 `media_unreadable`，源文件已被删除。
  旧普通文件同名亦在成功返回 target_met 后被删除。没有竞态/符号链接/提权。
- **DSP-R005 Medium**：`audio_dsp.py:2071–2096` resolver 只验证固定成员路径和字节数；
  错误/缺失 hash、samples=false、同尺寸损坏 WAV 均接受并返回文件对。
  不声称已存在产品API攻击入口，但不能视为坏引用/坏hash已验证。
- **DSP-R006 High**：`audio_dsp.py:2189–2194,2108,2147` 不检查 AAC逻辑hint与派生reference
  同名；合法 `output_aac_path=logical.wav.pair.json` 的旧文件在成功后被manifest覆盖，
  违反v2“logical hints never overwritten”。正在补真实可解码旧AAC复测。

原始值/断言在 extra-01.log/XML 与 extra-01-records；保留首红，不改产品或正式测试。
继续证据审计、反例复核与已知限制登记；完整结论在 report.md。
