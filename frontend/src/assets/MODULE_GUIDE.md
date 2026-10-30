# 打包資源

`planisphere-plana.png` 是預設 Logo 和 favicon，`planisphere.svg` 是保留的品牌向量資源。App 以模組匯入預設 Logo，`index.html` 使用 `/src/assets/planisphere-plana.png` 讓 Vite 輸出正確圖示；站點自訂品牌 URL 可覆蓋它。

更換或移動資源時同步更新 `index.html`、App、此文件與 `frontend/ARCHITECTURE.md`，執行 `npm run build` 並檢查 `dist/index.html` 與輸出資產。
