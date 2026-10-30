# 透明素材、集合與重複候選 API（2026-10-27）

所有路徑以 `/api/gallery` 為前綴，Cookie 寫入沿用 CSRF；個人 Bearer 令牌只使用既有明列白名單，不因本階段自動取得管理、回填、刪除或集合寫入權限。列表與候選先驗相簿整條祖先 ACL，私圖不透過數量、封面、雜湊或重複提示洩漏。400 為格式錯誤，401 未登入，403 無管理權，404 不存在或不可見，409 為版本／預覽過期或狀態衝突。所有批次及可刪改操作均在 UI 顯示影響後送 `confirm:true`。

## 透明屬性與顯示偏好

媒體列表及詳情新增 `hasAlpha:boolean|null`、`animated:boolean|null`；`null` 表示尚未偵測、超限無法判定或分析失敗，絕不冒充不透明。v37 的 `alphaState`／`alphaError` 區分這些狀態，新圖與回填按原尺寸動畫幀共用有界分析；詳見[新版透明回填契約](ALPHA_BACKFILL_API.md)。透明 PNG／WebP 原檔和衍生圖不合成背景；GIF／動畫的靜態縮圖仍只取第一影格，`animated` 明示。`GET /explore`、標籤建議／分類與風格數量接受 `hasAlpha=true|false`，只匹配已判定值；`q` 支援 `has:alpha` 與 `-has:alpha`，後者只匹配已判定不透明，不包含未知。

`GET /site` 增加 `transparency` 站點預設，管理員 `GET/PATCH /admin/settings/transparency` 以 `{version,values,confirm:true}` 保存。登入者 `GET/PATCH /me/transparency-preferences` 以相同版本物件讀寫跨裝置覆寫；`DELETE` 用 `{version,confirm:true}` 清除覆寫，下一次讀取站點預設。`values` 是 `{mode:"checker"|"light"|"dark"|"custom",color,checkerLight,checkerDark,size,thumbnails}`；顏色為 `#RRGGBB`、格子 `size` 為 4–64 px。未登入者由瀏覽器本機偏好覆寫 `/site`；背景只作用 CSS 展示，不改原圖、下載內容或雜湊。

舊圖回填仍須本人預覽、明確確認及背景處理；v37 新增子樹、持久游標、失敗／未知分離及取消後續跑。能力發現和完整接口見[新版契約](ALPHA_BACKFILL_API.md)。本站不把別人私圖納入管理員自動全站回填。

## 跨相簿有序集合

集合使用原 Szurubooru `Pool`／`PoolPost` 作成員與順序，Gallery 附加擁有者、公開性與顯示名稱，從首張可見圖片得封面。圖片保留原主相簿，可加入多個本人集合，不複製原檔或計入第二份容量。遷移在沒有任何 `PoolCategory` 時建立 Gallery 預設類別；現階段 `GET /collection-categories` 僅供選擇既有分類，管理分類介面另待實作。`GET /collections?scope=public|mine&after=&limit=30` 回有界列表；`POST /collections` 接 `{name,description,categoryId,visibility,confirm:true}`。`GET /collections/<id>?scope=public|mine` 回集合摘要；`PATCH` 接完整欄位與 `version,confirm:true`；`DELETE` 接 `{version,confirm:true}`，只刪集合引用，不刪圖片。

`GET /collections/<id>/media?scope=public|mine&after=<可見成員 ID>&limit=48` 回按集合順序的 `{items:[{position,media,previousId,nextId}],next}`。無 `scope` 時已登入擁有者看本人完整視圖，其他人看公開視圖；明確 `scope=public` 強制公開 ACL，即使擁有者已登入也只見公開成員，私密集合回 404；`scope=mine` 只准擁有者，未登入回 401。詳情封面、`visibleCount`、成員 `position` 和前後 ID 均依同一視圖重算；公開視圖只列完整路徑仍公開的 ready 成員，私圖位置及數量不外露，`canEdit` 為 false。擁有者 `POST /collections/<id>/media` 用 `{mediaId,afterMediaId,version,confirm:true}` 加入本人可管理圖片，`DELETE /collections/<id>/media/<mediaId>` 用 `{version,confirm:true}` 移除，`PUT /collections/<id>/order` 用 `{version,mediaIds,confirm:true}` 重排完整成員 ID 清單。所有寫入在同一事務鎖定集合，版本變動返回 409。跨帳號可見的圖片不能被加入別人的集合。

## 重複候選與人工處理

新上傳串流計算 SHA-256，與原檔 bytes 數共同判定精確重複；既有 SHA-1 保留上游相容。上傳 `duplicateAction=check|keep`，預設 `check`；只有本人或當前公開可見的命中才回 409 `{error:"duplicate",candidates:[Artwork],canKeep:true}`，其他人的私密命中不能阻擋上傳或洩漏存在。`keep` 明確保留獨立副本。舊圖雜湊與相似指紋由上述有界、確認後的本人背景任務漸進補齊。

`GET /media/<id>/duplicates?kind=exact|similar&after=<postId>&limit=20` 只允許來源圖片擁有者查，回 `{items:[{media,score,algorithmVersion}],next,analysisAvailable}`；返回前以一批查詢重新驗完整祖先 ACL，永不回傳雜湊值。相似候選每頁最多掃 500 個 ID，游標依 `postId` 前進；它是分段、非全域評分排序的人工線索。透明圖使用兩種背景與 alpha 指紋輔助，不因 Pixiv ID 相同或相似分數自動合併、刪除或共用原檔。`POST /media/<id>/trash-preview` 回十分钟有效的標籤、集合引用、bytes 與版本快照；`POST /media/<id>/trash` 送 `{previewId,confirm:true}`，若確認前標籤、集合引用或 bytes 改變則 409 要求重預覽。成功後本人的圖移入回收狀態，原檔與配額保留；`POST /media/<id>/restore` 送 `{version,confirm:true}` 恢復。回收中的圖不參與相簿列表、公開讀取、搜尋、封面、集合展示或候選，但引用保留供恢復，且不做跨帳號底層檔案去重。

登入者可用 `GET /me/trash?after=<postId>&limit=1..100` 按媒體 ID 倒序查看自己的回收項，回 `{items,next}`；每項有 `id,name,album:{id,name},version,sizeBytes,createdAt`，其中 `version` 直接用於恢復確認。`GET /me/trash/<id>` 另回 `albumPath`，方便在同名巢狀相簿中定位原相簿。游標必須是本人仍在回收狀態的項目；其他人的私圖、原檔 URL、指紋及雜湊均不輸出。恢復成功後該項即從回收列表消失，原相簿與容量保持不變。
