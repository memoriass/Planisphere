# 前端模組邊界

`frontend/` 是前端專案根目錄（原 `gallery-client/`），`npm run build` 在此執行，產物為 `frontend/dist/`。`index.html` 從 `/src/app/main.tsx` 啟動；favicon 使用 `/src/assets/planisphere-plana.png`。後端若指定靜態目錄，必須同步改為 `frontend/dist`。路由仍是 `/?scope=...`，所有 API 仍使用 `/api`；Vite 開發及預覽代理預設指向本機 8787，可用 `GALLERY_DEV_API_TARGET` 指向隔離實例。此遷移不改公開 URL、深連結或翻譯鍵。

`src/app/` 組裝路由、session 與站點狀態；`src/pages/<業務域>/` 放各頁及其專用元件；`src/components/` 放跨業務域 UI；`src/services/` 定義 API 與請求；`src/hooks/` 管理可重用狀態與視窗化；`src/styles/` 保持 `main.tsx` 的樣式載入順序；`src/locales/` 放固定介面翻譯；`src/assets/` 放打包資源。各目錄的 `MODULE_GUIDE.md` 是就近維護入口，改動模組邊界、資料流、權限或驗證方式時同步更新。`App.tsx` 的相簿渲染已交給 `pages/albums/AlbumWorkspace.tsx`，元資料深連結解析在 `app/navigation.ts`；`styles/admin.css` 與 `styles/personal.css` 分擔原本混合的管理及帳戶樣式。

| 模組 | 就近維護指南 |
| --- | --- |
| 應用與共用層 | [app](src/app/MODULE_GUIDE.md) · [services](src/services/MODULE_GUIDE.md) · [components](src/components/MODULE_GUIDE.md) · [hooks](src/hooks/MODULE_GUIDE.md) · [styles](src/styles/MODULE_GUIDE.md) · [locales](src/locales/MODULE_GUIDE.md) · [assets](src/assets/MODULE_GUIDE.md) |
| 業務頁 | [admin](src/pages/admin/MODULE_GUIDE.md) · [albums](src/pages/albums/MODULE_GUIDE.md) · [artwork](src/pages/artwork/MODULE_GUIDE.md) · [collections](src/pages/collections/MODULE_GUIDE.md) · [explore](src/pages/explore/MODULE_GUIDE.md) · [landing](src/pages/landing/MODULE_GUIDE.md) · [local-tags](src/pages/local-tags/MODULE_GUIDE.md) · [metadata](src/pages/metadata/MODULE_GUIDE.md) · [personal](src/pages/personal/MODULE_GUIDE.md) · [upload](src/pages/upload/MODULE_GUIDE.md) |

共用驗證命令（從倉庫根目錄執行）：`cd frontend; npm run build`。瀏覽器抽查先啟動後端，再執行 `cd frontend; npm run dev`，開啟 Vite 顯示的本機網址並附加下表查詢字串。`admin`、`metadata`、`local-tags` 需管理員帳戶；`personal` 需登入。相簿與作品的 ID 使用該環境實際可見的資料。

| 業務頁 | 抽查入口 |
| --- | --- |
| admin | `/?scope=admin&section=settings` |
| albums | `/?scope=public&album=<公開相簿 ID>` |
| artwork | `/?scope=public&album=<公開相簿 ID>&photo=<公開作品 ID>` |
| collections | `/?scope=collections` |
| explore | `/?scope=explore` |
| landing | `/?scope=home` |
| local-tags | `/?scope=local-tags` |
| metadata | `/?scope=metadata` |
| personal | `/?scope=profile` |
| upload | `/?scope=upload` |

資料流是 `App` 解析 URL 與 session → 業務頁取得所需資料 → `services` 呼叫後端 → 授權和版本衝突以服務端結果為準。跨頁狀態（目前使用者、站點資料、作品快取、導覽還原）留在 `App`；頁面內草稿與確認狀態留在各業務頁。檢查前端結構時在 `frontend/` 執行 `npm run build`，並抽查相簿、探索、作品、上傳、個人與管理深連結；更新靜態服務路徑時也需驗證 `frontend/dist/index.html` 與資產載入。

首次設置由 `App` 的 `needsSetup` 入口掛載 `pages/personal/SetupWizard.tsx`：先讀匿名只讀的 `/bootstrap/status`，顯示 Web、資料庫、圖片儲存及本地模型實況；資料庫和儲存就緒後才可填站點、管理員與本機一次性授權碼，最後明確確認並送 `/setup`。瀏覽器不編輯資料庫連線或實體資源路徑。既有站點返回登入，舊庫升級走本機 `doctor`／`upgrade`，不能當新站點初始化。`pages/admin/AdminResources.tsx` 僅在管理員的儲存設定頁讀 `/admin/resources`，顯示必要路徑、容量及 Web／worker／模型狀態，無秘密；詳細契約見 [INSTALL_BOOTSTRAP_API.md](../docs/INSTALL_BOOTSTRAP_API.md)。

第三階段的郵箱安全流程由 PersonalEmailPanel 與 EmailRecoveryDialog／EmailActionDialog 承接：前者讀取本人驗證與寄送狀態，後兩者分別處理匿名重設請求及一次性驗證／重設連結。App 在初次渲染後立即從 URL 移除連結 token，僅在當前對話框記憶體保留；關閉或重載不復原 token。AdminWatermarkForm 管理版本化的衍生圖水印與本機選圖預覽，原圖由後端維持不變。UploadPage 依服務端 `maxBatchFiles`／`maxBatchBytes` 分組送批次接口，逐檔呈現成功、失敗與重複候選；舊服務仍可走逐張接口。AdminMaintenance 以失敗媒體及相簿有界範圍建立重試／重建任務，AdminStorageMigration 以實際有媒體的來源及啟用且已測試的目標建立搬移任務；兩者都先預覽再確認，讀取進度與逐項錯誤，僅取消尚未開始的項目。停用位置仍可作來源，有效來源至單一目標也應顯示表單。後端接口和驗收結果見 [DAILY_MAINTENANCE_API.md](../docs/DAILY_MAINTENANCE_API.md)、[PLANISPHERE_FRONTEND_PROGRESS.md](../docs/PLANISPHERE_FRONTEND_PROGRESS.md)。

App 負責 session、站點設定、URL 導覽及頁面組裝。branding.tsx 提供公開語系／時區設定與一致的日期、數字格式；App 依品牌 URL 更新頂欄 Logo、favicon 與 html lang。PhotoWall／ExploreSquare 透過 useMasonryWindow 維持視窗內卡片，作品往返保持列表掛載與位置；不要改為一次渲染全部卡片。

管理維護頁的 `AdminDirectoryImport` 只以服務端 API 掃描伺服器絕對目錄，選擇本人可寫相簿，展示根層／子目錄的可見性、重複統計與分頁清單；明確確認後建立持久後台作業，暫停、取消、續跑和重試皆有確認。普通網頁上傳仍有 100 張限制。`AdminResources` 通過 `AdminQueueStatus` 展示各隊列心跳、積壓及可確認成功，缺欄位和查詢失敗各有明確狀態；不由前端啟停 worker。契約見 [DIRECTORY_IMPORT_API.md](../docs/DIRECTORY_IMPORT_API.md) 和 [QUEUE_HEALTH_API.md](../docs/QUEUE_HEALTH_API.md)。

大型圖片牆以 `feedWindow.ts` 保留最多 12 批圖片、最多 4 個完整查詢快取；超出窗口的圖片物件釋放，輕量游標紀錄限制為每個列表 4096 頁及最多 12 個淘汰列表。相簿的 `before`／`after` 與探索的反向排序讀取均遵守原查詢 ACL；首批圖片 ID 改變時清除舊後續頁，避免插入或移除造成缺頁。快速上跳跨過預取哨兵時，回頂直接讀取首批，中段按現有游標與列高檢查點定位，停止滾動 150 ms 後發起請求；失敗保留重試。`masonry.ts` 以列高檢查點增量追加／裁剪，按列二分查找可視卡片；App 以 history entry 對應的圖片 ID 和視窗偏移恢復位置，快取失效時 hooks 重取錨點。滾動列表不把窗口筆數誤當總數展示。

AlbumHeader 與 AlbumBreadcrumbs 共用於公開／我的圖庫每一層。封面以穩定相簿 ID 導覽，維持 scope；標題旁為有效公開性，標題下為返回父層與路徑。公開模式不展示管理操作，先驗相簿有效公開性後載入當層媒體。公開子層、計數與封面的完整 ACL 由後端處理，不在前端另造公開相簿樹。

ArtworkPage 展示作品圖下資訊並載入相鄰作品。PhotoViewer 是第二步原圖檢視，不承擔作品資訊側欄。PhotoCaption 提供列表共用的標題與相簿摘要。結構化作品標題必須使用後端契約，不在各入口解析檔名。

ArtworkMetadataEditor 依 metadataVersion 提交明確確認的作品欄位，409 保留草稿並要求重新載入。api.ts 保留 HTTP 狀態與欄位錯誤，photoTitle 共用 displayTitle 的 V1 相容回退。編輯結果由 App 同步到已載入列表及快取，不為更新一張作品丟棄整段捲動上下文。

TransparencyPreferences 的 Provider 共用作品頁、原圖 portal 和圖片牆設定。正式透明契約可用時，訪客採站點預設或本機覆寫、登入帳戶採版本化 `/me/transparency-preferences`；管理員以 AdminTransparencyForm 編輯站點預設，兩者先預覽再確認，409 保留草稿並重讀版本。舊服務沒有 `/site.transparency` 時才回退本機偏好。backgroundStyle 只產生 CSS，原檔、下載及雜湊皆不受影響；ArtworkPage 的 `hasAlpha=null` 顯示為未知，不歸入不透明。

探索頁的透明素材快捷鈕與進階篩選共用 `hasAlpha` URL 和後端查詢，明示未知素材不計入篩選結果。作品頁提供單圖本機移除背景，成功後可比較、下載透明 PNG 或確認另存本人可寫相簿；原圖保留，預覽底色不寫偏好。若舊服務不返回透明狀態，作品頁明示未提供，不能從格式推斷。

個人透明屬性檢測依服務能力啟用子相簿預覽及持久任務，確認後才執行；下一批從任務保存的範圍與游標重新預覽，失敗與無法判定項目須明確選入。舊服務沿用原單批流程。

LandingHero 的主內容與頂欄共用置中最大寬度，標題、按鈕及照片流設定由 `/site.homepage` 提供。LandingPhotoFlow 只用 CSS transform 動畫；手動播放選擇保存在當前文件的模組狀態，換圖／尺寸／路由切換不清除，整頁重載或新頁重新採站點預設。IntersectionObserver、visibilitychange 與 active 控制暫停；減少動態偏好將設定流速減半，鍵盤 focus-visible 暫停，滑鼠 hover 不停止整牆。監聽器隨卸載清除。

AdminPanel 已是 scope=admin 的獨立管理頁；section URL 可直接重現現有真實表單。ExploreSquare 的搜尋、相簿條件、排序、方向、格式與排列保存到 URL，作品頁使用同一 collectionQuery 返回。

管理功能按責任拆分為獨立表單，導覽只顯示具體頁籤。AdminBrandingForm 使用 multipart 上傳／移除資產並以版本保存；AdminHomepageForm、AdminProxyForm、AdminUploadForm 與 AdminEmailForm 對版本化設定使用完整 values 儲存，409 保留草稿並要求重讀。郵件密碼只提供保留／替換／清除操作，不回填；測試信由管理員指定地址並明確觸發。AdminInvitations 支援建立期限／次數及分頁摘要，原碼只在建立時顯示。AdminGroups 管理新人／訪客組、組配額、格式、單檔、併發、滾動頻率與可用儲存位置；AdminUserManager 指定使用者角色組，個人容量可繼承或覆寫。AdminStorage 管理站點預設、建立及測試 S3；AdminStorageLocationEditor 先讀影響預覽，再按版本編輯、停用或移除無引用的位置。連線身分資料與密鑰變更遵從後端禁止修改已引用位置的規則；既有圖不搬移。反代表單只展示／下載後端代理片段，不執行部署。

App 載入本人 `/me/upload-preferences` 並在帳戶保存、管理策略變更或成功上傳後同步。載入失敗會保留重試路徑；登入使用者在有效限制未就緒時不能選檔或提交，以免短暫使用全站寬鬆上限。AccountUploadPreferences 提供巢狀相簿、儲存位置、可見性、貼上模式和成功預覽清理的版本化表單；候選儲存位置只讀本人接口。UploadPage 以本人有效格式／單檔限制預檢，預設相簿用 `/media/default`，明確指定相簿用 `/albums/{id}/media`；貼上可直接上傳，成功清理僅移除成功項。失效偏好顯示後端回退與修正入口，不猜測新 ID。上傳總開關與像素提示仍由 `/site.upload` 提供；AlbumEditor 採用個人或站點的新相簿可見性預設，App／PhotoWall／ExploreSquare 使用站點列表批次數。新增 API 欄位和錯誤處理遵循 [GALLERY_API_V2.md](../docs/GALLERY_API_V2.md)。階段完成度與接口缺口記錄於 [PLANISPHERE_FRONTEND_PROGRESS.md](../docs/PLANISPHERE_FRONTEND_PROGRESS.md)。

原有七個管理入口之外，現有「AI 與元數據」頂層入口，內含 AI 接入、搜圖服務與本地打標子頁。舊 `section=branding|appearance|groups|invites` 仍進入對應的合併頁或子頁。註冊模式與新人容量只在用户管理；全站單檔硬上限只在上传；首頁遮罩只在首页。`adminFormScope` 將舊深連結與合併頁映射到同一掛載鍵，用户管理的三个子頁使用不同鍵；角色組列表、新建和穩定組 ID 編輯路由使用獨立掛載鍵。跨鍵導覽須先確認丟棄草稿，確認後卸載舊 AdminPanel，使 dirty 聚合隨表單生命週期重設。AdminPanel 以表單鍵聚合未保存狀態，單一 API 成功不清除其他表單草稿。AdminSettingsForm 僅呈現其所屬欄位，提交前讀最新值並合併，發現自身欄位外部改動時保留草稿。AdminBrandingForm 的品牌／遮罩分片在提交前讀取最新版本，相關欄位衝突時保留草稿。AdminGroups 列表只做可比較的政策摘要；`section=groups&group=<id|new>` 打開獨立編輯視圖，樣式單獨放在 admin-groups.css。容量、單張上限、處理數和五個滾動窗口在 UI 顯式選擇模式，再轉換為既有 API 的 null／0／固定值；容量與單張上限自動以可精確表示的 B／KB／MB 呈現，輸入按十進制位數換算為整數 bytes，未編輯的 bytes 原樣提交。存儲位置只列可用選項，失效值可移除。版本衝突保留草稿，保存與重讀使用頁內確認對話框。全站靜態 UI 文案以簡體中文呈現，預設 lang 為 zh-CN，使用者內容仍原樣顯示。

基本设置的 AdminSiteContentForm 獨立讀寫 `/admin/settings/site-content`，不與站名／說明或品牌表單共用保存結果；預覽只用 `/admin/settings/site-content/preview`，保存 409 保留草稿。SitePublicContent 只渲染 `/site.siteContent` 的公開欄位：HTML 必須來自後端受控 Markdown 轉換，不在前端從管理員草稿重新解析；公告關閉、備案與頁尾鏈接留空時不建立對應顯示。App 更新 meta keywords，其他已存在的首頁／頂欄組裝維持原樣。

MetadataWorkspace 是僅管理員可掛載的 `scope=metadata` 運維工作台，讀取 `/admin/metadata/automation` 策略、執行時段狀態、提供者、歷史補齊進度與本人待審／失敗清單；新上傳持續處理與歷史補齊分開啟動，補齊先預覽範圍和外發內容再確認，暫停、恢復、取消均需明確確認。MetadataAutomationSettings 每管理員保留一份版本化草稿，MetadataAlbumSelector 按完整路徑多選本人相冊並分別選擇後代，MetadataScheduleSettings 編輯時區／窗口／新圖延遲；策略只選服務和人工／規則審核，不配置接入點。保存草稿不啟用，啟用前重新預覽目的地、傳送資料與寫入。MetadataBatchReview 最多選 20 條候選，讀現值及依據後逐項選擇接受字段或拒絕，批量確認後顯示局部失敗；MetadataCandidateReview 保留逐欄應用並增加單條拒絕，後端再次核 ACL、版本與人工值。MetadataManualWorkspace 保留原單次預覽／逐圖流程作為例外入口，從我的圖庫、公開相冊或探索帶入的 ID 都重新以 `scope=mine` 核權，歷史任務只自動展開匹配的素材。AdminPanel 的基本设置維持七個頂層入口，AI 接入／搜圖服務配置地址、密鑰、實際診斷、預算與手動處理授權；MetadataScopeSelector 的舊名單折疊為手動專用，自動範圍只在策略中選一次。契約見 [METADATA_AUTOMATION_API.md](../docs/METADATA_AUTOMATION_API.md) 與 [METADATA_ENRICHMENT_API.md](../docs/METADATA_ENRICHMENT_API.md)。

介面語言與主題由 `interface-preferences.ts` 管理：訪客存瀏覽器，登入帳號以 `/me/interface-preferences` 的版本化契約保存；訪客未選語言時回退站點品牌語言。`i18n.ts` 及 `locales/` 只翻譯固定介面字串，使用者內容維持原文；日期、數字、`html lang` 隨目前語言，時區沿用站點設定。`theme.css` 的語意色彩變數與 `data-theme` 控制明暗主題；首頁圖片遮罩及原圖顯示設定保留各自責任。AppHeader 提供語言、主題、個人設定與管理入口；AccountPanel 只呈現帳號與配額摘要，PersonalSettingsPage 負責個人上傳偏好及帳戶安全。

AdminPanel 現將 AI 接入、搜圖服務及本地打標集中在「AI 與元數據」頂層入口的三個子頁，舊 `section` 深連結仍映射至對應表單。`scope=local-tags` 是獨立於 `scope=metadata` 的本地打標工作台：LocalTagSettings 管理本機模型狀態、版本化策略與確認啟用；LocalTagWorkspace 管理歷史批次及最多 20 個候選的人工審核。外部服務的資料補全策略與本機 WDTagger 任務不可互相代用。`local-tags-api.ts` 對應 [LOCAL_TAGGING_API.md](../docs/LOCAL_TAGGING_API.md)；所有寫入先由後端預覽／版本核對，再在頁內確認。ExploreSquare 以本人／公開範圍及正式標籤類別搜尋，補全選單將主標籤或別名轉為可組合的包含／排除條件；ArtworkPage 的標籤點擊帶著目前可見範圍回到搜尋，正式標籤類別仍以後端結果為準。

探索主輸入框內的正式標籤以 chip 呈現，草稿只有在選擇候選或明確按關鍵字搜尋後才改變結果；新 URL 的 `q` 保存關鍵字／進階條件，`tagChips` 保存正式 tag ID、名稱與排除狀態供返回／分享還原。已確認的正式 ID 以 `includeTagIds`／`excludeTagIds` 傳入結果、候選、類別和風格接口；舊 `tag:`／`#` 連結在畫面解析成 chip，尚未取得 ID 的舊條件保留在 `q`。作品標題、作者、來源和 Pixiv ID 有獨立可讀輸入，確認後以 `title`／`creator`／`source`／`pixivId` 寫入 URL 並同步傳給探索、候選、類別和風格接口；輸入草稿不改動結果。候選、類別、風格目錄依目前可見範圍、相簿子樹及已選條件向後端取得 ACL 計數；其回應與完整請求鍵綁定，切換可見範圍或條件的首幀不呈現舊私人候選和計數。`useExploreFeed` 以整個請求條件為鍵，在範圍或篩選變化的第一幀隱藏舊圖片牆，避免私人結果短暫出現在標為公開的新畫面。風格條件透過正式映射 ID 傳入探索接口；未啟用或無有效映射的風格不由前端補造。AdminStyles 在管理子頁編輯映射，先 POST 預覽再 PATCH 確認，版本衝突保留草稿。PersonalTokens 在個人設定建立及吊銷有限 scope 的 Bearer 令牌，原文只留在建立回應後的元件記憶體，離開頁面即消失。契約詳見 [TAG_STYLE_EXTERNAL_API.md](../docs/TAG_STYLE_EXTERNAL_API.md) 與 [METADATA_SEARCH_TAG_GOVERNANCE_API.md](../docs/METADATA_SEARCH_TAG_GOVERNANCE_API.md)。

AdminTagGovernance 是獨立管理子頁，分類、標籤及合併分開由 AdminTagCategories、AdminTags、AdminTagMerge 負責。分類與標籤編輯先顯示現值／待提交值，帶 `version` 與 `confirm` 提交；409 保留草稿並可重讀現值。標籤關係由 AdminTagPicker 依主名／別名找現有 ID，表單顯示可讀名稱；合併使用後端十分鐘 previewId，逐條呈現建議／蘊含入邊的重寫、去重或自環移除，並列受影響圖片、風格及舊 ID。未儲存的標籤草稿阻止確認合併。MediaTagBatchEditor 共用於本人作品頁及 PhotoWall 的最多 100 張選擇模式，依後端預覽顯示每張圖片的實際新增／移除（包括蘊含展開），確認後重讀；公開頁不掛載寫入入口。所有寫入仍由服務端核所有權、發布及關係版本，前端不在列表或搜尋回應推斷權限。

集合主導覽入口已撤下，舊 `scope=collections` 深連結仍可開啟，僅於進入該頁時探測 `/collection-categories`。CollectionPage 以 URL `visibility` 與集合 ID 為組件掛載鍵，切換範圍首幀不沿用舊私人列表／成員，所有待確認操作也隨鍵失效。公開列表、詳情與成員都明確送 `scope=public`，由服務端以公開 ACL 算封面、可見數、順序與前後 ID；`scope=mine` 才提供擁有者的跨相簿增刪、完整重排與版本化預覽確認。UploadPage 對可見精確重複 409 展示候選，僅二次確認後送 `duplicateAction=keep`。MediaDuplicatePanel 只列服務端可見的精確／相似候選；MediaTrashPanel 預覽影響後才回收，ArtworkPage 在原頁保留版本供立即確認恢復，列表快取同步移除回收項。PersonalTrashPanel 在本人設定以有界游標列表讀取回收項、選取詳情，再以版本與二次確認恢復，成功後重讀列表與作品快取。AlphaBackfillPanel 只由本人個人設定建立預覽確認任務、讀取進度與取消待處理項；所有這些入口都由新版站點契約啟用。接口細節見 [TRANSPARENCY_COLLECTION_DUPLICATES_API.md](../docs/TRANSPARENCY_COLLECTION_DUPLICATES_API.md)。

媒體格式能力以 `/site.uploadCapabilities.formats` 為來源，再與站點／角色組白名單交集；選檔、拖放、貼上共用 UploadPage 預檢，服務端按實際解碼結果最終裁決。PhotoCaption 與首頁流動牆只載靜態縮圖並依 `animated` 標記。ArtworkPage 僅在 `animationStatus=ready` 時按使用者操作載入受 ACL 保護的 `animationPreview`，暫停或離頁卸載圖片；`static_only` 顯示原因與原圖下載。契約見 [MEDIA_STORAGE_ANIMATION_API.md](../docs/MEDIA_STORAGE_ANIMATION_API.md)。
