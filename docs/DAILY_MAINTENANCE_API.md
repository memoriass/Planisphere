# 日常維護設定 API 契約（2026-10-27）

第三階段沿用 PostgreSQL、既有 Cookie＋CSRF、相簿祖先 ACL 和明列的個人 Bearer 權限表。所有下列新管理、帳戶、批次、回填與遷移端點預設只准瀏覽器 Cookie；不把個人 `read`／`upload` 令牌擴成管理能力。讀取列表須有界，寫入由服務層執行。下表是後端路由與本機 PostgreSQL 部署狀態；前端頁面及真實外部服務另行驗收。

| 能力 | 契約端點 | 狀態 |
| --- | --- | --- |
| 郵箱驗證／找回 | `/me/email`、`/me/email/verification`、`/email/verify`、`/password-reset/request`、`/password-reset/confirm` | 後端已部署 v34；隔離寄送測試通過，外部 SMTP 未驗 |
| 衍生水印 | `/admin/settings/watermark`、`/admin/settings/watermark/preview` | 後端已部署 v34；隔離測試通過 |
| 服務端批次限制 | `/admin/settings/upload.maxBatchFiles,maxBatchBytes`、`POST /albums/<id>/media/batch` | 後端已部署 v34；隔離測試通過 |
| 失敗任務／重建 | `/admin/maintenance/failed-media`、`/admin/maintenance/retry-preview`、`/admin/maintenance/retry`、`/admin/maintenance/rebuild-*`、`/admin/maintenance/jobs` | 後端已部署 v34；隔離測試通過 |
| 存儲遷移 | `/admin/storage/migrations/preview`、`/admin/storage/migrations`、`/admin/storage/migrations/<id>` | 後端已部署 v34；本機模擬 S3 通過，真實遠端未驗 |

## 郵箱

`GET /me/email` 回本人地址、是否已驗證及待驗證發送狀態。`POST /me/email/verification` 接 `{email,currentPassword,confirm:true}`；驗密碼、SMTP 已啟用、地址可用後排入持久寄送佇列，回 202 `{queued,deliveryId,expiresAt}`，不公開 token。`GET /me/email.pending` 回 queued／sent／failed、有限錯誤及到期時間。`POST /email/verify` 接 `{token,confirm:true}`，驗證一次性、有效期及所屬帳戶後才保存已驗證地址。現有舊帳戶不自動視為已驗證。`POST /password-reset/request` 接 `{email}`，不論是否存在都回 202 `{accepted:true}` 並受 IP／地址嘗試限制；只有已驗證地址可收一次性重設連結。`POST /password-reset/confirm` 接 `{token,newPassword,confirm:true}`，同一事務消耗 token、更新密碼、遞增 sessionVersion 並撤銷個人 Bearer 令牌。寄送連結僅用管理員設定的 `externalBaseUrl`；未設定時 409 拒絕排隊，不讀客戶端 Host。SMTP 未啟用、寄送最終失敗與過期 token 不偽裝成成功；公開重設請求對未知地址仍保持相同回應。管理員測試信沿用 `/admin/settings/email/test`。目前用本機替身驗寄送與錯誤，沒有真實外部 SMTP 帳戶驗收。

## 衍生水印

管理員 `GET/PATCH /admin/settings/watermark` 讀寫 `{version,values,confirm:true}`，`values` 為 `{enabled,text,position,opacity,fontSize}`；位置是 `top_left|top_right|bottom_left|bottom_right|center`，透明度 1–100，字體大小 12–96，版本衝突 409。`POST /admin/settings/watermark/preview` 以 multipart `values` JSON 和 `file`（最多 2 MiB）回 WebP 衍生預覽，不改原檔。worker 只對新生成的縮圖／預覽套用設定版本並記錄 `variant_watermark_version`，原圖下載及 SHA 不受影響；既有衍生圖僅可走下面的預覽確認重建。

## 批次與維護

`/admin/settings/upload` 增加 `maxBatchFiles`（1–20，預設 10）與 `maxBatchBytes`（1–200 MiB，預設 200 MiB），真正由 `POST /albums/<id>/media/batch` 執行。multipart `files`、`confirm=true`、可選 `duplicateAction=check|keep`；超出服務端檔數或總 bytes 限制在寫入前 413，沒有檔案寫入。已接受的批次回 207 `{created,failed,results:[{index,status,media? ,error?,candidates?}]}`，逐檔結果帶可讀錯誤和成功 ID。單檔格式、配額、組頻率、重複候選仍由既有上傳服務逐檔執行；每張成功可保留，部分失敗明示，前端不把逐張提交冒充服務端批次。

管理員 `GET /admin/maintenance/failed-media?after=<postId>&limit=1..100` 只讀失敗縮圖任務和有限錯誤；`POST /admin/maintenance/retry-preview` 接有界本人或全站 ID 清單並回命中／跳過和樣本，`POST /admin/maintenance/retry` 接 `{previewId,confirm:true}` 在同一事務把仍失敗者重新入隊。重建既有衍生圖另用 `POST /admin/maintenance/rebuild-preview` 與 `POST /admin/maintenance/rebuild`，保存有界 job／逐張結果、失敗、取消和版本快照；不得把原圖刪除或直接同步重建全站。

## 存儲遷移

管理員 `POST /admin/storage/migrations/preview` 接 `{sourceId,targetId,limit}`，`limit` 為 1–500；目標須啟用，S3 目標須曾通過連接測試。回 `previewId`、十分钟到期時間、命中數、原檔總 bytes、剩餘數與最多 20 個樣本 ID。`POST /admin/storage/migrations` 接 `{previewId,confirm:true}` 重新核對位置版本、選中媒體與容量後入背景 job。`GET /admin/storage/migrations?after=<jobId>&limit=1..100` 與 `GET /admin/storage/migrations/<id>` 回完成／失敗／待處理數、最多 20 項有限錯誤；`POST .../<id>/cancel` 接 `{confirm:true}`，只停未開始項。worker 在來源保留期間複製並核對原圖 SHA-1／大小、原圖及現有衍生圖的目標 SHA-256，再以媒體位置、狀態及衍生圖 key 條件原子切換單張位置。重建並發切換時會拒絕舊位置生成的衍生圖。失敗不把圖改指向缺失物件，不讓網路故障成為空結果。舊來源與競爭作業可能留下的無引用目標副本均保留，清理另行確認，避免刪掉另一作業已引用的物件。隔離測試使用本機模擬 S3；真實遠端帳戶缺失，尚未驗收。
