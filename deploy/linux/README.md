# 原生部署文件

`install.sh` 在完整发布源树安装锁定依赖及独立 Python，可选重新构建前端；不会执行 schema 更新或启动服务。`run.sh` 是 systemd 的薄入口，只选择 Web/worker 命令。`planisphere@.service` 以低权限账号启动，配置位于受限 EnvironmentFile，stderr 交给 journald。

`openresty.conf.example` 仅适用于中心 TLS 网关直连原生 VM 的专用域名根路径，覆盖转发头，阻止上游旧 API/静态私图入口。后台 `app/settings/proxy_settings.py` 的下载片段保持同一端口/信任策略。修改时运行 `tests/test_proxy_settings.py`，实际网关验收必须另做。

`backup.sh` 与备份 service/timer 是显式启用的离线维护窗口：停止当时活动的 planisphere 模板服务，调用业务备份模块，退出时恢复原服务。不能覆盖未被 systemd 管理的写者。不会自动删除旧备份或代替异机复制/失败告警。

安装、首管 SSH 流程、权限、模型、备份还原和升级边界见 [Linux 部署](../../docs/LINUX_DEPLOYMENT.md)。WSL 语法/隔离功能测试不等于云端 systemd/TLS 已验收。
