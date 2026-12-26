# Mac 外接 HUD 立體物件測試版

## 1221 測試版 · M4 雙 HUD 立體物件

配對使用 [C4 1221](https://github.com/FANHAOHSIANG/openpilot-carrot/tree/test/c4-hud-upstream-candidate-20261221) 和 [Mac 1221](https://github.com/FANHAOHSIANG/carrotMAC-HUD/tree/test/c4-hud-upstream-candidate-20261221)。兩端都要更新。這是顯示實驗，尚未在實車、M4 或 TURZX 面板驗收。原有的 JetLink 駕駛模型不變。

1. 停車並退出 JetLink 和 HUD helper。C4 切到上述測試分支。在已裝有 CarrotMacHUD 的 Mac 解壓 [測試包](https://github.com/FANHAOHSIANG/carrotMAC-HUD/archive/refs/heads/test/c4-hud-upstream-candidate-20261221.zip)，先執行 `Vision-Options.command` 選擇功能，再執行根目錄的 `Start-IONIQ5-HUD.command`。首次安裝需要網路和辨識權重。重開 JetLink。
2. 保留 USB 連線。兩台裝置也要在可互通的私人 IPv4 區網，允許 Mac 本機網路權限。訪客網路、熱點隔離或 VPN 可能阻斷回傳。不需要設定路由器轉發。只接 USB 仍可用原有 Mac HUD。
3. 在「設定 → 顯示 → 外接 HUD」啟用 Mac HUD，接上面板並切到有 3D 車道的模式，例如模式七。使用 C4 直連面板時另開 C4 HUD，選預設 3D 視角。此版需要 Mac HUD 正在輸出 3D 場景，切成道路攝影機、停止 helper 或缺少校正就不會送出新位置。
4. 停妥並保持車機行車畫面啟動，由乘客核對。Mac 的 `~/Library/Application Support/CarrotMacVision/worker.log` 應有新鮮 ROAD 影格與 HUD 回報。有可定位物件時，C4 內建畫面會出現 M4 3D 小圖，C4 直連 HUD 則在 3D 車道上顯示。關閉區網後，C4 額外物件應隨資料過期消失，Mac 可繼續使用 USB。空畫面不代表前方淨空。
5. 要停用回傳，停止 Mac Vision 背景辨識並退出預覽。要還原，停車退出 JetLink 和 helper，改回原 C4 分支並以原 Mac 安裝包重新安裝 HUD。

### 1221 視覺選項

在 Mac 解壓縮資料夾執行 `Vision-Options.command`，按住 Command 複選。儲存後退出 JetLink 和 HUD helper，執行 `Start-IONIQ5-HUD.command`，重開 JetLink。設定留在 `~/Library/Application Support/CarrotMacVision/vision-options.json`。選單取消不變更設定。

| 選項 | 初始值 | 用途 |
|---|---|---|
| 前方物件辨識 | 開 | 車輛、行人、兩輪車、三角錐、斑馬線 |
| 雙鏡頭融合 | 關 | 需開啟物件辨識。窄角與廣角拍攝時間相差最多 80 ms，廣角只用校正可靠的中央範圍，重疊目標優先窄角。三角錐和斑馬線沿用窄角 |
| 3D 環境佔用 | 關 | 僅非商業研究。首次下載並核對約 36 MB [模型與授權](https://github.com/TonyBinheWu/sunnypilot/releases/tag/formosa-front-occupancy-research-v1)，只用窄角。青色地磚和線框為可見表面，紫線為估距區間 |
| M4 GPU 優先 | 開 | YOLO11n 使用 PyTorch MPS，失敗回退 CPU。斑馬線與佔用透過 Core ML 允許 CPU 和 GPU，三角錐維持 CPU。後端選擇不代表每一層都在 GPU 執行 |
| Mac HUD 顯示辨識結果 | 開 | 關閉時仍需保留 Mac 3D helper 與面板，供 C4 回傳投影 |
| 回傳至 C4 HUD | 開 | 同時控制 C4 內建透視小圖與直連 HUD 的新增圖層 |

Carrot Web「設定 → 顯示 → 外接 HUD」分別選擇 C4 和 Mac 的「類 Tesla」風格，切換成淺色道路、藍色路徑與俯視角度。這一版沿用原選項並更新樣式，其他主題不變。C4 內建螢幕保留小圖。未更改原廠儀表、轉向、方向燈或駕駛模型。

缺影格、時間差超標或校正不足時不融合。查 `worker.log` 的 YOLO 裝置、dual 配對時間與 occupancy 結果。漏判和錯位可能來自坡度、廣角邊緣、遮擋及校正。沒有格子時不可推定淨空。停車檢查延遲，若影響原有 JetLink，請停用額外推論。完整 Lat2V Edge 只在獨立研究分支。

USB HUD 快照帶有原始影格時間、相機參數與一次性回傳金鑰。Mac 回傳至 C4 的私人區網 UDP 封包上限 1200 bytes，含 HMAC、最多 16 個目標、72 個地面或離地格子與 8 段區間。無影像，未加密，請使用可信任網路。C4 排除錯序、重複或拍攝時間超過 750 ms 的封包。

## Mac Vision 基本操作

Mac 第一次設定時先停止舊版辨識、退出 Jetlink，再雙擊根目錄的 `Start-IONIQ5-HUD.command`。完成後開啟 Jetlink。之後登入同一 macOS 帳號時，Mac Vision 會在背景等待 ROAD 影像。安裝後可移動下載資料夾。最近的解析度、幀率與 HUD 回報記錄在 `~/Library/Application Support/CarrotMacVision/worker.log`。執行根目錄的 `Disable-Mac-Vision-Autostart.command` 可立即停止背景辨識並取消登入啟動。

需要即時預覽視窗時，先停用背景辨識。停車時退出 Jetlink 與 HUD helper，解壓縮測試分支，開啟 Start-Mac-Vision.command。需要 Python 3.10 或更新、原有 CarrotMacHUD 與網路下載依賴及權重。保持終端機開啟，重新啟動 Jetlink，使用有 3D 車道的模式。道路預覽與相機校正都需要有效。物件出現於原有車道場景。Mac 使用選定的推論後端，首次載入可能較慢。

重播：在 Terminal 執行 bash Start-Mac-Vision.command --video /完整路徑/道路影片.mp4 --output /完整路徑/辨識預覽.mp4。輸出是標有辨識結果的影片。即時視窗左側顯示 USB ROAD 影像及辨識框，右側顯示更新率、延遲與 HUD 最近一次成功繪出的 3D 物件數。斑馬線會以 CROSSWALK 和條紋圖示顯示。按 Q 或 Esc，或用 Ctrl-C 停止即時辨識，退出 Jetlink 後執行 bash Start-Mac-Vision.command --remove 可移除 renderer 掛鉤。

目前使用前鏡頭預覽與平坦路面假設，立體圖形為類別示意，車頭方向未估算。測速與導航沿用原本 HUD。僅供顯示，低解析度、坡道及較遠的小物件可能誤判或漏判。尚待 M4／TURZX 實測。若安裝器提示找不到插入點，請保留原 renderer 版本與訊息。

[三角錐模型來源與授權說明](https://github.com/FANHAOHSIANG/openpilot-carrot/blob/e63ca079953b58bed02117914d060ac36e9a0f01/openpilot/selfdrive/carrot/web/vendor/road-detector/NOTICE.md) · [Ultralytics 模型](https://github.com/ultralytics/ultralytics)

也可以從解壓縮資料夾啟動 Carrot Vision.app。請將它與 Start-Mac-Vision.command 保存在同一資料夾。第一次會下載並驗證約 49 MB 的斑馬線模型。USB 接收仍由 Jetlink 提供。

[斑馬線模型來源、授權及限制](https://github.com/TonyBinheWu/sunnypilot/blob/83b562a5f21596e81f7e2bd50b41aa7b75d2a796/openpilot/selfdrive/carrot/web/vendor/road-detector/NOTICE.md)

### 自車尾燈

退出 Jetlink，執行本版 `Start-Mac-Vision.command` 後再開啟 Jetlink。3D 車道畫面會在自車車尾顯示紅色煞車燈與琥珀色方向燈。煞車燈讀取 comma 回報的 carState.brakeLights。左右方向燈與 HUD 箭頭共用閃爍節奏，雙黃燈兩側同閃。煞車與轉向可以同時顯示。車況訊號失效時熄滅燈號。安裝完成後，尾燈顯示直接讀取車況，不依賴鏡頭辨識。

### 辨識到了，HUD 有沒有畫出來？

在版面 5 的 3D 車道視角，Mac 會把新鮮且可定位的辨識結果畫在目標旁。行人、機車、自行車、三角錐、汽車、公車、卡車和斑馬線各有圖示，並為前車的紅色距離與速度文字預留空間。固定的 ROAD 圖示列彙整當前影格中辨識到的類別，斑馬線的實際寬度仍須參考道路畫面。

切到道路實景時，空間圖示跟隨已核對影格的前方 ROAD 影像。鏡頭切到廣角、資料過期或無法對齊時，以固定圖示列查看仍然新鮮的辨識結果。畫面上的 `ROAD 2` 表示這一幀有兩個圖示畫在目標旁。單獨顯示 `ROAD` 時，仍可從固定圖示列查看辨識到的類別。終端機與背景紀錄每五秒列出一次 HUD 回報。

| 終端機回報 | 畫面狀態 |
|---|---|
| `HUD 3D: 2 \| projected` | HUD 程式已對這張影格送出兩個立體物件的繪圖指令。 |
| `estimated height` | 有鏡頭角度校正，投影採用原 HUD 的預設鏡頭高度。 |
| `no camera calibration`、`outside ground view` 或 `no ROAD projection` | ROAD 圖示列仍可提示辨識類別。 |
| `matched 1 native` 搭配 `icons 1` | 同一部前車沿用原生車模，另外畫出一個汽車類別圖示。新增立體車模計數可以是 0。 |
| `2D view` | 道路實景使用固定圖示列。出現 `icons N` 表示另有 N 個圖示已畫在影像中的目標旁。 |
| `result expired` | 已排除時間過期或超前的辨識結果。 |
| `HUD: awaiting renderer` | 尚未收到新鮮的 HUD 繪圖回報。確認正在使用新版 Mac helper，並切到有 3D 車道的畫面，例如模式七。 |

### 前車重複顯示

Mac HUD 用實際距離比對 Carrot 和 ROAD 偵測到的車輛。位置吻合時立即沿用原生車模和距離標籤，避免同一台車疊上第二個灰白車身。只有 ROAD 看到的汽車、公車或卡車，會在連續兩張不同影格都有目標時顯示，並使用相同的 3D 距離比例。相鄰車道的目標仍可個別顯示。終端或背景紀錄的 `matched 1 native` 表示已配對一台原生車輛。

### 前車資訊、路緣與機車

原生 L1 的距離與速度使用亮紅字。01 自車保留 92% 的車身大小。煞車時，上排紅色像素和中央煞車燈亮起。打方向燈時，下排對應側的琥珀色像素會閃爍。兩排燈獨立加大，同時煞車、打燈時也能分辨。3D 場景以可靠且新鮮的道路邊緣，在各目標所在距離判斷它是否明顯位於路外。主要前車與切入警示保留；視野缺少可靠路緣時繼續顯示。ROAD 圖示列仍反映鏡頭辨識類別。

機車辨識保留較低分的候選，連續兩張新影格位置吻合才採用低分候選。騎士與車體一對一重疊時合併為機車。車體完全沒被模型辨識時，單靠人形框無法可靠區分騎士與行人。
