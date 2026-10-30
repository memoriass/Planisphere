# Gallery HTTP 适配层

`product_routes.py` 建立稳定的 `gallery_product` Blueprint 与 JSON、分页、登录边界 helper；本目录模块把请求参数交给服务，再提交事务与序列化响应。`library.py` 负责站点、透明图、集合、去重与回收；`identity_discovery.py` 负责账户、邮件、令牌、偏好与探索；`operations.py` 负责设置、维护、存储迁移及角色组；`media_admin.py` 负责媒体资料、标签、站点管理及用户／邀请。元数据、自动化、本机标签和治理使用各自的窄 Blueprint 模块。

Flask 路由的函数名构成 `request.endpoint`；个人 Bearer 白名单和 CSRF 依赖这些稳定名称。搬动函数时保持 Blueprint 名、URL、方法、函数名及错误状态；不可把管理员路由自动纳入 Bearer 权限。Cookie 操作仍经 session、CSRF 和相簿祖先 ACL；写入在业务服务执行。跨模块路由注册由 `web.py` 统一完成。

修改接口时同时核对 `docs/` 对应契约、前端 `frontend/src/services/` 调用及最邻近的 `tests/` 测试。结构调整后比较 `app.url_map` endpoint 并运行产品、搜索、授权及相关领域测试。
