# 跨頁元件

`Modal.tsx`、`Pager.tsx`、`Tree.tsx` 是共用互動元件；`PhotoCaption.tsx`、`MediaTagBatchEditor.tsx` 跨列表與作品入口；`TransparencyPreferences.tsx` 提供透明背景偏好與 Provider；`masonry.ts` 提供圖片牆排版計算。它們接收頁面傳入的資料與回調，不決定路由或直接繞過服務端權限。

資料來源與確認流程由所屬頁面決定；共用元件的狀態僅限呈現與局部互動。修改 props、鍵盤行為或樣式契約時同步更新本文件與使用它的頁面指南；以 `npm run build` 和相應入口的鍵盤／顯示抽查驗證。

`PhotoCaption` 依後端 `animated` 布林欄位標記動圖；相簿與探索列表仍只載入靜態縮圖，不在圖片牆播放動畫。

`masonry.ts` 保留同寬度、同首段的既有卡片座標，追加時只排新卡片；裁剪頂部時從各列檢查點續排。`visibleMasonryItems` 依各列已排序的底邊二分查找可見區，重點卡片與返回錨點另行保留。改動列寬、卡片高或裁剪規則時，需核對前後加載、窄屏及鍵盤焦點。
