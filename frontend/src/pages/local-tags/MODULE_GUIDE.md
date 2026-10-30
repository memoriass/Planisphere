# 本地打標

`LocalTagWorkspace.tsx` 管理批次與候選審核，`LocalTagSettings.tsx` 管理本機模型和策略；接口在 `services/local-tags-api.ts`。App 僅在管理員 session 下掛載工作台，URL 可帶入作品 ID。

本機任務與外部元資料補全分開；啟用策略及寫入候選前需後端預覽、版本核對和頁內確認。改動任務狀態或審核流程時同步更新本文件和 API 契約；驗證管理權限、批次進度、候選確認及深連結。
