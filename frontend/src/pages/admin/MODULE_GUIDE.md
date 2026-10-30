# 管理頁

`AdminPanel.tsx` 以 URL 的 `section`／`group` 選擇表單與掛載鍵；`AdminSettingsForm.tsx` 及 `Admin*Form.tsx` 編輯站點策略，`AdminGroups.tsx`、`AdminUserManager.tsx` 管理權限，`AdminStorage*` 管理儲存，`AdminTag*` 與 `AdminStyles.tsx` 管理標籤映射。`HomepageAlbumPicker.tsx` 是管理首頁設定的專用選擇器。

`AdminResources.tsx` 只在現有儲存設定頁讀 `/admin/resources`，顯示實際路徑、可寫性／可用容量及 Web、worker、本地模型摘要；不接受資源根或資料庫憑據的 Web 編輯。讀取失敗保留錯誤與重試入口，缺模型只標示相關功能受限。契約見 [INSTALL_BOOTSTRAP_API.md](../../../../docs/INSTALL_BOOTSTRAP_API.md)。

`AdminQueueStatus.tsx` 在資源頁展示各隊列覆蓋組心跳、待處理與終態失敗數、最舊等待和可確認的最近成功；舊服務缺欄位或資料庫查詢失敗要分別顯示，不當成空隊列。心跳過期只提示檢查進程／日誌及原實例啟動方式，不自動重啟。`AdminDirectoryImport.tsx` 位於維護作業，透過 `directory-import-api.ts` 掃描伺服器絕對路徑，選擇本人可寫相簿、可見性與重複策略；`DirectoryImportDetails.tsx` 分頁列目錄／文件，支持失敗篩選和單項確認重試。根層文件進入目標相簿，目標自身可見性必須與選擇一致；預覽分別列根層和子目錄的有效公開性，確認後才排隊。暫停、取消、續跑和批次重試均另有確認；活動任務 5 秒刷新、隱藏頁暫停。見 [DIRECTORY_IMPORT_API.md](../../../../docs/DIRECTORY_IMPORT_API.md) 與 [QUEUE_HEALTH_API.md](../../../../docs/QUEUE_HEALTH_API.md)。

上傳與角色組格式勾選只列 `/site.uploadCapabilities.formats` 宣布的解碼能力；PNG 含 APNG，AVIF 只標示靜態。能力缺欄位的舊服務仍顯示既有 JPEG／PNG／WebP／GIF。契約見 [MEDIA_STORAGE_ANIMATION_API.md](../../../../docs/MEDIA_STORAGE_ANIMATION_API.md)。

表單從 `services` 讀取版本化現值，先預覽需要確認的影響，再提交並通知 App 重讀站點／session。只由管理員路由掛載；每次寫入仍由後端核權及版本，409 保留草稿。增刪頁籤、表單或 section 別名時同步修改 `AdminPanel`、本文件與前端架構；驗證舊深連結、未保存導覽和管理頁載入。
