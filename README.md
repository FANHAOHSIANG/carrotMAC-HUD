# carrotMAC-HUD

## Mac JetLink 與 Springbock NOO v8 回放

**目前僅供離線開發。** 07 會下載[配對程式](https://github.com/FANHAOHSIANG/openpilot-carrot/blob/049a7362d591a8af032484d3d33c5da31ae666c5/tools/jetlink/research/MAC_NOO_V8.zh-TW.md)，搭配 1221 的 Parallax V4.2.2 和 JetLink 0.11.2。使用合成輸入，不連接 C4 或啟用實車控制。原本的 03 更新、06、HUD 和 USB 連線方式維持原樣。

1. 使用 Apple Silicon Mac 和原生 arm64 Python 3.12。保留完整工具包，在資料夾內執行 `bash 07-Springbock-NOO-v8.command --swift`。需要 Git、網路與能編譯 Swift 6.2 的 Xcode。它會在暫存目錄編譯 JetlinkKit 的 JetlinkServer，透過 1221 的 CarrotPX.exchange 與本機子程序通訊，結束後自動清理。雙擊 07 只執行 Python 版回放，省略 Swift 編譯。
2. 程式會顯示報告路徑 `~/Springbock-NOO-v8.XXXXXXXX/report.json`。沒有附加模型時，應有 9 幀、5 幀有地圖、4 幀無地圖，最後一幀重新握手。Swift 路徑的 `swift_relay` 應為 true。收到 NOT_READY 與核對值才算成功，`heads_executed` 和 `ready_for_driving` 都應為 false。
3. 取得來源可信的 `turn.onnx`、`curb.onnx` 和 `sha256.json` 後，可在指令最後加上模型資料夾完整路徑。可再加一個參數指定現有 Springbock 主模型。未指定主模型時會驗證快取或下載約 766 MB。未附原版轉向與路緣模型。Jetson 的 .plan 無法在這裡載入。
4. 雙模型回放會走完整 81 幀，分別統計轉向與路緣次數，測量其中 40 幀。Swift 會在單次推論交換達到 50 ms 時中止。使用 Python 路徑可另查耗時分布。兩種路徑都不能替代 Jetson 輸出、M4 實機與 USB 整體延遲驗證。

若已有 SR108 離線匯出目錄，可另執行 `bash 07-Springbock-NOO-v8.command --swift --sr108 "/匯出目錄"`。只核對配對的地圖和指令，檔案留在本機。報告中 `map_frames` 是有地圖的筆數，`eligible_turn_frames` 是符合 v8 左右轉判定的筆數。抵達或失去地圖時會清空指令。這些抽樣資料沒有同步的攝影機影像，因此不能搭配模型參數。Linux 的 Swift 測試僅用於檢查通訊，Mac 的 CoreML 與實機效能需另行測試。

開發測試可用 `bash 07-Springbock-NOO-v8.command --swift --test-relay`。完成 9 幀檢查後，另以測試替身逐幀比對 81 筆 Swift 回傳與直接回放的完整預測資料，並測試 6 筆合成 SR108 指令。只有這次額外的測試使用替身，數值與延遲不能用來評估導航品質。統計顯示在終端機，原有 report.json 仍只記錄 9 幀通訊檢查。

Swift 工作程序有模型時，先預熱 41 幀再清空歷史，之後開始正式計算 81 幀。預熱幀不計入 81 筆比對或延遲統計。無模型時仍只驗證通訊。測試替身使用單執行緒的數值運算，避免與 Swift 通訊競爭 CPU。保留每次推論交換 50 ms 的期限，超過就停止並列出請求編號。

### 官方 carrot-wip 與 1221 的配對

加上第一個參數 `--official` 可在暫存目錄載入 [官方 4b736d3d9](https://github.com/ajouatom/openpilot/commit/4b736d3d9b250f27b66f9008befa96fcea33f660) 的 JetLink、Parallax 4.2.25 與 NOO v8 讀取程式，搭配上述固定版離線工具。省略此參數則保留 1221 的 Parallax 4.2.2。兩組的握手名稱與雜湊必須成對，傳輸測試會拒絕版本混用。下列指令不更新 C4 或已安裝的 Mac App。

```bash
bash 07-Springbock-NOO-v8.command --official --swift --test-relay
```

若要使用 SR108 樣本，將最後的 `--test-relay` 換成 `--sr108 "/匯出目錄"`。官方的轉向和路緣模型仍需另外取得可用於 Mac 的格式。

## Mac mini M4 的 Parallax V4.2.2 測試入口

這個分支提供獨立的 `06-Parallax-Mac.command`，搭配 [C4 測試版 9d573d801](https://github.com/FANHAOHSIANG/openpilot-carrot/commit/9d573d801396f8d67d65260eefc43bd25788de35)。保留原本的 JetLink v0.11.2 與 HUD。執行 03 更新不會安裝或啟用 PX。

1. 準備 Apple Silicon Mac、原生 arm64 Python 3.12、Git 和 Xcode 命令列工具。先拔除 C4，雙擊 **06-Parallax-Mac.command**。也可在解壓目錄執行 `bash 06-Parallax-Mac.command`。
2. 每次啟動會下載固定版本的程式，在暫存環境裝入依賴並編譯模型。第一次另下載約 766 MB 的模型，驗證後保存在 `~/Library/Caches/CarrotMacPX`。已有相同模型時可執行 `bash 06-Parallax-Mac.command "/完整路徑/big_driving_supercombo.onnx"`。不會更換原 App 的模型。
3. 成功時會在家目錄新建 `Parallax-Mac.XXXXXXXX/report.json`。確認 `physical_mac_confirmed` 與 `reset_verified` 都是 true，`measured_frames` 為 40，`late_frames` 為 0。超時表示本機尚未達到每幀 50 ms 的測試目標。報告不含 USB 延遲或道路測試結果。
4. [配對條件與隔離實驗台操作](https://github.com/FANHAOHSIANG/openpilot-carrot/blob/9d573d801396f8d67d65260eefc43bd25788de35/tools/jetlink/research/MAC_PX_USB.zh-TW.md)。USB 測試只限與車輛完全斷開的實驗台，必須退出原 JetLink App，專用主機無法同時傳送 HUD。此版無實車驗收，請勿接車上路。

## 更新與清理 Mac 空間

下載並解壓 [main 工具包](https://github.com/FANHAOHSIANG/carrotMAC-HUD/archive/refs/heads/main.zip)，保留整個目錄。請用新版入口，舊版 03 不會自動取得新版入口本身。只清理舊暫存不必先更新 App。

1. 先退出 JetLink、停止 HUD helper，確認沒有在編譯或更新。雙擊 **05-Cleanup.command** 預覽每項路徑和估計占用量。按 Enter 取消。只有輸入大寫 `CLEAN` 才會永久刪除列出的項目，不經垃圾桶。也可在解壓目錄執行 `bash 05-Cleanup.command --dry-run` 只查看。
2. 手動清理只選取標準 `~/CarrotMacHUD/overlay-releases/update.*/candidate-jetlink` 內的 Swift .build、Xcode DerivedData、候選 Jetlink.app、編譯用 Python 與下載目錄，以及符合格式的舊 App 備份。保留歷史原始碼與其他檔案。APFS 共享區塊與快照會影響實際釋放量。
3. 以後雙擊新版 **03-Update.command**。本版設定 5 GiB 為更新前的最低可用空間，實際用量依 Xcode、依賴和版本而異。App 與 HUD 都成功後才自動清掉本次建立的工作目錄。編譯或安裝失敗時保留該目錄，並在 `~/CarrotMacHUD/update/last-failure.log` 留下最近一次失敗輸出的最後 512 KiB。分享前請檢查本機路徑和個人資料。
4. 備份依時間戳保留最近兩份可辨識的完整備份，另保護 `update/last-backup.json` 指定的還原目標。無法確認還原目標時保留全部備份。自動清理只處理新版標記的舊備份，先前未標記的備份由 05 預覽確認。**04-Rollback.command** 仍只還原最近指定的 App 與 helper。

## main：雙流光、可調加速度與 Carrot Web 整合（2026-12-07）

[下載 main HUD 原始碼與更新工具 ZIP](https://github.com/FANHAOHSIANG/carrotMAC-HUD/archive/refs/heads/main.zip) · [HUD-only 更新與驗證範圍](docs/HUD_MAIN_INTEGRATION_20261207.zh-TW.md)

main 已整合經典光條／連續後掠兩款效果、本機加速度設定及 Carrot Web 門檻接收，保留原有繁中安全提示、11 種主題與 C4/Mac 獨立開關。配套 C4 使用 `test/carrot-wip-upstream-20261104` 的 `e6e91ac` 或相容後續版本。設定為顯示用途，不調整車輛加速。

這是 main 原始碼整合，不是已完成實車驗收的 stable 發行。只需更新 HUD 的既有使用者，請依上方 HUD-only 文件；`03-Update.command` 會另外更新 JetLink App，並非單純 HUD 更新。下方 stable 下載入口與既有歷史實測紀錄保留不變。


## [⬇️ 下載最新版 Mac HUD 更新 ZIP](https://github.com/FANHAOHSIANG/carrotMAC-HUD/archive/refs/heads/stable.zip)

此入口提供最新通過實車測試的版本。適用於已安裝 CarrotMacHUD 的 Mac，包含繁中介面、P／R 檔畫面、高德紅綠燈倒數與測速提醒。

**安裝方式**　退出 Jetlink 和 HUD helper → 解壓縮 ZIP → 在 Mac 執行 `Update-HUD-Zh-TW.command` → 重新開啟 Jetlink。

**Mac mini 實機驗證（2026-11-15）**　Jetlink `0.9.0` 可完成更新，HUD 運作正常。此版修正既有 HUD 自訂造成的 P／R 補丁安裝失敗。[修正提交](https://github.com/FANHAOHSIANG/carrotMAC-HUD/commit/58dce3d1678438e451b95c1220f84813670a5c49)

## Mac JetLink 大模型清單（2026-12-16 核對）

本專案的 `main` 固定使用 **JetLink 0.11.1**、Protocol 3。Mac 的 **JetLink App → Models** 直接讀取 [ZoomPilot 官方模型索引](https://github.com/zoompilot/jetlink-model-index/blob/main/index/v1.json)，不是由 HUD helper 維護。看不到更新時，使用 **Refresh Model List**；只更新 HUD 不會改變或切換模型。

下表為官方索引與 [Carrot 測試分支 PR #134](https://github.com/FANHAOHSIANG/openpilot-carrot/pull/134) 按 ONNX SHA-256、大小及模型版本逐筆比對的 **27 款**。Carrot 與 Mac 兩端需選同一款；清單出現或模型準備完成，不等於外接推論已生效，更不是實車驗收。USB GPU（Chestnut）模型不列在這裡。原有 `stable` 及安裝版本未變更。

**openpilot 1.0 大模型：** 官方名稱 **Springbok**，JetLink 清單顯示 **Springbock Model (December 08, 2026)**。**Scarab** 是內建 GPU 小模型，不會出現在 Mac 的 JetLink 大模型清單。

<details>
<summary>展開 27 款大模型（含 1 款預覽）</summary>

| JetLink App 顯示名稱 | 類別 | ONNX SHA-256 前 12 碼 |
| --- | --- | --- |
| Impala Model v1.1 (December 14, 2026) | 2026 Deep RL Models | `d7767e9228fd` |
| Impala Model (December 08, 2026) | 2026 Deep RL Models | `4372a461bf5f` |
| Springbock Model (December 08, 2026) | 2026 Deep RL Models | `833d8f965c5d` |
| Behavior Conditioning Model (December 08, 2026) | 2026 Deep RL Models | `ef60867c007a` |
| Warthog Model (December 02, 2026) | 2026 Deep RL Models | `4eca9a828896` |
| Fairy Tale Model v1.1 (November 20, 2026) | 2026 Deep RL Models | `be6030a8b0c6` |
| Fairy tale model (November 18, 2026) | 2026 Deep RL Models | `bc125a9af330` |
| Light Speed 2 (November 04, 2026) | 2026 Deep RL Models | `909a14001905` |
| Light Speed Model v1.1 (October 29, 2026) | 2026 Deep RL Models | `6274eb4a3f3e` |
| Flip Flop Model (October 23, 2026) | 2026 Deep RL Models | `35976b11be39` |
| Train Track Model (October 16, 2026) | 2026 Deep RL Models | `ceb38c593005` |
| Cinque Terre Model V2 (September 08, 2026) | 2026 Deep RL Models | `09d080f36965` |
| Cinque Terre Model (September 04, 2026) | 2026 Deep RL Models | `e8d821733be1` |
| BMRLNAP Model v6 (September 01, 2026) | 2026 Deep RL Models | `f3669cb7c8a9` |
| Sad Model (August 28, 2026) | 2026 Deep RL Models | `3913109713cc` |
| BMRLNAP Model v3 (August 26, 2026) | 2026 Deep RL Models | `9ef28165590a` |
| BMRLNAP Model v2 (August 24, 2026) | 2026 Deep RL Models | `6afb28d58bfa` |
| Happy Birthday Model (August 24, 2026) | 2026 Deep RL Models | `ae90227c1ba5` |
| I Desire Model (August 21, 2026) | 2026 Deep RL Models | `dcd96339cae7` |
| BMRLNAP Model (August 20, 2026) | 2026 Deep RL Models | `57a3bf0c312d` |
| TTTTFBRLM (August 18, 2026) | 2026 Deep RL Models | `1c90cac0bb2b` |
| Tee Time (August 18, 2026) | 2026 Deep RL Models | `62345fa8406e` |
| Mountain Dew Model (October 10, 2026) | Master Models | `87fe86ca0813` |
| Cinque Terre V3 Model (September 17, 2026) | Master Models | `404a18cfd86d` |
| BMRLNAP Model v4 (August 30, 2026) | Master Models | `a086d5249fc3` |
| Lebowski Model (July 01, 2026) | Master Models | `a501760a9d1d` |
| #39490 Fairy Tale 2 | 預覽（未合併） | `d2523a08c822` |

</details>

## IONIQ 5 車尾燈與 Mac Vision（main 新增，選用）

從 [main ZIP](https://github.com/FANHAOHSIANG/carrotMAC-HUD/archive/refs/heads/main.zip) 解壓縮，停車並退出 Jetlink／HUD helper，執行 `Start-IONIQ5-HUD.command`。原有 stable 實車驗收版下載入口不變。此功能沿用測試分支 `025d3a5e`，已合併原始碼，仍需依 Mac／C4／TURZX 實機驗收；不替換車控模型。

- IONIQ 5 三種自車外觀、煞車燈、左／右方向燈及雙黃燈，可同時顯示煞車與轉向。
- 科技 AR、科技感、原廠高級感、類 BMW、類 Hyundai、類 Tesla、綜合版支援快速加速兩側背景流光。預設關閉。在外觀設定選低或中亮度，開啟「快速加速兩側背景流光」及「速度與加減速光流」，儲存後重啟 JetLink／HUD helper。
- `Configure-HUD.command` 可選 11 種 HUD 外觀、右側導航／監控版面、車模、懸浮方向箭頭與速限圓牌；尾燈讀取有效車況，不依賴物件辨識。
- Mac Vision 顯示行人、機車、自行車、汽車、公車、卡車、三角錐與斑馬線；需 ROAD 影像與相機校正，可能漏判或誤判，僅供顯示。
- 首次啟用需下載辨識套件及模型；背景辨識可用 `Disable-Mac-Vision-Autostart.command` 停止。完整移除請退出 Jetlink 後執行 `bash MacVision/Start-Mac-Vision.command --remove`。
- [完整 Mac Vision 操作指南](MacVision/README.md) · [Carrot Bridge 導航／速限／測速來源](https://github.com/FANHAOHSIANG/Carrot-Bridge/blob/main/docs/HUD_zh-TW.md)

### 實際 HUD 畫面與燈號動畫

以下為 main 的實際 HUD renderer（固定 Carrot helper `a564ce1d`，套用 Mac Vision 及導航補丁）離線輸出，使用模擬車況。不是 AI 概念圖、也不是實車拍攝。

**煞車燈：** 紅色上排像素與中央高位煞車燈。

![實際 HUD 煞車燈動畫](docs/images/hud/brake.gif)

**煞車＋雙黃燈：** 紅色煞車燈保持亮起，左右琥珀色方向燈同時閃爍。

![實際 HUD 煞車與雙黃燈動畫](docs/images/hud/hazard-brake.gif)

**物件類別圖示：** ROAD 圖示列（以模擬辨識結果呈現，非真實模型推論）。

![實際 HUD ROAD 類別圖示列](docs/images/hud/object-legend.png)

[左／右方向燈與全部實際 HUD 畫面](docs/HUD_GALLERY_zh-TW.md) · [Carrot Bridge 速限、測速與導航畫面](https://github.com/FANHAOHSIANG/Carrot-Bridge/blob/main/docs/HUD_zh-TW.md)

## 高德號誌與測速提醒

退出 Jetlink 與 HUD helper，再執行最新原始碼中的 `Update-HUD-Zh-TW.command`，完成後重新開啟 Jetlink。
全導航與小地圖沿用官方號誌區，有號誌圖片時優先顯示圖片。
駕駛摘要、系統資訊模式可同時顯示兩個提示。三燈與秒數位於車道畫面右上方，測速牌與距離位於其右下方。
車機版依收到的直行燈態亮紅燈或綠燈。綠燈自首次收到起顯示最多三秒。手機版燈色未確認時以三顆暗燈搭配中性秒數顯示。
測速使用既有 SDI 執法速限與距離，收到區間測速時優先顯示區間剩餘距離。過點資料歸零或撤銷時即隱藏提示。
手機版號誌需要 Carrot Bridge wide.71 的倒數輸出。神盾接續在 Carrot Bridge 顯示，手機版測速仍待實測封包。
C4 透過既有的 `carrotNavi` 轉送。Mac 更新會把封包的接收時間換算成 Mac 的時間基準，讓倒數與逾時在兩台設備開機時間不同時仍能正常判斷。C4 本機的手機版倒數顯示使用其配套版本。

CarrotPilot → Mac JetLink → TURZX HUD。這裡管理可閱讀的 HUD 原始碼補丁、Mac 更新腳本與官方更新檢查，不需要另外建立名為 jetlink 的 Fork。

## Mac 外接 HUD 繁中與 P／R 檔畫面更新

適用於已安裝 CarrotMacHUD 的 Jetlink 0.9.0。更新沿用現有的 Jetlink App、模型及 C4 通訊協定。先前已裝繁中版的使用者，請下載這一版再執行一次同名更新檔。

1. C4 的 `test/carrot-wip-upstream-20261104` 在 `10141758` 及 `943db73f` 都具備 Mac P／R 畫面所需的資料。把 C4 的語言設成「繁體中文」。如也使用 C4 直接接的 HUD，該端繁中顯示需要包含 `943db73f` 的版本。
2. 從本頁頂部下載最新版 ZIP 並解壓縮。退出 Jetlink App 及手動啟動的 HUD helper。
3. 在 Mac 的 Terminal 輸入 `bash `（後面留一個空格），把解壓縮後的 `Update-HUD-Zh-TW.command` 拖入視窗，按 Enter。完成後重新開啟原本的 Jetlink App。

- **P 檔駐車**顯示車輛圖、時間、電量、胎壓和本次行程。
- **R 檔倒車**顯示方向盤角度、盲點狀態和 Ioniq 5／EV6 的估算軌跡。請直接確認原廠後方影像及周圍環境。
- 繁中涵蓋駕駛資訊、已支援的狀態和導航文字，以及 ATC／TBT 文字提示。導航來源送來的圖片會照原樣顯示，圖片裡原有的韓中文字會保留。

需要還原時，退出 App 後用同樣的 Terminal 指令，在檔名後加上 ` --rollback`。Mac 駐車畫面目前提供 C4 已轉送的車況與行程資料，尚未顯示 C4 的天氣資訊。

車輛圖使用 CarrotPilot 的 [Ioniq 5／EV6 模型](https://github.com/FANHAOHSIANG/openpilot-carrot/tree/c8454993d2dbebe79010dcea0f3bfc5954f37222/openpilot/selfdrive/carrot/cluster/assets/models)，依 HUD 版面轉成去背點陣圖。Ioniq 5 原模型由 [andikapratamaw](https://sketchfab.com/3d-models/hyundai-ioniq-5-lowpoly-675e78311e8440d88714bd212cb7a8fb) 製作，EV6 原模型由 [Nazh Design](https://sketchfab.com/3d-models/2022-kia-ev6-gt-line-e14126e97cd14ad3a991fd32f5ec878b) 製作，採 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 授權。

## Protocol 3 更新版

- JetLink：`4b747aebad3d8d96ab26d76f1668f2b2ecb1b667`（官方 v0.8.5、Protocol 3；後續固定版本以 versions.json 為準）。
- C4：需更新到包含 `034581414fa57fb20738a47238d1f8b266fa38d3` 的 Carrot。
- Mac 顯示 helper 仍固定於 `a564ce1dc082909b1fdc73b72e64d920336b34d6`；它只是 renderer/USB 顯示執行環境，不是 C4 版本。
- HUD 與 App 自動啟動補丁已移植到 `overlays/protocol3/`，保留原本 v1 的 Protocol 2 補丁供歷史與還原參考。
- 新模型的選擇由 JetLink App 管理。熄火並保持 C4 供電時，選擇相容的模型、按 **Use Model**，等模型準備及 C4 規格驗證完成。C4 不再強制覆蓋為固定 Cinque v2。
- 不會因為發布新模型就自動切換；不是清單中的所有模型都符合 Carrot 的規格。READY 代表準備完成，還須確認外接推論啟用與延遲。
- 實體 Mac/C4/TURZX、真實模型精度、USB 穩定性與持續推論效能仍需停車驗證。

### RL Nav 模型封包支援

更新流程現在會套用 `overlays/protocol3/jetlink-nav-inputs.patch`，在 Mac 的 Swift 與 Python 模型規格加入 stateful 模型的 `nav_map` 和 `navigation`，順序與 carrot-nav 一致。這修正 RL Nav 第一個測試影格回報 `BAD_SHAPE (frame 0)` 的封包長度不符；既有無導航模型的封包保持不變。模型 staging 沿用各端依規格逐欄位填入的流程，不改控制或推論有效性門檻。

退出 Jetlink App 與舊 HUD helper，再執行根目錄 `03-Update.command`。更新使用固定的 Protocol 3 v0.8.5 來源，加上 HUD、自動啟動與導航封包補丁；不更動 C4 或已下載模型。成功後開原本的 App，offroad 選 RL Nav → Use Model，確認 C4 狀態含正確 SHA256，先做離線 Benchmark，再驗證實際影格與延遲。READY 不能代替成功推論或道路驗證。

已新增 Swift 規格回歸測試（舊／新導航向量形狀與 wire order），Mac 更新與 GitHub Actions 都會執行。Linux 環境只驗證補丁、Python 封包布局與一般模型不變；Mac Swift 編譯、CoreML 與 C4 連線仍需 macOS CI／M4 實測。若出現新錯誤請保留完整日誌，不要繞過規格驗證。

### C4 攝影機預覽補丁

新 Carrot 的 `hud_protocol.py` 仍只把 Jetson 的顯示 heartbeat 當成遠端攝影機預覽需求。
若 Mac HUD 需要道路攝影機畫面，尤其是 `ClusterHud=0` 時，請將
`overlays/protocol3/c4-camera-heartbeat.patch` 複製到 C4，再於熄火狀態執行：

```sh
cd /data/openpilot
git apply --check /data/c4-camera-heartbeat.patch
git apply /data/c4-camera-heartbeat.patch
sudo reboot
```

上例假設補丁放在 `/data/c4-camera-heartbeat.patch`。check 失敗時先查看是否已套用或版本改動，不要強行覆蓋。
此補丁只允許 MAC heartbeat，不改推論或控制。Mac 更新腳本不會登入或更新 C4。

## 已裝過 v1：更新 App 與 HUD

1. Windows 或 Mac 都可在本頁選 **Code → Download ZIP**，解壓縮。
2. 在 **Mac** 退出 JetLink，停止舊 `02-Start.command` 視窗中的 helper。
3. 執行根目錄 **03-Update.command**。它會抓本 repository 的 main，再依 versions.json 下載官方固定版本、套用 HUD 和 App 啟動補丁、執行 Swift HUD 測試並编譯。
4. 成功後才替換原本 `~/CarrotMacHUD/jetlink/macos/build/Jetlink.app`，並備份 App/helper。之後直接點修改版 App；保持 **Start server on launch** 開啟。
5. 需要還原時，在退出 App 後執行 **04-Rollback.command**。

更新前先確認 C4 已包含以上 Protocol 3 commit，並保持熄火。保留完整 Xcode、Homebrew 與現有 Python HUD 環境。雲端已用 Xcode 26.6 驗證；若本機出現 Swift typed throws 編譯錯誤，請先更新 Xcode 並選取完整 Xcode 開發目錄。此流程將 Mac App 從 Protocol 2 升級為 Protocol 3，但不更新 C4，不自動更換模型；C4 與 Mac 的實際通訊版本仍須配對。來源與備份會留在 ~/CarrotMacHUD，請管理磁碟空間。

第一次安裝可執行 [v1/01-Install.command](v1/01-Install.command)，再執行根目錄 03-Update.command。
[AppAutostart](AppAutostart) 保留獨立啟動整合補丁；原本 ZIP 也保留。

## 自動同步官方正式版

GitHub Actions 每 6 小時檢查官方最新正式 release（台灣時間約 02:17、08:17、14:17、20:17；排程可能延遲）。

- 先解析 release tag 的固定 commit，再檢查 Protocol 3、套用 HUD／自動啟動補丁、執行 Python 與 Swift 測試、編譯 Mac App 並驗證簽名。
- 全部通過後，直接更新本 repository main 的 versions.json。只更新 JetLink revision／版本，不更換 HUD helper、C4 配對或通訊協定。
- 不相容或編譯失敗時保留現有版本；沒有新版本則跳過 Mac 編譯。驗證期間 main 有其他修改也會延後同步。
- GitHub 同步不會遠端安裝到你的 Mac；要安裝最新通過驗證的版本，退出 App 後執行 **03-Update.command**。

手動檢查：打開 **Actions → Sync official JetLink releases → Run workflow**，選 main：

- `upstream_ref = latest`：立即執行正式版同步流程。
- `upstream_ref = main`、指定 tag 或 commit SHA：只產生測試候選，不自動推送到 main。
- 結果在 workflow Summary 與 compatibility-report artifact；不相容會顯示 **Update blocked; current version retained**。
- **Jetlink-HUD-candidate** artifact 包含 ad hoc 簽名的候選 App，未公證，仍需本機 HUD Python 環境與實機驗證。

若 Actions 尚未允許執行，按 GitHub 顯示的啟用按鈕。同步 job 已設定 contents: write，使用內建 GITHUB_TOKEN，無需 PAT；若 repository 分支規則禁止自動推送，該次同步會失敗並保留原版本。

## 維護方式

每次有新版通過實車測試，將 `stable` 分支更新到已驗證的提交，並在首頁下載入口下方記錄驗證日期與適用版本。下載網址固定使用 `stable.zip`。

Protocol 3 的 HUD 傳輸與 App 啟動補丁在 overlays/protocol3/；
helper 原始碼在 AppAutostart/mac_hud_supervisor.py。官方更新導致衝突時，需要先修補這些差異並更新測試。
這是「官方原始碼＋HUD overlay」流程，保留原始碼歷史與目前安裝，不會強制 reset 你的 Mac checkout。

[Protocol 2 舊版雲端驗證紀錄](https://github.com/FANHAOHSIANG/carrotMAC-HUD/actions/runs/37659804608)：6 項 Python 測試、補丁套用、舊版 2 項 Swift HUD 測試、Apple Silicon App 編譯及 ad hoc 簽名驗證（macOS 26／Xcode 26.6）。C4/TURZX 的新版自動啟動、退出清理與推論延遲仍需本機實測。
授權沿用各 upstream；本 repository 不包含模型權重。

<details>
<summary>原本 Protocol 2 v1 說明（歷史記錄，版本與更新方式以以上為準）</summary>

# carrotMAC-HUD
carrotpilot jetlink&HUD for MAC
CarrotPilot → Mac JetLink → TURZX HUD 移植版 v1
這是可套用的原始碼補丁與安裝工具，已在 Mac/C4/TURZX 實機驗證，不是已簽署的 DMG。安裝時會在你的 Mac 編譯 JetLink。
接線與執行方式
C4 Port 2 → USB 3 資料線 → Mac mini。
TURZX 1CBE:0092 → Mac 的另一個 USB 接口。
修改版 JetLink App 負責大模型推論與接收 HUD；Python helper 負責沿用 Carrot renderer、H.264 編碼及 TURZX 輸出。
C4 與 Mac 之間全部走原本 JetLink USB。導航媒體在 Mac 內使用 127.0.0.1:47741 UDP IPC，不需要 Wi-Fi，也不是 C4 的 JetLink port。
必要條件
Apple Silicon Mac、macOS 15 以上、完整 Xcode（Swift 6.2 或更新）、Homebrew。若 Xcode 第一次開啟要求安裝元件或接受授權，先完成。你的 CarrotPilot 必須有 `carrot_hud_v1` sender。
版本配對非常重要： 本版以提供的 Carrot commit `a564ce1dc082909b1fdc73b72e64d920336b34d6` 與 JetLink `51ffd10825d9704f21293dc51d08244e8af86197` 為基準。兩者都是 protocol 2，已比對 header、message IDs、flags、推論封包 layout 與 USB padding 常數。最新 JetLink main/v0.8.3 是 protocol 3，不能直接拿來配這個 Carrot commit。不要只更改版本數字。
在 Mac 安裝
解壓縮 ZIP，放在 Downloads 或桌面。
先確認 Homebrew 已安裝，Xcode 能正常開啟。
雙擊 `01-Install.command`。它會建立 `~/CarrotMacHUD`，下載上述固定版本、套用補丁、安裝 HUD 依賴、執行 Swift HUD 測試，再編譯 App。下載 ONNX Runtime/Xcode 依賴可能需要較長時間。
如果 macOS 不允許雙擊，開 Terminal 輸入 `bash `（後面留一個空格），把 `01-Install.command` 拖入視窗，再按 Enter。兩個後續 .command 也可用相同方式。
安裝中發生錯誤會停下；不要繼續到啟動步驟。保留 Terminal 錯誤訊息即可定位問題。此環境未跑過 Mac 的 Swift build，因此這一步的通過是使用前必要的驗證。
原始碼放在獨立資料夾，不覆蓋你的其他 checkout 或 Applications 中的舊 App。重跑時只接受指定版本，已套用的補丁會跳過；不會強制 reset 既有改動。
第一次啟動
結束原本下載的 JetLink App，避免同時占用 C4。
雙擊 `02-Start.command`，它會開啟修改版 JetLink App，並在 Terminal 執行 HUD helper。先維持 Mac 登入桌面、電源接妥且不睡眠。
在修改版 App 選用 CoreML/ANE 模式；Carrot 的這個版本只辨識符合 Mac peer 條件的 ORT/CoreML 裝置。等待 C4 大模型模型下載/準備/連線完成。模型選擇與推論流程由原本 CarrotPilot 和 JetLink 管理，本補丁沒有重寫模型。
HUD helper 會等待車輛 onroad 或 `ClusterHudDebug >= 1`，以及 TURZX 接上。熄火且 debug=0 時會結束顯示；需要時 launcher 會重新啟動 helper。`ClusterHud=0` 不會禁止 Mac 上的 HUD。

### Carrot Web 獨立 HUD 控制

配合 C4 Test 端新增設定的版本，停車後可在「設定 → 顯示 → 外接 HUD」分別選擇 C4 直連與 Mac 外接 HUD。Mac 的啟用設定 `ClusterMacHudEnabled`（0 關閉、1 啟用，預設 1）只控制 HUD helper 的顯示，原本點火／除錯條件仍適用。關閉後既有 mode-watch 退出並清理顯示資源，App 的模型推理連線維持原狀；再次啟用時等待 helper 自動開啟。舊 C4 沒有此欄位時沿用原本自動啟動行為。

`ClusterMacHudLanguage` 0 跟隨裝置、1 繁中、2 英文、3 韓文，只控制 Mac 本機渲染文字；C4 已產生的警告原文維持不變。風格 1–7 保留舊值，8–11 分別為原廠高級感、科技感、資訊清楚、綜合版。速度光效、強度及快速加速流光的 0 皆沿用 Mac 本機設定。流光仍只在支援風格、速度光效開啟及低／中強度下作動，既有警告、方向燈、煞車及 P/R 防護條件不變。

Mac 需要最新版 `03-Update.command` 更新顯示 helper 與風格檔案；C4 亦需包含對應設定，舊版本的未支援欄位不會控制 Mac。請於停車狀態完成更新及顯示驗證。
`03-Check.command` 會連續五秒顯示封包新鮮度與 USB 輸出 heartbeat。封包年齡應小於 0.5 秒、output heartbeat 小於 3 秒。
先停車測試：確認速度/ACC/導航資料更新、拔掉 TURZX 後大模型仍正常、停止 helper 後 App 仍正常、重新插入後能恢復。Big Model 連線成功與 HUD 成功是兩個獨立檢查，不可只看綠色圖示。
如果這個基底版本的 App 出現官方更新選項，關閉自動下載/安裝，避免官方 App 替換這個客製 build。
C4 端：道路攝影機 preview 的小補丁
基本速度、ACC、車道、導航狀態與導航媒體 sender 已存在，不需重寫。`a564ce1d` 的道路攝影機 preview 啟動條件卻只認 `jetSON` heartbeat；要讓 Mac HUD 在 `ClusterHud=0` 時也能取得 preview，需套用 `c4-camera-heartbeat.patch`，僅把允許的 host label 加上 `MAC`。
Mac 的 helper 原始碼補丁已包含這一行，但 Mac 的檔案不會自動更新 C4。將單獨的 `c4-camera-heartbeat.patch` 複製到 C4，在 `/data/openpilot` 執行：
```bash
git apply --check /path/to/c4-camera-heartbeat.patch
git apply /path/to/c4-camera-heartbeat.patch
```
`/path/to/` 換成你實際複製的位置。先停車處理，套用後重啟軟體或 C4。若 check 失敗，表示 C4 版本已有變動或已包含修正，應核對原始碼；不要強行覆蓋。這裡沒有遠端登入你的 C4，也沒有幫它刷機或推到 ajouatom 的分支。
本版涵蓋範圍
HELLO 宣告 `carrot_hud_v1`、`carrot_navi_v1`、`carrot_host=mac`。
接收 `0x4000` snapshot 與 `0x4001` 導航碎片，保留 upstream Wire enum。
HUD snapshot 背景驗證/原子替換，最多一個待處理 snapshot，過期資料會丟棄；HUD 處理不回覆額外協定訊息。
Mac 專用 IPC 路徑、跨 Swift/Python 的時鐘換算、導航碎片排序/丟包防護。
Carrot 既有 renderer、USB driver、libx264 H.264、10 FPS 啟動參數、熄火/debug/亮度/版面設定。
真實 USB 輸出 heartbeat 從 helper 回傳給 JetLink，再回 C4。helper 停止後回報會過期。
Mac helper 使用獨立 panel lock；一個 JetLink session 持有 HUD extension。
Mac 溫度讀取/Jetson 過熱門檻沒有移植；本版使用 Carrot 原有 MAC badge，不把 Mac 假裝成 Jetson。也尚未把 helper 嵌入 App bundle；目前用 `02-Start.command` 同時啟動兩者。顯示編碼/render 仍會與推論共用 Mac 資源，是否影響模型延遲需要實機量測，不能保證零影響。
驗證結果與限制
Python 封包、時鐘、導航 IPC/碎片缺失、資料過期、斷線 invalidation、HUD switch/ignition、Mac/Jetson camera heartbeat 等 36 項測試通過。
Carrot helper 全部依賴安裝後的 `--help` import/CLI 載入通過；腳本語法與補丁 whitespace 檢查通過。
两端 protocol 2 常數/message IDs/flags/inference layout 比對通過。
沒有 Mac SDK/Swift 編譯器、實體 C4、Mac mini 或 TURZX 可用；Swift tests 已附上，但未在此執行。Mac 編譯、raylib/OpenGL 顯示、TURZX 的 macOS libusb 權限、真實 H.264 畫面與推論延遲都尚未驗證。
尚未發布成 DMG，也未修改你的 Mac、C4 或遠端 repo。此檔案是完整的移植候選版本，不能當成已完成實機驗收。
移除與復原
退出修改版 App，關閉 HUD Terminal，再開原本的 JetLink 即可回復舊 Mac 端。若 C4 套過小補丁，可在同一個 checkout 用 `git apply --reverse --check` 後再 `git apply --reverse` 復原該補丁。
原始碼基準
https://github.com/ajouatom/openpilot/commit/a564ce1dc082909b1fdc73b72e64d920336b34d6
https://github.com/zoompilot/jetlink/commit/51ffd10825d9704f21293dc51d08244e8af86197
補丁套用後的原始碼仍依各 upstream 專案的授權；安裝工具沒有攜帶模型權重。

</details>


## 科技 AR 定速光流（審查候選）

原有 Mac 速度光效開啟、低／中強度即允許一般速度光流；快速流光必須達到原門檻才取代它。不修改加速度門檻、JetLink 推理或原生警告。新共用光流需要新鮮有效車況、D 檔、3D 版面且無煞車／警告／方向燈等抑制條件。保留兩款快速流光及其他主題；本輪主打科技 AR。未經完整原生輸出與實機驗證不得升級 stable。
