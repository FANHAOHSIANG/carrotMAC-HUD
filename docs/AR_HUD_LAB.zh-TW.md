# AR HUD Lab 試用版

這是獨立實作的 Mac 螢幕內 3D 預覽，未做擋風玻璃對位。靈感來自 [HUD Lab](https://github.com/greinermachine/hud-lab)。不改變車控、導航規劃或模型。

停車後更新對應的 Mac helper。可在本機風格選單選 12，或把 ~/Library/Application Support/CarrotMacVision/appearance.json 的 hud_theme 設為 ar_lab 並重啟 helper。Carrot Web 的「外部 HUD → Mac HUD 風格」選 12 會覆蓋本機，選 0 回到本機。原有 1–11 均保留。搭配 openpilot-carrot 的 test/ar-hud-lab-20261226 分支才有新增的 Web 選項。

沿用科技 AR 儀表。使用未交換面板的 3D 監控或地圖模式。模型時間軸可用時，青色窄帶顯示至多三秒的路徑，每半秒一個光點，前車或視野可能截短顯示。速度單位旁的 +3s ~數字是模型速度估計，非巡航設定。遇到資料過期、煞車、警報、非 D 檔、導航路線取代模型、路緣判定無效等情況，新增資訊會隱藏。其餘原生圖層仍由原本的 HUD 管理。

測試使用模擬資料與繪圖呼叫替身。尚待 Mac、C4 及 1920×462 螢幕驗證，請先在停車狀態以回放檢查字體、位置、延遲與警告退讓。
