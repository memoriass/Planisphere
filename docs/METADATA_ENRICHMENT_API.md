# 管理员元数据补充 API（M6 第一批）

持续自动处理及历史补齐的新增契约见 [METADATA_AUTOMATION_API.md](METADATA_AUTOMATION_API.md)；本文件的单次手动预览／确认接口继续保留。

所有路径以 `/api/gallery` 为前缀。所有端点只允许已登录管理员；涉及图片时还须通过原有相册／媒体拥有者 ACL，管理员身份本身不解锁别人的私图。写入使用现有 CSRF。配置默认停用，保存配置不触发查询。

## 能力与设置

- `GET /admin/metadata/providers` → `{items:[ProviderStatus]}`，固定返回 `filename`、`vision`、`danbooru`、`saucenao`。`filename` 是随时可试的纯本地解析，不外发；其余未配置时为 `unconfigured`。
- `PATCH /admin/metadata/providers/{provider}` 收 `{version,enabled,baseUrl?,model?,apiKeyAction:"keep"|"replace"|"clear",apiKey?,minimumIntervalSeconds,shortWindowBudget,dailyBudget,timeoutSeconds,maxRetries,cooldownSeconds,allowedAlbumIds:number[],allowedUserIds:number[]}`；仅 `vision|danbooru|saucenao`，返回更新后的 `ProviderStatus`。`baseUrl`、`model` 仅适用于 `vision`；其他服务目标固定为官方域名。密钥只写，响应仅 `apiKeyConfigured`；Danbooru 首批使用匿名 MD5 查询，不接受新 API Key。`vision` 的 Base URL 须指向兼容 `/chat/completions` 的服务；可用本机服务地址。
- `POST /admin/metadata/providers/{provider}/test` 收 `{confirmTransmission:true}`，返回 `{ok,latencyMs,detail,nextAllowedAt}`。测试调用也计入共享间隔／预算；只使用固定测试文本或合成图，不取图库图片。未配置、暂停、限流分别返回明确错误。

`ProviderStatus` 至少包含 `{provider,version,enabled,state:"ready"|"disabled"|"unconfigured"|"cooldown"|"paused",baseUrl?,model?,apiKeyConfigured,authPaused:boolean,minimumIntervalSeconds,shortWindowBudget,dailyBudget,timeoutSeconds,maxRetries,cooldownSeconds,allowedAlbumIds,allowedUserIds,localWindowUsed,localDailyUsed,nextAllowedAt,remoteRemaining}`。`remoteRemaining:null` 表示未知；所有额度是本系统的保守预算，并非第三方官方额度。只允许显式列入的用户／相册使用外部提供者；空列表不表示全库授权。

首批固定边界：同一提供者并发 1，任务按提交的 `providers` 顺序排队；正结果缓存 7 天、无结果缓存 1 天；SauceNAO 相似度低于 70% 不入候选。视觉模型只接受结构化的标题与标签建议，Danbooru 只接受精确 MD5 命中。以上暂不显示为可调表单；本地预算、超时、重试和范围字段均有后端实际消费者。

## 范围确认、任务与候选

- `POST /admin/metadata/preview` 收 `{scope:{mediaIds:number[]}|{albumId:number,limit:number},providers:("filename"|"vision"|"danbooru"|"saucenao")[]}`，返回 `{previewId,expiresAt,mediaIds,excluded:[{mediaId,reason}],transmissions:[{provider,destination,dataCategories,mediaCount}],counts:{selected,eligible}}`。单张或相册直属图片，批量上限 20；不递归、不扫描全库。仅准备范围，不发外网请求。
- `POST /admin/metadata/jobs` 收 `{previewId,confirm:true}` → `{jobId,status:"queued"}`。只有有效预览及明确确认才能入队；预览已说明每个目的服务、MD5／图片等数据类别和选中素材。相同素材与提供者的活跃任务合并，返回既有 jobId。
- `GET /admin/metadata/jobs?limit=20` → `{items:[Job]}`；`GET /admin/metadata/jobs/{id}` → `Job`；`POST /admin/metadata/jobs/{id}/cancel` → `Job`，只能取消仍在排队的项目。`Job` 含 `{id,status:"queued"|"running"|"ready"|"partial"|"failed"|"cancelled",providers,mediaIds,total,completed,failed,error,nextAllowedAt,createdAt,updatedAt}`。失败可用 `POST /admin/metadata/jobs/{id}/retry` `{confirm:true}` 重新排队；受共同限流约束。
- `GET /admin/metadata/media/{id}/candidates` → `{items:[Candidate]}`。`Candidate` 含 `{id,provider,matchedBy:"filename"|"md5"|"image"|"vision",score,title,creatorName,sourceProvider,sourceId,sourceUrl,tags:[{name,category}],fieldProvenance,retrievedAt,status}`；每个字段需标明依据，不能从视觉模型猜作者、Pixiv ID 或来源。
- `POST /admin/metadata/media/{id}/candidates/{candidateId}/apply` 收 `{version,fields:("title"|"creatorName"|"sourceProvider"|"sourceId"|"sourceUrl"|"tags")[],confirm:true}`。`version` 为当前 `metadataVersion`，不符回 409；默认只补空字段，不覆盖人工资料。选中 `tags` 会在持有作品行锁时原子追加至真实 `PostTag`，保留全部现有人工标签并可经搜索命中；首批不提供替换或删除标签，不能仅修改候选 JSON。返回 `{appliedFields,skippedFields,metadataVersion}`。

预览和任务绑定当时的提供者设置版本（含接收地址）；确认前或执行前改了设置就要求重新预览。任务领取时再次核对提供者启用、账户／相册授权、媒体拥有权及状态。外网故障保留失败状态，不冒充无结果。数据库维护跨 worker 的最小请求间隔、短窗／每日预算、Retry-After 冷却及有界重试；401／403 会将提供者标记 `paused`，后续排队项不得继续外发，更新密钥／接入点或明确重新启用后才能恢复。只缓存同一获授权范围内的查询结果，正负结果分开过期；强制刷新也不越过间隔与预算。Danbooru 仅发送原件 MD5，SauceNAO 发送缩小的图片，视觉模型发送缩小的图片；不生成公开图片 URL。结果只是可编辑候选，绝不自动写正式元数据。

Danbooru 的 `posts.json?md5=<hash>` 分支按[官方控制器](https://github.com/danbooru/danbooru/blob/master/app/controllers/posts_controller.rb)返回单个帖子或 404；适配器会再次核对回传 MD5。视觉模型按 [OpenAI Chat Completions 图片输入格式](https://developers.openai.com/api/reference/resources/chat)发送缩小图片的数据 URL；具体兼容程度取决于管理员填写的服务。

SauceNAO [官方 API 页面](https://saucenao.com/user.php?page=search-api)目前对开发环境返回 403，真实账户限额和远端兼容性尚未验证；[官方隐私／条款](https://saucenao.com/legal.html)说明上传查询图会被短时保存并按账户／IP 限额。适配器使用 POST multipart 的图片字段和 JSON 响应，在本机模拟及解析测试通过前默认停用；界面应标明“真实远端待配置／验证”，不能把模拟通过称为正式接通。
