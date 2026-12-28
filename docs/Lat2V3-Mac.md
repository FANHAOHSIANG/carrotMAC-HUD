# Tony Lat2V-3 R3 與 Mac JetLink 0.11.2

這個測試分支提供原始 R3、FP32 參考模型和 JetLink 匯入檔的重建工具。可用來核對模型身分、離線比較輸出及檢查 Mac 的模型分割。程式不寫入 C4 模型清單，也不會啟用車輛控制。

## Mac 上取得模型

已有兩個分卷時，解開第一包後執行其中的 Assemble.command。第二包可保留在上層資料夾。需要還原 Tony 原始 R3 時，再執行 Restore-R3.command，需有 Python 3。兩個指令只處理本機檔案，核對輸出雜湊後才會建立目標檔。

也可以從公開的兩份來源重新建立全部三個 ONNX 檔。在此分支雙擊 [Prepare.command](../tools/lat2v3/Prepare.command)，需有 Python 3.11 以上版本，首次下載模型約 1.57 GB，建議預留至少 6 GB。工具預設將模型放入使用者「下載項目」下的 Lat2V3-Offline 資料夾。如果環境缺少 NumPy 或 ONNX，會在同一資料夾建立獨立 Python 環境。原始套件只讀取已驗證的 JSON 說明及 FP16 權重，沒有執行 AMD 程式或反序列化套件的 Python 物件。

| 檔案 | 適用情境 | SHA-256 |
|---|---|---|
| Lat2V3-R3.onnx | Tony 原始 R3。Mac 分開處理視覺和決策的 ANE、ANE Both 路徑優先比較這個版本 | `346bbacddbf466d11821a3c315871ab4b5a62b78791f06690a0f4506705027b2` |
| Lat2V3-FP32.onnx | Tony FP32 參考圖。JetLink 0.11.2 的影像轉換器會拒絕直接載入 | `94308ffdee00b70e895746592c00e0c93a1d5d9e75334b0a53d292e3c9065d65` |
| Lat2V3-JetLink.onnx | FP32 運算的 JetLink 相容版。整張圖的 Core ML 路徑適用於比對 | `eaa9ced0ec733f4cb79b105ff5ac8c02f6fa87d86c5ad69734c36dbc94c76f2c` |

如需在 Mac App 操作，先拔除 C4 並確認沒有連接車機，使用 [Models → Add Model File…](https://github.com/zoompilot/jetlink/blob/c4261f1b319141aee654194625a6d95c15c33667/macos/Jetlink/Views/ModelsView.swift#L46)。App 匯入可能啟動本機服務。若環境要求完全禁止外部連線，請只用下列離線流程。不要替換現有快取、借用其他模型識別碼或將此候選用於道路駕駛。

## 模型來源與差異

- [ETCW Driving 基底](https://huggingface.co/datasets/sunnypilot/sunnypilot_models_v1/tree/e0530d6d123cee62fa08775c698620ba8a72acc3/models/onnx) 是 sunnypilot 提供的 ONNX。它本身未包含 Tony 的 R3 縱向係數。
- [Tony 的發布包](https://github.com/TonyBinheWu/sunnypilot/releases/tag/lat2v-3-gfx1200-r1) 提供 AMD 執行圖、權重及一組內建自測資料。以殘差動作輸出層第一列完整位元組定位唯一相符的二列張量，保留第一列，更新第二列的 512 個 FP16 係數及版本資料。
- [上游精度轉換](https://github.com/TonyBinheWu/sunnypilot/blob/9c344e8ab8f969397462b483adec123fd40d46a8/tools/dual_track/etcw_tw/lat2v3_precision.py) 公布兩個 R3 雜湊。重建的兩份 ONNX 分別精確符合。第三份在影像前端先將 uint8 轉為 FP16，再保留升為 FP32 的原始動作。0 至 255 的每個整數均可精確表示。原始 R3 與 FP32 版算術精度不同，兩者不能共用執行結果。
- FP32 權重展開節點會影響 JetLink 將模型分為視覺與決策兩段的位置。整張圖經過驗證的結果不能外推到 Neural Engine 或其他分段方式。

## 離線驗證

以下命令從此儲存庫根目錄執行。使用含 onnx 和 numpy 的 Python 環境。JETLINK 指向 [指定版本](https://github.com/zoompilot/jetlink/tree/c4261f1b319141aee654194625a6d95c15c33667) 的原始碼根目錄。已有模型時可略過 Prepare.command。重跑參考回放請使用新資料夾。

```bash
tools/lat2v3/Prepare.command
D="$HOME/Downloads/Lat2V3-Offline"
python3 tools/lat2v3/test_lat2v3.py
PYTHONPATH="$JETLINK" python3 tools/lat2v3/check_wire.py "$D/Lat2V3-JetLink.onnx"
V=$(mktemp -d)
python3 tools/lat2v3/replay.py reference "$D/Lat2V3-FP32.onnx" "$D/lat2v-3-gfx1200.pkl" "$V"
python3 tools/lat2v3/replay.py jetlink "$D/Lat2V3-JetLink.onnx" "$D/lat2v-3-gfx1200.pkl" "$V"
bash tools/lat2v3/mac_graph.sh "$JETLINK" "$D"
```

最後一步需 Apple Silicon 及支援 Swift 6.2 的 Xcode。它只編譯 JetlinkONNX 圖形準備程式，不執行推論、不載入 ONNX Runtime、不啟動伺服器。macOS 結果可在 [GitHub Actions](https://github.com/FANHAOHSIANG/carrotMAC-HUD/actions/runs/52317959385) 核對。

## 驗證範圍

[測試結果](../tools/lat2v3/results) 來自 Linux x86-64。JetLink 0.11.2 已成功匯入並建立原始版和相容版 CPU 引擎。以 ONNX ReferenceEvaluator 和 NumPy 對 FP32 參考版、相容版以及 JetLink 準備後的整張 CPU 圖逐一獨立回放。第一幀使用發布包自測，後面五幀為合成輸入，每個模型獨立更新影像、意圖及特徵歷史。四組輸出的最大絕對差與 FP32 參考版比較均為零。與 Tony 自測值比較的浮點相對與絕對容差均為 0.001，影像歷史要求完全相同。這些資料沒有使用道路影像。

Protocol 3 記憶體測試核對了 393,272 位元組輸入，以及移除隱藏狀態後的 8,292 位元組回覆，包含 2,068 個浮點值。沒有完成連續伺服器測試。實體 M4 延遲、Core ML / ANE 實際運算分配、USB 傳輸、C4 切換、故障恢復和駕駛行為都尚未驗證。不要把引擎載入成功當作已達 20 Hz。

### Swift 模型準備檢查

用 Swift 6.2.3 在 Linux x86-64 編譯此分支的 PrepareGraph.swift，直接使用指定 Jetlink 版本的 JetlinkONNX 和 JetlinkLog。三個布局均成功輸出，另以 ONNX checker 檢查五個輸出檔案，全部通過。

| JetLink 運算配置 | 模型 | 視覺權重位元組 | 決策權重位元組 | 整體權重位元組 |
|---|---|---:|---:|---:|
| ane | 原始 R3 | 698,569,800 | 67,910,740 | — |
| ane-both | 原始 R3 | 698,569,896 | 68,573,010 | — |
| coreml | FP32 相容版 | — | — | 766,475,732 |

這是跨平台的模型格式檢查。未呼叫 Apple Core ML 編譯器，沒有量測 Mac 上的延遲或 Neural Engine 使用率。六幀逐值比對涵蓋整張 FP32 圖，沒有涵蓋 ANE 分段圖。

[來源與授權](../tools/lat2v3/NOTICE.txt) ｜ [授權檔案](../tools/lat2v3/licenses)

This software is licensed under a custom license requiring permission for use.

This project uses software from Haibin Wen and SUNNYPILOT LLC and is licensed under a custom license requiring permission for use.
