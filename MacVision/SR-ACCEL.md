# SR127 Mac 雙鏡頭物件辨識

此工具讓 Android SR 顯示 C4 前鏡頭與廣角鏡頭辨識到的行人、自行車、機車、汽車、公車和貨車。Mac 回傳物件框、類別與信心分數。C4 依當下校正資料換算位置。這些結果只供 SR 畫面參考，不會送進車輛控制、JetLink 駕駛模型或外接 HUD。模型可能誤判或漏掉物件。

## 第一次使用

1. 停妥車輛後再設定，先結束導航。請使用已支援 Mac 辨識的 C4 分支及 SR127 或相容版本，Mac 和 C4 要能透過同一個受信任的區域網路互連。USB JetLink 本身不提供這條辨識連線。
2. 請退出 JetLink 和舊 HUD helper，再執行 CarrotMacHUD 根目錄的 `03-Update.command`。它會從 main 安裝 SR 啟動器，工具保存在更新暫存目錄以外。更新本身不會向 C4 要求配對，也不會開啟原先未啟用的 SR 登入服務。若同時執行外接 HUD 的 Mac Vision，兩個程序都會使用 CPU。
3. 在 Finder 按 ⇧⌘G，輸入 `~/CarrotMacHUD`，雙擊 `Start-SR-Acceleration.command`。首次使用請保持網路連線，啟動器會重用 Mac Vision，缺少環境時另建 SR 專用 Python 環境並安裝套件。請在 Mac 終端機輸入 `PAIR`，再輸入 C4 的區網 IPv4 位址。確認 C4 與 Mac 顯示同一組八位數後，才在 C4 允許。Mac 專用配對資料會存入 macOS 鑰匙圈，原本 Android SR 的配對會保留。
4. 在 C4 允許鏡頭辨識，在 SR 選「自動」或「Mac 優先」。維持 Mac 終端機開啟。C4 未啟用鏡頭、SR 在背景或沒有要求辨識時，Mac 會待命。「自動」需要連續 6 組有效雙鏡頭結果才接手，「Mac 優先」需要連續 2 組。請以 SR 畫面的「目前使用 Mac」確認是否接手。旁邊的毫秒數從較早的鏡頭曝光算到 C4 收到並換算完物件位置，未包含車機畫面繪製時間。可先在停妥狀態確認選項，實車測試由乘客觀察畫面。
5. 按 Control-C 停止。下次直接雙擊啟動器即可。位址或配對資料變更時，在終端機執行 `~/CarrotMacHUD/Start-SR-Acceleration.command --pair`。若要清除這台 Mac 的鑰匙圈資料，執行 `~/CarrotMacHUD/Start-SR-Acceleration.command --forget`。這只會清除本機紀錄。

## 選用登入自動啟動

完成首次配對後，先按 Control-C 結束前景辨識。若希望每次登入自動執行，請在終端機執行 `~/CarrotMacHUD/Start-SR-Acceleration.command --enable`。之後執行 03 會重新啟動已啟用的 SR 背景辨識，不用手動開第二個視窗。若使用前景辨識，更新前先停止，更新後重新開啟。

若要停用或重新配對，先執行 `~/CarrotMacHUD/Start-SR-Acceleration.command --disable`。這只影響 SR 物件辨識，保留 Mac 配對與原本 HUD 自啟設定。重新配對後如需登入啟動，請再執行一次 `--enable`。

## 如何判讀

- `idle` 表示 C4 未要求辨識。`warming` 表示正在等候連續有效回覆。`active` 表示 C4 已收到至少 2 組連續有效結果，即使兩張影像都沒有符合條件的物件也能成立。「自動」此時可能仍在等候更多有效結果。
- `busy` 表示資源或駕駛模型狀態不適合額外工作，或有其他 Mac 使用中。`stale` 表示資料過期或無效。`unavailable` 可能表示尚無同步且校正完成的雙鏡頭畫面。此時 SR 會嘗試由 C4 顯示辨識結果，C4 也需要具備鏡頭權限和足夠資源。
- 無法連線時請在停車後核對測試版、區網位址及配對。工具會重試原有加密連線，不會自動重新配對。

## 運作限制

- 雙鏡頭 JPEG 僅經專用加密通道在區網傳輸，工具不記錄影像或框選結果。Mac 同一時間只處理一對影像，逾時丟棄。C4 以原始曝光時間檢查 350 毫秒期限，每秒最多要求四對。此上限與 JetLink 駕駛模型的更新率分開計算。
- Mac 使用低優先權單執行緒 CPU 推論。模型輸入尺寸從 416 開始，若一次解碼加推論超過 200 毫秒，當次執行剩餘期間降為 320。CPU 使用率達 85% 或可用記憶體低於 1 GiB 時暫停要求影像。實際速度會受其他程式和無線網路影響。
- 指定的 YOLO11n SHA-256 為 `0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1`。首次啟動若沒有相符的模型，會從 Ultralytics 的 v8.3.0 發行版取得此指定模型並驗證雜湊，失敗時停止。原有的 Mac Vision 模型會保留。
- 可於本資料夾以 Mac Vision 的 Python 執行 `python -m unittest test_sr_accel -v`。測試使用合成影像，不需要連上車輛。
