# 保留兩種快速加速背景效果｜2026-12-07

## 需求與來源
管理者確認前後對照中的兩種效果都保留。基準為 d2ca5eb1b99e5970f2cc9327f544c26b6961cae8；沿用 test/tony-external-hud-20261130、PR #12，不新增分支或合併 main。

- 經典光條（舊版）／classic：完整保留 0a16623 的 streaks 幾何、相位、配色及裁切邏輯，僅函式改名為 streaks_classic。
- 連續後掠（新版）／sweep：保留 d2ca5eb 的固定射線、逆深度投影及拖尾邏輯，不做新的視覺改造。

## 設定
Mac Configure-HUD.command 在快速加速背景開關開啟後，新增「快速加速背景樣式（兩種均保留，不疊加）」選單。
本機 appearance.json 的 motion_warp_style 可為 classic 或 sweep；不存在或不合法時維持最新的 sweep。motion_warp 仍是獨立的預設關閉總開關；本次不自動開啟、不覆寫既有使用者設定。關閉時保留已選樣式，重新開啟可沿用。

一次只畫一種，不疊加。設定仍在停車時重新啟動 helper 套用。這是 Mac 本機設定，不新增 C4／Carrot Web 參數；11 主題及既有 Web ID 不變。

## 共用規則
allowed 與 WarpGate 函式原樣保留：持續正加速度至少 1.8 m/s²、0.35 秒才觸發；回落門檻、淡出、新鮮度與警示退讓沿用。平緩加速／巡航不新觸發，減速與警示立即停用。這些是暫定視覺參數，不是控車或安全驗收標準。
樣式加入 renderer context；模式切換會重設觸發累積，不沿用上一模式的亮度。兩種模式都由同一背景繪製入口呼叫，保留車速、中央車輛、導航、加速度表、胎壓的保護區域。

## 驗證與重現
新增 test_hud_warp_modes.py：比對固定歷史版本的函式 AST 雜湊、單一模式派發、設定缺值／錯誤值、選單取消與關閉保留、切換重新累積、平緩及警示退讓。沒有跳過字形測試。既有安裝入口、JetLink 傳輸、相機接收、模型推理及車輛控制不在修改範圍。

原生驗證命令：python scripts/render_hud_warp_modes.py <已安裝 helper 的 upstream> <輸出目錄>。
使用六款主題、兩模式的明示合成車況，產出平緩→快速→回落的 PNG/GIF；檢查流光開關前後指定資訊區逐像素相同、平緩畫面不變及 108 個退讓案例。實際結果見 CI artifact 中 warp-modes-verification.json。
每模式交錯八組 off/on 測量包含 Linux 原生渲染、PNG 讀回／解碼，不是 Mac 或 USB／Wi-Fi 並行推理延遲，也不能推論零影響。

## 限制
選單以 mocked osascript 呼叫契約測試，尚無 Mac 實機點選驗收；動畫是原生 renderer 合成資料，不是實車 Log。相機情境無真實影像來源，僅驗證停用／回退。未部署、未新增原始 Log、未分享字型或私人資料。使用者已認可的兩個效果保留，不再以新的視覺版本替代任一效果。
