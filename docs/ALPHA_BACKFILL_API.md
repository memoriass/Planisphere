# 透明属性分析与有界回填（schema v37）

`GET /api/gallery/site` 返回 `alphaBackfillCapabilities`，其中 `version: 2` 表示支持本文的子相册树、游标、取消后恢复和显式重试。旧服务没有此字段，前端必须按旧 `{limit}` 接口处理，不能向旧服务发送本文新增参数。媒体列表／详情的 `hasAlpha` 仍是 `true`、`false` 或 `null`；v37 另有 `alphaState` 和 `alphaError`：

- `known`：完整判定，`hasAlpha` 为 true／false。动画任一原尺寸显示帧有透明像素即可确定 true；所有帧完整检查且均不透明才为 false。
- `unprocessed`：尚未分析；旧版 `has_alpha IS NULL` 升级后归入此状态，不能推断其格式或透明性。
- `unknown`：已尝试但超出帧数、总解码像素或时间预算，`hasAlpha=null` 且原因在 `alphaError`；不等于不透明。
- `failed`：原图读取或解码失败，`hasAlpha=null`，可查看原因；不等于无结果。

新上传缩图处理和旧图回填共用原尺寸动画帧检查，不能在缩小后判断透明像素。分析最多 120 帧、总解码 120,000,000 像素、30 秒；可见透明像素已足以确认为 true，即使后续帧超过上限。动画预览的尺寸、时长限制独立于透明分析。失败或超限不会自动重复进入普通回填队首。

## 范围预览与确认

本人 Cookie＋CSRF 调用 `POST /api/gallery/me/alpha-backfill/preview`，例如：

```json
{"limit":500,"albumId":123,"after":456,"includeUnknown":false,"includeFailed":false}
```

`limit` 必填 1–500；`albumId` 可省略表示本人所有相册，指定时只包含本人该相册及其后代；无权或他人相册返回 404。`after` 可省略，给出时按媒体 ID 严格向后翻页。可选 `mediaId` 将本批限定为一张，便于重试。默认只选 `unprocessed`；`includeUnknown`／`includeFailed` 分别显式包含对应状态，仍须确认才执行。`scopeCounts` 分开统计范围内已判定、未处理、无法判定和失败的 ready 媒体，不把 unknown 视为 false。预览返回 `previewId`、`mediaIds`、`mediaCount`、`nextAfter`、`scopeCounts`、范围与选项；`remainingUnknown` 是旧字段，表示当前筛选和游标后的剩余可选项，并非无法判定的总数。

核对范围及数量后，`POST /api/gallery/me/alpha-backfill` 传 `{"previewId":"…","confirm":true}`。预览有效十分钟；确认时重新检查所有权、子树及所选状态，已移动或已判定项不会悄悄扩入任务。任务按明确 ID 持久化，worker 每次一项，超时租约可在进程恢复后重新领取；任务中途搬出已确认子树的媒体记 `cancelled`，不写其属性。最终写入时持相册 owner 锁并重核范围，避免与相册移动交错。

## 进度与继续

`GET /api/gallery/me/alpha-backfill/jobs` 分页列本人任务；`GET /jobs/{id}` 返回 `status`、`total`、`completed`、`unknown`、`failed`、`cancelled`、`pending`、`albumId`、`mediaId`、`after`、`nextAfter`、`batchLimit`、`includeUnknown`、`includeFailed` 和 `scopeCountsAtPreview`。范围、选项和下一批游标持久化，刷新或重启后仍可读；预览时的范围计数是快照，不是实时值。`GET /jobs/{id}/items?status=failed&after=<mediaId>&limit=50` 按媒体 ID 分页，`status` 可为 `pending`、`processing`、`completed`、`unknown`、`failed` 或 `cancelled`，上限 100；返回 `mediaId`、`status`、`error` 和 `next`。他人任务返回 404。

本批结束后，用任务持久的 `nextAfter` 与同一 `albumId`、`batchLimit` 和重试选项发起下一次预览，**每批都需用户确认**，不会自动全库回填。游标前后来新加入或移入的低 ID 不会自动吸纳，完整一轮后可从头重新预览。若存在 unknown／failed 或因范围变化取消的项目，任务为 `partial`；`completed` 仅指该批全部得到确定结果。可用 `mediaId` 加 `includeUnknown:true` 或 `includeFailed:true` 对单图重新预览并确认；超过预算的图重试后仍可能是 unknown。

`POST /jobs/{id}/cancel` 与 `/resume` 均需 `{"confirm":true}`。取消停止未领取项，保留已完成结果；正在处理的一项按取消状态处理。恢复只重排仍属于原范围、仍符合原筛选且未判定的取消项，不重跑已完成项；不合条件项保留取消。进程异常退出而任务仍为运行中时，启动对应 worker 后按租约恢复，不应把浏览器刷新当取消。所有操作仅针对本人媒体，原图和公开性不变。
