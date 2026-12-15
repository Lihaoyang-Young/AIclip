# DU06 Developer工程证据

状态：实现与D2/D3本地验证中，**不是验收完成**。R06待独立新Reviewer；
HC06延期未通过，正式Qwen/ASR验收缺授权仍阻塞；无push/PR/merge/公网。

基线 `9f4c1f95c8996d3285d3fb8b065046d1c3c476fd`，分支feat/phase3-du06，
继承DU05产品6e3ce79。初始dirty仅两份已完成环境安装日志，未重装依赖。
本次没有派子代理、没有指定DeepSeek、未读取旧.env/Key、不操作DU09。

## 实现

- `server/effects.py` Registry du06.1严格参数、单位/默认/动态能力；
  新命令/保护投影与授权枚举经同一TimelineService原子批次/CAS/undo/redo。
- 显式转场重叠、linked/all_downstream位移与只读预检；Clip局部曲线、
  smoothstep子域裁切；跨表示gain/opacity/transition保护。
- `server/preview.py`真正640×360持久FFmpeg Job/去重/缓存/权限/fencing；
  preview Artifact不冒充720p正式成片，不改last_success。
- GUI属性/预设/转场预检、两镜头可移除AI上下文、即时/近似/渲染标签，
  独立预览轮询与revision fencing；正式FFmpeg逐帧画面与逐样本音量。
- OpenAPI/生成TS与版本3.0.0-du06；旧IR v1与SQLite v2保留。

完整范围/参数与冻结门槛见[contract](contract.md)，实际累计结果见下列日志。
DU05六项共享问题等待主会话固定修复SHA，未在本DU抢修或宣称解决。

## 目前已记录实测（最终累计复跑仍在进行）

- `root-pytest-20261216-021250.log`：**267 passed / 9 subtests / 1 warning，
  524.88s**；含新增mono/stereo逐样本和完整DU06契约。该结果在主会话
  提供DU05修复候选之前完成，不能冒充合入修复后的累计结果。
- `web-check-20261216-021721.log`：13文件85 tests、typecheck/build通过；
  墙钟36.32s，Vitest11.52s。官方E2E最新扩展两镜芯片路径正在复跑。
- `du06-expanded-20261216-020542.log`：24 passed，71.84s；先前22 passed
  49.64s。真实所有转场、8个transform属性起中末、立体声逐样本曲线、
  两用户/CSRF/CAS/原子/授权、重启Worker/旧lease/缓存损坏均有断言。
- `web-check-20261216-015424.log`：typecheck、83 tests、build通过；
  后续新增UI/契约同步后继续累计复跑，不能拿本轮当最终结果。
- `e2e-full-20261216-020542.log`：官方全量21 passed，2.8m；
  DU06两条真实浏览器/loopback/FFmpeg纵向与RGB/中文字幕向量通过。
- 首次根全量`root-pytest-20261216-015424.log`：
  **249 passed/1 failed/9 subtests，510.28s**，唯一失败为精确OpenAPI路径
  集合尚未加入三个DU06新增路由；保留精确断言后同步集合，未放宽为包含判断。

## 首失败/修复链（不覆盖）

1. `pytest-first-20261216-013217.log`收集失败：新转场校验缩进，修正。
2. `pytest-20261216-013240.log`：10 passed/1 failed，965.63s；
   逐像素重复求嵌套geq曲线的720p导出过慢，终止本测试所属旧FFmpeg，
   未碰其他进程；改逐帧scale/overlay/sendcmd，不提高超时。
3. `web-typecheck-20261216-013909.log`首次TS失败：缺省曲线字段、Job
   unknown类型；同步生成类型调用后修复。
4. `media-20261216-014522.log`：5 passed/3 failed；无速率变化仍用atempo
   引入约1e-4的PCM误差。移除1倍atempo、静态volume双精度；保留原4e-5
   逐样本门槛，不改阈值。动态gain采用aeval，mono策略由后续向量追加。
5. `du06-all-20261216-014612.log`：PowerShell未展开pytest通配符，exit4。
   改显式文件名，不记作产品测试通过。
6. `du06-all-20261216-014623.log`为空、shell exit1；没有完整产物，
   **不计通过/不伪造耗时**。后续显式累计命令有完整日志。
7. `e2e-full-20261216-015634.log`：20 passed/1 failed，locator“转场”
   模糊匹配三个控件；改exact，不修改产品断言，原截图/trace存e2e-first-run。
8. `e2e-du06-20261216-020053.log`：1 passed/1 failed；测试误取音轨为
   streams[0]，改按codec_type选video后仍精确断言640×360/300帧；
   截图/trace存e2e-second-run。
9. `web-check-20261216-021250.log`：OpenAPI细化params Schema后生成TS
   union暴露动态索引错误；集中经parameter访问并继续检查，不撤销Schema。

## 范围映射与未测

R026/AT026：Registry+严格有效/无效契约；R027/AT027：逐种真FFmpeg/10s；
R028/AT028：8属性RGB/音量PCM/3插值/裁切；R029/AT029：真低清/缓存/
陈旧回包/浏览器RGB与中文字幕。G01～05/07为工程检查，具体结果以后续
最终日志为准；G06独立审查未执行、G08人类延期，不能写整体通过。

正式Qwen/ASR、目标服务器、Firefox/WebKit、真人听看/创作质量未测；
隔离loopback不替代模型验收。费用未知，不填0，不声称无依据加速。
本地真实媒体在outputs（不入库），JSON/hash/截图/命令在本目录。
