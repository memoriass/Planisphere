# Linux 原生部署与云端试运行

此流程先部署**新空库和合成测试图片**，实际云端验收通过后再决定迁移原图库。不要把本机数据库、配置密钥、Moto 或媒体目录直接复制进发布包。当前目标为专用域名根路径、中心 OpenResty、原生 Python 和 PostgreSQL；不使用 Docker。

## 1. 发布物与前置条件

源端执行 `cd frontend && npm ci && npm run build`，再在项目根运行：

```text
python scripts/gallery-release.py --output <新路径>/planisphere-release.tar.gz
```

脚本将当前源树、锁文件、模板和构建产物封装，附逐文件 `RELEASE-MANIFEST.json` 与归档 `.sha256`；不打包 node_modules、实例、模型、秘密和旧容器资料。manifest 记录当前 Git HEAD/脏状态，**不是已提交的发行标签**。仓库整理提交仍需单独完成，不靠忽略未追踪源码来制造干净状态。

VM 安装 PostgreSQL 及与服务器匹配的 pg_dump/pg_restore、uv、ca-certificates。脚本安装 Python 3.12 至发布目录 `.python`，避免 systemd 的 ProtectHome 阻止访问个人目录里的解释器。前端可使用包内已构建资产；重新构建需 Linux Node.js 22.12+ 和 npm。

以 root 建立服务账号和目录（已存在则先核对，不重建覆盖）：

```bash
useradd --system --home-dir /var/lib/planisphere --shell /usr/sbin/nologin planisphere
install -d -o planisphere -g planisphere -m 0755 /opt/planisphere/releases
install -d -o planisphere -g planisphere -m 0700 /var/lib/planisphere
install -d -m 0700 /etc/planisphere
```

验证 `sha256sum -c planisphere-release.tar.gz.sha256`，解压到全新 `/opt/planisphere/releases/<version>`。作为发布目录所有者执行 `bash deploy/linux/install.sh`（uv 必须在该用户 PATH 中）；选择重建前端时增加 `--build-frontend`。安装器不会初始化数据库、改旧配置或启动服务。把 `current` 链接指向验收后的版本，再将发布目录设为服务账号只读。不要把整个 `/opt/planisphere` 递归删除或以新包覆盖旧版本。

## 2. 新空库初始化

创建独立数据库 owner（无超级用户、无创建角色权限），密码交互输入，不写入命令历史：

```bash
sudo -u postgres createuser --pwprompt planisphere
sudo -u postgres createdb --owner=planisphere planisphere
```

初始化需要建表/索引及 pg_trgm 权限。初始单机流程用专用库 owner 执行；公网上线前应按实际语句验证运行账号的最小权限，不声称已经完成 DDL/DML 双账号部署。

进入发布目录，以服务账号读取秘密环境变量并创建新配置；下列命令在该账号的受控 shell 内执行，URL 中密码按 URL 规则编码：

```bash
read -rsp 'New PostgreSQL URL: ' GALLERY_DATABASE_URL; echo
export GALLERY_DATABASE_URL
.venv/bin/python -m app.maintenance.installation --instance /var/lib/planisphere --confirm-new-instance
unset GALLERY_DATABASE_URL
export GALLERY_INSTANCE_ROOT=/var/lib/planisphere
.venv/bin/python -m app init
.venv/bin/python -m app doctor
.venv/bin/python -m app bootstrap-token
```

配置器只接受新目录或空目录，生成随机密钥和 0600 配置；拒绝覆盖已有实例。一次性首管授权码在当前终端显示一次，不复制到日志或工单。已迁移的旧库不能重新生成密钥；本轮不执行旧库迁移。

## 3. 服务、模型与首次登录

以 root 复制 `deploy/linux/planisphere.env.example` 为 `/etc/planisphere/planisphere.env`（0600），复制 `planisphere@.service` 到 `/etc/systemd/system/`。保持初始 bind 为回环，然后：

```bash
systemctl daemon-reload
systemctl enable --now planisphere@web.service planisphere@all.service
systemctl status planisphere@web.service planisphere@all.service
journalctl -u planisphere@web.service -u planisphere@all.service -n 80 --no-pager
```

通过 SSH 隧道 `ssh -L 8877:127.0.0.1:8787 <运维账号>@<VM>`，浏览器访问 `http://127.0.0.1:8877`，使用一次性授权码创建首管。首次设置不允许普通外网来源，且创建后关闭。需要新码时在 VM 受控终端执行 bootstrap-token。

WD 模型按 [LOCAL_TAGGING_MODEL.md](LOCAL_TAGGING_MODEL.md) 显式安装并校验。抠图模型用所选实例环境执行 `python scripts/gallery-install-background-model.py`，校验成功后再启用 `planisphere@background-removal.service`。`all` 不含抠图，不能只启动一个 worker 就宣称全部功能就绪。缺模型显示不可用，不在请求内自动下载。

后台运行日志写 journald；本地非 systemd 模式按进程独立轮转文件。journald 保留期/磁盘上限由运维配置。服务无自动 DDL，升级须人工安排；不要让两套不同版本同时写同一实例。

## 4. 中心 OpenResty → 原生 VM

参考 Planetarium 的独立服务账号、受限配置、受信代理和恢复点逻辑；没有复制其 Docker 权限、端点或追加转发链。NCQQ 旧模板的全接口监听和默认非 Secure Cookie 不能直接用于本图库公网部署。

在后台反代设置填写专用域名的 HTTPS 外部地址、精确 Host、中心 OpenResty 实际 TCP 来源 CIDR、forwardedFor/forwardedProto 为 one、forwardedHost 为 ignore；启用 HTTPS 和 Secure Cookie。设置模板已统一为原生 8787，完整模板见 `deploy/linux/openresty.conf.example`。后台修改不会自动改中心网关。

部署顺序：先配置 VM 防火墙仅允许中心来源访问应用端口，再把环境文件 `GALLERY_BIND_HOST` 改为 VM 私网地址并重启 Web；数据库不开放公网。如果中心与 VM 不在受控私网，用受控隧道或经验证的上游 TLS，不直接穿公网发送 Cookie 和私图。模板仅适用于中心直接到原生 Web，不能再拼旧容器 Nginx。

中心模板放入现有 TLS server，替换域名和 VM 地址，保留中心证书管理。它覆盖客户端传入的 Forwarded/X-Forwarded-*，关闭敏感 API 缓存与写请求重试，允许最大 202 MiB 请求包络；业务单张/批次上限仍由后端限制。静态文件和 query 深链由同版应用提供；只允许专用域名根挂载。先执行中心配置语法检查，再按中心既有发布流程加载。

参考：[Nginx proxy 模块](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)、[systemd service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html)。真实云端仍需测 Host、来源 IP、HTTPS Cookie、CSRF、403/404、413、502、深链与较大上传，不能以本机模板测试代替。

## 5. 导入、备份、恢复与回滚

新实例仅允许从 `/var/lib/planisphere/imports` 导入，配置键 `gallery_import_roots` 为允许的绝对目录数组；也可通过 JSON 格式 `GALLERY_IMPORT_ROOTS` 环境覆盖。空数组禁用服务器目录导入。扫描和 worker 每批均重验，撤销允许目录会阻止旧任务继续；不得以 `/` 作为方便的授权根。既有实例未设置该项时默认拒绝服务器目录导入，普通浏览器上传不受影响。

先停止 Web 和所有写入 worker，在选定实例环境中运行：

```bash
.venv/bin/python -m app.maintenance.backup --destination /var/lib/planisphere/backups --confirm-stopped
```

备份包含 DB、媒体根和生效配置，完整后才写 manifest；失败保留现场。配置含密钥，备份必须受限保存。当前原生备份不接受带 query 的数据库 URL；托管 PG/TLS 参数尚未适配，不能静默丢弃。S3 对象、模型、临时抠图结果不在该归档内。

`planisphere-backup.service`/`.timer` 是**可选离线备份**：每日服务器时区 04:00 暂停当前活动的 `planisphere@*.service`，备份结束或失败后恢复原服务。仅适合所有写者均由这组 systemd 单元管理的实例；存在手工/其他主机写者时不能使用。确认短暂维护窗口后才安装并 enable timer。查看 `journalctl -u planisphere-backup.service`，将完整备份另复制至异机；定时器本身不是异机备份或告警系统。

恢复到另一全新目录与空数据库，先预检，目标 URL 通过 `GALLERY_RESTORE_DATABASE_URL` 环境传入：

```bash
.venv/bin/python scripts/gallery-restore.py --backup <完整备份目录> --target-instance <全新绝对目录> --pg-restore /usr/bin/pg_restore
# 确认预检目标正确后，追加 --execute --confirm-empty-target
```

本工具仍只接受本机 PG 目标；恢复默认把远端存储设为离线，避免演练误触原 S3。已修复 Debian/Ubuntu pg_wrapper 软链接解析问题。恢复后核对登录、相册/媒体计数和文件哈希；不要只看进程启动成功。

升级前保存同一停写点的程序版本、数据库、媒体及配置；新版本显式执行 upgrade 后才启动。需要回滚 schema 时恢复成套备份到隔离目标再切换，不只回切 current 指针。此次只建立空库试运行准备，**云端验证通过之前不迁移现有 123 本相册/632 张图片**。

## 6. 验收边界

本地 Windows、WSL Linux 的实际检查及结果见 [云端审查清单](CLOUD_DEPLOYMENT_READINESS.md) 顶部最新状态。WSL 不等于云端；VM 的 CPU/内存/磁盘、大图混合负载、中心防火墙/TLS、进程重启和告警要在目标环境补验。前端构建目前有超过 500 kB 的主包警告，首次加载性能需纳入云端实测。
