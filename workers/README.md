# 后台任务入口

Linux 使用 `planisphere@all.service` 及单独 `planisphere@background-removal.service`，其他队列可按同一模板分别托管。环境及日志由 systemd 管理，升级前停止所有写入组；`deploy/linux/backup.sh` 仅恢复备份前已活动的托管组。详见 [原生部署](../docs/LINUX_DEPLOYMENT.md)。

`-Queue background-removal` 是单独的二次元试用抠图工作者，不包含在 `all` 或 `general` 中。它持 PostgreSQL 单实例锁，复用固定 CPU 模型并按数据库滑动期限清理临时结果；不启动时新任务会排队。正常缩图、邮件和其他队列不等待模型推理。详情见 [背景移除 API](../docs/BACKGROUND_REMOVAL_API.md)。

如使用独立锁定的运行环境，启动脚本可传 `-PythonPath` 指定其 Python；同一实例必须单独启动一个 `-Mode worker -Queue background-removal -PythonPath <python>`，并由既有进程管理方式保持运行，不会由普通队列自动创建。

`runner.py` 对缩图、元数据、本机标签、透明旧图、邮件、衍生图重建和存储迁移轮转，每次处理一项后从下一队列继续；单队列异常退避五秒，不阻塞其他队列。实际任务步骤在相应 `app/` 业务模块；持久队列、claim 和 lease 位于 PostgreSQL，重启后可继续领取。

默认 `python -m app worker`／`scripts/gallery-run.ps1 -Mode worker` 覆盖原有队列；背景移除须另行启动专用进程。为防长时间 WD 推理阻塞其他任务，可分别运行 `-Queue general`、`-Queue metadata`、`-Queue local-tags` 三个进程；`analysis` 是后两队列的合并选项，`import` 和 `thumbnail` 也可独立运行。每个组记录各自心跳并保留旧共享心跳；[队列健康契约](../docs/QUEUE_HEALTH_API.md)说明覆盖、积压和成功时间的边界。修改时核对 `tests/test_worker_scheduler.py` 和各业务队列测试；测试数据库须使用专用 `gallery_test` 或 `gallery_test_*`。
