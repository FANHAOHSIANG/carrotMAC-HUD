# 雙鏡頭 HUD：唯一影格配對與歷史 Log 時間回歸

本輪接續既有 `TonySceneLab/pair_audit.py`，保留歷史統計，再增加有界、一對一的 ROAD／WIDE 時間配對。是顯示研究的離線／停車唯讀工具，**沒有安裝進 MacVision worker、沒有新增 WIDE 模型推論、沒有接管原生 renderer**，也不會修改 JetLink、相機傳輸、模型、車控或原始 Log。main 與 stable 不更動。

## 解決的問題與限制

舊稽核的 50 毫秒檢查是診斷視窗，`changed_pair` 可以重用一側影格，不能解讀成新鮮雙路處理 FPS。保留該欄位供舊報告比較，另外增加 `unique_timing_pair_counts`、`unique_timing_pair_skew_ms`、`unique_timing_pair_rate_hz`。

新配對器要求 ROAD 和 WIDE 的拍攝時間屬於同一來源時鐘與明確 session。每顆鏡頭的影格編號和拍攝時間都必須前進；同一張影格最多用一次。預設時間差 10 毫秒、最大影格年齡 300 毫秒、每路最多四張待配對紀錄。這是本輪研究政策，**不是感測器規格、安全閾值或同步曝光證明**。

C4 拍攝時間與 Mac 收件時間分開處理，用來源資料年齡加上本機等待時間判斷過期，不直接相減兩台裝置的開機時鐘。舊的 JPEG 產製 `time` 不當成 `capture_time`；ROAD_HD 不當成 WIDE。時鐘倒退、frame ID 倒退或來源重開機需操作者明確開始新 session，不能藉更新收件時間刷新舊影格壽命。

缺一路時診斷為 `road_only`／`wide_only`；不同步為 `unsynchronised`；兩路都失效為 `waiting`。這些是診斷狀態，不是已接入原生 HUD 的畫面回退。`images_verified`、`geometry_verified` 始終為 false：即使時間能配對，也未證明 JPEG 能解碼、兩路目標相同或公尺距離正確。

## 使用既有原始 Log

以 Python 3.11 以上與系統 `zstd`，在儲存庫根目錄執行：

```bash
python -m unittest discover -s DualCamera/tests -v
python -m DualCamera.replay --archive /本機已授權的行車資料.zip --out /新的輸出目錄/雙鏡頭時間回歸.json
```

輸入 ZIP 唯讀。每段 rlog 必須符合封包內 SHA256SUMS；未知程式版本先拒絕，核對 schema 後才能擴充。相機事件依其原始 logMonoTime 重播；每個選定片段是新 session，不跨越缺失的片段接續配對。輸出只有匿名片段代號、雜湊與彙總統計，不含 GPS、裝置識別、車內影像或原始二進位內容。輸出檔已存在即停止，不覆寫。

目前受限解析器固定於已核對的歷史 schema，僅讀取事件封裝及允許的相機、編碼索引、版本、校正與基本效能欄位，不是通用完整 LogReader。CI 用原始 schema 的 pycapnp 作 288 個合成交叉比對，其中 216 個是多段訊息。未知或異常指標、過大訊息、非預期版本均停止，不能把解析不到的資料稱為分析完成。

## 接續原有停車稽核

```bash
python TonySceneLab/pair_audit.py --stationary --seconds 60 --report /新的輸出目錄/pair-audit.json
```

只讀取原有快照檔，不啟動攝影機、不啟動推理，也不產生新的對外服務。原本 legacy 50 ms 統計與新增唯一配對數分開，不能把輪詢命中數當成掉幀率。

## 本輪歷史資料驗證

實際可讀取的一包歷史行車資料含 14 段 rlog、14 段 qcamera；28 個媒體檔案符合 SHA256 清單。讀取 1,199,731 個事件封裝，ROAD／WIDE 各 16,800 筆相機紀錄，16,800 組唯一時間配對，無單邊影格重用。最大記錄時間差 0.085937 ms。這些是選定的 14 段，不宣稱連續完整行程，也不推論其他車型／所有情境。

故障注入另外標示：三次送入每筆事件時，唯一配對仍是 16,800；每十筆移除一筆 WIDE 時配出 15,120 組，未用相鄰影格補成假配對。這不是實際掉幀率。

qcamera 實際讀取為 H.264、526×330、20 fps，各 1,200 幀。這包沒有 fcamera.hevc／ecamera.hevc，兩路 FrameData 的內嵌 image 欄位也都是空；有 WIDE 編碼索引不代表原始廣角影像已在附件中。原始影片不轉交公開儲存庫，影像沒有被用來宣稱雙路辨識／去重／深度驗收。

**成熟度分開列**：配對模組有 D2/D3 證據，僅其時間資料路徑具有 D4 歷史回歸證據。完整雙鏡頭 HUD 尚未達到 D4；還缺真實成對像素、跨鏡頭身份、校正幾何、WIDE 原生疊圖及實體 Mac／JetLink 並行負載。現有畫面、兩款特效、11 主題和 CJK 驗證保留不動。
