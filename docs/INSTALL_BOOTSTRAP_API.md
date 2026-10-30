# 本机安装与首次管理员契约

本页供首次引导页面接线。数据库连接、实例根、秘密与媒体路径只由本机 `scripts/gallery-setup.ps1` 写入，不提供匿名 Web 修改接口；前端仅展示就绪结果，不回显凭据。新安装执行脚本预检及 `-Initialize` 后，再由本机命令 `python -m app bootstrap-token` 领取只显示一次的授权码。

`GET /api/gallery/bootstrap/status` 匿名可读，返回 `needsSetup`、`authorizationRequired`、`database`、`storage`、`model` 的状态枚举与简短提示，不返回物理路径、连接字符串或秘密。现有 `GET /api/gallery/session` 的 `needsSetup` 仍兼容；旧库版本不足时 Web 不自动升级，应按 CLI 诊断和备份后执行 `python -m app upgrade`。

首次页面顺序为环境与资源状态 → 站点名称、管理员名称与密码 → 显式确认。`POST /api/gallery/setup` 仅本机回环访问，要求 Cookie CSRF、`X-Gallery-Setup-Token` 一次性授权头与 JSON `{ "siteName": "...", "name": "...", "password": "...", "confirm": true }`。成功返回原有 `{ "user": ... }`、设登录 Cookie，之后 `needsSetup=false`；并发请求仅一个成功。缺授权为 403，参数错误为 400，已初始化为 409。注册端点不能替代首次管理员流程。安装或授权码生成失败可在本机修复后重试，不在 Web 自动重建数据库。

管理员登录后 `GET /api/gallery/admin/resources` 返回数据库、媒体根、实例目录、容量／可写性、Web／worker 与本机模型就绪摘要。路径只对管理员显示，任何响应都不包含密码、令牌或完整数据库 URL。缺 WD 模型仅显示 `missing`，基本图库继续可用。无服务时 `python -m app doctor` 输出相同类别的诊断，供本机安装排错。

当前入口实现及资源布局见 [架构](../ARCHITECTURE.md)和[快速入门](GALLERY_QUICKSTART.md)。
