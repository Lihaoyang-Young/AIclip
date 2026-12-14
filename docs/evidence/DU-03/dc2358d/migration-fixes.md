# DU-03 迁移切片失败与修复

## 首次失败：测试夹具哈希被SQLite数值转换

- 命令：`python -m pytest tests/p3/test_du03.py tests/p3/test_du02.py::test_migration_checksum_future_version_partial_rollback_and_backup_failure -q`
- 实际：1 failed、1 passed。新增测试中断言预期64个 `a`，实际数据库为字符串 `0`。
- 根因：夹具SQL写 `'a' * 64`，SQLite按数值乘法处理，并非Python字符串重复。迁移本身保留了该错误输入。
- 修复：夹具改用Python完整hash常量和SQL参数绑定，原数据保留断言不变。

## 第二次失败：注入的DDL并非无效

- 实际：同一新增测试在 `pytest.raises(MigrationError)` 处报告 DID NOT RAISE。
- 根因：`ALTER TABLE ... ADD COLUMN mime_type TEXT INVALID` 被SQLite接受为自定义类型名，未触发预期故障。
- 修复：改成带明确语法错误的尾随逗号DDL。这样第一条ALTER成功、第二条实际失败，测试真实覆盖v2事务回滚。
- 最终：同一命令 **2 passed**，新增v1→v2数据/备份/回滚和既有迁移回归均通过。

以上为开发工具输出的如实摘要；最终全量原始日志另行保存。没有删除失败测试、放宽业务断言或修改v1 checksum。
