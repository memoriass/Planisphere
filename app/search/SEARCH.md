# 搜索模块

`search.py` 统一本人／公开可见范围、相簿子树、稳定游标和标签／风格交集；`metadata_search.py` 负责标题、作者、来源及精确 Pixiv ID 条件。查询只读 PostgreSQL 与现有作品字段，不在读取时写入推断资料；无 ArtworkMetadata 行时使用保守文件名回退。

公开查询和建议计数均先受完整相簿路径 ACL 约束，不能泄漏私图、私密 Tag ID 或候选。修改时核对 `routes/identity_discovery.py`、`docs/METADATA_SEARCH_TAG_GOVERNANCE_API.md`、`tests/test_search.py` 及隔离 `tests/test_scale.py`；规模计时不能代替浏览器体验测试。

正向 `album:<id>` 在没有显式 `albumId` 时走同一授权子树查询，隐藏或不存在的相簿仍返回空结果；负向条件仍在可见范围内排除该子树。

探索实际列表复用已连接的相簿／拥有者并加载单值作品资料，loader 只加在最终列表，不污染 tag／facet 的列裁剪查询。明确给出 `limit` 时不读取默认页大小。
