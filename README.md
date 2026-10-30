# Planisphere

Planisphere 是以 Python、PostgreSQL 與 React 建立的本機素材圖庫，沿用 Szurubooru 的使用者、作品、標籤與集合資料模型。提供多層相簿、私密／公開瀏覽、背景縮圖、正式標籤、作品資料、集合、回收與管理維護。

## 本機啟動

需要 Python 3.12／3.13、`uv`、PostgreSQL；從原始碼建置前端另需 Node.js 22.12 以上。Windows PowerShell 先執行 `./scripts/gallery-setup.ps1` 預檢，再以 `./scripts/gallery-setup.ps1 -Initialize` 建立新實例。Python 依賴由根目錄 `pyproject.toml`／`uv.lock` 鎖定。首次管理員須使用安裝時顯示的一次性授權碼；若指定 `-InstanceRoot`，啟動時亦傳入相同路徑。其後分別在兩個終端執行：

```powershell
./scripts/gallery-run.ps1
./scripts/gallery-run.ps1 -Mode worker
```

開啟 [http://127.0.0.1:8787](http://127.0.0.1:8787)。完整設定、升級、備份及本機 Moto 演示步驟見 [快速入門](docs/GALLERY_QUICKSTART.md)。郵件、遠端 S3 等外部服務須各自配置並驗證；本機 Moto 僅是模擬服務。

## 文件與來源

- [Linux 原生部署與雲端試運行](docs/LINUX_DEPLOYMENT.md)：先新空庫驗證中心 OpenResty，再考慮資料遷移；不使用 Docker。
- [產品方案](docs/GALLERY_PRODUCT_PLAN.md)、[API 契約](docs/GALLERY_API_V2.md)、[文檔導航](docs/README.md)
- [架構與模組邊界](ARCHITECTURE.md)、[後端進度與限制](docs/PLANISPHERE_BACKEND_PROGRESS.md)
- 前端位於 `frontend/`，Gallery 業務、HTTP、資料庫及任務分別位於根目錄的 `app/`、`routes/`、`database/`、`workers/`；執行資料、媒體、模型及備份留在忽略版控的 `.runtime/`。

当前版本为 **0.1.0-rc.1**，用于部署前试运行。[版本说明](CHANGELOG.md)列出验证结果与限制。代码仓库为 [memoriass/Planisphere](https://github.com/memoriass/Planisphere)。

上游来源和保留边界见 [NOTICE.md](NOTICE.md)，授权见 [LICENSE.md](LICENSE.md)。旧前端与容器部署入口已退役；私密媒体须走 Gallery API。
