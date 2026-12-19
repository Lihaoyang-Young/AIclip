# DU11 受控辅助生成：D1/D2 与本地回归证据

状态：**D1、离线/loopback D2及本地D3累计已完成；独立Review待收口。真实Provider、真实费用、图生/首尾帧正式采用及HC11均未通过。** 本目录不宣称DU11完成。

## 固定对象

- main基线：`e61e4481f7ad60d029c9b9abdb65c8c3461e7f23`；其合并后CI `50264309757` SUCCESS。
- 文档交接：`57e08535685aa63477d9db6830662ded75fa19ae`。
- 工作分支：`feat/phase3-du11-local-20261218`；固定产品/测试/初版证据目标：`c71f46c4e312006ce648e78a50b97250aa168361`。后续文档与Reviewer证据提交另行登记，不回写该产品目标。
- 进入DU11的用户明确顺序例外及DU10遗留验收见[PR27/28核对](../../PR27_PR28_HANDOFF_20261218.md)。
- 所有媒体均为非隐私合成测试文件；未读取旧Key/`.env`，未发起付费Qwen/视频生成。

## 已实现真实路径

1. 项目级总开关和五种用途白名单，服务端策略CAS/幂等，Worker提交前复核。
2. 独立AI建议Job，通过既有Qwen兼容文本接口产生严格JSON建议；不提交视频生成。
3. 待批准请求指纹、单次授权消费与生成Job原子创建；auto模式不自动批准；重放不重复submit，重生成新建请求。
4. DashScope异步submit/query适配、provider task id与usage持久化、未知结果对账、取消/中断不自动重试。
5. 服务端限域/限额下载、非空/hash/FFprobe/尺寸/时长/完整解码校验，生成候选Asset及来源/许可未知标记。
6. 候选预览、舍弃、重生成和采用；采用走统一add_clip、项目/Timeline CAS、派生幂等键，普通撤销/编辑/正式导出可复用。
7. 真实素材、AI候选和当前Timeline中已采用AI画面的时长用量可见；未设未表决的比例门槛。
8. 主界面新候选自动进入可见位置；正式E2E对播放器和采用按钮均使用`toBeInViewport`，无测试代滚。

## 实际检查

| 检查 | 实测结果 | 证据 |
| --- | --- | --- |
| DU11后端 | **12 passed / 0 failed / 0 skipped**，13.93s | `commands.log`；首败另存 |
| 受影响后端首轮 | 2 failed / 62 passed；修复后两个失败项隔离2/2通过 | [失败记录](failures.md) |
| 完整Web check | **23 files / 137 tests passed**，typecheck和生产build通过 | `web-check-final.log` |
| DU11 Chromium/Worker/FFmpeg | 最终纵切片1/1通过；含提交计数、候选媒体、采用、两次导出和完整解码 | [媒体清单](media-manifest.json) |
| 受影响正式浏览器累计 | DU05/DU08/DU10/DU11 **4/4 passed**，36.7s | `e2e-affected-final.log` |
| 导出媒体 | H.264/yuv420p 1280×720，AAC 48k立体声，2.000000秒，54928 bytes | `media/du11-export.mp4` |
| OpenAPI | 46 paths；相对main旧36路径无删除/定义变化，新10路径；Asset仅新增provenance；securitySchemes不变 | `commands.log` |
| 文档 | 62需求、14 DU、1290活动链接通过 | `commands.log` |
| 全仓Python（固定c71f46c） | **775 passed / 3 skipped / 0 failed，9 subtests passed**，897.62s | `pytest-full.log`；skip原因见`storage-skip-reasons.log` |

## 媒体与截图检查

Developer实际打开并查看`du11-candidate.png`和`du11-generation-off.png`。候选截图中“AI生成候选、非实拍”、采用/重生成/舍弃和播放器同时可见；版本为3.0.0-du11。第二张显示AI Clip已进入视频/原声联动轨，关闭生成后的普通导出仍可用。MP4由真实FFmpeg完整解码，规格和SHA见[清单](media-manifest.json)。

## 保留失败

首次收集红、首版实现3红、API启动环境失败、runner端口失配、候选操作区视口失败及累计回归首败均登记于[failures](failures.md)。可用原始日志原样保留；被后续Playwright覆盖的trace明确注明，不声称仍存在。

## 未完成与阻塞

- 至少一个真实Provider的账号/区域/预算、实际request id、真实视频URL下载和实际账单未执行；loopback不算该通过。
- 图生视频/首尾帧需要受控参考传输；当前会提交前拒绝，不能将AT048标为完成。
- 真实2小时、服务器/POSIX/UNC、全播放器、Provider条款/许可未验证。
- 独立Reviewer尚未审查本实现；HC11未开放。不得push/PR/merge/部署，除非另有明确授权。
