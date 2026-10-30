# 0.1.0-rc.2 预发布检查

检查日期：2026-10-30。数据库 schema v38；Python 包版本 `0.1.0rc2`，前端和 Git 标签使用 `0.1.0-rc.2`。

rc.1 的 Windows 全量结果见下文；其首次干净 Linux CI 为 217 通过、8 失败、2 跳过。失败暴露 WD 流程测试依赖开发机模型，以及首次孤立文件清理受主机启动时长影响。rc.2 修复首次扫描，并隔离 WD 工作流测试的模型依赖、增加真实缺模型阻止激活检查；相关 24 项本机测试通过。rc.1 候选转为草稿，仅保留历史标签用于追溯。

## 文件树与来源

- 业务、HTTP、数据库、任务、配置、前端分别位于根目录独立模块；架构与就近模块说明随源码归档。
- 旧客户端、Compose、Docker 镜像发布流程与上游安装脚本从发布树移除。开发机保留忽略版控的可恢复副本；不删除上游 Git 历史和许可证。
- 当前部署入口是 `deploy/linux/` 和 `scripts/`；CI 使用锁定依赖、原生 PostgreSQL 和当前 `tests/`。
- 私有实例、原图、数据库、配置密钥、模型、缓存及构建临时目录不进入 Git；仅源码包可包含预构建的 `frontend/dist`。
- 相对 Markdown 链接检查通过；拟归档路径中未发现运行数据或高置信密钥格式。此检查不等同于正式安全审计。

## 实际验证

- Windows、Python 3.13、独立 PostgreSQL `gallery_test_rc1_*`：`pytest -q tests --tb=short --maxfail=4 --junitxml=...`，**226 passed, 1 skipped**，238.53 秒。设置了 `NGINX_TEST_EXE`，真实 Nginx/Waitress 的私图与上传限制测试通过。
- 跳过项：`test_one_group_stops_without_masking_other_workers` 需要显式启用原生进程测试，未将其计为通过。
- 两条旧 v1 升级夹具补还原历史列；v34 升级夹具移除全部后续版本标记；标签默认分类测试自行创建分类，不依赖别的测试遗留数据。
- `npm run build --prefix frontend`：TypeScript/Vite 成功。现有主包大于 500 kB 警告保留，未为消除警告而调整阈值。
- `uv lock --check`、`git diff --cached --check`、三个 Linux shell 入口 `bash -n` 均通过。
- 此前同版部署逻辑已在 WSL Ubuntu 22.04/Python 3.12/PG14 隔离实例验证初始化、三层私图、worker、备份和恢复；详见 [云端准备记录](CLOUD_DEPLOYMENT_READINESS.md)。

rc.2 干净 Linux CI 已通过：[运行 41032095912](https://github.com/memoriass/Planisphere/actions/runs/41032095912)，代码提交 `8d39e87d6ae3d7b786f751f9f21d3fd95377f75e`。Ubuntu 24.04、Python 3.12、原生 PostgreSQL：**226 passed, 2 skipped**，173.20 秒；前端构建、锁定安装、diff 和 shell 检查成功。两项跳过为未配置真实 Nginx 及未显式启用的原生多进程测试；真实 Nginx 已在上述 Windows 检查通过。最终归档提交仅补充此验收文档，未改变被测代码。

## 试运行边界

中心 OpenResty 的实际云端 TLS、网络、防火墙、服务重启、外部 S3/SMTP 和生产负载仍待目标主机验收。先部署空实例，验收后再决定是否迁移旧数据。现有图库服务、图片和数据库在本次归档中未切换或迁移。

源码包由 `python scripts/gallery-release.py --output <新文件.tar.gz>` 生成，包含 Git 提交、工作区状态、schema 和逐文件 SHA-256 清单。包的 `.sha256` 文件用于下载校验；不包含实例备份。
