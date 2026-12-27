# lat2v-3 與 Mac JetLink 的離線比對

Tony 的 [lat2v-3 說明](https://github.com/TonyBinheWu/sunnypilot/blob/33d702fa97e0cbd512472ab5ec85f1be66694592/docs/LAT2V_3.zh-TW.md) 記載此版以 ETCW Driving 為底，沿用 R3 的縱向係數及 Alpamayo 2 Edge 教師訓練結果。它和 MLX 分支先前測過的完整 BF16 模型不同，舊的速度和記憶體數字無法沿用。

## 目前能確認的事

[發布包](https://github.com/TonyBinheWu/sunnypilot/releases/tag/lat2v-3-gfx1200-r1) 的目錄大小為 798,321,283 bytes。這是給 AMD gfx1200 的 SPTGPLN1 套件。[載入程式](https://github.com/TonyBinheWu/sunnypilot/blob/33d702fa97e0cbd512472ab5ec85f1be66694592/openpilot/sunnypilot/modeld_v2/helpers.py) 的程式節點只填入已編譯的二進位資料，原始核心文字為空。Mac 無法直接以 Core ML 載入。請勿以 pickle 開啟。此處未取得實際發布包，也未執行其內容。

[精度比對程式](https://github.com/TonyBinheWu/sunnypilot/blob/33d702fa97e0cbd512472ab5ec85f1be66694592/tools/dual_track/etcw_tw/lat2v3_precision.py) 公開了 R3 原始 ONNX、FP32 計算候選的 SHA-256 及四組輸出。Tony 的[重現說明](https://github.com/TonyBinheWu/sunnypilot/blob/33d702fa97e0cbd512472ab5ec85f1be66694592/tools/dual_track/etcw_tw/README.zh-TW.md) 將來源檔標為私有。需要作者授權提供的匯出檔才能確認完整輸入、欄位切片和計算結果。

| 比對對象 | 結果 |
|---|---|
| [C4 1221 已審核清單](https://github.com/FANHAOHSIANG/openpilot-carrot/blob/fe4706ec3db6e330efe2347343fbd23d42f58c90/openpilot/selfdrive/modeld/model_catalog/jetlink-models-reviewed.json) | 27 筆中 0 筆符合已知的兩個 ONNX 或 AMD 發布檔指紋。14 筆的四個輸出名稱與尺寸相同，含另檔讀取的 Cinque Terre V3。 |
| [官方索引](https://github.com/zoompilot/jetlink-model-index/blob/main/index/v1.json) | 此次讀到 28 筆，0 筆符合上述指紋。清單可能更新。 |
| [Mac 1221](https://github.com/FANHAOHSIANG/carrotMAC-HUD/tree/f76fb746d28d0c82645cc33947719265b98e4330) 與 JetLink 0.11.2 | 在套用該版導航修改的 Python ModelSpec 上檢查。14 筆中有 13 筆推論請求長 393,272 bytes，另 1 筆多了 behavior_cond，長 393,276 bytes。這些是現有對照模型的封包長度。R3 的實際輸入仍未知。 |

四組原始輸出分別是 18,452 個主輸出值和三個歷史佇列。對照模型的 JetLink 回覆會扣除隱藏狀態，只有 2,068 個浮點值。單用 USB 回覆無法證明 R3 四組原始輸出一致。

## 執行

Python 3.12。比對索引及 SHA-256 僅需標準函式庫。讀取身分符合的 ONNX 需要 onnx，逐幀比對需要 numpy。所有輸入都由本機檔案提供。程式不連車、不下載權重、不啟動推論、不寫入模型清單。

```sh
cd tools/alpamayo-mlx
python3.12 -m unittest test_lat2v3_audit.py
python3.12 lat2v3_audit.py --catalog "$C4/openpilot/selfdrive/modeld/model_catalog/jetlink-models-reviewed.json" --index "$INDEX/index/v1.json"
python3.12 lat2v3_audit.py --model "$AUTHORIZED_R3_ONNX"
python3.12 lat2v3_audit.py --compare "$REFERENCE_NPZ" "$MAC_NPZ"
```

C4 和 INDEX 分別指向本機的 openpilot-carrot 與 jetlink-model-index 原始碼根目錄。最後兩個命令需要另行提供模型及同幀原始輸出。比較前需確認兩端使用相同影格、輸入與初始狀態，後續各自回填歷史。NPZ 須依序包含 outputs、next_state_img_q、next_state_desire_q、next_state_feat_q。影像歷史逐位元組相同，其他張量逐元素使用相對與絕對容差各 0.001。工具只判斷單幀數值，無法確認資料來源或時序。

## 驗證範圍

七項單元測試通過。另用 24 組合成偏差與 Tony 的 compare 函式交叉比對，接受或拒絕結果與最大誤差一致。沒有使用真實 R3 權重、CUDA 參考回放、Apple Silicon 推論或車輛資料。尚未驗證 M4 上的速度、記憶體、長時間誤差或駕駛行為。未加入 1221 模型選單或任何控制路徑。
