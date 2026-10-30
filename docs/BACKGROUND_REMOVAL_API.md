# 本机背景移除试用 API（schema v38）

用户主动选择一张当前可读的静态图，在本机 CPU 生成临时透明 PNG；这与透明检测或 WD 标签无关，不上传到外部推理服务。图片本身可能存放在站点已有的远端存储，因此按原存储策略读取。模型或依赖未安装时返回清晰错误；动画及超过 1600 万像素的原图拒绝处理。结果就绪时起保留 24 小时；有效下载和首次确认另存会把有效期延长至该操作之后至少 24 小时。后台预览、详情、列表和轮询不续期，过期、缺文件或无权请求不能复活结果。等待处理时的排队期限仍单独为创建后 24 小时。专用 worker 以数据库有效期为准清理临时文件；未另存的过期任务记录七天后清理，已另存回执保留以支持幂等。处理时间依机器及队列而异，不提供虚构百分比。

- `GET /api/gallery/background-removal/status`：登录后返回 `{available, model, trial, reason}`；`trial: true` 明确表示二次元人物抠图试用，`available` 是模型文件已校验，不代表 worker 心跳正常或视觉质量通过。
- `POST /api/gallery/media/{mediaId}/background-removal`，JSON `{"confirm":true}`：校验当前源图 ACL，返回 202 `{jobId,status,expiresAt}`。缺模型 503，动画或过大图片 400，不能读取的源图 404。
- `GET /api/gallery/media/{mediaId}/background-removal/jobs`：校验源图当前 ACL，最多返回本人该图最近 10 项，倒序 `{items:[{id,status,error,expiresAt,savedMediaId,savedAlbumId}]}`。页面离开或刷新后可重新发现。
- `GET /api/gallery/background-removal/jobs/{jobId}`：返回同样的任务字段；状态 `queued`、`processing`、`ready`、`failed`、`expired`。只允许发起人且源图仍可读。
- `GET /api/gallery/background-removal/jobs/{jobId}/preview` 和 `/download`：就绪后返回 `image/png`；download 使用附件响应并续期，响应头 `X-Background-Expires-At` 返回新的 ISO 8601 时间；服务端接受并开始交付不代表文件已保存到用户磁盘。`HEAD` 不续期。仅发起人可读，过期或文件不存在为 410，尚未就绪为 409，匿名 401，其他用户 404。响应 `private, no-store`。
- `POST /api/gallery/background-removal/jobs/{jobId}/save`，JSON `{"albumId":123,"confirm":true}`：用户明确另存到本人可写嵌套相册，返回 `{mediaId,albumId,expiresAt}`；成功首次另存会在同一事务续期，此功能当前没有其他引用消费者。源图不覆盖，私密来源不允许保存到完整祖先路径均公开的相册。实际 PNG 按现有上传服务的格式、容量、配额和存储位置策略校验；同任务、同相册重复确认返回同一媒体 ID 和当前有效期，不再次续期；换目的相册返回 409。过期后可取回既有另存回执，但不能新建另存或恢复临时文件。正式另存媒体不随临时文件清理。

使用独立 `background-removal` worker；站点通用 worker 不做推理。数据库锁限制同一实例同时只有一个专用 worker 持有可复用的 CPU session，避免多个常驻模型副本。下载和清理通过任务行锁串行化；后台分批扫描孤儿临时文件，不依文件 mtime 删除仍有数据库记录的 PNG。试用模型固定为作者 `skytnt/anime-seg` 的 `isnetis.onnx`，针对二次元人物，复杂背景可能误删肢体、道具和头发或留下残影，须人工预览；下载及哈希说明见模块文档。接口均为 cookie＋CSRF 现有规则；只有明确下载的 GET 会续期。
