# 单服务器部署与运行维护

状态：方案未部署；CPU/内存/磁盘/GPU/OS/域名/预算待验证。实际命令、锁文件及服务定义由DU-01/14补齐并实跑。本包不含已验证的Docker或systemd配置，不宣称复制即能上线。

## 目标拓扑与基础设施

一台服务器运行反向代理/静态React、FastAPI、同机worker、SQLite和本地媒体目录。无需PostgreSQL、Redis、MinIO和微服务。外部Qwen/ASR/生成Provider通过服务端配置访问；无本地推理GPU必需承诺。
建议Linux LTS+进程服务管理，容器可选，须由实际服务器决定。DU07精确AAC路径还须登记并复测FFmpeg/FFprobe能力：CI固定`n9.1-53-gc00b149001`（Linux归档SHA256 `940f44aa4b756eabbb9c0787b835dfb038ce8241d84d8f411495d9bda5a2fa23`）；Ubuntu 8.0.1/8.1的默认解码尾部padding实测不符合精确断言。部署不得只改测试或跳过该项，且本文仍不代表已部署。SQLite文件必须在支持本地文件锁的持久盘，不能放网络共享盘。前端和API同源部署，反向代理HTTPS、上传与请求超时显式配置。

~~~text
runtime/
  releases/<commit>/       只读程序和前端静态产物
  shared/
    config/                私有环境配置，服务账户可读
    db/aiclip.db            受保护数据库（含可能的WAL/SHM）
    users/<uid>/projects/<pid>/
      assets/ analysis/ previews/ exports/ work/
    logs/
  backups/<timestamp>/     数据库一致性快照+媒体清单
~~~

目录名与用户ID不构成权限控制。所有预览/原片/成片下载经应用验证归属，可支持Range；禁止Nginx公开整个shared/users目录。

## 配置清单（待实际落地）

| 类别 | 必须登记 |
| --- | --- |
| 程序 | commit、Python/Node/包管理器、锁文件hash、前端build版本、FFmpeg/FFprobe版本与字体 |
| 网络 | 域名、TLS、监听地址、反向代理和可信代理、CORS同源、外部Provider域名白名单 |
| 身份 | 随机高熵会话、有效期、Secure/HttpOnly/SameSite Cookie、会话绑定CSRF、Argon2id参数；数据库不存原始会话/CSRF令牌 |
| DU-02本地/生产配置 | `AICLIP_DATA_DIR`指定SQLite与项目数据根；`AICLIP_SECURE_COOKIES`生产必须为true，仅显式本地开发可false；测试必须用隔离数据目录 |
| 存储 | 数据根、数据库位置、单文件与项目/用户配额、临时目录、最低剩余磁盘、保留期 |
| 资源 | render/proxy/analysis/generation并发、队列上限、超时、线程、最大媒体时长/尺寸、内存限制 |
| Provider | DASHSCOPE_API_KEY及实际模型ID/URL；ASR配置；生成/图像Provider、能力、预算/费用授权 |
| 运维 | 备份位置/保留数、恢复目标、日志脱敏和轮转、健康、告警接收方式（不得擅自发送消息） |

基线模型ID为源码中的qwen3.8-omni-flash，ASR为qwen-audio-3.1-asr-flash，代表代码配置，非当前可用性验证。不要以安装新模型库为由更换主模型。服务端环境密钥不得写入前端VITE_*、导出项目包、截图、日志或Git。

## 开发基线与历史保护

正式开工时先保存用户未提交工作；本次未修改repo检出或创建Tag。以下为**开工命令模板**，执行前核对目录、分支/Tag是否已存在，不盲目重复：

~~~powershell
git status --short
git rev-parse HEAD
git show --no-patch 7bdbd350568eac7f90bbe74253e5bc8818bc9aea
git tag -a phase2-final-20261208 7bdbd350568eac7f90bbe74253e5bc8818bc9aea -m "Phase 2 reviewed baseline"
git switch -c feat/phase3 7bdbd350568eac7f90bbe74253e5bc8818bc9aea
~~~

源码快照可供离线查阅，但不能代替完整Git历史。需恢复基线时优先在隔离检出使用上述SHA，不reset --hard覆盖现有开发。新worktree若使用Codex，遵守当前宿主worktree路径及附件约定。没有明确授权不执行push、远端tag/分支修改、PR或生产发布。

## 从干净环境安装与升级流程

1. 记录服务器硬件/OS/网络和磁盘，确定锁定运行时；预留渲染临时空间与备份空间。
2. 检出明确release SHA，安装实际锁定依赖；核验FFmpeg编码器、字体/subtitles滤镜、媒体样例及Provider域名连通。
3. 配置私有密钥、认证、存储和资源限额。初始渲染并发1作为待测保守提案，分析和生成另有限额；注册账号数不等于渲染进程数。
4. 在维护窗口停止接收写入/worker领取；创建数据库与媒体一致性备份；执行版本化迁移，失败回滚或保留原库。
5. 启动API与worker、反向代理；检查schema与build版本一致；queued任务可恢复，旧running任务通过租约识别interrupted。
6. 跑登录/项目/上传/权限/编辑/渲染/下载冒烟，再做S1真实模型成片与生成关闭回归。
7. 记录release SHA、schema、配置摘要（不含秘密）、安装命令、端口、健康与样例证据。旧release与备份在确认前保留。
8. 未有生产发布授权时只完成本地/隔离环境演练和交付运行手册，目标服务器关卡标未执行，不宣称部署完成。

## 上传与任务资源安全

上传流式保存到隔离staging，限制声明与实际字节、文件数量、媒体时长/分辨率；服务端探测真实媒体，不信扩展名。配额检查须在并发下原子计入已占用+预留字节，失败回收预留。导入zip限制条目数/总展开大小/压缩比，拒绝绝对路径、..、符号链接逃逸。
FFmpeg只处理登记的本地路径和受限协议，命令采用参数数组，不执行模型提供的shell/filter文本。受控进程账户无系统目录写权限；限制CPU、内存和超时，磁盘不足可读失败。Job幂等，原片只读，取消/崩溃后不发布半成品。媒体文件不允许被任意URL或前端path参数读取。

## 会话、权限与访问

安全密码哈希（优先成熟库、盐与参数版本）、登录失败节流、会话过期与退出撤销。HTTPS Cookie并配CSRF或等价同源防护；不把长期令牌放无保护持久存储。管理员角色只给必要管理能力，普通注册不可自选角色。
每个API、媒体Range、预览、生成参考和项目导出均检查用户与项目归属，系统内部Job也携带归属且复核；管理员管理不默认得到任意创作内容公开链接。密钥仅服务端，Provider URL由受信配置，禁止任意内网请求和跨域带钥重定向。

## 备份、恢复、回滚

代码Tag不备份数据。最简一致性方案：暂停项目写入/生成落盘，停worker或等待安全结束，用SQLite backup API生成完整库（不用只复制aiclip.db忽略WAL），复制数据库引用的媒体与哈希清单后恢复服务。更高级增量备份可后续选择，不能假设文件拷贝自动一致。
备份记录schema_version、release SHA、时间、项目/资源数量、hash、机密配置的独立恢复方式。备份权限等同用户私有媒体；密钥不进可分享证据。
DU-14在全新目录/实例恢复，验证账号、归属、计划、Timeline revision、引用文件、已发布成片可下载和新渲染成功。恢复点和耗时实测记录，未实测不承诺RPO/RTO。
代码回滚需同时核对schema兼容性；不兼容时恢复匹配数据库与媒体快照，切回旧release，做冒烟后再接收写入。保留新失败现场与数据，不为恢复演练删除用户原数据。

## 健康、日志与交付证据

存活、数据库可写/只读、worker心跳、队列长度、磁盘水位分别可查；不把Provider昂贵请求放在每次健康探测。结构化日志包含trace/user/project/job/revision、阶段、错误码、耗时与用量，脱敏prompt与密钥，轮转并限制访问。
最终部署证据含：目标机器配置、真实启动命令、服务与反向代理配置脱敏版、TLS与权限测试、不同及同规范用户名并发注册、并发渲染观测、故障重启、备份恢复、升级回滚、真实成片和完整解码。所有未知值留在[OPEN_QUESTIONS](OPEN_QUESTIONS.md)并指明解锁DU。
