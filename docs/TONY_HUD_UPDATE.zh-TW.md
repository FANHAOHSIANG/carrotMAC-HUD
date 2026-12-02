# Tony 外部 HUD 測試分支更新

- JetLink v0.10.4（214c31c81e7d983a3853808d8afd1a1376bf0711），沿用 main 已驗證的 frame_parts 相容補丁及 Protocol 3。
- 只更新 Mac 端；C4 的 Tony 模型、控制、雙鏡頭研究分支不變。
- 停車、退出 JetLink 與 HUD helper，從本分支執行 `bash 03-Update.command`。只下載本測試分支，先編譯/測試 App，成功才安裝並備份，再更新 HUD。已裝 Mac Vision 直接更新顯示補丁，未安裝則走既有安裝流程。
- 如果 App 更新完成但 HUD 步驟失敗，保留錯誤日誌，不要開車測試。App/helper 的備份可由 `04-Rollback.command` 還原；該還原不包含 renderer 外觀補丁。
- `Configure-HUD.command` 可匯入照片與設定風格，原本本機外觀設定不覆寫。
- 此為測試分支，需通過本分支 CI 及 Mac 停車驗證；不可視為實車驗收。
