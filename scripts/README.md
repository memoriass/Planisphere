# 本机脚本

`gallery-release.py` 在前端构建后封装当前完整源树与静态产物，逐文件摘要和 Git 状态记录在 RELEASE-MANIFEST.json；不自动提交、不包含实例、密钥和模型。原生 Linux 安装/运行/systemd/可选离线备份模板在 `deploy/linux/`，使用 [Linux 部署说明](../docs/LINUX_DEPLOYMENT.md)，不使用旧容器模板。

`gallery-setup.ps1` 先预检，带 `-Initialize` 才以根 `uv.lock` 同步实例 venv 并创建资源；支持本机或现有 PostgreSQL，测试库仅由显式 `-CreateTestDatabase` 建立。本机 PG 的 `pg_ctl` 使用独立隐藏进程和文件输出。`gallery-run.ps1 -InstanceRoot ...` 运行 Web 或指定队列 worker；`gallery-test.ps1` 将 test 依赖同步到独立 `.runtime/test-venv`，只对专用 `gallery_test` 执行 pytest。`gallery-backup.ps1` 备份 DB、当前配置媒体根与必要配置并记录校验；演示与 Moto 脚本只操作各自的本机样本。

`gallery-performance-fixture.py` 仅接受本机 `gallery_perf_*` 数据库、明确实例根及双确认参数，在空实例生成标识清楚的合成文件与元数据；清单记录规模、模板和完成状态。此工具不清理或覆盖现有图库。

`gallery-restore.py` 对清单、dump、媒体归档和空目标做只读预检；目标数据库 URL 仅从 `GALLERY_RESTORE_DATABASE_URL` 读取，明确确认后才写新实例根和空数据库。执行失败保留现场，不清理原图库；参见[恢复步骤](../docs/RESOURCE_LAYOUT.md)。

日常入口和停止方式见 [快速入门](../docs/GALLERY_QUICKSTART.md)。脚本设置 `PYTHONPATH` 后运行 `python -m app`，不依赖调用者 cwd；旧 `python -m szurubooru.gallery` 仅保留命令兼容。升级须先停 Web／worker、备份，再明确执行 `upgrade`；`doctor` 只显示资源状态，不回显连接秘密。需要搬实例媒体根时，另用 `python -m app migrate-resources --target ... --backup-dir ...` 预览，停写后加 `--execute --confirm-stopped`，逐文件复制校验后才切配置，原目录留存。实例资源可在项目外，职责、清理及恢复见 [资源布局](../docs/RESOURCE_LAYOUT.md)。
