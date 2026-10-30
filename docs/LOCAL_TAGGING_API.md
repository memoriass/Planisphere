# 独立本地自动打标接口（2026-10-26）

前缀 `/api/gallery`。以下 `/admin/local-tags` 只允许管理员处理**本人**相册／图片；打标策略、队列、候选、拒绝与统计均独立于 `/admin/metadata`。模型只在本机 ONNX Runtime CPU 中处理原图的推理副本，不外发图片或 MD5，不修改原图透明度。模型版本和设备在策略响应中给出。`rating` 预测不写可见性，也不作为正式标签自动应用。

## 策略与任务

- `GET /admin/local-tags` → `{version,enabled,paused,activeVersion,draft,active,model,runtime,summary}`。`draft` 为 `{scope:{albums:[{albumId,includeDescendants}]},generalThreshold:number,characterThreshold:number,maxTags:number,reviewMode:"all_manual"|"auto_general",processNewUploads:boolean,schedule:{mode:"anytime"|"daily"|"weekly",timezone,start,end,weekdays},readyDelaySeconds:number,readyJitterSeconds:number}`。初始阈值为一般 0.35、角色 0.85，最多 30 个标签，默认全人工。`model` 给官方来源、Apache-2.0 许可、固定 v2.0 revision、CPU 设备、模型／标签 SHA-256 及可用／错误状态；`runtime` 给 `{timezone,nextWindowAt,nextRunAt,waitingReason}`；`summary` 分别计待处理、运行、待审、失败、已完成，不混元数据统计。
- `PATCH /admin/local-tags` 收 `{version,draft}`，完整替换草稿；相册须本人所有。改变生效范围或规则会停用旧策略并取消未开始的旧任务。`POST /admin/local-tags/activation-preview` 收 `{version}`，回 `{previewId,expiresAt,scope,automaticWrites,newUploads,modelRevision}`；`POST /admin/local-tags/activate` 收 `{previewId,confirm:true}` 才启用今后新图处理。`POST /admin/local-tags/pause|resume` 收 `{confirm:true}` 控制本策略，不影响元数据补全。
- `POST /admin/local-tags/backfill/preview` 收 `{version}`，回 `{previewId,expiresAt,readyCount,snapshotMaxMediaId,scope,modelRevision}`；`POST /admin/local-tags/backfill` 收 `{previewId,confirm:true}`，只对快照内现有 ready 图片排队。`GET /admin/local-tags/backfill` 查询进度；`POST /admin/local-tags/backfill/{id}/pause|resume|cancel` 收 `{confirm:true}` 管理此历史批次。新上传由缩图 ready 事件入队；持久任务遵守独立策略的窗口和延迟，重启后继续。
- `GET /admin/local-tags/tasks?state=review|failed|recent&after=<id>&limit=20` 返回 `{items,next}`，每项含 `id,mediaId,mediaName,status,error,candidateCount,createdAt,modelRevision,durationMs`，最多 50 项。`GET /admin/local-tags/media/{mediaId}` 返回该图当前正式标签、独立任务与候选 `{id,name,category:"general"|"character",score,modelRevision,status}`；分数是模型输出，不声称正确率。未审候选仅在管理员本人范围显示。
- `POST /admin/local-tags/candidates/batch` 收 `{confirm:true,actions:[{candidateId,decision:"accept"|"reject"}]}`，1–20 个不同候选；返回 `{items:[{candidateId,status:"applied"|"rejected"|"no_change"|"failed",error?}]}`，逐项独立结果。接受只追加 Szurubooru 正式 Tag／TagName／PostTag，别名归一、不覆盖人工标签；拒绝按图片＋模型 revision＋类别＋标签名持久记录，重跑不补回。`auto_general` 仅自动追加达到阈值的一般标签，角色始终待审；全人工则全部待审。

## 正式标签搜索

- `GET /explore?scope=public|mine&q=...`：`public` 沿完整公开祖先 ACL，`mine` 须登录且只查本人图片（含私密）。`tag:<名称或别名>` 按现有 TagName 归一为正式 tag ID，多个正项为交集，`-tag:<名称>` 排除；`tagCategory:<现有类别ID>` 筛选已附标签类别。其他已有搜索词、方向／格式／日期与游标规则保持。点击作品下方正式标签可用 `tag:<名称>` 进入当前可见范围；未审候选不参与搜索。
- `GET /tags/suggest?q=<前缀>&scope=public|mine&limit=20` 返回 `{items:[{tagId,name,aliases,categoryId,categoryName}],next:null}`，只建议在当前可见图片中已附着的正式标签，别名可匹配但返回主名；访客请求 `mine` 返回 401。`GET /tags/categories?scope=public|mine` 返回当前可见标签涉及的既有类别 ID／名称。模型一般标签映射现有默认类别，角色映射既有角色类别或受控建立的「角色」类别；不推测作者、版权关系或标签蕴含关系。

工作台可以先接策略、任务和审核；作品页只显示已有正式标签，候选另取 `/admin/local-tags/media/{id}`。历史回填、策略启用与批量审批均是明确确认后的持久写入。
