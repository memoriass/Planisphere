# 相簿模块

`albums.py` 维护相簿树、移动、可见性与完整祖先 ACL；`covers.py` 更新本人／公开封面缓存。`collections.py` 使用上游 Pool／PoolPost 管理集合，`trash.py` 用版本化预览确认回收及恢复。相簿、集合、回收状态存在 PostgreSQL；媒体二进制由 [媒体模块](../media/MEDIA.md)管理。

公开读必须核整条祖先路径，不能仅凭当前相簿的标志放行。可见性级联只更新需要改变的后代，封面对全部后代按深度由下而上刷新，并与变更处于同一事务。移动、集合成员和回收写入经路由鉴权及相应确认边界。修改时核对 `routes/library.py`、`docs/GALLERY_API_V2.md`、`tests/test_flow.py`、`tests/test_public_albums.py`、`tests/test_collections.py` 和 `tests/test_album_visibility.py`。

封面按子节点到祖先顺序刷新，同深度节点以一条聚合 upsert 批量取直接媒体与子树封面；结构写入仍持有 owner advisory lock，级联只触及选定子树。列表页的子相簿及媒体计数按当前页批量聚合，沿用现有索引，不逐节点读取。
