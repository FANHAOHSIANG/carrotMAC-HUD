# Mac HUD main 整合｜2026-12-07

## 授權、範圍與來源
管理者在本輪明確要求「直接合併到main」。本次只整合 `FANHAOHSIANG/carrotMAC-HUD/main`，以 `28bd8f3d9b7adb0d935d7a80311b6f2d847ffab6` 為基底，接入既有 `test/tony-external-hud-20261130` 的 `97098e5ed47d8352a36004922f6589da74dd778a` HUD 功能。這是範圍限定的內容整合，不將 PR #12 內的 TonySceneLab、YOLOX、HF/NVIDIA 研究工作流或其他實驗程式一併帶入。

main 上 PR #13–15 的繁中安全與導航文字、獨立 C4/Mac 顯示和語言、現有 updater 與回退修復完整保留；不是用測試分支全目錄覆蓋 main。測試分支、stable 與 C4 儲存庫的分支均不更動。不要把本次 main 整合等同於 stable 升級、實車部署或正式實車安全驗收。

## 整合功能
- 經典光條 classic 與連續後掠 sweep：保留兩種原生幾何，選單切換、一次一種，不疊加。
- Mac 本機可調啟動、退出加速度與持續時間；預設 1.8／1.2 m/s²、0.35 秒，保留數值驗證與設定取消不儲存。
- Carrot Web 五個新增顯示參數的接收：樣式、設定來源、啟動、退出、持續時間。完整有效快照才套用，來源切回本機可回退。
- 預設總開關仍關閉；警示、失效資料、凍結、煞車、P/R/N、方向燈、盲點、相機／環視等既有退讓不變。加速度設定只控制顯示，不修改車輛加速。

配套 C4/Web 來源：`FANHAOHSIANG/openpilot-carrot/test/carrot-wip-upstream-20261104`，已驗證整合版 `e6e91acdcb34f7109d18c29e5bcb0b48ba84bc1c` 或保留這組契約的後續版本。只更新 C4/Web 不會自動安裝 Mac helper。

## 驗證範圍
main 基底候選的 HUD 單元測試 156 項、既有相容性 34 項、既有光效 1 項通過；未跳過 CJK 驗證。缺字反例測試預期會輸出 `HUD atlas missing: U+8DEF`，不代表正常預覽缺字。
main 原有完整語言補丁分層升級、重裝、逐位元組移除與繁中安全提示斷言保留；新版 CI 加入兩種原生效果、本機三組門檻與 Web 完整快照門檻驗證。後續 CI 是否通過以該 main 提交的 GitHub Actions 結果為準，不以來源分支通過代替。

`versions.json`、JetLink overlay、推理／傳輸準備程式、模型、接收器、main 顯示安裝／回退核心與原始 Log 不變。沒有新增網路服務、推理模型或每幀檔案讀取。

## 已安裝 Mac 的 HUD-only 更新
下載 main 原始碼 ZIP，解壓縮；停車並退出 JetLink App 與 HUD helper，保留原有安裝及外觀設定備份。以下只更新顯示補丁與模組，不重新建置 JetLink App、不啟動新辨識模型。

在 Terminal 輸入 `cd ` 後拖入解壓縮資料夾，按 Enter，再執行：

```bash
(
  set -euo pipefail
  PY="$HOME/CarrotMacHUD/carrot/.mac-hud-venv/bin/python"
  DEST="$HOME/CarrotMacHUD/carrot/openpilot/selfdrive/carrot/cluster"
  [[ "$(uname -s)" == Darwin && -x "$PY" && -d "$DEST" ]]
  "$PY" MacVision/install.py "$DEST" --check
  bash Update-HUD-Zh-TW.command
  "$PY" MacVision/install.py "$DEST" --check
  "$PY" MacVision/install.py "$DEST"
)
```

任何步驟失敗就停止並保留訊息，不能跳過版本、中文字形或補丁檢查。兩個安裝步驟各有既有檢查／回退，但不宣稱上述整段指令具有跨步驟完整交易式回滾。完成後重新開啟原本 JetLink App，先停車檢查。

原有 `03-Update.command` 仍取得 main，且會更新／重建 JetLink App；只為本次 HUD 顯示功能更新，不必選用該較大更新流程。stable 下載入口不變，尚未升級 stable。

## 設定與限制
Carrot Web → 顯示 → 外接 HUD → Mac 外接 HUD。保留既有開關；要從 Web 調整加速度，選「使用 Carrot Web」，再設定完整的三個數值。兩款效果共用同一組門檻。獨立本機入口 `Configure-HUD-Acceleration.command` 不會自動啟用特效。

本輪只具原始碼、單元與合成原生整合驗證，不含歷史實車 Log 回放。實體 Mac、C4↔Mac USB／Wi-Fi、長時間並行推理負載、日夜辨識度與人因未驗證。不得為了觀看特效安排危險急加速。未傳送字型、私人資料或憑證；新增功能與畫面數據的真假來源須明確區分。
