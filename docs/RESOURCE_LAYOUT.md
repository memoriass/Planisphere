# 实例资源、备份与恢复

源码与资源寿命分开：公开且随版本发布的 Logo／字体等源文件位于 `frontend/src/assets`，构建输出在 `frontend/dist`；私有实例根由 `-InstanceRoot` 或 `GALLERY_INSTANCE_ROOT` 指定，默认项目 `.runtime`，可放在项目外，路径允许空格。新安装在实例根建立：

| 路径 | 用途与保留 |
| --- | --- |
| `config/gallery.yaml`、`config/db-password`、`config/bootstrap.json` | 数据库 URL、session secret、本机 PG 密码及未使用的一小时首管员授权摘要。仅本机读；授权成功后删除摘要。备份须按含秘密文件保护。 |
| `storage/originals`、`storage/variants` | 原图与静态／动画 WebP 衍生图。数据库持有相对对象 key，私图及衍生图只通过 ACL API；不直接挂公共静态目录。新上传 key 规则见[媒体契约](MEDIA_STORAGE_ANIMATION_API.md)。 |
| `storage/site-assets` | 新实例中管理员确认发布的背景、Logo、favicon，按内容摘要存文件，仍只由对应公共 API 提供；旧实例数据库中的图片 BLOB 保留读取兼容。无引用文件不自动清理。 |
| `models` | 可选本机 WD 模型及标签表，固定 revision 和 SHA-256；未安装只影响本机打标。只由明确的模型安装操作取得，不随 Web／worker 自动下载。 |
| `tmp`、`cache` | 上传先进入 `tmp/uploads`，提交成功或失败后清理本次暂存；其他临时分析／迁移目录使用后自动删除。cache 当前含 worker 心跳。不要按“可缓存”删除待处理上传、原图或持久任务。 |
| `logs` | Web／worker 的 `gallery.log` 按 10 MiB、5 份轮转；本机 PG 日志单独放此处。错误不得写入秘密或私图内容。 |
| `backups` | DB dump、storage 归档、必要配置与校验清单；与 `storage` 分开，不自动删除。 |
| `pgdata`、`venv` | 仅选择本机 PostgreSQL／本机 Python 环境时使用。外部 PG 的数据目录不在实例根。 |

路径解析集中在 `config/paths.py`。上游默认配置、`server/config.yaml`（旧实例）先加载；有 `config/gallery.yaml` 时覆盖，再应用显式环境变量 `POSTGRES_*`、`GALLERY_SECRET`、`GALLERY_DATA_DIR` 等。新实例配置的相对 `data_dir` 以实例根为基准；旧 `server/config.yaml` 的相对路径继续以 `server/` 为基准。新 `init` 不搬旧数据；显式资源迁移须停写并走下方命令。旧 32 位对象 key 与既有 `.runtime/wd-vit-tagger-v3` 继续可读。Web／worker 可从任意工作目录启动，升级仍须明确命令。资源状态对匿名只返回枚举，对管理员才显示路径与可写空间，不返回 DB URL 或密钥。

## 备份与隔离恢复

停 Web／worker 后，对新实例运行 `./scripts/gallery-backup.ps1 -InstanceRoot 'D:\Planisphere Data'`，旧实例不传 `-InstanceRoot`。脚本用 `pg_dump` 生成自定义格式 DB dump、归档**当前配置的媒体根全部内容**、复制实例配置及本机 PG 密码（若有），最后写各文件 SHA-256 的 `manifest.json`；缺清单的目录是未完成备份。归档内是媒体根的相对文件，恢复须解到目标媒体根。远端 S3 对象不在本机归档内，须按供应商机制另备份并记录 bucket／prefix。模型可重新按固定版本安装；cache、tmp、日志不属于可恢复业务数据。

恢复命令只接受**可信来源的备份**、本机另一个空数据库与尚不存在的实例根；数据库 dump 恢复会执行其中的 SQL，完整性校验不代表来源可信。先在受控终端把目标数据库 URL 放进环境变量 `GALLERY_RESTORE_DATABASE_URL`，不要写入命令行、日志或截图；源 DB 的名称不能与目标相同。以下先预检，核输出的目标、组件及文件数，再明确追加确认参数执行：

```powershell
$projectRoot = (Resolve-Path .).Path
$env:PYTHONPATH = "$projectRoot;$projectRoot/server"
$backup = "$projectRoot/.runtime/backups/已校验的备份目录"
$target = "$projectRoot/.runtime/新的恢复实例"
$pgRestore = "$projectRoot/.runtime/postgres/pgsql/bin/pg_restore.exe"
& .runtime/venv/Scripts/python.exe scripts/gallery-restore.py --backup $backup --target-instance $target --pg-restore $pgRestore
# 核对后才运行：在相同参数后追加 --execute --confirm-empty-target
```

预检逐个校验清单声明文件的大小及 SHA-256、dump 可读、tar 不含越界路径或链接、目标数据库无用户对象／扩展／其他连接，且目标实例根尚不存在。执行前重复预检，解档到新媒体根，并以单事务 `pg_restore --exit-on-error` 恢复；配置中的数据库连接及媒体根改指目标，实例根及配置目录限制为当前用户及系统。若解档或数据库恢复失败，保留部分目标供检查，使用新的空目标重试，**不自动清理或覆盖**。恢复前必须确保没有其他进程随后连接或写入目标数据库；工具无法为不遵循此约定的外部进程提供全局排他保证。

还原后的 schema 保持备份版本；核版本、原图 hash 和原始数量，再按版本说明明确升级。恢复的数据可能包含原 SMTP、元数据供应商或 S3 配置，工具在目标配置设置 `gallery_s3_offline: true`，阻止 Web／worker 使用原 S3 连接；尝试读远端素材会明确返回 503。须单独恢复并核对目标 S3 后，才可显式修改此配置并重启目标实例。未核授权前不要启动 `all`／`general` worker；只需验证缩图时可启动 `-Queue thumbnail`。在独立浏览器会话或用独立 `GALLERY_SESSION_COOKIE_NAME` 验证登录及 ACL，避免同主机不同端口覆盖主站 Cookie。核 `doctor`、账户／媒体数、登录与媒体 ACL 后才考虑正式恢复。远端 S3 对象不包含在本机备份内，必须另行恢复并验证。v35 到隔离目标的实际文件哈希、版本升级和未验 S3 限制见 [后端进度](PLANISPHERE_BACKEND_PROGRESS.md)。

## 开发实例媒体根迁移

先停 Web／worker，做上述完整备份并核 `pg_restore -l`、tar 文件数与 SHA-256，再明确执行 schema `upgrade`。在**目标和备份目录都尚不存在**时预览：

```powershell
$projectRoot = (Resolve-Path .).Path
$env:PYTHONPATH = "$projectRoot;$projectRoot/server"
& .runtime/venv/Scripts/python.exe -m app migrate-resources --target "$projectRoot/.runtime/storage" --backup-dir "$projectRoot/.runtime/media-migration-backup"
```

核绝对来源、目标、文件数和总 bytes 后，追加 `--execute --confirm-stopped`。命令先保存 DB dump、原媒体 tar、配置副本和逐文件清单，复制并重新计算每个 SHA-256；只有全部通过才原子切配置 `data_dir`。如失败，配置仍指旧根；保留部分目标与备份供检查，勿直接删除。**停机时**先核 `doctor`、清单、DB 数量及本机 metadata／WD／衍生渲染读取；然后重启 Web／worker，**服务就绪后**再用 HTTP 核原图／预览／下载与私图 ACL、worker 状态。**旧根保留**；切换后若有新上传，回退配置前必须先停写并把新对象反向复制校验到旧根，否则新图会失联。远端 S3 与源 Lychee 资料不在此命令范围。

2026-10-27 本机开发实例实测：从 `.runtime/media` 复制到 `.runtime/storage`，清单 1,893 文件／503,403,583 bytes（原图 631、衍生图 1,262）；来源与目标逐文件 SHA-256 均一致，旧根留存。DB v35、632 媒体／123 相簿不变；公开原图／缩图／预览 200、私图原图 404，metadata、WD 与衍生渲染读取通过。备份位于忽略版控的 `.runtime/live-resource-migration-v35-20261027`；先前 v34 完整备份位于 `.runtime/backups/gallery-20261027-235006-435a1075`。

定期检查备份可读、哈希和 S3 独立副本。清理只针对明确完成的临时任务目录、过期缓存与轮转日志；原图、衍生图、站点资产、数据库及备份须经现有预览／确认或人工恢复流程，不在安装／启动时扫描删除。
