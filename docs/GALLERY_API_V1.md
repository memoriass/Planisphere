# 產品第一版 API 契約

所有路徑以下列前綴起始：`/api/gallery`。沿用 session Cookie、X-CSRF-Token 與 `{error:string}` 錯誤；金額 / 容量均整數 bytes。所有寫入要求 CSRF。既有 albums / media API 相容不變。

## 公開及帳戶

- `GET /site` → `{name,description,registrationMode:"closed"|"invite"|"open",maxUploadBytes,appearance:{color,image:string|null}}`，不含機密。
- `GET /session` 保留既有 `{user,csrf,needsSetup}`；user 保留 `{id,name,admin}`。
- `POST /register` `{name,password,inviteCode?:string}` → `{user}`，成功登入。
- `GET /me` → `{user,usedBytes,quotaBytes:number|null,photoCount,albumCount}`。
- `PATCH /me/password` `{currentPassword,newPassword}` → `{ok:true}`。
- `GET /explore?before=<id>&limit=48` → PhotoPage，僅 ready 且整條祖先均公開，匿名可讀。`q` 最長 200 字、20 條件：空格交集、雙引號詞組、`-` 排除；普通詞搜尋檔名／公開相簿完整路徑／上傳者／既有標籤及別名。欄位包括 `name:`、`path:`、`tag:`、`user:`、`album:<id>`（含公開子孫）、`width:>=1920`、`height:1080`、`after:YYYY-MM-DD`、`before:YYYY-MM-DD`（UTC 上傳日期，含當天）。另支援 `orientation=landscape|portrait|square`、`format=jpeg|png|webp|gif`、`order=newest|oldest`。篩選後分頁，`before` 為上頁末筆 id，續載保留同樣條件。結果附 `albumName`、`albumPath`、`ownerName`、`mime`、`tags`（主標籤名）。
- `GET /explore/sample?limit=18` → PhotoPage，`next:null`，最多 24 張不同的 ready 公開圖片。隨機 id 起點取得有界候選批後抽樣，非全庫等機率；與探索共用祖先 ACL。
- `GET /media/<id>/details` → 媒體清單欄位加 `{sizeBytes,mime,createdAt,ownerName,albumPath:[{id,name}],source,tags:[string]}`，與圖片相同 ACL。`source` 直接讀取既有 Post.source，tags 為既有主標籤名，不推測作者／來源。
- 相簿媒體／探索清單的圖片包含 ISO `createdAt`（本系統上傳時間）。
- `GET /media/<id>/original` 預設 attachment 下載；加 `?inline=1` 供原尺寸檢視。位元組不變，均經同一祖先權限檢查並使用 `Cache-Control: no-store`。

- `GET /site/background?v=<digest>` → 管理員指定的公開背景 WebP；未設定時 404。

## 管理員

- `GET /admin/appearance` → `{color:"#RRGGBB",image:string|null}`。
- `PATCH /admin/appearance` 使用 multipart：`color` 必填，`image` 可選、`removeImage` 為 `true`／`false`（不可同時移除與上傳）。JPEG／PNG／WebP 限 10 MiB、4,000 萬像素，轉為最長邊 2560px WebP；設定與圖片在同一交易儲存。
- `GET /admin/settings` → `{name,description,registrationMode,defaultQuotaBytes:number|null,maxUploadBytes}`。
- `PATCH /admin/settings` 同上完整欄位 → 同上。`maxUploadBytes` 為 1–104857600，動態立即生效；反代額外保留 multipart 封裝空間。
- `GET /admin/users?after=<id>&limit=30` → `{items:[{id,name,admin,enabled,usedBytes,quotaBytes:number|null}],next:number|null}`。
- 既有 `POST /users` `{name,password,quotaBytes?:number|null}` → `{user}`。
- `PATCH /admin/users/<id>` 部分欄位 `{enabled?:boolean,admin?:boolean,quotaBytes?:number|null,password?:string}` → `{user}`。不得停用或降級最後一位啟用的管理員。
- `POST /admin/invitations` `{}` → `{code:string}`，一次性邀請碼，只在建立回應返回明碼；資料庫只存雜湊。

設定與管理 UI 使用明確儲存 / 確認按鈕；密碼不回傳。停用帳戶每次請求重新判定。配額與使用量在資料庫交易內保護；新媒體失敗不得消耗配額。預設邀請制、預設 10 GiB、單檔 100 MiB。註冊 / 登入具有有限重試保護，不把失敗當成空資料。

若後端實作需要改約，先回報主對話；不可自行更改前端需消費的字段。
