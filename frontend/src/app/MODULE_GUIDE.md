# App 與導覽

初次 session 与站点配置错误分别保留，不被相册刷新清除；全页面提供可重试按钮，session 成功后才继续依赖它的列表请求。重试失败不能视为匿名成功，站点读取失败也不能静默冒充正常默认配置。

`main.tsx` 固定樣式載入順序並掛載 React；`App.tsx` 持有 session、站點資料、URL、列表快取與返回位置，按 `scope` 掛載業務頁。`AppHeader.tsx` 顯示跨頁入口；`navigation.ts` 解析相簿游標與元資料深連結；`branding.tsx`、`appearance.ts`、`homepage.ts` 提供站點公開設定的呈現預設。

資料由 `services/api.ts` 進入 App，再以 props 傳給頁面；頁面修改成功後透過回調重讀或更新快取。`scope=admin|metadata|local-tags` 只在 session 確認且使用者有管理權限時掛載。管理表單的未保存狀態會攔截跨表單導覽。新增 scope、深連結參數或跨頁狀態時同步更新本文件和 `frontend/ARCHITECTURE.md`；以 `npm run build` 及直接開啟深連結驗證。

相簿／探索導航將可見圖片 ID、卡片視窗偏移、頁面 y 和焦點綁定 browser history entry；返回時先找 ID 再還原偏移，找不到才在限時後回退 y。完整圖片資料只保留有界快取，登出及身分切換清空快取與輕量游標紀錄。作品頁返回時焦點回到原圖片按鈕。
