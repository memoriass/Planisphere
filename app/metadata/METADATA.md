# 元数据与本机标签服务

`metadata_settings.py`、`metadata_providers.py` 定义有版本的提供者设置、只写密钥、预算与适配；`metadata_jobs.py`、`metadata_worker.py` 获取候选，`metadata_apply.py`、`metadata_review.py` 按字段或逐项确认应用。`metadata_automation.py`、`metadata_backfill.py`、`metadata_runtime.py`、`metadata_scope.py`、`metadata_schedule.py` 控制持续策略、历史游标、时段与去重；`metadata_diagnostics.py` 只用合成图测试连接和真实候选能力。

`local_tagger.py` 从 `.runtime/wd-vit-tagger-v3/<固定 revision>` 加载经 SHA-256 核对的 ONNX 与标签表；`local_tag_policy.py`、`local_tag_backfill.py`、`local_tag_worker.py`、`local_tag_review.py` 保存独立的范围、队列、候选与拒绝。模型推断及第三方结果只是候选，人工值优先；外发只在管理员已确认的目的、素材范围和预算内运行。网络错误、无匹配和未配置是不同状态，worker 重启依持久 claim／lease 恢复。

变更时对照 `docs/METADATA_AUTOMATION_API.md`、`docs/LOCAL_TAGGING_MODEL.md`、`docs/LOCAL_TAGGING_API.md`。验证 `test_metadata_enrichment.py`、`test_metadata_operations.py`、`test_local_tags.py`；真外部账号未配置时只报告模拟／本机结果。
