# 设置与个人偏好服务

反代片段统一使用原生 8787，供中心 OpenResty 直接连接 VM；显式覆盖转发头、拒绝错误 Host、关闭 API 缓存和写请求重试，不串接旧容器 Nginx。完整部署及实测边界见 [Linux 部署](../../docs/LINUX_DEPLOYMENT.md)。

`settings.py` 是基础站点设置；`appearance.py`、`branding.py`、`homepage.py`、`site_content.py` 管理可公开的品牌、背景、首页与公告。`groups.py`、`upload_settings.py`、`user_preferences.py` 合并站点、组与个人的上传限制和位置选择；`interface_preferences.py` 只保存本人语言／主题；`proxy_settings.py` 控制可信 Host、HTTPS、外部基址；`watermark.py` 只处理新衍生图或明确重建的预览，不改原图。

新实例的背景、Logo 与 favicon 由 `site_assets.py` 写入实例 `storage/site-assets`，数据库保留摘要和版本；公开资源仍只经对应 Gallery API 提供。旧实例已有的数据库图片 BLOB 可继续读取，不在升级时搬动。无引用文件不在读请求或安装时自动删除；资源清单见 [资源布局](../../docs/RESOURCE_LAYOUT.md)。

管理设置使用版本号和完整字段验证，旧版本写入返回冲突；读取只暴露可公开字段，密钥不回传。个人偏好按当前登录用户读写，失效的默认相簿或位置须明确提示并安全回退。上传服务再次执行最终硬上限及组策略，不能只依前端表单。邮件链接的外部基址由 `proxy_settings.py` 决定。

修改字段时同步数据库模型／迁移、服务消费者、`routes/operations.py` 或 `identity_discovery.py`、`docs/GALLERY_API_V2.md`。相邻测试为 `test_groups.py`、`test_upload_settings.py`、`test_proxy_settings.py`、`test_watermark.py` 和对应设置测试。

反代示例按单图／批次的有效 request body 上限较大值加 multipart 余量生成；诊断分别报告两者及 Waitress 上限，示例不表示真实外部代理已部署或检测。
