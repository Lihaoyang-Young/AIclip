# DU06 接管恢复 · Developer 工程交接

**不是 DU06/R06/HC06 通过。** 原现场只读保全后在新本地恢复分支工作；
未push、建PR、正式公网部署、读旧.env/Key/私有媒体、增加付费调用或操作DU09/10。
独立Reviewer由主会话安排，本会话未派子代理或恢复旧会话。

## 固定来源与工作区

- 当前产品候选：`c4460b32efe9f391e727fa4502aeac19ab5fe49b`。
- 恢复合并 `e56736d97a2e762af8569767d5fb4ef4e30d584d` 的双父是原DU06
  `f2f187056889ee8fed1e712dd99b5c668bb487fd` 与DU05 R1修复
  `5fbdd26774ea6bf8f42df3e1059464762c1ad30e`。
- c4460b3在保存本地证据后进一步合入主会话给出的归档
  `4180285ed15f71de72684827aa22ce0e1317ad76`（产品b8a51fd）。
  F01历史源坐标投影候选已整合，独立R2尚无通过结论，不代签High关闭。
- 新目录：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-recovery-du06-20261216`；
  分支：`feat/phase3-du06-recovery-20261216`。所有后续写入只在这里。
- 原始独立精确字节快照在同级 `AIclip-recovery-evidence-du06-20261216/files/`。
  [source-manifest](source-manifest.json)记录142个显式变化路径的前后/快照SHA256及长度，
  读取期间全部一致，stable=true；HEAD/status/index与普通/cached/combined/HEAD diff见raw。
  仅复制清单内变化，未复制.git、依赖、runtime、输出、.env或秘密。
  六个原merge冲突按两侧语义核对并stage，没有整文件ours/theirs。

## 实现与继承边界

完整DU06定义继续以 [原契约](../implementation/contract.md)为准：
Registry du06.1；硬切/渐明/渐暗/淡黑/溶解；scale/position/opacity/crop八属性、
volume逐样本左右声道曲线、linear/hold/smoothstep与裁切子域；
统一GUI/Agent命令、明确重叠与下游位移、提交前预检、低清持久Job与正式Artifact隔离。
5s红+6s蓝/1s重叠仍10s，低清640×360与正式1280×720各300帧，成片FFmpeg权威。

本次恢复补强：

- 保留E1项目CAS/幂等优先、E2 loop独立duration、E5待批原子lease/cancel/ref/revision fencing。
- E7仍显式`Database.read_snapshot()`/WorkspaceReader/前端有界同步；
  同一快照完整返回`effect_registry`与独立`preview_artifacts`，不混入正式last_success。
  新测试把真实preview发布穿插在读事务中，旧queued/无Artifact与新succeeded/有Artifact不能混搭。
  GUI属性面板优先使用工作区Registry，预览仍独立轮询并做项目/id/revision fencing。
- E8由全部41个受保护属性重算grants上限41000；Schema/端点413/生成类型/精确集合回归同步。
  不扩大为通配授权、不减少50命令上限，exact scope、旧/新摘要/候选绑定和单次消费保持。
- 原DU06 E2E失败先原样复现，再显式走`visual_opacity_policy`逐字段批准；
  精确断言未批准不推进、唯一冲突、一次消费后r5及单次undo。没有移除保护或加timeout。
- 导航首个workspace前的enabled窗口由确定性红→绿定位，最终最小修复保持初始化全程disabled；
  20次重复实测通过。早先无效排队尝试及全部首失败保留。
- DU04/DU06浏览器用例先等待实际GUI编辑确认，再冻结导出/undo期望，
  原revision/hash/300帧/色卡/字幕/PCM断言不放宽。
- F01新增源字幕/覆盖按每历史实例投影，缺覆盖pending显式恢复，手写/删除undo保留；
  三产品文件与14新测试按 [整合记录](integration-4180285.md)接入。
  [跨集成投影样例](samples/du06-f01-projection.json)精确比较非字幕轨/effects/keyframes/
  保护/转场不变并核对两条cue源→输出映射；这是纯投影检查，不另算真实媒体或独立审查。

## 本轮实际累计结果

所有最终命令元数据记录同一c4460b3、cwd、UTC起止、exit，原输出不覆盖。

| 检查 | 实际结果 | 原始证据 |
| --- | --- | --- |
| DU05 review、新历史映射与全部DU06定向 | **67 passed / 1 warning，258.01s** | raw/targeted-f01-integrated.txt、XML、meta.json |
| 根全量（合入418后） | **295 passed / 9 subtests / 1 warning，655.32s**；无skip | raw/root-f01-integrated.txt、XML、meta.json |
| web typecheck / 单元 / build | **16文件91 tests通过**；check墙钟56.82s | raw/web-check-f01-integrated.* |
| 官方全量Chromium E2E | **21 passed（3.7m）** | raw/e2e-full-f01-integrated.* |
| 导航额外重复 | **20 passed（1.9m）**，对应未改变的导航代码 | raw/e2e-navigation-twenty.* |
| OpenAPI | 29 paths与实际app一致 | raw/openapi-check-f01-integrated.* |
| 生成TS | 与实际契约重新生成结果**精确字节相同**，144579 bytes | raw/generated-match.json（SHA256 777a0c3d…） |
| 文档 | 本轮活动链接检查通过；最终归档后再校验 | raw/docs-check-f01-integrated.* |
| E2E服务隔离 | 15673/18602/19691先检查空闲，禁止复用，结束监听false；默认端口不变 | raw/e2e-f01-integrated-listeners.json |

这不是CI结果。正式付费Qwen/ASR、目标服务器、Firefox/WebKit、人工听看和创作质量未测；
loopback HTTP不替代正式模型验收，费用未知不填0。Python沿用原锁定3.13.14，
新cwd用Node24.22.1实际npm ci；没有安装新venv。实际包版本见raw/runtime-packages.json。

## 不掩盖的失败与限制

[failures](failures.md)与原raw记录包含：宿主中止、字段缺失红测、自写hook KeyError、
原保护批准E2E失败、后续GUI确认竞态、导航首败及无效尝试，均未删除或放宽。

特别注意：合入418前最后一次`root-frozen`是**280 passed / 1 failed / 9 subtests**，
失败为DU04代理损坏缓存四并发中一次500；不是全绿。仅开启TestClient exception的单独诊断
1 passed不能关闭该问题，也没有证据认定一定是长路径。更早一次281+9根全绿不覆盖后来的红。
此类storage/database/proxy共享问题由主会话另线定位，本分支未为这些失败改动相关实现；
database.py仅继承并保留5fbdd26已授权的E7显式读快照增量，未抢修长路径。
主会话c7a01仍是部分长路径候选，本轮未整合；默认较短tmp_path通过不证明已修复长路径。

最新同一c4460b3根/定向/web/E2E均已完成并通过，但以上观察到的共享500仍单列交接，
不能靠一次重跑或短路径关闭。独立R2/R06、HC04–08仍未通过。
后续只在收到主会话新的固定修复SHA/Reviewer发现后语义整合并重跑受影响累计，
不得覆盖Registry/preview/E8扩展，不操作待审worktree，不把候选归档当作验收。

## 产物与复核入口

- [D1/恢复清单](plan.md)、[418整合](integration-4180285.md)、
  [独立审查状态](review.md)、[Human状态](human.md)。
- `samples/f01-integrated-ir-media.json`：完整IR/720p与360p probe/RGB/PCM/媒体hash与本地路径；
  `screenshots/du06-f01-integrated.png`为当前成功GUI截图。
- `first-failure-artifacts.json` / `later-failure-artifacts.json`与short-path截图保留首败；
  原Playwright trace与合成媒体目录本地保留，不复制私有媒体或提交大二进制。
- 默认累计测试使用独立pytest tmp_path；真实合成成片在本目录记录的
  `outputs/recovery-du06-20261216/`下。正式入口启动方式见README，自动化后不留下冒充正式服务的临时账号/Provider。
