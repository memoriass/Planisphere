# API 服務

`api()` 容错代理的非 JSON 错误体，保留 HTTP 状态；409 等结构化错误继续保留 fields/body。成功状态但 JSON 无效仍报错，取消请求保持 AbortError。不能把解析失败转换为空结果。

`api.ts` 提供 HTTP 包裝、型別、錯誤狀態和相簿 URL；`metadata-api.ts`、`local-tags-api.ts`、`tag-governance-api.ts` 分別封裝業務接口。頁面與 hooks 呼叫此層，服務層不持有 React 畫面狀態，也不把網路錯誤轉成空列表。

首次設置仍使用 `api.ts` 的同源 Cookie／CSRF 流程，唯 `/setup` 額外帶本機一次性授權頭；匿名 `/bootstrap/status` 不提供秘密或實體路徑，管理員 `/admin/resources` 才顯示資源摘要。改動這些型別前核對 [INSTALL_BOOTSTRAP_API.md](../../../docs/INSTALL_BOOTSTRAP_API.md)。

`Photo` 的 `animationStatus`／`animationReason`／`animationPreview` 與 `SiteInfo.uploadCapabilities` 依 [MEDIA_STORAGE_ANIMATION_API.md](../../../docs/MEDIA_STORAGE_ANIMATION_API.md) 定義；列表只載靜態縮圖，動圖 URL 僅於作品頁播放時載入。

`directory-import-api.ts` 封裝管理員伺服器目錄掃描快照、分頁、明確確認、暫停／取消／續跑及失敗重試；不在畫面直接讀磁碟或繞過服務端 ACL。`AdminResourcesStatus.queues` 對應逐隊列健康，可缺席（舊服務）或明示不可用，不把失敗當作零積壓。

`alpha-backfill-api.ts` 封裝透明屬性預覽、確認、任務與項目分頁、取消及恢復；`SiteInfo.alphaBackfillCapabilities` 控制新接口入口，無能力欄位時保留舊服務流程。

`background-removal-api.ts` 封裝本機去背可用狀態、單圖處理、任務輪詢、受權結果預覽／下載與確認另存；相簿權限和原圖保留由服務端再次驗證。

請求沿用 `/api` 契約，權限與版本最終由後端判定。新增接口或錯誤欄位時同步更新本文件、對應頁面指南與 API 文檔；以 `npm run build` 驗證型別，並抽查成功、403、409 與網路失敗畫面。
