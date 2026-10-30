# Planisphere Gallery API v2 契約

狀態：2026-10-25 發布的實施契約。`/api/gallery` 為共同前綴；未列為「現有」的端點，須待後端進度文件標示就緒後才能接入。V1 路徑及原欄位保留，新增欄位只增不刪。舊 `GET /explore` 的 `tag:` 目前是別名模糊匹配；V2 就緒時改成別名解析後的精確 tag ID 篩選，UI 模糊找標籤改用補全。`name:` 始終搜尋原檔名。

## 共通規則

- JSON 使用 camelCase。ID 是穩定整數，寫入以 ID 定位；容量為原圖 bytes 整數，`null` 配額表示不限，`0` 表示禁止新增。日期時間為含時區的 ISO 8601；不存在傳 `null`，不可用 Pixiv ID 推算日期。
- Session Cookie、`GET /session` 回傳的 CSRF token、所有寫入的 `X-CSRF-Token` 維持 V1。成功寫入後明確回傳已儲存內容；錯誤一律 `{error:string,fields?:{[field]:string}}`。400 無效輸入；401 未登入；403 已登入但無操作權；404 不存在或不可見；409 版本衝突／配額或操作條件衝突；413 上傳超限；429 限流；503 後端依賴不可用。
- 私人媒體、標籤使用統計、集合成員、候選與檔案均先套相簿整條祖先 ACL。無權看到資源回 404，列表不可藉 `next`、數量、封面洩漏。管理員／內容管理員無跨帳戶私人圖片讀取特權。
- 分頁 `limit` 預設 48、最多 100，標籤補全最多 20；`next` 是 opaque 字串或 `null`。現有 V1 媒體／相簿／explore 的 `before`／`after` 與數字 `next` 保持相容。帶排序與篩選的 V2 新分頁游標只在相同參數可用，否則 400。批次最多 100 筆，每筆 `{id,ok,error?,version?}`；已成功者不因別項失敗回滾，除明定 atomic 操作。
- 相簿媒體 `GET /albums/{id}/media` 的 `before` 向舊圖翻頁，回傳 `next`；`after` 向新圖取最接近游標的一頁，結果仍按 ID 降序，回傳 `previous` 作下一次 `after`，沒有更多新圖時為 `null`。兩個參數不可同時使用；每次均重新核完整祖先 ACL，`limit` 最多 100。
- 媒體原圖及錯誤回應維持 `private, no-store`。已鑑權的縮圖／預覽／動畫提供版本 ETag 與 `private, no-cache, must-revalidate`；每次重驗先核 ACL，匹配才回 304。本機及 S3 行為一致；本輪不支援 Range，HEAD 回對應長度及條件狀態。
- 媒體、標籤、集合、分區設定都帶 `version`。PATCH 需送目前 version；不符 409 `{error, currentVersion}`。批次寫入需明確確認 `confirm:true`，preview 不改資料。

## 作品與圖片（M1）

`Artwork` 加在現有 Photo 回應（相簿圖片、explore、搜尋、集合成員、上傳結果），詳情 `GET /media/{id}/details` 同欄位。保留 V1 `name`（原檔名）、`ownerName` 等原欄位。

```json
{
  "id": 42, "name": "302-12 - ATDAN- - Nightmare shop[pid=78077471].jpg",
  "displayTitle": "Nightmare shop", "title": "Nightmare shop",
  "creatorName": "ATDAN-", "sourceProvider": "pixiv",
  "sourceId": "78077471", "sourceUrl": "https://www.pixiv.net/artworks/78077471",
  "pageIndex": null, "sourcePublishedAt": null, "createdAt": "2026-10-25T00:00:00+00:00",
  "metadataVersion": 1, "metadataStatus": "parsed", "metadataOrigin": "filename",
  "hasAlpha": false, "tags": [], "uploadOwner": {"id": 1, "name": "owner"}, "canEdit": false
}
```

`title` 可空；`displayTitle` 永遠非空，無可靠標題時為去副檔名的原檔名。`creatorName` 是作品作者顯示名，非上傳帳號或推測的 Pixiv user ID。`sourceProvider` 為 `pixiv|url|other|null`；`sourceId` 是字串（可空，多頁可共用）；`sourceUrl` 是絕對 http(s) URL 或 null；`pageIndex` 非負整數或 null。`metadataStatus` 為 `unparsed|parsed|ambiguous|reviewed`；`metadataOrigin` 為 `filename|sidecar|manual|fallback|automatic`。人工確認欄位不被後續解析覆寫。`hasAlpha` 為 boolean 或 null；v37 的 `alphaState` 區分已判定、未處理、超限未知和失敗，見[透明回填契約](ALPHA_BACKFILL_API.md)。GIF 動畫另用 `animated` boolean。

`uploadOwner` 是穩定的上傳帳號 ID 與名稱，與作品 `creatorName` 分開。`canEdit` 依當次查看者與列表範圍計算；`scope=public` 列表即使登入擁有者也為 false。作品詳情則依本人擁有權計算，前端在公開瀏覽模式仍應保持純瀏覽。

作品欄位版本與標籤版本分開：`metadataVersion` 只保護作品標題／作者／來源 PATCH；`tagsVersion` 只保護 `PUT /media/{id}/tags`，分類 Tag 本身的 `version` 保護字典治理。`tags` 完整形狀為 `[{id,name,category:{id,name,color,sort}}]`，按分類 sort、標籤名稱排序；舊 V1 詳情曾回字串 tags，在對應 M2 API 就緒前仍維持舊值，前端以進度文件辨識切換時間。

- `PATCH /media/{id}/metadata` `{version,title,creatorName,sourceProvider,sourceId,sourceUrl,pageIndex,sourcePublishedAt}` → 完整 Artwork；只限擁有者。上述所有可空欄位須明確傳入，清空傳 null；`name` 不可在此改。人工修改寫入欄位來源及審計。
- `POST /admin/metadata/preview` `{scope:"all"|"album",albumId?:number,limit?:number}` → `{previewId,counts:{parsed,ambiguous,skipped},samples:[{id,name,proposed,conflicts:[],reason}]}`；僅管理員或擁有者可針對自己的相簿預覽。只展示可見範圍。
- `POST /admin/metadata/jobs` `{previewId,confirm:true}` → `{jobId}`；`POST /admin/metadata/jobs/{id}/undo` `{confirm:true}` → `{jobId}`。背景任務只套用當前版本仍吻合且無人工覆寫的欄位，其他逐項略過，保留原檔與相簿 ID。先有 preview 才允許執行。

## 標籤（M2）

重用上游 Tag／TagName／TagCategory／PostTag。`Tag`：`{id,version,name,aliases:string[],category:{id,name,color,sort},description,published,visibleUsageCount,suggestionIds:number[],implicationIds:number[]}`。`visibleUsageCount` 只計目前查看者可見圖片；匿名只見管理員發布或在公開圖使用的標籤。

- `GET /tag-categories`、`POST /admin/tag-categories`、`PATCH /admin/tag-categories/{id}`、`DELETE /admin/tag-categories/{id}`：分類為 `{id,version,name,color:"#RRGGBB",sort,default}`。刪除先 `POST /admin/tag-categories/{id}/delete-preview`，若仍有標籤必須送 `{version,reassignCategoryId,confirm:true}`，不可靜默棄標。
- `GET /tags?q=&categoryId=&after=&limit=`；`GET /tags/suggest?q=&limit=20` → `{items:[Tag],next}`。補全匹配主名及別名，字元至少 1、最多 128，結果按可見使用數及名稱排序；前端只使用最新請求結果。`GET /tags/{id}` 讀完整 Tag。
- `POST /tags`、`PATCH /tags/{id}`：管理標籤權限；主名稱與別名唯一，`{version?,name,aliases,categoryId,description,published,suggestionIds,implicationIds}`。implication 有環或指向自己回 409。suggestion 只做提示，implication 在後端寫媒體標籤時遞迴補入。編輯既有規則不自動改舊媒體。
- `POST /tags/{id}/merge-preview` `{targetId}` → `{previewId,affectedMediaCount,aliasConflicts}`；`POST /tags/{id}/merge` `{previewId,confirm:true}` → target Tag；先鎖並重驗版本／衝突。原標籤引用、關聯與名稱移至目標，記審計。沒有直接刪除仍被引用標籤的隱式行為。
- `PUT /media/{id}/tags` `{version,tagIds:number[]}` → 完整 Artwork。只限媒體擁有者，ID 須為可使用標籤；別名只用於查詢及補全，寫入是 ID。`POST /media/tags/batch-preview` `{mediaIds,addTagIds,removeTagIds}` → `{previewId,items:[{id,version,beforeIds,afterIds}]}`；`POST /media/tags/batch` `{previewId,confirm:true}` → `{items:[{id,ok,error?,version?}]}`。移除父標籤不自動移除其他已存在標籤。

## 搜尋（M2）

`GET /search?scope=public|mine|album|collection&q=&albumId=&collectionId=&descendants=false&order=newest|oldest&orientation=&format=&cursor=&limit=48` → `{items:Artwork[],next:string|null}`。匿名僅 `public`；`mine` 只查本人；`album` 先驗相簿 ACL；`collection` 先驗集合 ACL，再逐媒體驗 ACL。預設僅 ready 圖。`order`、scope、上下文與 q 可由 URL 完整還原。

`q` 支援一般詞、雙引號詞組、空格 AND、`-` 排除；`title:`, `author:`, `source:`, `pixiv:`, `name:`, `path:`, `tag:`, `category:`, `user:`, `album:`, `collection:`, `has:alpha`, `width:`, `height:`, `after:`, `before:`。`tag:` 精確解析主名／別名，`category:` 使用分類 ID，`collection:` 與 `album:` 使用 ID；無效欄位／運算符 400。`after`／`before` 為 YYYY-MM-DD，表示上傳日期 UTC 邊界；原作日期使用 `publishedAfter:`／`publishedBefore:`。`pixiv:` 精確 sourceId，不能把不同頁視為同一圖。既有 `GET /explore?q=...` 保持公開舊路由，遷移後使用共同 ACL／語法服務。

公開巢狀相簿沿用 `GET /albums?scope=public&parent=<id>&after=<id>&limit=24` 與 `GET /albums/{id}/media?scope=public&before=<id>&limit=48`。root 的 parent 省略；children 回應保留 `{items,next,path,canEdit,effectivePublic}`，`path` 是根至當層的麵包屑。`scope=public` 對登入擁有者仍只列整條祖先公開的相簿／圖片，`canEdit:false`；私密祖先下的公開子層 404，不提升至公開根層。`scope=mine` 僅本人可用，含其私密分支。公開封面、childCount、photoCount 均按公開可見內容計算；私密媒體和封面不洩漏。前端同一頁首結構使用 path，標題旁顯示可見性標記，麵包屑與返回父層同列；不為特定 album ID 寫例外。

相簿分支可見性補充（不新增持久化模式或資料遷移）：`POST /albums` 建立根相簿但省略 `visibility` 時沿用個人→站點預設；建立子相簿但省略時使用**父相簿儲存的** `private|public` 值，明確傳入值仍優先。前端新建子相簿若未觸碰可見性選項，須省略欄位，不可先塞入全站預設。`PATCH /albums/{id}` 若省略 `visibility`，保留該相簿現值；若指定值與現值不同，保存時在同一交易內將本節點及全部後代同步為該值、只遞增實際更改的後代版本，兄弟／祖先／其他分支不變。若本節點已是目標值，但需要將舊私密後代重新同步，明確傳 `applyVisibilityToDescendants:true`；僅改名或移動時不傳，不能順帶級聯。該欄只接受布林值，建立新相簿不得使用。前端在發送會級聯的保存前，清楚提示「此相册及所有子相册会一起改为公开／私密；同级相册不变」，以明確保存作確認邊界。私密祖先仍優先：即使子節點欄位為 public，匿名仍不可訪問；改子節點不會暗中公開祖先。版本衝突回 409 且整個交易不應部分生效。移動仍依新舊祖先的既有 ACL 計算實際公開狀態，單純移動不改後代儲存值。

作品詳情 `GET /media/{id}/details?scope=public|mine` 同樣驗 scope；public 對擁有者也按公開祖先 ACL，私密直連 404。未帶 scope 時保留 V1 的擁有者可讀行為，供個人圖庫向下相容。前端公開作品頁必須帶 `scope=public`，不能只靠頁面先查相簿再阻擋渲染。

## 集合（M2）

集合跨相簿引用原圖片，不複製原檔，擁有者可維護；公開集合只列其成員中整條相簿路徑公開的圖片。

`Collection` 為 `{id,version,owner:{id,name},name,description,category:{id,name,color,sort}|null,visibility:"private"|"public",cover:Photo|null,visibleCount,createdAt}`。`GET /collection-categories` → `{items:[{id,name,color,sort}],next}`；分類由管理員在設定 tags/collections 分區維護。`visibleCount` 依查看者 ACL 計算，封面不存在或變不可見時回 null。

- `GET /collections?scope=public|mine&after=&limit=30` → `{items:[Collection],next}`；`POST /collections` `{name,description,categoryId,visibility}` → Collection。
- `GET /collections/{id}` → `{...Collection,items:Artwork[],next}`；`PATCH /collections/{id}` `{version,name,description,categoryId,visibility,coverMediaId?}` → Collection；`DELETE /collections/{id}` `{version,confirm:true}` → `{ok:true}`，不刪原圖。
- `GET /collections/{id}/media?after=&limit=48` → `{items:[{position,media:Artwork,previousId,nextId}],next}`，position 穩定整數。`POST /collections/{id}/media` `{mediaId,afterMediaId?:number|null,version}`、`DELETE /collections/{id}/media/{mediaId}` `{version}`、`PUT /collections/{id}/order` `{version,mediaIds:number[]}` → 更新後 Collection；只能引用自己有權讀且有權管理的圖片。封面也須逐次核 ACL；不可見成員不影響公開數量。

## 重複與治理（M3）

- 上傳可帶 `duplicateAction=check|keep`，預設 `check`。精確 SHA-256＋大小，在可見範圍有命中時回 409 `{error:"duplicate",candidates:[Artwork],canKeep:true}`；不能因別人私密媒體命中而回 409。`keep` 保留獨立副本。上傳成功可回 `duplicateCandidates`，只含可見候選。相似候選不阻止上傳。
- `GET /media/{id}/duplicates?kind=exact|similar&after=&limit=20` → `{items:[{media:Artwork,score,algorithmVersion}],next}`；同時套雙方 ACL。背景 SHA-256／感知指紋回填為有界任務，可續跑。
- `POST /media/{id}/trash-preview` → `{previewId,affectedTags,collectionIds,bytes}`；`POST /media/{id}/trash` `{previewId,confirm:true}` → `{ok:true}`；`POST /media/{id}/restore` `{version,confirm:true}` → Artwork。僅擁有者或被明確授權的內容管理者；回收站隔離展示，配額計算與實際原圖保存保持一致。跨帳戶底層去重不做。
- `GET /admin/audit?after=&limit=50` → `{items:[{id,actorId,action,targetType,targetId,at,summary}],next}`，不回密鑰或原密碼。

## 偏好、管理與任務（M2–M4）

- `GET /me/preferences`、`PATCH /me/preferences` `{version,transparency:{mode:"checker"|"light"|"dark"|"solid",color:"#RRGGBB",checkerColorA:"#RRGGBB",checkerColorB:"#RRGGBB",checkerSize:number},thumbChecker:boolean}` → 同結構；訪客自行保存在瀏覽器。這些只改顯示，不改原圖 bytes、hash、下載。`GET /site` 新增公開預設 `transparency`、`capabilities`（各能力 `available|unconfigured|disabled`）。
- 偏好讀取永遠回有效整組值，另回 `source:"site"|"user"`；`PATCH /me/preferences` 接受 `transparency:null,thumbChecker:null` 時清除個人覆寫並回站點預設，其他情形完整驗證並保存。`checkerSize` 為 4–64 CSS px。
- `GET /admin/settings/{section}`、`PATCH /admin/settings/{section}`，section 為 `site|browse|auth|roles|upload|processing|tags|collections|storage|email|api|moderation|maintenance`。GET → `{version,values,fieldState}`；PATCH `{version,values}` → 同。每分區完整欄位原子保存、逐欄驗證；密鑰欄位只回 `configured:boolean`，更新用單獨 `secrets` 子欄，不回明碼。原 V1 `/admin/settings` 五欄保持相容並立即生效。
- `GET /admin/capabilities` → 每功能 `{status,reason?,source:"database"|"deployment",restartRequired:boolean}`。部署級欄位（可信代理、資料庫、連接埠）只讀、實際由啟動設定決定。
- `GET /admin/roles`、`PATCH /admin/roles/{id}`；`GET /admin/groups`、`POST /admin/groups`、`PATCH /admin/groups/{id}`。角色權限明確列 `manageTags|managePublicContent|manageUsers|manageSettings|viewAudit|runMaintenance`；用戶組配置預設配額、檔案及儲存策略。`PATCH /admin/users/{id}` 在 V1 欄位外新增 `roleId,groupId`，仍不可停用最後啟用管理員。內容管理權限不含私人媒體可見性。
- `GET /admin/jobs?after=&limit=30`、`GET /admin/jobs/{id}` → `{id,kind,status:"pending"|"running"|"done"|"failed",processed,total,errors,createdAt,finishedAt}`；`POST /admin/jobs/{id}/retry` `{confirm:true}`。縮圖／hash／搜尋重建、容量校正／備份還原先 preview → job，前端顯示進度。郵件及 S3 未配置時 capability 回 `unconfigured`，發送／上傳回清楚錯誤，不宣稱成功。

所有批次套用、公開可見性、回收站、角色和持久資料操作由明確保存／確認動作觸發。前端先對照 `PLANISPHERE_BACKEND_PROGRESS.md` 的就緒清單接線；尚未就緒的能力需顯示未提供，不呈現成功假象。

## M4 優先分區：首頁與反代

`GET /admin/settings/homepage` → `{version,values,fieldState}`，`PATCH /admin/settings/homepage` 收 `{version,values}`（完整值）並回同結構。`values`：`{headline:string,primaryLabel:string,primaryAction:"upload"|"explore"|"public",secondaryLabel:string,secondaryAction:"upload"|"explore"|"public",sourceAlbumId:number|null,includeDescendants:boolean,photoCount:6..48,speedPixelsPerSecond:10..200,autoplay:boolean}`。文字 1–160 字；sourceAlbumId 若非 null 必須為當時整條祖先公開的相簿。預設 headline「收藏所愛。\n讓靈感，\n層層展開。」、主按鈕「上傳圖片」/upload、副按鈕「探索公開圖片」/explore、sourceAlbumId null、含子層、18 張、速度 32 CSS px/s、預設播放 true。`GET /site` 加 `homepage:values`；`GET /explore/sample` 使用所存圖片來源與張數上限，來源後來轉私密則返回真正空結果，絕不提升私人分支。前端文案、動作、張數、速度和初始播放從公開設定讀取；手動暫停優先於站點預設。背景底色／圖片沿用已就緒的 `appearance` 分區，管理員另以 `/admin/appearance` 保存，立即在 `/site.appearance` 生效。`fieldState` 每欄為 `{source:"database",effective:"immediate"}`。

`GET /admin/settings/proxy` → `{version,values,fieldState,diagnostics}`；`PATCH /admin/settings/proxy` `{version,values}` → 同結構；`GET /admin/settings/proxy/snippets` → `{nginx:string,openresty:string,environment:string}`，皆只限管理員。`values`：`{externalBaseUrl:string|null,allowedHosts:string[],trustedProxyCidrs:string[],forwardedFor:"ignore"|"one",forwardedProto:"ignore"|"one",forwardedHost:"ignore"|"one",requireHttps:boolean,secureCookie:boolean}`。Host 是不帶 scheme 的 DNS 名／IPv4，CIDR 用 ipaddress 驗證；forwarded 頭只在可信 TCP 來源使用，超出信任範圍全部忽略。外部 URL 必須 http(s) 且 Host 在 allowlist；requireHttps 與 Secure Cookie 有 HTTPS URL，且 localhost／127.0.0.1 保留本機恢復入口；是否已連通中心 TLS 須由部署診斷。診斷回目前 Host、scheme、Cookie 是否標 Secure、原 TCP peer、代理信任判定、處理後 remoteAddress；傳輸上限與超時的舊欄位僅為生成片段示例，非實測；`fieldState` 區分 database/env 覆寫、immediate/restart。片段是可下載的 Nginx HTTP 範例與插入現有 TLS OpenResty server 的指令，必須替換實際 VM 位址並由部署者套用，不會由網頁執行 shell 或變更中心代理。前端只有在後端進度標為就緒後才可提供保存表單。

`GET /admin/settings/upload` → `{version,values,fieldState}`；`PATCH /admin/settings/upload` 收 `{version,values}`（完整值）並回同結構。上傳格式、像素、縮圖尺寸／品質、預設可見性、列表頁大小及批次檔數／總量由上傳服務和 worker 消費；實際格式能力另見 `/site.uploadCapabilities`。單檔 bytes 由 `/admin/settings.maxUploadBytes` 控制，批次總量最多 200 MiB；生成的代理示例按兩者較大值加 2 MiB multipart 餘量。縮圖設定只影響新處理的 variant，不重建既有縮圖。

`GET /admin/settings/branding` → `{version,values,fieldState}`；`PATCH /admin/settings/branding` 收 multipart form `version`、`defaultLocale`（BCP47 語言，可帶語系或地區，例如 zh-Hans、zh-CN、zh-TW）、`timeZone`（有效 IANA 名稱）、`overlayOpacity`（整數 0–100），可選 `logo`、`favicon` 或 `removeLogo=true`、`removeFavicon=true`，回同結構。每個圖片最多 5 MiB、1,600 萬像素、來源 JPEG／PNG／WebP，轉為最大 512 px WebP Logo、256 px PNG favicon。`values` 包含兩個帶摘要查詢參數的圖片 URL；`GET /site.branding` 公開同組值，`GET /site/logo` 和 `/site/favicon` 公開回圖片，未設定時 404。管理員保存後 API 即時生效；前端需把語言、時區、遮罩、圖像連到實際標題／日期／首頁呈現，否則只代表後端可配置，不代表畫面已完成。

品牌消費契約：`/site.branding` 預設為 `{defaultLocale:"zh-TW",timeZone:"Asia/Taipei",overlayOpacity:0,logo:null,favicon:null}`。Logo／favicon 為 null 時使用產品內建資產；設定後使用 API 所回的版本化 URL，不自行拼接摘要。`overlayOpacity` 是整數百分比，前端換算為 CSS 0–1；只覆蓋首頁背景，不覆蓋原圖或縮圖。`timeZone` 用於展示絕對時間，API 繼續回標準 ISO 時間，不改持久化時間。`defaultLocale` 目前是站點預設而非已完成翻譯清單，前端只可讓實際有語言資源的選項出現在 UI。`fieldState` 每欄為 `{source:"database",effective:"immediate"}`；管理表單用 multipart 和 `X-CSRF-Token`，成功後重新讀 `/site` 更新畫面。亮暗 Logo、alt 文案、顯示高度、回復內建資產按鈕及 SVG 驗證仍屬 C03 待補，不可標成已完成。

`POST /admin/invitations`（管理員）收 `{expiresInHours?:1..8760|null,maxUses?:1..100}`，回 `{code,expiresAt,maxUses}`；省略時沿用舊行為：不限期、單次使用。`GET /admin/invitations?after=<64位小寫hex>&limit=1..100` 回 `{items:[{id,createdAt,expiresAt,maxUses,useCount,lastUsedAt}],next}`，只回雜湊 ID，**不重顯**邀請碼。註冊消費時鎖定邀請列檢查到期及剩餘次數，成功後遞增用量；失敗不消耗。C08 的郵箱驗證與刪除政策仍未完成。

`GET /admin/settings/email`（管理員）→ `{version,values,hasPassword,fieldState}`；`PATCH /admin/settings/email` 收 `{version,values,passwordAction:"keep"|"replace"|"clear",password?:string}`，完整 `values` 為 `{enabled:boolean,host:string|null,port:1..65535,security:"none"|"starttls"|"ssl",username:string|null,fromName:string,fromEmail:string|null,contactEmail:string|null,timeoutSeconds:2..30}`。`replace` 才收新密碼，回應及後續 GET 不回密碼；資料庫中以站點密鑰衍生金鑰加密。`POST /admin/settings/email/test` 收 `{to:string}`，由管理員按鈕明確觸發；成功回 `{sent:true,recipient}`，未配置回 409，網路／SMTP 失敗回 503。設定只影響後續連線，不會自行寄信。C09 的驗證、忘記密碼、通知模板仍需實作與本機捕獲驗收；目前不提供會保存但沒有消費者的開關。

`GET /admin/storage`（管理員）→ `{version,defaultLocationId,locations:[{id,version,name,description,kind:"local"|"s3",enabled,capacityBytes,mediaCount,usedBytes,endpointUrl,region,bucket,prefix,accessKey,hasSecret,lastTestedAt}]}`。`usedBytes` 是已記錄原圖的邏輯 bytes，不含衍生圖或供應商實際計費；`capacityBytes:null` 不限。`POST /admin/storage/locations` 收 `{name,description?,capacityBytes?,endpointUrl,region,bucket,prefix,accessKey,secretKey}` 建立 S3 相容位置；密鑰加密且只在寫入時提供。`POST /admin/storage/locations/{id}/test` 收 `{}`，實際執行 bucket 檢查及探針物件寫／讀／刪，成功記錄 `lastTestedAt`，失敗回 503。`PATCH /admin/storage` 收 `{version,defaultLocationId}`，S3 須先測通才可作站點預設。

`GET /admin/storage/locations/{id}/impact` 回 `{id,version,mediaCount,usedBytes,groupIds,groupDefaultIds,userOverrideCount,userPreferenceCount,isSiteDefault,canDelete}`。`PATCH /admin/storage/locations/{id}` 收 `{version,values,secretAction?:"keep"|"replace",secretKey?:string}`；本機 `values` 為 `{name,description,capacityBytes,enabled}`，S3 再加 `{endpointUrl,region,bucket,prefix,accessKey}`。名稱、說明、容量可原地修改；有媒體或任何分配引用時禁止改動 S3 endpoint／region／bucket／prefix／access key／secret key，應建立新位置並明確重新分配。未使用且未分配的位置可在 `enabled:false` 下更新連線資料，此時測試狀態清空；重新測通後方可啟用。停用站點或組預設前須先改指其他位置；停用後新上傳會回退到該組允許的可用位置，舊圖仍按原策略及相簿 ACL 讀取。`DELETE /admin/storage/locations/{id}` 收 `{version,confirm:true}`，只可移除沒有媒體與引用的非本機位置；有存量時 409，沒有隱式搬移。新圖提交時固定位置，原圖和衍生圖同位置；容量上限在提交前依原圖 bytes 檢查，達限回 409。所有 S3 讀取先走 Gallery 相簿 ACL 再私有代理串流，**不回公開 bucket URL**。站點品牌資產儲存、實際物件容量核算及資料搬移仍屬 C10／C11 待補。

`GET /admin/groups`（管理員）→ `{version,defaultGroupId,guestGroupId,groups:[{id,version,values,fieldState}]}`；`PATCH /admin/groups` 收 `{version,defaultGroupId,guestGroupId}`，兩者須是不同的現有組。`POST /admin/groups` 直接收完整 `values`；`PATCH /admin/groups/{id}` 收 `{version,values}`。`values` 為 `{name,quotaMode:"inherit"|"fixed"|"unlimited",quotaBytes:number|null,maxUploadBytes:number|null,maxConcurrentUploads:number|null,uploadRateLimits:{minute,hour,day,week,month},allowedFormats:string[],storageLocationIds:number[],defaultStorageLocationId:number|null}`。新組須指定非空且包含預設位置的儲存清單；既有種子組可以保持空清單及 null，表示繼承站點位置。組儲存位置必須啟用，S3 還須測通。新帳戶加入唯一預設組，`PATCH /admin/users/{id}` 可改 `groupId`、設定 `quotaBytes` 個人覆寫，或以 `inheritQuota:true` 恢復組配額；列表回有效 `quotaBytes`、`quotaInherited`、`quotaOverrideBytes`、`groupId`。新上傳的儲存位置依個人覆寫／偏好、組預設、站點預設逐級選擇，只能用組允許的位置；轉組後不搬舊圖，私人 ACL 不變。上傳的格式、單檔大小取全站與組限制交集。`maxConcurrentUploads` 計算該用戶 pending／processing 圖片；頻率按該用戶已接收圖片的最近 1 分鐘／1 小時／24 小時／7 天／30 天滾動計數，`null` 不限、`0` 禁止，達限回 429。組不能放寬全站硬上限。

組 `quotaBytes` 是**每位成員各自**的上傳配額，不是共享組容量：`inherit` 讀全站 `defaultQuotaBytes`，`fixed` 須填非負整數且 `0` 禁止新增上傳，`unlimited` 代表不限容量且 `quotaBytes:null`；個人容量覆寫優先於組模式，從舊資料升級的帳戶保留原個人覆寫，需明確選「恢復繼承」才受新組容量影響。組 `maxUploadBytes:null` 沿用站點單檔上限，正數值仍受站點上限約束；`maxConcurrentUploads:null` 不限制、`0` 無效；各滾動頻率 `null` 不限制、`0` 禁止。管理頁現有 `GET /admin/settings` 已回全站 `defaultQuotaBytes`、`maxUploadBytes`，`GET /admin/settings/upload` 的 `values.allowedFormats` 回全站格式；公開 `/site` 回站點單檔與格式，本人 `/me/upload-preferences.effectiveUploadLimits` 回合併後的實際限制。角色組編輯不需另建讀取接口。

`GET /me/upload-preferences`、`PATCH /me/upload-preferences`（已登入本人）獨立於尚待實作的透明背景 `/me/preferences`。首次 GET 回 `version:0`；PATCH 收 `{version,values}`，`values` 完整欄位為 `{defaultAlbumId:number|null,defaultStorageLocationId:number|null,defaultVisibility:"private"|"public"|null,pasteMode:"wait"|"direct",clearPreviewAfterUpload:boolean}`。回應另含 `effective:{defaultAlbumId,defaultStorageLocationId,defaultVisibility}`、`invalidFields:string[]`、`availableStorageLocations:[{id,name,kind}]`、`effectiveUploadLimits:{groupId,groupName,maxUploadBytes,allowedFormats,quotaBytes,usedBytes,maxConcurrentUploads,uploadRateLimits}` 和 `fieldState`。候選清單僅含目前角色組允許、啟用且已測通的位置，轉組後重讀；一般使用者不需管理員 API，也不應猜位置 ID。`effectiveUploadLimits` 已合併站點與組硬上限，供上傳頁展示／預檢，服務端仍於提交時重驗。預設相簿須屬於本人；儲存位置須啟用、S3 已測通且獲組允許。`POST /media/default` 使用有效預設相簿接收單圖，未設定或已失效回 409；原 `/albums/{id}/media` 仍可明確指定相簿。新建根相簿省略 visibility 時使用個人預設，再回退站點預設；新建子相簿省略時沿用直接父層儲存的 visibility，私人祖先仍會使整條分支對訪客不可見。新圖儲存按管理員個人覆寫→有效個人偏好→組→站點選擇；偏好因轉組等失效時保留原設定供修正，但 `invalidFields` 明示並回退到允許位置。貼上後等待／直接上傳及清理預覽已由前端接線；後端不會因保存這些值自行上傳剪貼簿內容。

## 当前有效值与诊断来源补充

管理員 `GET/PATCH /admin/settings/proxy` 另回 `effectiveValues`，欄位與 `values` 相同。`values` 是資料庫保存值；`effectiveValues.trustedProxyCidrs` 使用 Web 進程啟動時取得的非空 `GALLERY_TRUSTED_PROXIES` 覆寫，否則使用資料庫值；`effectiveValues.secureCookie` 使用非空 `GALLERY_COOKIE_SECURE`（包括字串 `false`），空字串則回退資料庫策略。PATCH 的 `effectiveValues` 表示保存後下一次請求會採用的策略；`diagnostics` 只描述當前請求。`diagnostics.secureCookieEffective` 表示當前請求的 Cookie 是否真的標 Secure，仍受 HTTPS 狀態影響。`fieldState` 只報來源／生效時機，不包含當前有效值。

`diagnostics.applicationUploadRequestLimitBytes` 和 `applicationBatchRequestLimitBytes` 分別是站點單圖與批次上限加 2 MiB multipart 餘量；`waitressRequestLimitBytes` 是 202 MiB。`externalProxyStatus:"not_detected"` 表示未偵測中心代理。`maxUploadBytesTransport` 是生成片段中兩個有效請求上限的較大值，與 60s／120s 超時一樣標為 `transportValuesSource:"generated_snippet_example"`，不代表外層代理的實際配置。API 不回環境變數明文、密鑰或外部代理配置檔。

`GET/PATCH /me/upload-preferences.fieldState` 的 `pasteMode`、`clearPreviewAfterUpload` 現為 `effective:"immediate"`：保存後前端在下一次貼上或上傳完成時讀取新偏好，舊預覽不會追溯清理。

## L01 基本资料与站点公告（schema v16）

`GET /admin/settings/site-content`（管理员）→ `{version,values,previewHtml,fieldState}`；`PATCH /admin/settings/site-content` 收 `{version,values}` 并回同结构，版本不一致回 409，完整字段原子保存。`values` 固定为 `{keywords:string,filingNumber:string,footerLinkLabel:string,footerLinkUrl:string,announcementEnabled:boolean,announcementMarkdown:string}`。默认全部为空字符串且公告关闭，因此升级后原页面不新增内容。关键词最多 250 字；备案号最多 100 字；页尾链接文字最多 120 字、URL 最多 2048 字，两者必须同时为空或同时提供，URL 限完整 `http(s)`、不含账号密码及控制字符；公告 Markdown 最多 4000 字，开启时须有非空内容。字段均由数据库提供，保存后下一次读取立即生效，既有 `/admin/settings` 五字段请求保持不变。

`POST /admin/settings/site-content/preview`（管理员）收 `{markdown:string}` → `{html:string}`，只预览、不保存；管理员 GET/PATCH 的 `previewHtml` 同样用保存后的 Markdown 生成，即使公告关闭也可供编辑预览。公开 `GET /site` 新增 `siteContent:{keywords,filingNumber,footerLink:null|{label,url},announcement:null|{html}}`，公告关闭时为 null，不公开未启用的草稿 Markdown。前端将关键词填入 meta keywords，备案号／链接用文本和安全锚点展示，只有 `announcement.html` 可作为服务端受控 HTML 显示。

公告支持段落、`#`／`##` 标题、`-` 列表、`**粗体**`、`*斜体*` 与 `[文字](URL)` 链接；不执行原生 HTML、脚本、图片、嵌入内容或任意样式。所有用户文本先 HTML 转义，链接仅允许完整 `http(s)` 且输出 `rel="noopener noreferrer"`；非法链接按普通文本显示。前端不得将 `values.announcementMarkdown` 用任意 Markdown/HTML 引擎再次渲染，公开内容以 `/site.siteContent.announcement.html` 为唯一展示来源。页面展示位置与样式由前端实现，后端不擅改原首页布局。

## 管理员元数据补充（M6 第一批契约）

当前稳定端点、请求及响应以 [METADATA_ENRICHMENT_API.md](METADATA_ENRICHMENT_API.md) 为准；本节以下保留完整远期设计作为背景，不能把其所有字段或路由视为已实现。首批只限管理员，并对图片再次检查原有拥有者 ACL。

選型及先後順序：本地 sidecar／已確認欄位及授權範圍內快取 → Danbooru 官方 API 的原檔 MD5 → 已知 Pixiv ID／來源 → 經授權後的 SauceNAO 圖片查找 → 本機 WD Tagger 標籤候選。只補缺少的欄位；MD5 是外站匹配鍵，本機完整性與重複判斷仍用 SHA-256。多頁 Pixiv 回多候選；來源、作者與標籤均須人工確認，不因匹配自動寫正式欄位。MD5、來源 ID 和圖片都可能識別私人素材；在使用者設定提供者、範圍並確認前，不向外部發送。SauceNAO 接口及帳戶限額尚待驗證，能力狀態維持 `unconfigured`。

規劃端點：`GET /admin/metadata/providers` → `{items:[ProviderStatus]}`；`PATCH /admin/metadata/providers/{provider}` `{version,enabled,priority,transmission:"off"|"hash_id"|"image",allowedAlbumIds:number[],allowedUserIds:number[],minimumIntervalSeconds,concurrencyLimit,shortWindowBudget,dailyBudget,timeoutSeconds,maxRetries,cooldownSeconds,positiveCacheDays,negativeCacheDays,minimumCandidateScore,apiKey?:string|null,confirmImageTransmission?:boolean}` → 不回明碼的 ProviderStatus。`provider` 僅 `danbooru|saucenao`；`apiKey` 只寫，回 `apiKeyConfigured:boolean`。管理員需明確保存；`transmission:"image"` 需明確列出相簿／使用者範圍並送 `confirmImageTransmission:true`，介面同時顯示具體服務。預設 Danbooru 間隔 5 秒、SauceNAO 15 秒、各並發 1、超時 30 秒、最多重試 2 次，均為本產品可調的保守起值，不宣稱是官方限額；短窗／每日額度須依真實帳戶驗證後設定，未知不能視為無限。

`ProviderStatus`：`{provider,version,enabled,transmission,apiKeyConfigured,minimumIntervalSeconds,concurrencyLimit,shortWindowBudget,dailyBudget,timeoutSeconds,maxRetries,cooldownSeconds,positiveCacheDays,negativeCacheDays,minimumCandidateScore,queuedCount,localWindowUsed,localDailyUsed,remoteRemaining:number|null,nextAllowedAt:string|null,cooldownReason:string|null,paused:boolean}`。`remoteRemaining:null` 表示未知。`GET /media/{id}/metadata-candidates` → `{items:[{candidateId,provider,score,matchedBy:"md5"|"pixiv_id"|"image",title,creatorName,sourceProvider,sourceId,sourceUrl,tags,fieldProvenance,retrievedAt}],status:"idle"|"queued"|"running"|"ready"|"failed",nextAllowedAt}`，仍先套媒體 ACL。`POST /media/{id}/metadata-candidates` `{providers:string[],forceRefresh:boolean,confirmTransmission:boolean}` → `{jobId,status,nextAllowedAt}`；`forceRefresh` 只能跳過結果快取，不能跳過共同 CD／額度。重複點擊相同查詢合併為同一任務。`POST /media/{id}/metadata-candidates/{candidateId}/apply` `{version,fields:string[],confirm:true}` → Artwork；逐欄再驗媒體版本、人工覆寫及候選來源，衝突 409。

排程規則：所有 worker、手動測試、重試與強制刷新共用資料庫中的提供者＋帳戶＋必要出口限制狀態。最早允許時間取可調間隔、短窗／每日預算、提供者 Retry-After／已驗證額度重設時間的最晚值。401／403 暫停並提示憑證或權限；429 依 Retry-After（秒或 HTTP 日期）冷卻，缺值時起始 60 秒、連續限流延長；超時／網路錯誤重試最多 2 次，不寫負快取。成功快取預設 30 天、確定無結果 7 天；快取鍵含提供者、查詢鍵、帳戶可見範圍和適配器版本，不能跨私人範圍洩漏。排程與冷卻必須跨程序、重啟後仍有效。
