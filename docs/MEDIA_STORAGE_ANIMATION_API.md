# 媒体存放与动画预览契约（v35）

上传先写入实例根 `tmp/uploads/<随机 ID>`，服务端按解码结果核格式，再写受管原图；数据库引用和缩图任务最后提交。提交失败时删除本次本机文件或新 S3 对象，原文件名只用于展示及安全下载名。新原图 key 是 UTC 上传年月下的 `originals/<owner-id>/<YYYY>/<MM>/<资源 ID 前两位>/<资源 ID>.<解码扩展名>`；`storage_key` 保存这个相对 key。旧 32 位 key 仍按 `originals/<前两位>/<key>` 读取。新衍生 key 是 `variants/<media-id>/v1/<处理 ID>`，下面有 `thumb.webp`、`preview.webp` 和可选的 `animation.webp`；旧 key 继续兼容。相册或集合只保存逻辑引用，不驱动物理重命名或复制。

`GET /api/gallery/site` 的 `uploadCapabilities.formats` 是当前服务端解码器可接受的格式；是否允许某个用户上传，仍取站点与角色组 `allowedFormats` 的交集。AVIF 只在本机 Pillow 声明支持时出现，静态 AVIF 才列入本轮能力。GIF、动态 WebP、APNG 都作为相应 GIF／WEBP／PNG 格式上传。

`GET /api/gallery/media/{id}` 与列表项保留静态 `thumbnail` 和 `preview`，并增加 `animated`、`animationStatus`、`animationReason`、`animationPreview`：

| 状态 | 行为 |
| --- | --- |
| `none` | 静态图，无播放入口 |
| `ready` | `animationPreview` 为同 ACL 的 `/api/gallery/media/{id}/animation`，类型 `image/webp`；前端在作品页明确播放／暂停，列表只载静态封面 |
| `static_only` | 原图仍可下载，静态预览可用；显示 `animationReason`，不可把它标为完整动画 |

动画预览最多 120 帧、60 秒、总解码 1.2 亿像素、总输出 4000 万像素及 30 秒处理时间；输出边长至多 960 像素。保留有效源帧延时、循环与透明通道；APNG 有独立默认封面帧时从实际动画首帧开始。水印作用于每一帧。超限回 `static_only`，不改变原图字节。路由对原图和全部衍生图使用相同相册 ACL。前端暂停时卸载动画 URL，离开作品页停止请求／播放，并显示加载与错误状态。

旧 live 数据升级 schema 后仍按旧 key 与配置根读取；需要对旧动画建立播放预览时通过明确的衍生图重建作业执行。资源根迁移是单独的停写、备份、复制校验与配置切换操作，绝不能混入新实例 `init`。
