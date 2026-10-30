# Gallery 业务模块

HTTP 适配见 [routes](../routes/ROUTES.md)，长期模型和升级见 [database](../database/DATABASE.md)。业务实现直接位于本目录，按实际职责分开：

| 目录 | 维护说明 | 主要调用方向 |
| --- | --- | --- |
| [accounts](accounts/ACCOUNTS.md) | 身份、邮箱、个人令牌 | 路由 → 账户与邮件任务 → PostgreSQL／SMTP |
| [albums](albums/ALBUMS.md) | 相簿树、祖先 ACL、封面、集合与回收 | 路由 → 相簿服务 → PostgreSQL |
| [media](media/MEDIA.md) | 上传、原图、缩图、透明分析与去重 | 路由／worker → 媒体服务 → PostgreSQL／对象文件 |
| [tags](tags/TAGS.md) | 正式标签、关系、合并、风格与批量写入 | 路由 → 标签服务 → PostgreSQL |
| [search](search/SEARCH.md) | 可见范围、作品字段与游标搜索 | 路由 → 搜索服务 → PostgreSQL |
| [metadata](metadata/METADATA.md) | 联网候选、自动化、本机 WD | 管理路由／worker → 候选与审核 → PostgreSQL／受控外部服务 |
| [settings](settings/SETTINGS.md) | 站点、角色、上传、品牌、偏好与水印 | 管理路由 → 版本化配置 → 消费者 |
| [storage](storage/STORAGE.md) | 位置策略、S3 适配、确认迁移 | 上传／媒体服务／worker → 原图位置与容量 |
| [maintenance](maintenance/MAINTENANCE.md) | 失败任务、重试和衍生图重建 | 管理路由 → 预览／作业 → worker |

旧 `szurubooru.gallery` 只保留命令入口，业务实现只有本目录一份。新实例的资源根、配置与诊断由 [config](../config/README.md) 统一管理，首管员授权码由 `accounts/bootstrap.py` 处理，站点图片存放由 `settings/site_assets.py` 处理；目录和恢复边界见[资源布局](../docs/RESOURCE_LAYOUT.md)。新增业务优先进入相应领域，不在 `app/__main__.py`、`routes/product_routes.py` 或 `workers/runner.py` 堆叠逻辑。网络失败应保留明确错误，持久或批量写入须经过已有确认边界。

在项目根目录按业务选择相邻测试，例如 `./scripts/gallery-test.ps1 -Tests @('../tests/test_flow.py')`；上表模块说明列出各自的测试文件。该脚本固定使用专用 `/gallery_test`，不应以 live 数据库直接运行 pytest。
