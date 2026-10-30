# 服务端目录导入契约（v36，后端定向测试中）

2026-10-30：来源必须落在实例 `gallery_import_roots` 或 JSON 环境变量 `GALLERY_IMPORT_ROOTS` 指定的绝对根目录内；未配置默认禁用。新 Linux 实例只授权自身 imports 目录。扫描、确认和 worker 每批均重验，撤销后不能继续读取旧快照。目录祖先链接被拒绝；操作系统还应使用低权限服务账号。

此接口扫描**运行 Gallery 的服务器**可读的绝对目录，不读取浏览器所在电脑的路径。仅管理员 Cookie＋CSRF 可用，任务只对创建者可见；扫描结果本身是持久预览草稿，不建立相册、不复制原图。扫描可能耗时，遇到无法遍历目录会明确失败并回滚草稿。普通浏览器上传不受影响。

## 预览与确认

`POST /api/gallery/admin/directory-imports/preview`：

```json
{"source":"D:\\Pictures\\Album", "parentId":123, "visibility":"private", "duplicatePolicy":"skip"}
```

`parentId` 是创建者已拥有的目标相册 ID，目录根直接映射到它，根内每级目录映射为子相册，包含空目录。为避免根目录图片意外公开，目标相册自身的可见性必须等于所选 `visibility`，否则返回 409，须选择或创建合适的目标；`visibility` 也要求新建和复用子相册一致。全部祖先仍按既有 ACL 生效。复用同名子相册时若其可见性与预览选择不同，该目录会失败，不修改原相册。来源不允许是链接本身，也不能包含或位于当前媒体目录；目录中的符号链接／Windows junction 不跟随，并在 `skippedLinks` 显示数量。只扫描 JPEG、PNG、WebP、GIF、AVIF 扩展名；其他文件计入 `ignoredFiles`。单次最多 200,000 个目录及图片，长路径或不可遍历目录明确报错。

返回 201 和 `id`、`source`、`parentId`、`parentPath`（祖先 ID、版本、可见性）、`visibility`、`effectivePublic`、`rootFileCount`、`rootEffectivePublic`、`subfolderEffectivePublic`、`duplicatePolicy`、`status=preview`、按状态分组的 `files`／`folders`、`bytes`、`ignoredFiles`、`skippedLinks`、`duplicateOwnerCount`、`duplicateEarlierCount` 与时间。根与子目录的预计公开性取决于完整祖先路径；执行时重新检查。重复统计使用原图 SHA-256＋字节数：前者只统计创建者当前未回收的媒体，后者统计本次扫描中先出现的相同原图；两者可以重叠，不泄露其他用户私图。`keep` 保留独立副本；`skip` 在执行时再次检查创建者的媒体，遇到重复则记录 `skipped`，并不移动或删除原文件。

`GET /api/gallery/admin/directory-imports/{id}/folders?after=<路径>&limit=50` 按相对路径排序并分页，`items` 含 `path`、`parentPath`、`name`、`depth`、`status`、`albumId`、`error`；`next` 是字符串游标，应 URL 编码。`GET /{id}/items?after=<数字>&limit=50` 返回相对路径、稳定数字 `cursor`、大小、SHA-256、预览时 `duplicateOwner`／`duplicateEarlier`、状态、媒体 ID、尝试次数和错误；`next` 为数字或 `null`。两种分页上限均为 100，任务快照不自动吸纳扫描后新增文件。

两种列表均可附 `status=failed` 分页查找失败项。目录还接受 `pending`／`ready`；文件还接受 `pending`／`processing`／`imported`／`skipped`。无效状态返回 400。

用户核对来源、目标、祖先权限、预计公开性及重复策略后，`POST /{id}/confirm` 请求 `{"confirm":true,"visibility":"private"}`（可见性须与预览一致）。服务器重新核对目标及全部祖先版本与可见性后排队；变动则返回 409，须重新扫描。处理每项时再次检查权限和文件 SHA-256；来源被替换、路径变成链接或权限改变不会静默导入，错误留在任务里。原图复制仍经过既有上传策略、配额、图像格式验证和受控存储层。

## 进度及恢复

- `GET /api/gallery/admin/directory-imports` 返回创建者最近 50 个任务；`GET /{id}` 返回单个任务摘要。
- 任务状态：`preview → queued → running → completed|failed`；显式暂停为 `paused`，取消为 `cancelled`。文件状态为 `pending`、`processing`、`imported`、`skipped` 或 `failed`；目录状态为 `pending`、`ready` 或 `failed`。
- `POST /{id}/pause`、`/cancel` 或 `/resume`，请求 `{"confirm":true}`；暂停或取消后正在处理的一项可能完成，不再领取下一项。取消保留快照及已导入数据；暂停或取消后的任务均可再次确认恢复，恢复会重新核对祖先权限。
- `POST /{id}/retry` 请求 `{"confirm":true}`，重试有扫描哈希的失败文件及失败的目录；`POST /{id}/items/{cursor}/retry` 仅重试一个失败文件。扫描时无法读取、未取得哈希的文件必须重新扫描，内容改变的文件需恢复为确认时的内容或重新扫描。
- 每个原图记录与该导入项的 `imported` 回执在同一 PostgreSQL 事务提交。进程在提交前失败会回滚，提交后中断可从稳定游标继续；过期处理租约可由新 worker 接管。失败单项不伪装为成功。

后台需运行 `general`、`all` 或单独的 `import` worker。此功能需要显式升级到 schema v36；不能对正在运行旧版的数据库直接升级。现有生产实例尚未升级，也没有接入新的管理页面。
