# 管理员元数据自动补充（M6 增量契约）

前缀 `/api/gallery`。所有端点仅管理员可用，且只能处理自己拥有的相册与图片；管理员身份不穿透其他人的私密素材。现有手动预览、任务与候选 API 保持可用。外部提供者仍默认停用，保存草稿或 API Key 不会外发。

自动策略的相册范围是持续授权的**唯一范围入口**。提供者设置页原有 `allowedAlbumIds`／`allowedUserIds` 只约束旧手动逐次任务，不扩大自动策略，也不会拦下已明确授权的后代相册；启用状态、接入地址、密钥与全局预算仍共用。勾选后代只包含所选根相册的内部子树，今后新建的子相册也在范围内，同级兄弟不在范围内。接入目的地址、模型或身份变更使策略失效，纯预算调整不撤销持续授权。

## 一份策略与持续授权

- `GET /admin/metadata/automation` → `{version,enabled,activeVersion,needsConfirmation,draft:{scope:{albumId:number|null,includeDescendants:boolean},providers:string[],processNewUploads:boolean,autoApply:{filenameFields:boolean,exactMd5Source:boolean,visionTags:boolean}},active:null|{...draft,providerConsentRevisions,activatedAt},summary:{queued,running,review,failed,empty,ready,backfillStatus}}`。首次草稿为空范围、仅本地 `filename`，推荐的三种受限自动写入默认勾选；未确认前不执行。
`summary.queued`、`running`、`failed`、`empty`、`ready` 按提供者任务项计数；`ready` 只表示服务处理完成，不代表字段已写入。`review` 按待审核候选计数。历史补齐进度则按图片计数。

- `PATCH /admin/metadata/automation` 收 `{version,draft}`，完整替换并校验本人相册范围及受控提供者名单；返回同 GET。只保存草稿。若已启用且范围、服务顺序、目的地对应配置或自动写入规则改变，则撤销旧持续授权并取消尚未执行的旧任务；更改纯限流预算不撤销授权。
- `POST /admin/metadata/automation/activation-preview` 收 `{version}` → `{previewId,expiresAt,scope,transmissions:[{provider,destination,dataCategories}],automaticWrites:string[],newUploads:boolean}`。只展示将持续处理的范围、目的服务、会传送的 MD5／缩小图片，以及会自动写入哪些字段，不入队。
- `POST /admin/metadata/automation/activate` 收 `{previewId,confirm:true}` → 更新后的策略。此确认授权今后所选范围内的**新上传**按策略持续处理，无需逐张确认；它不启动现有库回填。预览或队列期间若服务目的地、模型、密钥或策略发生变化，须重新预览启用；旧手动任务的 `allowedAlbumIds`／`allowedUserIds` 变化不影响自动授权。`POST /admin/metadata/automation/pause` 暂停派发，`POST /admin/metadata/automation/resume` 仅在上述确认仍有效时恢复；已有运行项会在发外网及写入前重验策略。

`filename` 只把明确解析出的标题／作者／来源补空，泛用文件名 stem 仅列候选；`danbooru` 精确 MD5 命中的来源字段可按策略补空；`vision` 只可按策略追加视觉标签到真实 PostTag。视觉标题、SauceNAO 相似来源、冲突和其他未授权字段进入待审核。人工现值永不被自动覆盖；审计记录 `automatic`、提供者、策略版本及实际写入字段／标签。自动任务复用现有提供者 CD、短窗／每日预算、Retry-After、缓存及失败重试，认证失败暂停提供者并提示修改配置。

## 历史补齐与运维队列

- `POST /admin/metadata/automation/backfill/preview` 收 `{version}` → `{previewId,expiresAt,scope,matchedCount,readyCount,snapshotMaxMediaId,transmissions,automaticWrites}`。范围取当前策略中的指定相册及可选后代；服务端记录 ready 时间截点与 ID 上界，稍后才 ready 的旧 ID 不进入已确认批次；只做有界索引计数和快照，不把全图读入内存。
- `POST /admin/metadata/automation/backfill` 收 `{previewId,confirm:true}` → `{id,status,cursor,total,queued,completed,failed,empty}`。这些数量均按图片计：`total` 是预览时 ready 图片数，`queued` 是此回填实际新建任务的图片数（重复的新上传任务不会重建），`completed` 是所选策略版本所有提供者完成的图片数（含已处理的新上传），`failed` 是终结且至少一个提供者失败的图片数，`empty` 是全部完成但没有候选的图片数。同一策略只允许一个活跃补齐；后台每轮至多派发 20 张、以 media ID 游标继续。扫到快照尾时状态为 `draining`（等待已派发项目），所有项目终结后才是 `completed`。`GET /admin/metadata/automation/backfill` 返回当前任务；`POST /admin/metadata/automation/backfill/{id}/pause|resume|cancel` 也作用于已派发但未开始的项目，暂停时不外传，取消时丢弃这些项目；取消不撤销已完成候选／写入。
- `GET /admin/metadata/automation/activity?state=review|failed|empty|recent&after=<id>&limit=20` → `{items:[{id,mediaId,jobId,provider,status,error,candidateCount,createdAt}],next}`。每页最多 50，只列该管理员策略的任务；`review` 为待确认候选，`empty` 为提供者成功但无结果，`failed` 保留网络／授权错误。既有 `GET /admin/metadata/jobs/{id}` 与显式 `POST .../retry` 可查看和重试失败项，仍受同一预算。

新上传在缩图状态变为 `ready` 的同一数据库事务中按策略范围入队，不阻塞上传 HTTP；策略手动暂停或提供者认证暂停期间仍记录待处理项，恢复后继续。每张素材与策略启用版本有唯一运行记录，重复 worker 不重复派发或自动应用。历史派发从保存的游标恢复；策略暂停时不继续派发或外传，撤销授权才取消未执行项。数据表均在现有 PostgreSQL；仍使用当前低优先度 worker，不另建调度平台。

## 2026-10-25 增量：多范围、时间与审核

以下字段扩展同一份策略，不另建规则引擎。旧策略的 `scope:{albumId,includeDescendants}` 在迁移后等价于 `scope:{albums:[{albumId,includeDescendants}]}`，原启用状态与授权范围保留。新草稿 `scope.albums` 最多 50 项，去重、按 albumId 排序；每项是本人相册，后代选项仅作用于该根，父子重叠只处理一次。空数组不能启用。`GET /admin/metadata/automation` 的 `draft` 与 `active` 均回新形状；`PATCH` 完整替换仍按版本保存，范围变化须重新预览／确认。

策略另有 `schedule:{mode:"anytime"|"daily"|"weekly",timezone:string,start:string|null,end:string|null,weekdays:number[]}`、`readyDelaySeconds:0..86400`、`readyJitterSeconds:0..3600`、`reviewMode:"all_manual"|"rules_auto"`。时间是当地 `HH:MM`，周一为 1、周日为 7；`anytime` 的起止为 null 且周日数组为空，`daily` 使用起止且周日数组为空，`weekly` 另需非空且不重复的星期数组。起止不同，跨午夜窗口归属**开始日**：例如周一 23:00–周二 02:00 属周一。时区为 IANA 名称，默认 `Asia/Taipei`。新图 ready 后将基础延迟加上一次 0 至附加延迟的随机值写入持久任务 `next_at`；重启、暂停、恢复不会重新抽取。历史派发与自动重试在窗口外等待，不启动新的远端请求。策略 `GET` 增加 `runtime:{timezone,nextWindowAt,nextRunAt,waitingReason}`；`nextRunAt` 根据当前队列、时段和共享提供者截止时间推算，无待办时为 null，不保证外部服务完成时间。原因可为 `paused|outside_window|provider_paused|ready_delay|provider_cooldown|null`；提供者自身 `nextAllowedAt` 仍给出共享预算时间。

`reviewMode=all_manual` 时所有候选只入待审，不自动写入；`rules_auto` 时只有已勾选的可靠文件名字段、精确 MD5 来源、视觉标签按原规则补空／追加，其余待审。现有启用策略迁移为 `rules_auto`，保持原授权行为。待审列表与单图候选增加 `mediaName`、`current`（当前标题／作者／来源／版本）及 `matchedBy`／`fieldProvenance`，保持素材 ACL。

审核操作：`POST /admin/metadata/candidates/batch` 收 `{confirm:true,actions:[{mediaId,candidateId,decision:"accept"|"reject",version,fields?:string[]}]}`，一次 1–20 个不同候选。接受必须提供非空 `fields` 并复用逐字段补空和真实标签追加；拒绝不得带 `fields`。返回 `{items:[{candidateId,status:"applied"|"rejected"|"no_change"|"failed",appliedFields?:string[],skippedFields?:string[],error?:string}]}`，每项独立事务保存点，局部失败不撤销其他成功项。拒绝在数据库记提供者／素材／候选内容指纹，重跑相同候选仍标拒绝且绝不自动补回。版本、管理员身份与相册拥有权在每项写入前复核；没有实际写入时返回 `no_change`，不标应用成功。旧单候选 apply 端点继续可用。

提供者设置增加 `randomExtraSeconds:0..300`，与现有 `minimumIntervalSeconds` 一起在**实际预约请求**时设置共享下一调用时间；连接测试、手动、自动、重试均走同一预约／短窗／每日预算／429 冷却，随机等待不承诺规避风控。`GET /admin/metadata/providers` 各项增加 `diagnostic:{checkedAt,connection,capability,detail}`，状态为 `not_configured|not_tested|passed|no_match|failed`。`POST /admin/metadata/providers/{provider}/diagnostics` 收 `{confirmTransmission:true,mode:"connection"|"candidate"}`，只使用独立合成 PNG／MD5，不读取用户图片。`filename` 本地测试；视觉服务使用已保存地址／模型／密钥，候选模式实际验证 JSON 候选；Danbooru 与 SauceNAO 向官方端点提交合成 MD5／图片，正确响应但无匹配记 `connection=passed,capability=no_match`，不得称真实候选能力通过。未配置项目准确回 `not_configured`，不外发；真实错误和额度状态沿用提供者保护逻辑。旧 `/providers/{provider}/test` 保留兼容。
