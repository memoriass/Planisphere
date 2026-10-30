# Gallery 运行配置

启动校验拒绝缺失、短值和已知占位 secret；已有数据库必须保留原 secret，不自动轮换。`import_roots.py` 读取 `gallery_import_roots` 或 JSON 环境变量 `GALLERY_IMPORT_ROOTS`，服务器目录导入默认禁用，扫描/执行均重验允许范围。`GALLERY_LOG_TARGET=stderr` 用于 systemd/journald；其余模式写按 PID 分开的轮转日志，避免多进程重命名同一日志文件。Linux 安装与权限见 [原生部署](../docs/LINUX_DEPLOYMENT.md)。

`paths.py` 集中解析项目根、实例根、媒体、模型、静态资源与临时目录；`runtime.py` 在共享 `szurubooru.db` 引擎导入前加载实例配置及环境覆盖。上游默认配置与旧 `server/config.yaml` 均按文件绝对路径读取，不依赖启动时的当前工作目录。新实例的秘密在 `<实例根>/config/gallery.yaml`，旧实例原有 `server/config.yaml` 不搬动；`gallery.example.yaml` 只含占位值。详情和优先级见 [资源说明](../docs/RESOURCE_LAYOUT.md)。

`diagnostics.py` 提供不回显凭据的资源就绪摘要，`queue_diagnostics.py` 根据组心跳和业务表分别报告队列覆盖与积压；`logging.py` 设置有限轮转。多实例共享浏览器主机名时可设置独立 `GALLERY_SESSION_COOKIE_NAME`，避免不同端口覆盖同名登录 Cookie。原生安装脚本可连接既有 PostgreSQL 或建立本机实例；`init` 初始化空库，对当前版本既有库直接返回，旧库须由明确的 `upgrade` 命令升级。Web／worker 仅核 schema 当前版本，不在启动时升级或下载模型。修改配置消费者时核对 `scripts/gallery-setup.ps1`、`routes/web.py`、`database/migrations.py` 和最近的设置测试。
