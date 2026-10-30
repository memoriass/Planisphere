# Gallery 產品第一版後端交付

> 历史设计与交付记录，不作为当前部署说明。现行目录见 [架构](../ARCHITECTURE.md)，安装见 [原生部署](LINUX_DEPLOYMENT.md)，版本见 [CHANGELOG](../CHANGELOG.md)。

本輪只修改後端、後端測試／腳本、部署配置與本文件；未改動 `gallery-client`、共享產品／API 契約、README 或 ARCHITECTURE。未切換分支、提交、重啟既有服務或升級 `gallery_poc`。所有執行過的資料庫測試均限 `gallery_test`，原有未提交內容保留。

## 已實作

- `/site`、三模式 `/register`、`/me`、改密碼、管理設定、用戶分頁／建立／啟停／配額／角色／重設密碼與一次性邀請。
- `/explore` 僅回傳 ready 且從根到所在相簿全部公開的圖片，使用遞減 id 游標。即使是擁有者，廣場也不混入私密圖片。
- `/media/<id>/details` 使用相同祖先 ACL，回傳真實檔名、尺寸、原圖 bytes、格式、時間、相簿與擁有者。
- 新增 `gallery_account`、`gallery_settings`、`gallery_invitation`、`gallery_auth_attempt`、`gallery_schema_version`；沿用 User／Post／原相簿／媒體資料。
- 上傳在交易中鎖住 account，再核對配額並同時寫入用量及媒體。0 禁止上傳，null 不限；配額低於用量時保留原圖並拒絕新增。驗證／資料庫提交失敗會回滾用量與媒體記錄並移除本次檔案。
- 邀請明碼只回傳一次，資料庫存 SHA-256；註冊交易鎖住邀請列，失敗不消耗邀請。管理員變更使用交易鎖，不能同時停用／降級最後管理員。
- 每次請求重新核對 enabled 與 session version。停用後即使再啟用，也不能恢復舊 session。管理員重設密碼撤銷該帳戶全部 session；本人改密碼保留當前 session、撤銷其他 session。登入與改密碼／重設密碼共用 account 鎖。
- 登入、註冊、改密碼使用跨 web 程序的有限重試保護：每操作、每帳號 15 分鐘最多 10 次，每來源 IP 最多 40 次（包含成功請求）；逾期桶在後續認證請求清理。資料庫只保存不可直接讀取名稱／IP 的雜湊鍵、次數與期限。
- 所有 API 回應，包括原圖／預覽／縮圖與錯誤，設定 `Cache-Control: private, no-store`。資料庫錯誤明確回傳 503 JSON，不偽裝成空結果；日誌不輸出 SQL 參數或連線憑證。

## 契約與整合注意

沒有修改 API 路徑或欄位。新增的驗證限制為 `maxUploadBytes` 只能設為 **1–104857600（100 MiB）**，超出回傳 400。Waitress 與 Nginx 使用 102 MiB 的 HTTP body 上限，保留 multipart 封裝空間；管理設定降低上限立即生效，無須重啟。配額整數上限為 JavaScript 可精確表示的 `2^53-1`。

既有 session 沒有 session version，升級後需要重新登入。CSRF 的取得及登入前後 token 用法保持相容。管理員 PATCH 回傳的 user 包含既有 id/name/admin，加上 enabled/usedBytes/quotaBytes。`POST /users` 保留原 201；`POST /register` 回傳 200 並登入。

容量按已保存原圖計算；縮圖失敗仍保留可下載的原圖及其用量，重試縮圖不重複計費。上傳／交易失敗則不計費。尚無媒體刪除端點，也未新增背景垃圾回收。

## 修改檔案與模組責任

| 檔案 | 內容 |
| --- | --- |
| `server/szurubooru/gallery/models.py` | 產品資料表 |
| `server/szurubooru/gallery/accounts.py` | 帳戶、配額資料、邀請、管理用戶、密碼邏輯 |
| `server/szurubooru/gallery/settings.py` | 設定序列化及完整欄位／bytes 驗證 |
| `server/szurubooru/gallery/security.py` | 有期限的認證限流與可信來源代理中介層 |
| `server/szurubooru/gallery/product_routes.py` | 產品 API 的薄路由層 |
| `server/szurubooru/gallery/app.py` | 工作階段檢查、CSRF、錯誤及上傳上限接線 |
| `server/szurubooru/gallery/media.py` | 原圖配額交易、公開廣場及詳情服務 |
| `server/szurubooru/gallery/migrations.py` | 交易式版本升級、用量／封面回填、啟動版本檢查 |
| `server/szurubooru/gallery/__init__.py` | 容器環境配置覆寫；憑證不落地 |
| `server/szurubooru/gallery/__main__.py` | init／upgrade／serve／worker 入口 |
| `server/gallery_tests/conftest.py` | 專用資料庫防護、升級與測試資料重設 |
| `server/gallery_tests/test_product.py` | 產品 API、ACL、配額、認證、競爭與失敗回滾測試 |
| `server/gallery_tests/test_upgrade.py` | 舊資料回填、重跑、較新版本拒絕、升級回滾 |
| `server/gallery_tests/test_proxy.py` | 可選的實際本機 Nginx → Waitress 測試 |
| `scripts/gallery-test.ps1` | 從既有本機配置讀入憑證，在程序內切換到 gallery_test |
| `deploy/gallery/Dockerfile` 與同名 `.dockerignore` | 後端獨立映像；排除本機配置、資料與 cache |
| `deploy/gallery/Dockerfile.nginx` 與同名 `.dockerignore` | 前端建置與 Nginx 映像 |
| `deploy/gallery/compose.yaml`、`nginx.conf`、`.env.example` | 本機 PostgreSQL／升級 job／web／worker／反代配置 |

## 已執行驗證

在專用 `gallery_test` 執行，測試程式會檢查資料庫名稱再允許重設測試資料，不列印原連線密碼。

```powershell
.\scripts\gallery-test.ps1
```

首輪 20 passed。之後新增「資料庫提交失敗不得消耗配額」案例，連同既有測試執行結果為 **21 passed**。範圍包含既有八項相簿／worker 流程、產品案例，以及升級案例；未執行不受本次改動影響的 100k 圖片規模測試或上游全庫測試。

```powershell
$env:NGINX_TEST_EXE = Join-Path $env:TEMP 'gallery-backend-nginx-1.30.6/nginx-1.30.6/nginx.exe'
.\scripts\gallery-test.ps1 -Tests gallery_tests/test_proxy.py
```

本機測試用 Nginx 1.30.6 從 [Nginx 官方下載頁](https://nginx.org/en/download.html)取得，解壓到系統暫存目錄。首次反代測試因 Windows Nginx 的臨時目錄未建立而失敗，已修正測試 setup；重跑 **1 passed**。實際檢查 `nginx -t`、HTTP 靜態入口、登入 Cookie／CSRF、私密原圖／縮圖／預覽／詳情、匿名拒絕、禁止舊 `/data/` 與 `/api/posts`、上傳成功及調低限制立即回傳 413。兩個臨時服務皆使用新 loopback 埠，測試結束已停止；未使用或重啟 8787。

另外執行 `git diff --check -- server scripts deploy docs/GALLERY_BACKEND_DELIVERY.md`，退出碼 0，無 whitespace error（只有既有 LF／CRLF 提示）；執行 `git status --short -- server scripts deploy docs/GALLERY_BACKEND_DELIVERY.md` 核對範圍。使用 Python `yaml.safe_load` 解析 `deploy/gallery/compose.yaml`，斷言五個預期服務、僅 Nginx 綁定 localhost 埠、DB／web／worker 不發布埠，結果通過。這是 YAML／曝光面靜態檢查，不等同 `docker compose config` 或實際容器建置。

## 主對話本機升級步驟（本對話未執行）

1. 確認 `gallery_poc` 資料庫備份、原圖／variants 目錄及 `server/config.yaml` 備份可用。**保留原 secret**，它同時參與既有密碼雜湊。
2. 停止既有 web 與 worker 的寫入。不要讓舊版本服務在升級後繼續接收上傳，因為舊服務不會更新新用量表。
3. 在專案根目錄執行：

   ```powershell
   Push-Location server
   try {
       & ../.runtime/venv/Scripts/python.exe -m szurubooru.gallery upgrade
       if ($LASTEXITCODE) { throw 'Gallery upgrade failed' }
   } finally { Pop-Location }
   ```

   版本 1 升級會鎖定相關表、回填既有原圖用量／封面、新增產品表及預設設定，保留所有原相簿／圖片／可見性。新帳戶配額預設 10 GiB，既有用戶也套用此預設；超額資料保留。升級成功寫入版本；失敗整筆交易回滾；重跑不重設管理設定或已修改配額。
4. 由主對話建置前端，再以現有 `scripts/gallery-run.ps1` 和 `scripts/gallery-run.ps1 -Mode worker` 啟動 web／worker。入口在 schema 尚未升級或版本不匹配時拒絕啟動。
5. 重新登入驗收公開空狀態／公開圖片、巢狀相簿、帳戶用量、管理設定、邀請、上傳與私密媒體。需要更大既有帳戶配額時，透過管理 API／UI 設定，勿繞過服務直接改用量。

Windows 直連 Waitress 使用 Flask `send_file` 傳送所有檔案，無 X-Accel-Redirect 依賴。Nginx 也會將每一次圖片請求送回後端核對 ACL；沒有可繞過 ACL 的原圖／縮圖靜態掛載。

## 本機 Docker 配置（未執行容器建置）

後端對話未找到 Windows 原生 Docker／Podman，也未使用主機既有 WSL Docker 環境，因此本輪未執行圖庫映像建置或 Compose 啟動。Compose YAML 的解析與服務配置做靜態檢查；Nginx 已另以上述 Windows 實際程序驗證。主對話採現有 Windows Python／PostgreSQL 完成本機部署。遠端虛擬機／中心 OpenResty／TLS 配置依使用者最新指示暫不交付。

在具備 Docker 的本機，用獨立的新資料卷：

```powershell
Copy-Item deploy/gallery/.env.example deploy/gallery/.env
# 編輯 .env，設定兩個獨立的隨機憑證；不要使用範例字串。
docker compose --project-directory deploy/gallery -f deploy/gallery/compose.yaml up --build -d
```

此配置只將入口綁在 `127.0.0.1:8088`，PostgreSQL／web 不發布主機埠。升級 job 完成後才啟動 web／worker。Docker 網段預設 `172.30.87.0/24`，Nginx 固定 `172.30.87.10`；Waitress 只信這個來源 `/32` 的轉發頭，Nginx 覆寫客戶提供的 X-Forwarded-For／Proto。若本機網段衝突，須同時調整 network、Nginx 固定 IP 及 `GALLERY_TRUSTED_PROXIES`。HTTP 本機 Cookie 不設 Secure；HTTPS 部署另案處理。

此新資料卷不會自動匯入本機現有圖庫。移轉既有資料需要一起遷移 DB、媒體檔與原 secret；不能只搬圖片或只換 secret。既有容器安裝升級時，先停止 web／worker、備份，再執行獨立升級 job，最後啟動對應版本。

## 已知限制

- 本輪沒有升級 live `gallery_poc`、重啟既有服務、做前端整合或對外發布；由主對話完成本機整合。
- Docker 全棧建置未執行；Nginx 反代實測使用臨時靜態頁，正式前端顯示驗收由主對話建置後完成。
- 程序被強制終止或主機斷電可能在檔案落地與 DB 提交之間留下孤立原圖；一般可捕獲的上傳／交易失敗已有清理。未擴充垃圾回收或儲存後端。
- 認證限流以資料庫暫存表實現跨程序一致性；有效期 15 分鐘，成功請求也計次。
- 版本 1 回填以 Gallery 相簿所屬用戶及原圖 Post.file_size 為準，不納入無 Gallery 媒體關聯的上游獨立 Post。
