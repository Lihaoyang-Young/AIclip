# PR22 累计OpenAPI契约修复

来源：[审核评论](https://github.com/Lihaoyang-Young/AIclip/pull/22#issuecomment-7736901285)。修复基线为PR头提交 `3552927f79c9bdc784e3f11c5f3756f539c59f12`。

## 复现与原因

[原CI运行](https://github.com/Lihaoyang-Young/AIclip/actions/runs/49552262593)实际为193通过、1失败，失败位置是 tests/p3/test_du02.py 的 test_openapi_exposes_du03_asset_routes_and_unknown_api_error_shape。Developer在本地锁依赖环境重现同一断言失败，输出见 raw/before.log。

测试仍对DU03的19条API路由做精确集合相等断言；DU09合法新增 `/api/projects/{project_id}/plans` 和 `/api/projects/{project_id}/plan-commands` 后，旧预期没有同步。这是累计测试契约遗漏，不归因于Python版本，也不以先前局部通过代替完整CI。

## 改动

- 在原测试的明确闭集预期中增加两个DU09端点，仍使用精确集合相等；没有删除或跳过用例，没有改为允许任意新增端点的子集断言。
- 保留全部19条旧路由、固定版本断言、401/404/422及其错误响应体断言。
- 新增两个端点GET/POST方法、规划响应、命令请求与成功响应、规划409冲突模型的精确引用检查，并核对声明的错误状态。
- 不修改产品API、Schema、依赖锁或前端实现。

## 本地验证

1. 修改前复现：同一用例失败，仅多出上述两个路径（raw/before.log）。
2. 修改后目标用例 + 全部35项DU09：36通过（raw/targeted.log/xml）。Python3.12.14与锁定依赖；因工具沙箱socketpair限制，使用此前仅更改测试事件循环唤醒方式的内存ASGI运行器，没有真实模型调用。
3. `.venv/Scripts/python.exe scripts/export_openapi.py --check`：21条路径一致。
4. `npm --prefix web run generate:api` 后 `git diff --exit-code -- contracts/openapi.json web/src/api/generated.ts`：无漂移。
5. `git diff --check`：通过。

完整远端CI须针对固定修复HEAD重新运行：pytest、OpenAPI、历史/映射/链接、类型生成漂移、前端检查及全部浏览器E2E。最新结论以本PR该HEAD的Actions结果为准，不将本地36项写成完整累计通过。HC-09仍等待另一位人类，PR保持Draft，未授权合并。
