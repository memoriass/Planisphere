# 媒体存储服务

`storage.py` 保存本机与 S3 相容位置、连接探针、只写凭证、站点／组／个人分配、容量核对及读写适配。`keys.py` 是原图与衍生图相对 key 的唯一解析器：新上传用稳定 owner ID／UTC 年月／资源 ID 与实际格式扩展名，旧 32 位 key 继续读；本机与 S3 同义。`storage_migration.py` 为管理员生成 1–500 张有界预览；确认后 worker 逐张复制并校验原图与现有衍生图（含动画），最后按位置、状态和 variant key 原子切换数据库引用。

读取对象前，HTTP 媒体路由仍先做相簿祖先 ACL；私图不直接暴露 bucket URL。迁移失败不改位置，旧来源和可能无引用的目标副本保留，避免并发作业删到已引用对象；清理由另行确认的维护流程负责。目标配置版本、测试状态与容量在预览及提交时重新核对。真实远端故障不是空列表。

`app/maintenance/resource_migration.py` 是停写后的实例媒体根迁移命令：先预览并明确确认，再 `pg_dump`、归档旧媒体、逐文件 SHA-256 复制校验，最后切配置的 `data_dir`；旧目录及配置备份保留。它不由新实例 `init` 触发，也不搬未知远端 S3 物件。路径与回退步骤见[资源布局](../../docs/RESOURCE_LAYOUT.md)。改路径／key 时同时核对 `media.py`、`thumbnail_worker.py`、`database` 的位置引用及 `docs/DAILY_MAINTENANCE_API.md`。验证 `test_storage.py`、`test_storage_migration.py`，含重复迁移与重建交错；Moto 只代表本机 S3 模拟器。
