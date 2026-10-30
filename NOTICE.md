# 来源与保留边界

Planisphere 基于 [Szurubooru](https://github.com/rr-/szurubooru) 开发，保留 Git 历史、源码版权声明及根目录 GPL-3.0 许可证。上游基线为提交 `10ac850`。

`server/szurubooru/` 中的配置、数据库、User/Post/Tag/Pool 模型及相关函数仍被业务模块使用。当前受控入口位于 `routes/`，业务位于 `app/`，前端位于 `frontend/`。保留的上游 API、迁移和测试源码用于维护溯源，不作为 Planisphere 对外服务或发布验收入口。

旧 Szurubooru 客户端、Docker/Compose 入口和容器发布流程已退役。Planisphere 采用原生 Python、PostgreSQL、systemd 与中心 OpenResty 部署。

Lychee、Chevereto、PhotoPrism 和 Pixiv 是交互设计参考，不属于此仓库的运行依赖。第三方 Python/npm 包及可选模型各自遵循其许可证；模型、私人图片、数据库、密钥及演示实例不随源码归档发布。模型下载与使用边界见 `docs/LOCAL_TAGGING_MODEL.md` 和 `docs/BACKGROUND_REMOVAL_API.md`。
