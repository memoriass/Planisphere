# 作品资料搜索与正式标签治理 API（2026-10-27）

所有路径以 `/api/gallery` 为前缀。失败返回现有 `{error, errorCode?}`，不可当作空结果。正式标签仍使用 Szurubooru 的 Tag、TagName、TagCategory、PostTag、TagSuggestion 与 TagImplication，不建立平行标签库。

## 作品资料筛选

`GET /explore` 增加可独立组合的 `title`、`creator`、`source`、`pixivId` 参数；各非空条件相交，再与既有公开／本人／相册子树 ACL、正式标签 ID、风格、尺寸、格式、关键词及游标条件相交。`title`、`creator` 不区分大小写匹配作品标题／作者名的子串；`source` 不区分大小写匹配来源平台、来源 ID 或来源 URL 的子串。`pixivId` 只接受正整数 ID 或 `https://www.pixiv.net/artworks/<ID>`，精确匹配 `sourceProvider=pixiv` 且 `sourceId=<ID>`，不把普通数字推断为 Pixiv。空字段不匹配筛选。筛选值变更时清除 `before` 游标。

原有 `q` 普通词语义不变；为了旧式可分享链接，另支持 `title:`、`creator:`、`source:`、`pixiv:` 及其前置 `-` 排除写法。前端应提供标明字段的普通输入，不要求用户手写语法。`q` 引号、长度和条件数量沿用现有上限。

`GET /tags/suggest`、`GET /tags/categories` 和 `GET /styles` 接受相同的四个筛选参数。它们的 `usageCount` 必须与当前资料筛选及现有其他条件相交后，计算用户可见的不同图片数；标签建议的草稿 `q` 仍仅作为候选名称前缀，已提交的其他词放 `contextQ`。公开范围不回私密媒体、标签或风格计数；`scope=mine` 必须登录。读取权限沿用既有 Bearer `read` 白名单。

既有图片没有 `gallery_artwork_metadata` 保存列时，详情使用保守的檔名解析；上述搜索、计数和补全现沿用同一解析规则读取该图的标题、作者、Pixiv 来源 ID／URL，不需先批量写库。只有匹配 `编号-编号 - 作者 - 标题[pid=编号]` 且作者／标题非空、标题无额外 ` - ` 分隔符的文件名可解析。保存过作品资料的图片只查保存列，即使其中字段为 `null` 也不退回旧文件名，避免人工清空后又出现旧值。旧图回填仍须另行预览确认；读时解析在大库有额外 CPU 成本，见性能核查。

## 正式标签治理

管理操作仅限浏览器管理员会话，不能使用个人 Bearer 令牌；修改前由页面展示当前值和预览，提交必须有显式确认及版本条件。普通用户与外部 `tag:write` 仍只能对本人作品追加已有正式标签，不能创建、合并或维护标签字典。

标签治理需要管理分类、主名和别名、建议与蕴含边、以及合并。合并的预览必须列出源／目标、受影响 PostTag 作品数、重复关联数、风格映射及关系边；确认时在同一事务中处理所有引用，版本或受影响集变化需拒绝过期预览。自合并、重名、无效类别和蕴含循环均拒绝。审核中或已拒绝的 WD 候选不因治理操作自动转成正式标签。

`GET /admin/tag-categories` 返回 `{items:[{id,name,color,order,default,version}]}`。`POST /admin/tag-categories` 接收 `{name,color,order,default,confirm:true}`，`PATCH /admin/tag-categories/<id>` 再要求 `version`；`DELETE` 接收 `{version,confirm:true}`，返回 `{deletedId}`。颜色须为 `#RRGGBB`，排序为 1–10000；改换默认分类会递增旧默认的版本。默认分类或仍有标签的分类不可删除。

`GET /admin/tags?q=&after=&limit=` 按正式标签 ID 游标返回 `{items,next}`，上限 50；`GET /admin/tags/<id>` 返回单个标签。每项包含 `{id,version,categoryId,categoryName,description,names,suggestionIds,implicationIds,postCount,published}`，`names[0]` 为主名，其余为别名。`POST /admin/tags` 接收 `{names,categoryId,description,suggestionIds,implicationIds,published,confirm:true}`，`PATCH /admin/tags/<id>` 再要求 `version`；`DELETE` 接收 `{version,confirm:true}`，返回 `{deletedId}`。名称 1–20 个，按大小写与空格／下划线归一后须全字典唯一；关系每类最多 50 个现有 ID，不允许自身或循环。蕴含目标须先发布；仍是蕴含目标时不可取消发布。被图片、风格、关系或旧 ID 重定向引用的标签不可直接删除。`published` 令尚无可见图片使用的标准标签也能供普通使用者选择；草稿不会泄漏至公开建议。

`POST /admin/tags/merge-preview` 接收 `{sourceId,targetId,sourceVersion,targetVersion}`，返回十分钟有效的 `previewId`、`expiresAt`、源／目标标签快照、`sourcePostCount`、`duplicatePostCount`、`styleIds`、`duplicateStyleCount`、`publishedResult`、`redirectedIdCount` 以及 `relationEdges`。后者有 `suggestions` 与 `implications` 两组，每条为 `{fromId,toId,resultFromId,resultToId,action}`，另附四个对应的 `fromName`／`toName`／`resultFromName`／`resultToName` 主名供画面展示；`action` 为 `rewrite`、`deduplicate` 或 `removeSelfEdge`，自环移除时结果 ID 与名称为 `null`。`relationCounts` 为两组原始受影响边数量。预览包括第三个标签指向源标签的入边；页面应展示关系边去向和去重后再确认。`POST /admin/tags/merge` 接收 `{previewId,confirm:true}`，返回目标快照及搬移计数。事务会搬移 PostTag 与风格映射、保留可容纳的别名、重写建议／蕴含边，并把旧标签 ID 的筛选链接重定向至目标；来源 ID 不再可编辑。合并后主名加别名若超过 20 个会拒绝预览。标签版本或图片、风格、名称、发布状态、关系引用在预览后变化则返回 409。

本人图片的正式标签批量维护：`POST /media/tags/batch-preview` 接收 `{mediaIds,addTagIds,removeTagIds}`，1–100 张图片、新增／移除各至多 20 个 ID，返回 `{previewId,expiresAt,mediaCount,willAddCount,willRemoveCount,items:[{mediaId,addTagIds,removeTagIds}]}`。新增会展开蕴含闭包，且只允许本人可见使用过或管理员发布的正式标签；移除只移除指定 ID，不反向删蕴含的其他标签。`POST /media/tags/batch` 接收 `{previewId,confirm:true}`，返回 `{mediaCount,items:[{mediaId,addedTagIds,removedTagIds}]}`。预览十分钟有效，确认时重验每张图片所有权、标签集合、蕴含关系与标签可用性，任一变化整个请求拒绝。单图 `GET /media/<id>/details` 的 `tags` 与 `tagIds` 同序，可用来显示现值。

Schema v26 在现有 PostgreSQL 中增加合并／批量短效预览、发布标签与旧 ID 重定向表，并建立作品资料及标签名 `pg_trgm` 模糊匹配索引；v27 再建立媒体文件名 `pg_trgm` 索引。单一 Pixiv ID 与带数字的来源查询先产生持久资料和文件名回退候选，列表再套 ACL 与游标；标签建议／分类／风格计数的标题、作者条件也先产生候选。普通标题列表保留对分页较快的相关条件。无需更换数据库。短中文词可能仍走顺序扫描，实际查询计划与写入成本见性能核查。
