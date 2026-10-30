# 探索标签、风格与个人 API 契约（2026-10-26）

所有路径以 `/api/gallery` 为前缀；JSON 错误是 `{error, errorCode?}`，失败不会伪装为成功空列表。本文件定义本轮新增行为，原有列表字段继续保留。正式标签来自 Tag／TagName／PostTag；WD 待审、拒绝项不参与查询或计数。

## 探索及联想

- `GET /explore?scope=public|mine&q=...&includeTagIds=1,2&excludeTagIds=3&albumId=<id>&styleIds=1,2&before=<mediaId>&limit=...`：主搜索框内经用户确认的标签块使用稳定正式 `tagId`，包含 ID 各自取交集，排除 ID 再扣除；风格取并集，然后与 `q`、当前相册子树及其他条件取交集。`q` 留给明确提交的关键词／高级查询，兼容旧链接的 `tag:名称`、`#名称`、`-tag:名称`、`-#名称`，别名解析到同一标签；普通词语义不变。用户不必输入这些语法。`albumId` 限当前 `scope` 下可见的子树，不可见返回 404。`scope=mine` 必须有身份。游标 `before` 仍是严格媒体 ID 边界，筛选更改后应清除游标。
- `GET /tags/suggest?q=<完整草稿>&scope=...&albumId=...&contextQ=...&includeTagIds=...&excludeTagIds=...&styleIds=...&limit=20`：按主名或别名前缀及 `_`、空格等词段前缀查找，输入中的空格可匹配下划线标签，返回 `{items:[{tagId,name,aliases,categoryId,categoryName,usageCount}],next:null}`；已有中文别名可命中，不自动翻译或导入外部词表。`usageCount` 是与当前相册、已确认 ID、`contextQ` 及风格筛选相交后可见的**不同媒体数**。`contextQ` 只含已经提交的其他搜索条件，不含当前草稿。无可见使用的标签及私图计数不返回。候选加载不触发探索结果请求；中文输入法组合期间延后候选请求，确认汉字不自动选择候选。无匹配时由前端提供明确的按关键词搜索动作，不自动建标签。
- `GET /tags/categories?scope=...&albumId=...&contextQ=...&includeTagIds=...&excludeTagIds=...&styleIds=...` 返回 `{items:[{id,name,usageCount}]}`，同样按可见媒体计数。标签建议的分类来自正式 TagCategory，不把类别当风格。
- `GET /styles?scope=...&albumId=...&q=...&includeTagIds=...&excludeTagIds=...&styleIds=...` 返回 `{items:[{id,name,order,usageCount}],selectedStyleIds:[...]}`，仅列已启用且映射有效的风格；公开目录不披露映射的正式标签 ID，映射只由管理员接口提供。`usageCount` 对每个风格计算“已有所选风格 ∪ 此风格”与其他筛选条件相交的可见媒体数；未选择风格时是此风格自身数量。图片可同时属于多个风格，只要它含该风格任一正式 tag ID。初始目录：二次元、写实、像素、线稿、水彩、3D，默认全部停用、无映射；未映射图片为未分类，不伪造匹配。

前端应在**同一个主搜索输入**内呈现已确认的标签块和当前草稿：输入自然文字时只请求候选；点击候选或方向键＋Enter 才把正式 `tagId` 加为标签块、清空草稿并保留焦点。按 `tagId` 去重，标签块可切换排除或移除；Esc 关闭候选。输入法组合期间不选中候选，未匹配时不自动选首项或建标签，只提供明确的「按关键词搜索」动作。链接保存稳定 ID、排除状态、关键词、风格与相册上下文；刷新及作品返回恢复可读标签块。候选请求本身不刷新图片墙。

## 风格管理

- `GET /admin/styles`：管理员读取六个目录项，含 `{id,name,enabled,order,version,tagIds,needsRepair}`。`POST /admin/styles/{id}/preview` 收完整 `{version,name,enabled,order,tagIds}`，验证正式 tag ID、唯一名称、数量与版本，返回 `{previewId,expiresAt,matchingMediaCount}`。`PATCH /admin/styles/{id}` 收 `{previewId,confirm:true}` 才保存；预览一次性、短期有效，版本变化回 409。启用须至少映射一个正式标签，停用不会删除映射。映射使用外键约束，标签删除/合并不能无声丢失引用；维护工具需先重定向映射。此操作仅管理目录，不批改原图。

## 个人 Bearer 令牌

- 浏览器会话专用 `GET /me/tokens`、`POST /me/tokens`、`DELETE /me/tokens/{id}`。创建收 `{name,scopes:["read",...],expiresAt,confirm:true}`，可用 scope 为 `read`、`upload`、`album:write`、`tag:write`；默认仅 `read`，到期必须是未来且不超过 365 天。创建仅回一次 `{token,record}`；列表和日志不回 token，只回 ID、名称、scope、创建／到期／最后使用／吊销时间。删除是吊销，不可恢复。令牌不能调用这些管理端点，也不能提升自身权限。
- Bearer 使用 `Authorization: Bearer <secret>`，摘要存储。只要存在 Authorization 头，就只按 Bearer 验证；无效、过期、吊销或用户禁用一律 401，不回退 Cookie。普通 Cookie 写请求继续要求 CSRF；有效 Bearer 写请求不用 CSRF，但只在下表白名单内有效。Bearer 的读写仍执行当前用户的相册 ACL、配额、格式与存储策略。一个令牌不自动获得管理员设置、AI 密钥、批量候选审核或其他未列路由。

| 路由 | Bearer scope |
| --- | --- |
| `GET /explore`, `/tags/suggest`, `/tags/categories`, `/styles`, `/albums`, `/albums/{id}/media`, `/media/{id}/details`, `/media/{id}/status`, `/media/{id}/{original|thumb|preview}` | `read` |
| `POST /albums/{id}/media`, `/media/default` | `upload` |
| `POST /albums`, `PATCH /albums/{id}` | `album:write` |
| `POST /media/{id}/tags`（`{tagIds:[正式标签ID],confirm:true}`，仅为本人媒体追加，1–20 项） | `tag:write` |

令牌读、普通写、上传分别有每分钟上限；超限 429、`Retry-After` 秒数与 `{error}`。上传成功是 201，媒体先为 `pending`，轮询 `GET /media/{id}/status` 得到 `pending|processing|ready|failed`；`ready` 后读取详情与 `/media/{id}/original`。分页沿用现有 `next` 游标，继续请求传 `before=<next>`。

没有浏览器 Cookie 的示例（凭据从本机环境变量取得，不放 URL 或源码）：

```sh
curl -H "Authorization: Bearer $GALLERY_TOKEN" 'http://127.0.0.1:8787/api/gallery/explore?scope=mine&includeTagIds=4'
curl -H "Authorization: Bearer $GALLERY_TOKEN" -H 'Content-Type: application/json' -d "{\"name\":\"child\",\"parentId\":$GALLERY_ALBUM_ID,\"visibility\":\"private\"}" 'http://127.0.0.1:8787/api/gallery/albums'
curl -H "Authorization: Bearer $GALLERY_TOKEN" -F 'file=@demo.png' "http://127.0.0.1:8787/api/gallery/albums/$GALLERY_ALBUM_ID/media"
```

完整机器可读路径、字段和响应见 `docs/GALLERY_EXTERNAL_OPENAPI.yaml`；上线应只经 HTTPS 暴露令牌端点。
