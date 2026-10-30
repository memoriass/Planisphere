# 后台队列健康接口（v36）

管理员 `GET /api/gallery/admin/resources` 的 `queues` 返回 `heartbeatExpirySeconds`、`groups` 和 `items`；匿名安装状态不返回该字段。若 PostgreSQL 不可用，`queues` 是带 `status=unavailable`／`errorType` 的对象，不会伪装成空队列。

`groups` 每项为 `id`、覆盖的 `queues`、`status` 和 `heartbeatAt`。进程每 15 秒触碰对应组的心跳文件，超过 60 秒或从未收到为 `stale`，并不单独证明进程已退出：长时间运行的同步任务也可能使该进程未及时更新。`all` 覆盖既有队列，不覆盖需要单独启动的 `background-removal` 试用推理队列；`analysis` 覆盖 `metadata` 与 `local_tags`；`general` 覆盖 `thumbnail`、`alpha`、`email`、`rebuild`、`storage`、`import`；`metadata`、`local-tags`、`import`、`thumbnail` 各只覆盖对应队列。多个组同时运行时，只要某覆盖组心跳有效，队列状态就是 `ready`；`activeGroups` 列明原因。旧版共享心跳只能证明至少有一个旧 worker 活着，不参与新版分组判定。

`items` 每项为队列 `id`、`status`、`activeGroups`、最近有效 `heartbeatAt`、`pendingCount`、`oldestPendingAt`／`oldestPendingAgeSeconds`、`failedCount`、`lastSuccessfulAt`、`successSource`、建议的 `restartQueue`。待处理数包含各队列的排队／处理中条目，导入还包含待映射目录；已暂停或已取消导入不计待处理。最旧时间取媒体创建时间或所属任务创建时间，可能早于单条入队；失败数是保留在数据库中的终态失败，不等于最近一次执行失败数。

成功时间来自缩图 `ready_at`、就绪本机标签任务的 `updated_at`，或对应**完整成功任务**的 `updated_at`（元数据、透明回填、重建、存储迁移、目录导入）。邮件原表没有送达时间，新版 worker 在 SMTP 调用成功且结果提交后写本机 cache 标记，`successSource=success marker since upgrade`；升级前或 cache 丢失时为 `null`，不应显示为从未成功。无成功记录时均返回 `null`。心跳和邮件标记是运行时缓存，不含密钥，不是业务任务真值。

重启时使用同一实例原有的启动配置，将 `restartQueue` 传给 `scripts/gallery-run.ps1 -Mode worker -Queue <组>`；独立实例还需加其 `-InstanceRoot`，旧实例保持原有启动方式。不要仅因为 `stale` 就自动启动或停止进程；先检查长任务、日志及实际实例。重启后正常空闲进程首次循环写心跳，随后每 15 秒更新。
