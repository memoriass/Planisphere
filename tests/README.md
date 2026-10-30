# Gallery 测试边界

WD 标签流程与队列测试对模型就绪检查和推理分别使用测试替身，不依赖开发机模型缓存，也不表示验证了真实模型效果。缺模型阻止激活的路径另有测试覆盖；真实模型推理按显式本机验收记录单独报告。

`conftest.py` 要求 `GALLERY_TEST_DATABASE` 指向专用 `gallery_test` 或 `gallery_test_*`，并在每个 fixture 清理测试资料；**不要**把 live URL 用作测试库。并行验收须使用不同数据库或串行安排唯一写者。`scripts/gallery-test.ps1` 在独立 test venv 同步锁定依赖，并在进程内构造 `gallery_test` URL，不输出数据库密码。

按改动选择相邻测试：`test_upgrade.py` 核 schema 版本与旧数据，`test_flow.py` 核相簿、媒体、worker 与 ACL，`test_product.py` 核账户／设置，`test_search.py` 与治理测试核筛选及正式标签，`test_storage.py`、`test_storage_migration.py` 核模拟 S3、确认迁移及并发交错。`test_scale.py` 只生成合成元数据，`test_native_worker_delivery.py` 使用磁盘合成图片；两者的计时不代表真实浏览器、远程存储或正式并发容量。

结构调整需验证应用导入、endpoint 名、迁移锁与版本顺序，并执行相关 Gallery 测试。带真外部服务的测试须有明确配置；未配置时不声称已验证 SMTP、远程 S3 或联网搜图。v1 升级回放须同时还原旧字段结构，不能只修改版本号。CI 使用原生 PostgreSQL 的独立测试库；可选真实 Nginx 测试由 `NGINX_TEST_EXE` 启用并读取当前 `deploy/linux/openresty.conf.example`。
