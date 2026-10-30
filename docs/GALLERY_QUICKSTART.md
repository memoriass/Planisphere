# 層映本機整合版使用說明

此版本整合多層相簿、圖片展示及帳戶管理，僅監聽本機 `127.0.0.1`。

## 已可操作

- 建立根相簿及多層子相簿；不同父層可使用相同名稱。
- 頂欄切換公開廣場、公開相簿與我的圖庫；點封面進入子相簿，以麵包屑或上一層按鈕返回；瀏覽器返回、相簿返回保留本次工作階段的頁碼與位置。
- 編輯名稱、公開／私密設定，透過逐層選擇器移動整本相簿及所有子層。
- 當層圖片與子相簿分開呈現。相簿每頁 24 本；圖片每批 48 張，往下捲動會自動續載，失敗時可重試；樹狀目錄每層每頁 20 本。
- 相簿封面的名稱與建立月份內嵌於圖片底部；月份是本圖庫的建立時間，並非來源圖庫的原始日期。
- 參考 Lychee，以堆疊封面卡片逐層進入；卡片可直接新增子相簿、編輯或移動。父層封面可使用子層圖片，依觀看者權限篩選。
- 圖片參考 Chevereto 的直向瀑布流，保留原始比例；名稱在懸停或鍵盤聚焦時顯示。左上角可展開／收合輔助目錄。
- 批次選擇圖片、確認後逐張上傳；背景建立 WebP 縮圖及預覽。處理失敗可重試。
- 預覽與原圖下載都檢查權限；私密祖先下的所有相簿與圖片只允許擁有者存取。
- 首次建立管理員；管理員可新增帳號，每位使用者有自己的相簿空間。
- 公開廣場自動續載所有可公開的圖片；個人整理與公開展示分開，匯入的私密素材不會自動出現在廣場。
- 圖片開啟全螢幕檢視，按「資訊」顯示檔名、尺寸、大小、格式、上傳時間與擁有者；手機詳情可獨立捲動。
- 登入後可對靜態圖片使用「二次元去背（試用）」，先檢查透明 PNG，再下載或確認另存到本人相簿。複雜圖片可能漏掉人物、頭髮或道具，也可能殘留背景；不會覆蓋原圖，動畫不支援。
- 右上角帳戶按鈕查看用量與配額、修改密碼；盾牌按鈕進入系統管理。
- 管理員可儲存站名、說明、註冊模式、預設配額及單檔限制，管理使用者啟停／角色／配額、重設密碼及建立一次性邀請。
- 註冊預設需要邀請碼；配額 0 表示禁止新增上傳，不限容量則單獨勾選。配額減少不會刪除原圖。

## Windows 啟動

需要 Python 3.12 或 3.13、`uv` 及 PostgreSQL；從原始碼建置前端時需要 Node.js 22.12 以上與 npm。本機 PostgreSQL 可使用安裝腳本找到的可執行檔或指定 `-PostgresBin`；外部資料庫須先建立空庫。Python 依賴由根 `pyproject.toml`／`uv.lock` 提供，安裝腳本對實例 venv 執行 `uv sync --locked`。於專案根目錄選一個**新**實例根，先執行預檢，再明確初始化：

```powershell
$instance = 'D:\Planisphere Data'  # 改成自己的私有目錄；路徑可含空格
./scripts/gallery-setup.ps1 -InstanceRoot $instance -DatabaseMode Local
./scripts/gallery-setup.ps1 -InstanceRoot $instance -DatabaseMode Local -Initialize
```

無舊設定的新檢出可省略 `-InstanceRoot`，預設使用 `.runtime`；若本機 55439 埠已使用，先以 `-DatabasePort` 選空埠。本機模式使用獨立 PG 資料目錄、受控設定與 Python 環境，建置前端、初始化**空** Gallery 庫，不會自動建測試庫或匯入演示資料。若已有 PostgreSQL，改用 `-DatabaseMode Existing -DatabaseUrl $env:GALLERY_DATABASE_URL`，URL 須指向已建立的空庫；安裝會檢查連線及版本。需要隔離測試庫時才在本機模式加 `-CreateTestDatabase`。

初始化完成後腳本只顯示一次一小時有效的本機授權碼。先啟動 Web，在首次引導填站名、管理員名稱／密碼及授權碼並確認；普通公開註冊不能取代首位管理員。站點完成設定後入口關閉，重跑安裝不覆蓋現有配置。資源位置、秘密及模型可選性見 [資源布局](RESOURCE_LAYOUT.md)，首次頁面契約見 [安裝接口](INSTALL_BOOTSTRAP_API.md)。

接著開兩個終端，各執行一個程序：

```powershell
./scripts/gallery-run.ps1 -InstanceRoot $instance
```

```powershell
./scripts/gallery-run.ps1 -InstanceRoot $instance -Mode worker
```

開啟 [http://127.0.0.1:8787](http://127.0.0.1:8787)。沒有 worker 時仍可上傳，但縮圖會等待處理。兩個程序可用 Ctrl+C 停止；本機 PG 可用安裝時選用的 `pg_ctl.exe -D "$instance/pgdata" -m fast stop` 停止。外部 PG 由其原管理方式維護。`python -m app doctor` 可在服務離線時診斷 DB、媒體、worker 心跳與模型；缺 WD 模型不阻止一般圖庫。

預設 worker 處理一般佇列；二次元去背需要另啟一個 `-Mode worker -Queue background-removal` 專用 worker，並先在實例環境執行 `python scripts/gallery-install-background-model.py` 安裝固定模型。推理在本機 CPU 執行，詳見[背景移除契約](BACKGROUND_REMOVAL_API.md)。若使用長時間本機 WD 推理，可分別啟動 `-Mode worker -Queue general`、`-Queue metadata` 和 `-Queue local-tags`，讓推理與其他任務各自進程；共享心跳只表示至少一個 worker 正在運行。根 `main.py` 與安裝後 `planisphere` 命令均轉到同一 `python -m app` 實作，不自動初始化或升級。

### 既有資料升級

先停止 Web／worker，執行 `./scripts/gallery-backup.ps1 -InstanceRoot $instance` 並保存完整清單，再於專案根目錄執行：

```powershell
$projectRoot = (Resolve-Path .).Path
$env:PYTHONPATH = "$projectRoot;$projectRoot/server"
$env:GALLERY_INSTANCE_ROOT = $instance
& "$instance/venv/Scripts/python.exe" -m app upgrade
& "$instance/venv/Scripts/python.exe" -m app doctor
```

其後建置前端並重啟。`init` 可初始化空庫；已有當前版本的 Gallery 庫會直接返回，舊版本須走 `upgrade`，不會由 `init` 隱式升級。升級本身不搬媒體／模型，也不自動下載 WD。本版本 schema 为 v38；開發期媒體根從 `.runtime/media` 到 `.runtime/storage` 的顯式搬遷、校驗及回退邊界見[資源布局](RESOURCE_LAYOUT.md)，歷次證據見[後端進度](PLANISPHERE_BACKEND_PROGRESS.md)。

### 可選示範內容

僅在完全沒有帳號的本機驗證庫使用：

```powershell
& "$instance/venv/Scripts/python.exe" scripts/gallery-demo.py
```

建立 `demo` 帳號（測試密碼 `demo-gallery-only`）、四層相簿、相簿分頁及 53 張程式生成的測試圖片。這是公開記載的示範憑證，只供本機測試；已存在任何帳號時腳本會拒絕執行。

### 可选 S3 演示

Moto 仅模拟本机 S3，不代表真实云端服务已验收。新验证实例可设置 `UV_PROJECT_ENVIRONMENT` 为该实例的 `venv`，再运行 `uv sync --locked --extra demo`。使用该环境启动 `python -m moto.server -H 127.0.0.1 -p 5005`，经管理界面的存储策略连接测试后再分配给专用演示用户。

Moto 内存对象在进程结束后可能丢失；正式部署不要依赖它。`gallery-moto-demo.py` 是旧开发演示的封存恢复工具，依赖原演示快照和数据库对应关系，不是新安装步骤。历史验收图片、私有账号和素材来源不随源码分发。

## 圖片支援及權限

接受 JPEG、PNG／APNG、WebP（靜態或動態）、GIF；本機 Pillow 解碼器支援時可由站點和角色組開啟靜態 AVIF。每張最多 100 MB / 4,000 萬像素。列表用靜態縮圖；作品頁的合規動圖提供可播放的 WebP 動畫預覽，超過幀數／時長／解碼量限制時明示僅靜態預覽，原檔位元組保留。實際格式能力由 `/api/gallery/site` 的 `uploadCapabilities` 提供，動畫契約見[媒體存放與動畫](MEDIA_STORAGE_ANIMATION_API.md)。

一張圖片目前只屬於一本相簿，權限由該相簿及全部祖先決定。只有整條路徑都公開，訪客才可讀取；將父相簿改成私密會立即阻止後續媒體請求。已下載到使用者裝置的圖片無法收回。

## 目前限制

原版圖片資料的完整遷移、影片、分享密碼與到期連結及公開部署尚未接入。標籤治理、回收恢復、郵件找回與預覽確認後的存儲遷移已有後端；真實外部 SMTP／S3 帳戶及各階段前端頁面仍須分別驗收。PostgreSQL 備份不包含原圖／衍生圖或本機 Moto 快照；正式使用自己的素材前，須一起保留這些檔案。

新安裝的資料庫（若選本機 PG）、上傳檔案、設定及備份分置所選實例根，不進 Git；舊實例仍可使用原 `server/config.yaml`，程式更新不自動搬動。開發實例已經明確備份並校驗後切至 `.runtime/storage`，舊 `.runtime/media` 留作恢復副本。搬移時按[資源清單](RESOURCE_LAYOUT.md)保留舊根與備份，勿把任何私密媒體根掛到原版 Nginx 公共靜態目錄。

登入前首頁採暖白一體化頂欄與圖片拼貼，首頁「上傳圖片」開啟獨立上傳頁，可先選圖再登入、選擇相簿，「探索公開圖片」前往獨立廣場。手機導覽直接排列於頂欄下排，不使用側欄。首頁流動牆使用公開圖庫照片，不讀取會員私密圖片；首頁下方不重複顯示廣場。

### 自訂登入前背景

管理員登入後，點頂欄「系統管理」→「首頁外觀」。可選擇底色或上傳 JPEG／PNG／WebP（10 MiB 以內、最多 4,000 萬像素），預覽後按「儲存首頁背景」套用。圖片會公開作為訪客首頁背景；可移除圖片改回純色，或恢復預設背景後儲存。此設定不變更右側拼貼照片。

產品名稱：**Planisphere · 星圖儀**。點頂欄 Logo 可返回首頁（`/?scope=home`）；公開廣場使用 `/?scope=explore`。照片牆可按右下角按鈕暫停，並尊重系統減少動態偏好。右側照片數量以實際公開圖片為準，私密匯入素材不會自動公開。

### 獨立上傳頁

`/?scope=upload` 採先選圖、再設定、最後送出的流程。支援多選、拖放與貼上圖片；每批最多 100 張，可移除待傳圖片。登入前選圖會在登入後保留；選擇或建立巢狀相簿後按「開始上傳」。逐張顯示結果，失敗可重試，成功可查看原圖、複製連結及前往相簿。私密圖片的連結仍須權限；複製不會改變可見性。尚未送出的佇列屬於目前頁面，離開後不保存。
