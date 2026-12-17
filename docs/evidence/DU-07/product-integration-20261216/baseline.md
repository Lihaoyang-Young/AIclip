# DU07产品接入基线

基线产品cfb3862c000ad0f7c0c0931194342e404eefa060：从DU06证据4222cb6（产品db0c88f）合入DSP证据171c9ad（产品163a503），无生产文件冲突，仅ROADMAP/RTM历史状态冲突，保留当前DU06说明与原DSP失败证据链接。

实际git diff逐字节核对：现有core/Timeline/renderer/preview/recovery/subtitles/web/contracts与DU06父提交一致；audio_dsp/audio_dsp_mux及4份DSP正式测试与163a503一致。新增生产代码仅DSP两个模块，未自动开启归一化或修改现有渲染行为。

独立模块证据e7a65879d2cdb27fadd1dcd18450013336f66761：245过2skip，684.12s，R004/R005/R006/E001关闭，R001～003指定反例未回退；范围仅模块、同Windows登录会话，不签跨会话服务部署/完整产品/AT/HC。未再次跑245项。

本集成冒烟`baseline-smoke-01.log/xml`：DSP helpers6＋DU06深preview1＋深crop/opacity1，**8 passed，10.11s**，同默认TEMP/TMP，真实FFmpeg。不是完整DU07回归。

后续按tasks/DU-07既定范围最短纵向推进R030（淡入淡出/交叉淡化/J-L独立音画）及R031（音乐对白避让/归一化及保护/用户授权），不得仅以DSP模块字段宣称已实现。复用统一命令/Registry/undo/保护/预览/Artifact，不建第二条编辑或发布路径。main2d94641尚未合入，DU09现场不碰。
