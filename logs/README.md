# 项目日志归档

本目录保存截至 2026 年 12 月 11 日（北京时间）本地已有的运行日志、部署与验收快照，以及本次重新运行的测试输出。

| 路径 | 内容 |
| --- | --- |
| `archive/cloud-deploy.log` | 初次部署输出 |
| `archive/cloud/cloud-app.log` | 已获取的应用日志；原文件为空，保留空文件 |
| `archive/cloud/cloud-tunnel.log` | 已获取的转发日志，包含历史超时记录 |
| `archive/cloud/public-update.log` | 公开浏览更新、备份和账号初始化输出 |
| `archive/cloud/*.json` | 已保存的后台任务、运行状态与公网验收快照 |
| `manifest.json` | 归档来源、文件大小、SHA-256 和脱敏替换次数 |
| `validation/unit-tests.log` | 本次单元测试完整输出和退出码 |

所有日志保持原有内容与错误记录；如包含已知私密凭据，替换为 `[REDACTED]`，个人电脑路径替换为 `[LOCAL_PROJECT]` 或 `[LOCAL_USER]`。状态快照记录的是当时状态，不能用来判断当前服务是否在线。首次整站口令模式的验收与后来公开浏览的验收分别保留。

仓库不包含 `.env`、会话密钥、口令文件、账号密码清单、SQLite 数据库及备份、远程操作剪贴板内容或桌面截图。项目开发与部署阶段说明见 [开发日志](../docs/开发日志.md)。
