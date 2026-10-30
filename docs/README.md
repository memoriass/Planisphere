# 文档导航

用户从 [本机启动与使用](GALLERY_QUICKSTART.md) 开始；整体代码边界和实际目录见根目录的 [ARCHITECTURE.md](../ARCHITECTURE.md)。

## 用户与产品

- [产品方案](GALLERY_PRODUCT_PLAN.md)与[实施计划](PLANISPHERE_IMPLEMENTATION_PLAN.md)
- [本机启动与备份](GALLERY_QUICKSTART.md)
- [实例资源与隔离恢复](RESOURCE_LAYOUT.md)、[首次管理员接口](INSTALL_BOOTSTRAP_API.md)
- [媒体存放与动画预览](MEDIA_STORAGE_ANIMATION_API.md)
- [界面语言与偏好](INTERFACE_PREFERENCES_API.md)

## 接口契约

- [Gallery V1](GALLERY_API_V1.md)、[V2](GALLERY_API_V2.md)、[外部 OpenAPI](GALLERY_EXTERNAL_OPENAPI.yaml)
- [搜索与标签治理](METADATA_SEARCH_TAG_GOVERNANCE_API.md)、[风格与令牌](TAG_STYLE_EXTERNAL_API.md)
- [透明图、集合、去重与回收](TRANSPARENCY_COLLECTION_DUPLICATES_API.md)
- [透明分析与分批回填](ALPHA_BACKFILL_API.md)、[服务端目录导入](DIRECTORY_IMPORT_API.md)、[队列健康](QUEUE_HEALTH_API.md)
- [二次元背景移除试用](BACKGROUND_REMOVAL_API.md)
- [日常维护、邮件、水印与存储迁移](DAILY_MAINTENANCE_API.md)
- [元数据候选](METADATA_ENRICHMENT_API.md)、[自动化](METADATA_AUTOMATION_API.md)、[本机 WD 打标](LOCAL_TAGGING_API.md)

## 维护与验收

- [0.1.0-rc.2 预发布检查](RELEASE_CHECK.md)
- [Linux 原生部署、服务与恢复流程](LINUX_DEPLOYMENT.md)
- [云端部署前审查与放行清单](CLOUD_DEPLOYMENT_READINESS.md)（原生 Linux／PostgreSQL／中心 OpenResty）
- [后端交付进度](PLANISPHERE_BACKEND_PROGRESS.md)、[前端交付进度](PLANISPHERE_FRONTEND_PROGRESS.md)、[独立验收记录](PLANISPHERE_ACCEPTANCE.md)
- [现版能力缺口复审](PLANISPHERE_FOLLOWUP_AUDIT.md)
- [PostgreSQL 搜索规模证据](PG_SEARCH_PERFORMANCE_2026-10-27.md)、[WD 模型维护](LOCAL_TAGGING_MODEL.md)
- [模块地图](../app/README.md)、[测试边界](../tests/README.md)

`API.md` 仅供核对保留的上游模型与历史接口，不代表本产品开放这些端点。旧 Docker 安装资料已退役；Planisphere 使用上方 Gallery 文档及原生 Python/PostgreSQL 启动路径。历史计划和进度记录含旧路径与旧环境状态，以当前架构、版本说明和模块文档为准。
