# 账户服务

`accounts.py` 管理注册、登录、用户组／配额、邀请、停用及密码版本；`email_settings.py` 保存只写 SMTP 密码并执行管理员测试信；`email_auth.py` 处理本人地址验证、一次性找回 token 和持久投递；`personal_tokens.py` 创建／吊销摘要保存的 Bearer 令牌，并在受控端点表内鉴权。

`bootstrap.py` 只为本机空库签发一小时授权摘要；首次设置同时要求回环访问、Cookie CSRF、授权码和明确确认，在数据库 advisory lock 内建立唯一首管员与站点名，成功后关闭入口。普通开放注册在首管员存在前也拒绝，不能抢占空库。接口见 [首次管理员契约](../../docs/INSTALL_BOOTSTRAP_API.md)。

路由先核对 Cookie、CSRF 或显式 Bearer 范围，再由服务在 PostgreSQL 中锁账户／邀请／令牌记录。寄信由 worker 在事务外进行；验证／找回链接只采用管理员配置的 `externalBaseUrl`，不能用请求 Host 拼接。找回成功更新 session version 并撤销个人令牌。未知邮箱的公开请求保持相同响应，但实际 SMTP 错误在本人／管理员状态中可见。

变更时核对 `routes/identity_discovery.py`、数据库账户／邮件模型和 `docs/DAILY_MAINTENANCE_API.md`。相邻验证：`test_product.py`、`test_email_auth.py`、`test_email_settings.py`、`test_tag_style_api.py`。
