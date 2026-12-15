# DU-03 真实 S2 两轮评估证据（Developer）

状态：**结构与持久状态通过；独立Reviewer确认事实质量不通过，阻断P3-AT013。当前S2计划不得批准/渲染；无S2 ASR或HC。**

## 真实运行与用量

正式React页面、API/Worker、DashScope `qwen3.8-omni-flash`，项目 `78a3cf71-9e2b-46ed-9e86-66b48ff9f631`。运行产品目标 `d7755ff`，证据HEAD `c74a3d9`。两轮goal、30秒target、prompt=null、Skill、mode及RenderOptions保持一致，仅追加03-pickup。

- 第一轮 `53210f068c2b4ce0be43bb735a84fd4e`：122.471秒、16238 total tokens；仅interview/venue。
- 第二轮 `8b5844a4e63d46d983c29cd43ae3eba6`：75.153秒、15671 total tokens；追加pickup后cached=false、provider_calls=1。
- 合计31909 total tokens；请求ID未持久化、实际费用未知。第二轮DashScope内部cached_tokens=7168，不是应用结果缓存命中。

## 已通过的结构断言

1. 前两Asset的ID和完整SHA-256在追加后逐字节不变；03-pickup使用新Asset ID `ee27579ebcbf435a965eaf5e39c72f07`，hash与冻结清单一致。
2. 第二轮asset_bindings明确 `video_03 -> 03-pickup`；新媒体触发miss，两个Provider调用均有started/completed和usage。
3. 第一轮等待批准被第二轮cancelled/superseded，只有第二轮当前等待；creation revision 1→2，对话和goal一致。
4. 第一轮明确没有抓取/搬运动态近景，action为补拍夹爪抓取/搬运圆盘特写，purpose为操作近景及同期声，fallback为video_02移动中景；没有虚构颁奖/名次结果。
5. 第二轮活动经过关联video_03操作近景，并保留无明确比赛结果的降级说明；Field 2 Queuing收尾与原片20秒帧一致。

## 未关闭问题

### REAL-S2-F1 高：补拍证据的物体/颜色描述与原片不符（Reviewer确认阻断）

第二轮活动经过写“机器人行驶并接触、搬运**黄色环与锥体**”。实际 `raw/source-frames/pickup-05.png`、`pickup-10.png`、`pickup-15.png` 显示红/蓝圆环、黄色目标底座/立柱和机器人，并未支持“黄色环与锥体”。实际操作近景存在，但具体可见事实描述不准确，不能直接签“不得把未拍内容写成真实素材证据”。需要后续修复/复跑，不修改冻结容差或假装通过。Reviewer已独立追加抽帧并确认为P3-AT013高严重度事实质量失败，详见 `review.md`；当前revision 2禁止批准/渲染。

### REAL-S2-F2 低：默认prompt来源标签不准确

两个Job的产品输入均prompt=null，但Core analysis_meta均 `prompt_source=custom`，因为服务端合成默认规则后以prompt_override传入。完整prompt hash、Job输入和缓存材料仍正确；该标签不能冒称用户自定义prompt。后续应区分server-preset与user-custom，可从持久输入恢复，无需为标签重跑模型。

## 原片抽帧

interview为军机前人物采访；venue为人群/场馆和较宽比赛视角，20秒可见机器人但不是抓取近景；pickup前段为机器人、红蓝圆环和黄色目标件的近景，20秒为Field 2 Queuing检查。抽帧是AI事实核对，不替代组员看片/听声。

详见 `review.md`（若已返回）和raw。HC-03未执行。
