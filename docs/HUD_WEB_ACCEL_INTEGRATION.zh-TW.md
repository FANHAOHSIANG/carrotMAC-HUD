# Carrot Web HUD 特效設定整合｜2026-12-07

## 接續基準與用途
依管理者要求，沿用 `openpilot-carrot` 的 `test/carrot-wip-upstream-20261104`，基準 `35e8885f01610db6829217ed890755cdc0d08ed6`，保留 PR #125 已合併的 C4 直連／Mac 外接 HUD 獨立開關、語言、11 款主題及設定區。不另開分支、不合併 main、不部署車輛。

配套 Mac helper 接續 `carrotMAC-HUD` 的 `test/tony-external-hud-20261130`、`cad65ce221a7ced7a83af0eff48be01670ccb3e5`；窄範圍沿用 main 的 `a6b8db9` Web 顯示開關／語言接收補丁與測試，並保留雙樣式與本機可調門檻。未整支合併 main、未覆寫其他協作者的工作樹。

## 在哪裡設定
`Carrot Web → 顯示 → 外接 HUD → Mac 外接 HUD`。
原有「Mac 特效強度」「Mac 速度光效」「Mac 快速加速背景流光」沿用，不新增重複總開關。要使用快速加速效果，強度須為低／中、速度光效與快速加速背景流光須開啟，且原有顯示、車況與安全退讓條件仍須成立。請在停車狀態下調整。

新增五項：

| Web 欄位 | 參數 | 數值與預設 |
|---|---|---|
| Mac 加速流光樣式 | `ClusterMacHudWarpStyle` | 0 本機（預設）；1 經典光條；2 連續後掠 |
| Mac 特效加速度設定來源 | `ClusterMacHudWarpThresholdSource` | 0 本機（預設）；1 使用 Carrot Web |
| Mac 特效啟動加速度 | `ClusterMacHudWarpOnAccel` | 0.5–4.0 m/s²；預設 1.8；內部整數 5–40，單位 0.1 m/s² |
| Mac 特效退出加速度 | `ClusterMacHudWarpOffAccel` | 0.1–3.9 m/s²；預設 1.2；須比啟動值低至少 0.1 |
| Mac 特效加速持續時間 | `ClusterMacHudWarpDwellMs` | 300–2000 毫秒；預設 350 毫秒，即 0.35 秒 |

加速度用選單直接顯示物理單位，不要求使用者把 18 換算成 1.8。兩款效果共用一組門檻，一次選一款，不疊加。調低門檻可能讓平緩加速也達標；本次不降低既有預設。這些只是顯示參數，不是加速控制或安全標準。

設定來源維持「本機」時，下方 Web 數值只保存，不覆寫 Mac 本機門檻。切換為「使用 Carrot Web」後，必須收到完整且有效的三項值才套用；不把半組 Web 值與半組本機值混用。選「沿用 Mac 本機」可回退。快速加速背景流光選「關閉」可停用，不會關閉 JetLink 推理。

## 完整資料鏈與驗證規則
Web 目錄 → 既有 Params 儲存 → 既有 JetLink 顯示快照 `params` → Mac `hud_style.refresh_remote` → `hud_warp` 的樣式／門檻。只擴充顯示參數白名單五個名字；`hud_protocol.py` 所有函式與類別 AST 與基準一致，訊息 ID、capability、傳輸版本、推理內容、相機接收、快照及參數輪詢頻率不改。

API 在原有一般 clamp 前驗證新欄位，非法／非有限／非整數／越界輸入與不合理啟動退出組合回傳 HTTP 400，且不寫入。服務層也驗證直接寫入。降低啟動值前，可先降低退出值；不能自動幫使用者放寬門檻。設定來源 0 在 Web 舊值錯誤時仍可選，作為回退。

Mac 僅接收既有新鮮快照；失效快照不覆蓋最後有效偏好，但既有車況失效退讓仍立即停用效果。新門檻或樣式生效會重設觸發累積，須重新達到完整持續時間。Web 來源的資料缺漏／格式錯誤／門檻組不合法時停止快速加速裝飾，並保留「快速加速模式取代一般光流」的選擇，避免意外恢復平緩加速的舊光效。內部診斷 `REMOTE_WARP_STATUS` 區分 local、web、invalid-web-source、incomplete-web-thresholds、invalid-web-thresholds；本輪不宣稱 Web 已有裝置回覆確認狀態。

未收到新欄位的舊 C4 仍使用 Mac 本機值；舊 Mac helper 不會理解新門檻，故 **必須搭配本次 Mac 接收版本**。只更新 openpilot/Web 不等於 Mac 特效已更新。本輪不把 Mac 特效安裝進 C4 直連 renderer，C4 HUD 顯示開關與語言保持獨立。

## 已執行的離線驗證
- Web 全套 895 項測試通過；Web build 成功且產生檔與追蹤版本一致；其中設定相關 248 項通過。
- 後端、設定目錄、型別／儲存及 JetLink 顯示快照共 150 項測試通過；設定 Wiki 產生器另 13 項通過，包含新增欄位。
- Mac HUD 156 項單元測試、31 項相容性測試通過；保留 CJK 缺字驗證。
- 真正 Web 儲存服務（測試用記憶體 Params）至真正 SnapshotBuilder.packet 的序列化通過；11 個合成設定值、591 bytes，不含實車 events／cameras；原本 1 秒參數更新、0.1 秒快照節奏不變。
- 既有原生 Raylib renderer：六主題 × 兩效果 × Web 門檻 1.8／2.8，共 24 個案例；同樣 2.0 m/s² 合成車況下，1.8 觸發、2.8 不觸發。指定車速／中央車輛／導航／加速度／胎壓區逐像素一致。
- 原本 Mac 本機三種門檻 × 兩效果 × 六主題，共 36 個原生案例通過；不是改寫測試取代遠端驗證。
- 實際 Web 靜態資產配唯讀合成 API，390×844 與 1280×900 Chrome DOM、文字、物理單位與頁面寬度檢查通過；沒有水平溢出，不是重畫示意 UI。
- 重裝／移除五個原始核心檔案逐位元組回復；既有 main Web 顯示 adapter 測試通過。已含 main 繁中顯示補丁的隔離 helper 套用候選 localizer 為不修改的 no-op，保留原有翻譯。

## 成熟度與未驗證
本輪為顯示層 D2 實作／D3 單元及合成整合驗證。沒有使用原始實車 Log，不算 D4 歷史 Log 回放、D5 實車觀察或正式發行。尚未驗證真實 Mac 設定點選、實體 C4↔Mac USB／Wi-Fi、並行推理負載、日夜顯示與駕駛人因。不得聲稱「完全不影響 JetLink」或因 CI 成功宣稱實車安全。

不修改控車、模型推理、原始 Log，不散布字型、憑證或私人資料。停止／回退均屬顯示設定，不關閉原生警告或人工接管能力。CI、提交 SHA 與下載附件以實際 GitHub 執行結果為準。
