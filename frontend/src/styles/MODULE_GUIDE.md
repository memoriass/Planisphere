# 樣式

`app/main.tsx` 保持全站 CSS 載入順序。`theme.css` 定義語意色彩變數，`styles.css` 定義基礎版型；`navigation.css`、`dialogs.css`、`gallery-display.css` 等按畫面責任覆蓋；`admin.css` 是管理表單與管理風格映射，`personal.css` 是帳戶及個人設定。其餘檔名對應業務頁。

樣式只讀取 DOM 類別與設計變數，不承擔資料或權限判定。新增或移動選擇器時同步更新本文件與對應模組指南，保留 import 順序並檢查重疊選擇器；以 `npm run build` 和管理／個人／作品畫面抽查驗證。

`dialogs.css` 的 `.setup-*` 選擇器讓首次向導於 390px 內維持縱向流程；`admin.css` 的 `.resource-status-*` 為既有儲存頁的精簡狀態摘要。檢查鍵盤焦點、錯誤公告與窄寬度，不為狀態頁新增另一套版型。

`gallery-display.css` 的 `.photo-stream-retry` 讓相簿／探索向上回載失敗時的重試提示停在可視區，避免深層滾動時錯誤只出現在長圖片牆頂端。

`admin.css` 的 `.directory-import-*` 處理任務摘要、長目錄路徑與分頁明細；重用管理表單的窄屏單欄排版，390px 檢查長檔名不造成整頁橫向溢出。

`explore.css` 的透明快捷篩選與 `artwork.css` 的去背結果比較使用現有語意色和換行；檢查選中狀態、焦點和 390px 佈局。

`transparency.css` 的補齊範圍、任務與項目控制可換行，長錯誤訊息不得撐寬窄螢幕。
