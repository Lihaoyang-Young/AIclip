# PR #26 main整合、Linux AAC/CI修复与评论补漏

状态：固定整合/修复提交`1c0df21c80b3df4b16f8e601366e3b6bd4ca32df`完成本地全仓后端验证并获独立Review `9b1b9a815cfff0104b81bdb658cf07dc7699d81a`通过；远端首轮CI后端/前端通过、E2E 29过1文案失败，后续`0aad467f397cfa354056f5de8e1d8b761f4d94bb`已修并待R2/新远端CI。**HC07未通过，不合并main**。

## 固定对象与冲突

- 原PR #26 Head：`8e1c05981bd0bfa2fd01ea84c05d1ef503db0a0d`。
- 合入main：`9ec9e06550a63e1cf5b7ad19084db2c75706b890`（PR #25 merge，包含已合并DU05/06及DU09）。
- 普通merge提交：`eb645059cfbdd1dfd621b17cecbfaa08c6027273`，双亲原样保留；未rebase或重写原候选。
- 实际6个冲突：README、ROADMAP、RTM、OpenAPI、生成TS、WorkspacePage。文档保留main已验收事实并叠加DU07；OpenAPI/TS由真实合并应用重建（33 paths）；Workspace同时保留DU09规划页文案和DU07渲染预览判定。
- 修复提交：`1c0df21c80b3df4b16f8e601366e3b6bd4ca32df`。相对merge未改`server/audio_dsp.py`或`server/audio_dsp_mux.py`，不伪称修改DSP算法。

## 遗漏评论与原始失败

Reviewer公开评论：<https://github.com/Lihaoyang-Young/AIclip/pull/26#issuecomment-7790203017>，同时要求main冲突/完整CI与排查#27 Linux `aac_sample_count_mismatch`。原CI：<https://github.com/Lihaoyang-Young/AIclip/actions/runs/49847713637/job/153598144759>。

本地原`8e1c059`探针使用与CI一致的Ubuntu FFmpeg `8.0.1-3ubuntu2`：2秒/96000样本的自定义及原生M4A默认解码均96256，末包无discard。对照固定Linux `n9.1-53-gc00b149001`：两者均精确96000，首`skip_samples=1024`，末`discard_padding=256`。原始日志见`raw/aac-probe-ffmpeg-8.0.1.log`和`aac-probe-ffmpeg-9.1.log/json`。

CI因此固定构建：
`https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-12-16-13-58/ffmpeg-n9.1-53-gc00b149001-linux64-gpl-9.1.tar.xz`，SHA256 `940f44aa4b756eabbb9c0787b835dfb038ce8241d84d8f411495d9bda5a2fa23`（本地下载实算一致）。AAC精确断言没有放宽。

## 其它真实根因

1. Linux FFmpeg9.1下先跑DSP，AAC失败消失，但仍有**180 passed/12 failed/1 error**：Windows deny-delete/rename权限、`ctypes.WinDLL`、扩展路径/大小写别名假设，以及文档已声明的NTFS强制源写fence。首红`raw/linux-dsp-first.log/xml`保留。
2. 除NTFS专用fence两项在非Windows明确skip外，其余改为真实POSIX等价验证：非空目录/父目录权限产生实际rename错误、`SIGKILL`锁恢复、`/proc` RSS和POSIX别名；未用替身代替成功FFmpeg。
3. DU02 closed route set漏加2个归一化端点，已补齐而旧路由不删。
4. DU04 running-export gate未透传DU07新增kwargs，实际`TypeError`发生在gate前；现原样转发，15秒门槛及并发/保旧断言不变。

## 实测

| 检查 | 固定提交/环境 | 结果 |
| --- | --- | --- |
| Windows定向 | `1c0df21`工作树修复内容，Python3.13/当前新FFmpeg | **13 passed/22.64s**，含NTFS fence原断言、权限/锁、DU04 gate、路由 |
| Linux DSP+两项根因定向 | 同补丁，Ubuntu26.04 WSL，Python3.14.4，固定FFmpeg9.1 | **192 passed,2 skipped/175.81s**；两skip仅POSIX无NTFS强制源写fence |
| Linux全仓后端 | **`1c0df21`**，同固定FFmpeg | **620 passed,32 skipped/755.33s**，652 collected，0 failed/error |
| 前端 | merge `eb64505`，Windows | **21 files/124 tests passed**，typecheck/build通过 |
| 契约/文档 | merge/fix内容 | OpenAPI **33 paths**一致；54历史blob、62映射、14DU、1094链接通过；workflow YAML可解析 |

原始日志/XML在`raw/`；全仓32项skip逐项见`linux-root-skips.json`，其中DU07仅上述两项。Linux本地Python3.14.4与CI 3.13不同，远端CI结果另记，不能互相冒充。

## 保留限制

未以本地全仓代替GitHub完整CI/浏览器E2E；真实服务器、真实2h/盘满、UNC/跨账号、全播放器及真实人耳HC07未验。POSIX仍要求外部协调源写入，两项NTFS fence测试只在Windows执行，不宣称完整POSIX认证。旧PR的5条非阻断UI建议见[评论审计](comment-audit.md)，未在本轮暗改。
