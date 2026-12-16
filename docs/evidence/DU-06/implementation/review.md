# R06 独立审查交接

状态：**未执行，待另一个全新独立Reviewer**。本Developer没有派子代理，
不把自测或本文件当作Reviewer通过。HC06延期未通过。

基线：`9f4c1f95c8996d3285d3fb8b065046d1c3c476fd`；
目标产品提交由summary/最终交接填写。需要读取tasks/DU-06、R026～029、
AT026～029/G01～08、C04/05/06/08、UI_DESIGN、完整diff与原始产物，
不能只读Developer摘要。

重点复测：

- Schema/Registry能力与真实FFmpeg逐项一致；5+6-1=10，300帧，不能双扣。
- 所有动态属性、hold/smoothstep、trim子域、音量左右声道/mono保幅；
  protected static/curve/gain/fade/transition的间接物理覆盖及单次授权。
- GUI预检时间变化与实际位移，undo整批，权限/CSRF/CAS/幂等/原子失败。
- 真640×360持久预览，Registry/hash/revision配置失效，旧回包与旧租约
  fencing，不污染正式成片/当前Timeline，失败保留历史。
- 固定浏览器截图RGB与正式FFmpeg、中文字幕边界；实际听看媒体。
- 根pytest、web check、官方全量E2E及OpenAPI/文档；首失败日志不得忽略。

DU05 E1/E2/E5/E6/E7/E8由主会话另线修复，尚待提供固定SHA协调同步；
不要将其既知基线问题写成本DU已修好。正式付费Qwen/ASR验收未授权未测，
本地loopback仅工程路径验证。目标服务器、跨浏览器、听感/创作质量未验收。
