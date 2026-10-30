# 首頁與公開內容

`LandingHero.tsx` 組裝首頁動作和 `LandingPhotoFlow.tsx`，`SitePublicContent.tsx` 顯示公告及頁尾。App 從 `/site` 取得公開設定後傳入首頁；圖片流依可見性與使用者動態偏好暫停，公開內容使用後端產生的受控 HTML。

首頁不持有管理寫入權限；管理設定在 `pages/admin`。改動首頁設定或公告欄位時同步更新本文件及相應管理表單；驗證訪客首頁、行動版、動態偏好與公告顯示。

首頁流動牆只用靜態 `thumbnail`，`animated` 圖片另顯示標記與可讀連結名稱，不同時解碼多張動畫。
