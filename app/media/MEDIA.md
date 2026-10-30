# 媒体模块

临时抠图孤立文件清理在 worker 首次轮询即可执行；五分钟间隔仅适用于已经执行过的扫描，不能依赖主机已启动五分钟。

`background_model.py`／`background_removal.py`／`background_worker.py` 是独立的二次元抠图试用：固定 `skytnt/anime-seg` 作者 revision `493cb60893f47441b26ec4fb9a306bce9e342982` 的 `isnetis.onnx`，176,069,933 bytes，SHA-256 `f15622d853e8260172812b657053460e20806f04b9e05147d49af7bed31a6e99`，模型权重与项目为 Apache-2.0，rembg 为 MIT；来源 [模型卡](https://huggingface.co/skytnt/anime-seg)及 [rembg](https://github.com/danielgatis/rembg)。由明确命令 `python scripts/gallery-install-background-model.py` 安装并校验，Web／worker 不自动下载。专用单实例 CPU worker 用 rembg 2.0.86 和 ONNX Runtime 处理静态图片，生成 PNG 的 alpha 为原始 alpha 与预测遮罩相乘。结果仅发起人短期可读；有效下载及首次确认另存续期，详情和自动预览不续期；文件清理由数据库时间及任务行锁控制。再次确认才经上传服务另存、保留源图、执行现有配额／存储规则。复杂插画可能漏掉肢体、道具、细发或留下残影，必须检查预览，不代表效果验收通过。契约见[背景移除 API](../../docs/BACKGROUND_REMOVAL_API.md)。

`media.py` 创建与读取 Post／Gallery Media，上传先写实例 `tmp/uploads`，按实际解码内容核格式、像素、配额和位置，再持久化原图，最后提交数据库；失败回滚配额并清理本次 staging／本机对象／S3 对象。`artwork.py` 管理作品字段及保守文件名回退；`thumbnail_worker.py` 领取持久 claim／lease，`variants.py` 生成静态 WebP 缩图、预览及有界动画 WebP。`transparency.py`、`alpha_backfill.py` 分析透明图，`duplicates.py` 只显示当前用户可见的候选。

透明分析对动画按原尺寸帧检测，不用缩图后的 alpha 推断；共享 `limits.py` 帧数、像素及时间预算。`has_alpha` 为判定结果，`alpha_state` 区分未处理、已判定、超限未知和失败。回填的子树、游标与重试选项持久化，任务提交前重核所有权和范围；详情见 [透明回填契约](../../docs/ALPHA_BACKFILL_API.md)。

原图和衍生图存在本机媒体根或 S3 位置，引用与处理状态在 PostgreSQL。JPEG、PNG/APNG、WebP、GIF，以及本机解码器实际支持的静态 AVIF 可上传；动画超限保留原图和带原因的静态预览。HTTP 原图及动画预览读取先核相簿祖先 ACL；缩图失败保留原图可读，成功提交只更新原 claim 所属项目。契约见[媒体存放与动画](../../docs/MEDIA_STORAGE_ANIMATION_API.md)。修改时核对 `routes/web.py`、[存储模块](../storage/STORAGE.md)、`tests/test_flow.py`、`tests/test_media_formats.py`、`tests/test_transparency.py`、`tests/test_duplicates.py` 和 `tests/test_native_worker_delivery.py`。

相簿媒体分页可用 `before` 向旧图、`after` 向新图读取相邻有界页，两者互斥且共用祖先 ACL。衍生图的 ETag 随媒体 ID、variant 和生成 claim 变化；本机与 S3 均在鉴权后条件重验，原图和无权响应不缓存。Range 暂不支持，HEAD 可取得长度和条件状态。

相簿列表在最终分页查询中一次载入单值相簿／拥有者／作品资料，减少序列化往返；其他只读范围及标签统计不复用该 loader。明确给出 `limit` 时路由不额外读取默认页大小。
