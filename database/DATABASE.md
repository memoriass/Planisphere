# Gallery 数据层

v38 添加短期背景移除任务与另存回执；临时图片存在实例 tmp，专用 worker 清除过期文件，数据库保留幂等回执。背景移除不可绕过现有上传／权限／存储服务。

`models.py` 汇总分域模型；`core.py` 定义相簿、媒体、作品资料、账户与 schema 版本，`metadata.py` 定义候选、自动化及本地标签任务，`governance.py` 定义正式标签治理、风格与个人令牌，`settings.py` 定义站点、存储、用户组和个人偏好。`library_models.py` 保存透明分析、集合与回收预览；`maintenance_models.py` 保存邮件、水印、维护和存储迁移任务。上游 `User`、`Post`、`Tag`、`Pool` 继续由 `szurubooru.model` 提供，Gallery 只加关联表及产品字段。

`migrations.py` 提供 `upgrade(initialize=...)`／`require_current` 入口；历史步骤在 `migration_steps.py`。升级在一个 PostgreSQL 事务内取得 advisory lock，按已记录版本顺序执行、最后记版本。Web 和 worker 只检查版本，不在启动时自行升级或扫描旧媒体。改模型结构时同时更新步骤、新库初始化、`test_upgrade.py` 和本页；不重排已经发布的版本步骤。

长期账户、相簿、媒体、配置、审核与作业状态存在 PostgreSQL；v35 扩展原图／衍生 key 并记录动画预览状态，v36 增加目录导入快照与事务回执，v37 增加透明分析状态和有界回填的持久范围／游标。源码版本与运行中的实例版本须分别核对；现行共享主实例已升 v38。预览 token 有期限、worker claim／lease 可恢复。原图与衍生图在配置的媒体根或 S3 位置，不在数据库备份内。模型仅由本目录注册；旧 `szurubooru.gallery` 保留命令兼容，不再承载业务模型或迁移实现，避免重复 mapper 注册。

验证：`scripts/gallery-test.ps1 -Tests @('../tests/test_upgrade.py','../tests/test_flow.py')`。重大变更另在隔离库还原真实备份并核对版本、媒体／相簿数量；不得在 `gallery_poc` 跑会清表的测试。
