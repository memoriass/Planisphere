# 维护作业服务

`installation.py` 创建新/空实例的 0600 配置并生成持久随机密钥，拒绝覆盖，不执行 DDL；`backup.py` 仅在明确停止写者后生成 DB/媒体/配置归档及与 restore 兼容的校验清单。Linux 入口见 [部署流程](../../docs/LINUX_DEPLOYMENT.md)。恢复保留 pg_restore 的原始可执行路径，不能 resolve Debian/Ubuntu 的 pg_wrapper 软链接。目录导入根由 `config/import_roots.py` 授权，确认与 worker 每批重验撤销状态。

`maintenance.py` 提供管理员有界失败列表、重试预览确认、衍生图重建预览确认、持久 job／item 进度及取消。普通缩图 worker 在成功或失败时回填重试结果；重建由独立 `run_rebuild` 领取，依据快照生成新 WebP，最后校验媒体仍是原位置和原 variant 后才切换引用。

重建期间原图和旧衍生图保持可读；失败或取消不把引用改到不存在的文件。存储迁移与重建交错时，条件提交阻止旧位置衍生图覆盖新位置。大范围作业须先预览再明确确认；worker 网络／文件错误保留逐项有限错误，未开始项目可取消。

修改时同步 `routes/operations.py`、数据库维护任务模型、`docs/DAILY_MAINTENANCE_API.md`，并运行 `test_maintenance.py` 与 `test_storage_migration.py`。

`directory_import.py` 管理服务器绝对目录的持久扫描预览、哈希、目录映射与确认；`directory_import_worker.py` 分步领取并通过既有上传服务复制原图。媒体与导入回执同事务提交；所有权锁保护提交前的祖先 ACL 重验。失败、暂停和取消保留状态，续跑须确认；[接口与范围](../../docs/DIRECTORY_IMPORT_API.md)。

`restore.py` 校验备份各文件 SHA-256、归档路径以及全新实例根与本机空目标数据库；明确确认后才解档并以事务调用 `pg_restore`。失败保留目标供检查，不能自动清理；远端 S3 不在本机归档中。命令与限制见 [资源恢复](../../docs/RESOURCE_LAYOUT.md)，验证见 `tests/test_restore_preflight.py`。
