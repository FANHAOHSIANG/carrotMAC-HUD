# N16 Nav 與台灣離線導航回放

[Mac 測試工具包](https://github.com/FANHAOHSIANG/carrotMAC-HUD/archive/refs/heads/test/c4-hud-upstream-candidate-20261221.zip) · [C4 HUD 1221](https://github.com/FANHAOHSIANG/openpilot-carrot/tree/test/c4-hud-upstream-candidate-20261221) · [SR 108 說明](https://github.com/FANHAOHSIANG/Carrot-Bridge/blob/90af4c5dc6a273e51b4fabf5de4180fb4c67a718/variants/wide108-sr/notes108.md)

## 先選測試項目

- 確認 N16 能不能在 Mac 載入，請用下方 Mac 測試。可以先不接 C4。
- 確認 SR 108 算出的路線能不能轉成模型輸入，請用下方 C4 回放。這部分不需要 Mac。
- 目前兩項測試獨立執行。SR 108 不會把路線發給行車中的模型或車控。測試不切換高德，也不變更方向盤、速度、PRE 或自動變換車道功能。

## Mac 下載、核對與匯入

1. 解壓本分支的工具包，保留 scripts 目錄。使用已套用導航封包補丁的 HUD 1221 JetLink 0.11.2。若已安裝相符版本，不必重裝。請先斷開車輛，以離線方式測試。
2. 從解壓目錄執行 `bash 07-N16-Nav.command`。這會從 JetLink 對應來源下載約 815 MB 的 ONNX 到「下載項目」。工具不會切換模型。如果已有 ONNX，可執行 `bash 07-N16-Nav.command --check "/完整路徑/模型.onnx"`，只檢查本機檔案。
3. 在 JetLink 的 Models 按「＋ Add Model File…」，加入 `N16-Nav-96244b1f.onnx`。核對 SHA-256，選 Use Model，先跑離線 Benchmark。若舊模型已符合完整指紋，可沿用。若沒有加入檔案按鈕，請先核對 App 版本。不要把外接顯卡用的 .pkl 檔改名匯入。
4. 若原先在用共用 PX 模式，請依 [1221 操作說明](README.md) 回復一般模型流程，再在隔離台架配對。單機 Benchmark 未包含 USB、相機、HUD、Mac Vision 與持續運轉負載。

| N16 ONNX | 核對值 |
|---|---|
| 位元組數 | 814591107 |
| SHA-256 | `01effc679eb46d6036ce0302673a87fe2dcfcc95a679daeeb929679e53c3647a` |
| 地圖 | nav_map，float32，1 × 1 × 256 × 256，像素值 0–255 |
| 導航指令 | navigation，float32，1 × 47。K-model 的距離編碼不同，另存為 k_navigation |

## C4 回放

C4 使用 HUD 1221，需含 [台灣離線圖層](https://github.com/FANHAOHSIANG/openpilot-carrot/commit/d3e1cfe3e064433f228e0293ebce42fb23c12503)。SR 108 先下載台灣資料。使用停車、與車輛斷開的測試環境，在 C4 終端機執行下列指令。路徑以標準安裝為例。

```bash
cd /data/openpilot
replay=openpilot/selfdrive/carrot/server/features/sr108/run_noo.sh
bash "$replay" --check
bash "$replay" --points 120.968 24.804 121.04039 24.80749 --style fast
```

第一行檢查結果的 target 是要比對的模型指紋。host 顯示 n16 才表示收到新鮮且符合指紋的 JetLink 執行狀態。沒有主機或未在執行推論時會顯示 no_fresh_nav_host，仍可獨立回放。第二項用經度、緯度指定起訖點。選路可使用 fast、free、short。

若要測 App 選出的路線，另執行 `bash "$replay" --wait`，然後在 60 秒內用已配對的 SR 108 按「開始離線導航」。工具只取下一筆成功回傳的規劃，可能是重新規劃。它不會讀取先前路線，也無法得知 App 何時結束導航。請勿同時讓多台裝置選路。

預設沿規劃路線取樣，不使用真實車速。frames 包含抵達等未產生輸入的樣本。paired 是道路圖與導航資料同時有效的樣本數。commands 是有可用轉向指令的樣本數。缺圖時只產生指令，不會把空白圖當成有效輸入。

可加 `--rlog /完整路徑/rlog.zst`，用同一路線的記錄定位比對外部導航。只有確認記錄來自高德時，才能把 compared 和 same_turn 解讀成高德比較。這兩項只核對方向類別，不代表車道及動作正確。預設不保存座標。指定 `--out /新目錄` 會另存含路線座標的 JSON、指令和 NPZ，請保留在本機。

## 已驗證範圍

[台灣路網與 N16 測試紀錄](https://github.com/FANHAOHSIANG/openpilot-carrot/actions/runs/52168378843)使用實際台灣 Valhalla 圖資、模擬定位與模擬攝影機。三種路線分別有 217、211、214 個有效的地圖配對樣本，另各有一筆抵達事件。CPU 推論測了兩個人工路口及一個新竹路網樣本，未逐一推論所有取樣點。[HUD 與 PRE 回歸測試](https://github.com/FANHAOHSIANG/openpilot-carrot/actions/runs/52168378858)另外執行。上述結果不代表路線選擇正確率或實際車輛表現。

[Mac 端測試](https://github.com/FANHAOHSIANG/carrotMAC-HUD/actions/runs/52168373538)使用 macOS 26、Xcode 26.6 和虛擬 Apple M1。HUD 1221 的 Swift 伺服器通過 5 項規格測試，並成功建置和載入 N16。未最佳化的 Debug 版在 10 秒測試中完成 70 幀，平均每幀 137.2 ms，70 幀全部超過 50 ms。這台機器未達 20 Hz，不能用此結果判定實體 M4 的速度。若需要重新編譯，建議採用測試通過的 Xcode 26.6。Xcode 26.3 在 JetLink 的 TensorRT.swift 遇到 typed throws 編譯錯誤。
