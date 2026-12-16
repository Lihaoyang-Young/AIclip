# DU-08 D1 补充01：保护全集按新增效果实际重算

原D1中“新增playback_rate/z_order后50项”只计算了命令字段，漏计新Registry效果及跨表示保护，不能作为最终实现上限。按实际代码重新枚举：

- R031既有48项；
- `playback_rate`、`z_order`：2项；
- 静态效果：rotate 1、color 4、blur 1，共6项；
- 动态曲线：rotate.angle_deg、color.brightness，共2项；
- 静态/曲线等效覆盖：effective.rotate.angle_deg、effective.color.brightness，共2项。

因此DU08 `PROTECTED_PROPERTIES=60`，`MAX_AUTHORIZATION_GRANTS=1000*60=60000`。该数仍是容量上界，不是实际授权条数；每条冲突仍绑定精确Clip/property/old/new digest。`z_order`仅解释为目标Clip所属视频Track，非任意全局目标。测试已核对Literal与tuple集合完全一致，并验证受保护rotate曲线不能被Agent静态角度修改绕过。

此补充纠正Developer自己的D1算术，不放宽任何授权、效果或资源门槛；R031固定c09a311独立通过对象仍保持其48/48000契约，DU08属后续版本迁移。
