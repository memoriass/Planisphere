# 上傳頁

`UploadPage.tsx` 管理目前使用的選檔、拖放、貼上、批次上傳與結果；`UploadAlbumPicker.tsx` 選目標相簿。`UploadDialog.tsx` 是未掛載的舊入口。App 傳入 session、站點限制和本人有效偏好，成功後更新偏好與列表狀態。

登入者偏好未就緒時不可用寬鬆站點預設提交；重複保留與失效偏好需明確確認或修正。服務端仍核配額、格式、相簿和儲存位置。改動上傳策略或錯誤結果時同步更新本文件及本人偏好／管理設定；驗證選檔、貼上、部分成功、重複候選與上限。

格式選項由 `/site.uploadCapabilities.formats` 與站點／角色組白名單交集決定；PNG 包含 APNG、WebP 包含動圖，AVIF 只在服務端宣布能力時顯示並標明靜態。選檔、拖放與貼上共用預檢，內容真實格式和限制由服務端最後判定。契約見 [MEDIA_STORAGE_ANIMATION_API.md](../../../../docs/MEDIA_STORAGE_ANIMATION_API.md)。
