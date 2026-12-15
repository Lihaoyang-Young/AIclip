# DU-03 S2 默认评估 prompt v3（真实重跑前冻结）

冻结时间：2026-12-15 15:03（本机）；产品代码 `fabada632118f307f397fa35af488212cad5e12b`。本登记发生在任何v3真实输出之前。v1/v2失败均保留，验收门槛不变。

## 不变项

S2公开素材、顺序/hash、goal、30秒、prompt=null、campus Skill 1.0、collaborative、RenderOptions、模型 `qwen3.8-omni-flash`、Schema和两轮流程全部不变。只给服务端默认prompt追加规则；S1自定义prompt分支/hash不变。

## v3完整身份

- 版本：`du03-default-assessment-grounding-v3`
- 完整prompt与Skill快照：`raw/prompt-v3-frozen.json`
- UTF-8完整SHA-256：`9787f3f0e4bb62412605da486232314d9a7e8e43758c1926bea85b0624590679`
- Core短hash应为 `9787f3f0e4bb6241`，来源仍须 `preset`。
- S1自定义完整SHA-256仍为 `548a494a1a996766a5a1647efbffce1daf93cd26e858fca04d4a12f4f7cc32f7`。

v2完整文本后继续追加：

```text
无论节点是纯缺口还是同时含可用素材的混合节点，只要存在缺口，action必须只写该缺口所需的补拍动作，purpose必须只写该补拍用途，fallback写现有素材的降级用法；source_ids和evidence可描述可用素材，但不得把已有画面的动作或用途填进补拍action或purpose。证据时间区间应按实际镜头切换收紧，宁可缩短也不跨入不支持该描述的相邻镜头。物体形状无法确认时只写可见颜色加物体等中性词，不列举圆盘或锥体等猜测；排队区不得推断为赛前或赛后，人物身份只采用明确字幕等直接证据。
```

## 验收要求不变且更明确

第一轮即使有可用场馆素材，只要抓取/搬运仍缺失，就必须把该补拍动作和用途写入action/purpose，fallback写现有素材降级；source_ids/evidence可保留现有可用素材。第二轮同样适用，新增素材不自动关闭缺口。继续核对物体/动作/人物/声音、真实镜头边界、30秒算术和无结果诚实降级。

不得随机重抽v2，不得以v2事实通过抵消结构失败。v3须在新项目/目录完整重跑两轮并独立审查，通过后才可进入HC准备。
