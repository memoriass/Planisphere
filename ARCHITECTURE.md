# Planisphere 架构与维护边界

当前预发布为 `0.1.0-rc.2`，schema v38；文件树、锁定依赖、源码包与跨平台验证见 [预发布检查](docs/RELEASE_CHECK.md)。Git 保存代码与维护文档，实例资源不进入版本库。

背景移除是独立的二次元试用能力：`routes/background_routes.py` 验证请求，`app/media/background_removal.py` 处理任务权限与确认另存，`background_worker.py` 运行本机固定模型和过期清理，`background_model.py` 在加载前核 SHA-256。单独 `background-removal` worker 持数据库锁并复用 CPU session；常规 `all`／`general` 不运行推理。临时结果只对发起人开放；就绪、有效下载及首次另存延长有效期，自动预览和轮询不续期；下载和按数据库期限清理通过行锁串行化。另存经过上传服务并与回执同交易提交。详见[背景移除 API](docs/BACKGROUND_REMOVAL_API.md)。

Planisphere 以 Python、PostgreSQL 和 React 构建本机图库，沿用上游 Szurubooru 的 `User`、`Post`、`Tag`、`Pool` 模型。Gallery 的受控 HTTP 入口是 `/api/gallery`；私密媒体不能经上游静态 `/data` 路径公开。

```text
README.md / ARCHITECTURE.md   用户入口 / 当前架构
frontend/                     React 页面、组件、服务、语言与样式
app/                          账户、相簿、媒体、标签、搜索、元数据、设置、存储、维护
routes/                       Flask 组装、Blueprint、鉴权与请求适配
database/                     Gallery 模型登记和 PostgreSQL 迁移
workers/                      独立后台进程与队列调度
config/                       集中路径、运行配置、诊断、轮转日志与无秘密示例
tests/                        专用 gallery_test 的验收测试
scripts/                      Windows 原生安装、启动、测试与 Moto 演示
deploy/linux/                 Linux 安装、systemd、离线备份与中心 OpenResty 模板
pyproject.toml / uv.lock      Gallery 运行及测试依赖的唯一声明与锁定
docs/                         用户、API、维护及验收资料
server/szurubooru/            保留的上游代码；gallery/ 仅兼容旧命令
实例根（默认 .runtime/）       私有配置、媒体、模型、临时文件、日志、备份和可选 PG
```

目录入口见 [业务模块](app/README.md)、[HTTP 层](routes/ROUTES.md)、[数据层](database/DATABASE.md)、[worker](workers/README.md)、[配置](config/README.md)、[资源与恢复](docs/RESOURCE_LAYOUT.md)、[测试](tests/README.md)、[前端架构](frontend/ARCHITECTURE.md)和[文档导航](docs/README.md)。`server/szurubooru/` 保留实际依赖的上游代码与历史模块，来源见 [NOTICE.md](NOTICE.md)。旧 `client/`、Compose、容器发布流程与安装脚本已从发布树退役，`deploy/linux/` 是原生部署入口。Linux 隔离验收和实际云端验收分开记录，步骤见 [原生部署](docs/LINUX_DEPLOYMENT.md)。

## 启动和数据流

`scripts/gallery-setup.ps1` 预检 Python 3.12／3.13、uv／Node、实例根、数据库连接或本机 PG 端口；只有明确 `-Initialize` 才用根 `pyproject.toml`／`uv.lock` 同步实例 venv、创建资源和初始化空库。Moto 属于演示／测试组；`server/requirements.txt` 仍是上游项目清单，不是 Gallery 运行依赖来源。新实例配置位于 `<实例根>/config/gallery.yaml`，可使用既有 PG 或独立本机 PG；测试库及演示数据均需另行选择。脚本签发只显示一次的一小时本机首管员授权码；Web 的首次表单还要求回环访问、CSRF 与确认，数据库锁保证只有一个首管员。普通开放注册不能抢占空库，已有账号不再出现向导。`init` 对空库建立 schema，对当前版本的既有 Gallery 库直接返回；旧版本库不会隐式升级，须停写、备份后明确执行 `upgrade`。

`scripts/gallery-run.ps1` 为选定实例运行 `python -m app serve|worker`；`app/__main__.py:main()` 是唯一命令实现，根 `main.py`、安装后的 `planisphere` 和旧 `python -m szurubooru.gallery` 均转入它。editable 安装把上游 `szurubooru` 映射到 `server/szurubooru`；上游配置从固定 `server/` 路径读取，实例配置和环境覆盖由 `config/runtime.py` 加载，资源路径集中在 `config/paths.py`。Web 和 worker 只检查 schema，不隐式升级、搬文件或下载模型。`doctor` 提供离线诊断，管理员资源 API 只对管理员显示必要路径。

`routes/web.py` 组装 Waitress 所用 Flask 应用、静态前端、Cookie／CSRF、Bearer 白名单、Host／代理边界及错误响应。衍生图先核 ACL 再作私有 ETag 重验，原图及拒绝响应不缓存；不把私有目录作为静态目录公开。`routes/product_routes.py` 保留稳定 Blueprint 名和 endpoint；其他路由处理请求验证、权限入口和事务提交。后台 `workers/runner.py` 轮转各持久队列并对单队列异常退避；可将 general、metadata 和 local-tags 分进程运行，避免 WD 长任务阻塞其他组。新版按进程组记录心跳，管理诊断依覆盖关系分开显示队列状态；旧共享心跳仅证明至少一个旧 worker 活着。多实例同一主机预览可设不同的 `GALLERY_SESSION_COOKIE_NAME`，避免浏览器跨端口共享会话名。

```mermaid
flowchart LR
    UI[frontend] --> HTTP[routes]
    HTTP --> Logic[app 业务模块]
    Queue[workers] --> Logic
    Logic --> PG[(PostgreSQL)]
    Logic --> Media[本机媒体或 S3 位置]
```

## 持久状态和权限

`database/models.py` 汇总分域模型，但每张表只注册一次。`database/migrations.py` 在 PostgreSQL 事务中取得 advisory lock，按已发布顺序执行 `migration_steps.py`；源码当前 schema 为 v38，2026-10-30 本机 8787／8788 已部署同版，升级须停写并明确执行。变更版本须同时核对模型、新库初始化、历史升级、测试和契约。长期账户、相簿、媒体、配置、审核与作业进度入 PostgreSQL；原图和衍生图在配置的媒体根或对象位置，`pg_dump` 不包含文件。Linux 隔离实例的安装、私图上传、worker、备份及恢复已验证；真实云端与中心 OpenResty 联调尚未验收，具体门槛见[云端部署前审查](docs/CLOUD_DEPLOYMENT_READINESS.md)。

相簿读写核完整祖先 ACL；公开探索、封面、集合成员和媒体读取只返回整条路径公开的内容。Cookie 写入需 CSRF；个人 Bearer 只接受明确 endpoint 与 scope，不能获得管理能力。令牌仅保存摘要，配置密钥只写。上传由业务模块重新核格式、配额、组策略和位置容量。需要持久或批量变更的操作保留预览／确认边界；元数据提供者和 WD 输出只是候选，人工值优先。网络失败保留错误状态，不伪装为空结果。

服务端目录导入的持久扫描快照与逐项回执由 `database/import_models.py` 保存，管理员先审阅目录映射、原图哈希和可见性再确认；worker 经既有上传与相册服务处理。相册变更共用的 owner 锁保护最终 ACL 重验，媒体记录和导入回执同事务提交，避免提交后中断造成重复。来源只读、错误和未判定项可检查；详情见 [导入契约](docs/DIRECTORY_IMPORT_API.md)。恢复命令仅预检已校验备份，并在明确确认后写入不存在的实例根与本机空数据库，失败保留现场，不自动清理原数据。

透明分析对静态原图及有界动画使用相同的原尺寸像素判定，`alpha_state` 区分未处理、已判定、超限未知与读取失败。本人旧图回填按可选相册子树、媒体 ID 游标分批预览并确认；范围、状态筛选和继续游标随任务持久化，未知与失败不会反复占据默认队首。完整状态及重试边界见 [透明回填契约](docs/ALPHA_BACKFILL_API.md)。

实例根与配置的数据根不入 Git。新安装按[资源布局](docs/RESOURCE_LAYOUT.md)将秘密、原图／衍生图、公开站点资产、模型、tmp／cache、轮转日志及备份分开。上传先暂存并核实际格式、限额和配额，再以 `app/storage/keys.py` 的相对 key 保存不可变原图；worker 生成静态封面与有界动画预览，全部读取经相簿 ACL。旧 key 仍可读；本机开发实例经明确停写、备份、逐文件 SHA-256 复制校验后将媒体根从 `.runtime/media` 切到 `.runtime/storage`，旧根保留。`server/config.yaml` 与旧 WD 路径仍兼容。新站点图片写入 `storage/site-assets` 并由 API 提供，旧 BLOB 仍可读。`gallery-backup.ps1` 归档 DB、当前媒体根、必要配置与哈希；远端 S3 对象及 Moto 演示快照另行保存。缺 WD 模型只影响本机打标。真实外部 SMTP／S3、真实 OS 中文输入法、浏览器 heap 与长列表持续滚动、令牌浏览器创建／吊销仍按[独立验收](docs/PLANISPHERE_ACCEPTANCE.md)记录。

## 修改与验证

按职责修改[账户](app/accounts/ACCOUNTS.md)、[相簿](app/albums/ALBUMS.md)、[媒体](app/media/MEDIA.md)、[标签](app/tags/TAGS.md)、[搜索](app/search/SEARCH.md)、[元数据](app/metadata/METADATA.md)、[设置](app/settings/SETTINGS.md)、[存储](app/storage/STORAGE.md)及[维护](app/maintenance/MAINTENANCE.md)。保持 `app/__main__.py`、`routes/web.py` 和 `workers/runner.py` 薄；新增功能进入相应业务模块。稳定约束写在本文件及就近模块说明，实际交付证据记在[后端进度](docs/PLANISPHERE_BACKEND_PROGRESS.md)。

`tests/conftest.py` 只接受数据库名 `gallery_test` 或 `gallery_test_*`，fixture 会清理数据，不能指向 live 库；并行测试使用不同专用库或串行安排写者。结构变更核导入、endpoint、迁移锁／版本，再运行相关测试和 `git diff --check`；跨模块移动运行较广 Gallery 套件。规模探针与依赖真 Nginx 的代理测试须分别报告，不把中断或未跑的测试记为通过。
