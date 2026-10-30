# 帳戶與個人設定

`AccountDialog.tsx` 與 `EmailRecoveryDialog.tsx` 處理登入、註冊及郵件一次性操作；`AccountPanel.tsx` 顯示摘要；`PersonalSettingsPage.tsx` 組裝上傳偏好、郵件安全、令牌、回收與透明度補齊。App 持有 session 及本人上傳偏好，儲存後重讀；一次性 token 僅存於對話框記憶體。

`AlphaBackfillPanel.tsx` 根據 `/site` 能力選擇子相簿或舊版單批流程；新流程先顯示範圍統計、明確確認，再建立持久任務。已取消項目可確認恢復，下一批沿用任務保存的範圍與游標並重新預覽；未知與失敗只在明確勾選時納入。`AlphaBackfillItems.tsx` 按需分頁顯示項目與錯誤。

`SetupWizard.tsx` 僅在 `/session.needsSetup` 時掛載，從 `/bootstrap/status` 顯示實際就緒狀態，依序檢查環境、資源／資料庫、站點／管理員、確認、完成。`/setup` 帶 CSRF 與本機一次性授權碼，密碼與授權碼只留元件記憶體；既有站點不再顯示向導。契約見 [INSTALL_BOOTSTRAP_API.md](../../../../docs/INSTALL_BOOTSTRAP_API.md)。

個人頁在登入後掛載，所有寫入由本人接口再次核權；令牌原文只在建立回應中展示。變更帳戶欄位或 session 流程時同步更新本文件、App 與相關服務契約；驗證匿名入口、登入狀態、版本衝突及離開頁面後敏感資料不殘留。
