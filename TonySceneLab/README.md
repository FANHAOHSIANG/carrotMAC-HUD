# Tony External HUD Lab（隔離測試）
以現有 MacHUD main 為底，新增獨立瀏覽器顯示視窗，不替換原生 HUD、不修改 Jetlink 模型或任何控車服務。

## 停車／離線測試
在本資料夾執行 `python3 scene_lab.py --replay demo.json`，Mac Safari 開啟 http://127.0.0.1:8769，將視窗移到外接 HUD，再按全螢幕。demo.json 為合成資料，只驗證顯示形狀與分類，不能當成模型測試。
執行 `python3 -m unittest -v test_scene_lab.py` 測試封包與過期清除。

## 即時唯讀研究
`python3 scene_lab.py` 讀取 MacHUD 現有 snapshot.packet。需配套 C4 測試分支 test/tony-external-hud-20261130 並有新版 Tony 原生 scene 資料來源。C4 匯出預設關閉，未提供資料時只顯示等待。已有窄／廣角 JPEG 可顯示縮圖。
C4 配套以 Tony 純鏡像 75bde019 為底，該鏡像仍僅有 ROAD EfficientDet；上游 6c311cb8 的雙鏡頭 YOLOX、van、Occupancy 尚未同步至該基底。不能以合成或舊資料宣稱雙鏡頭／模型已運作。後續應在可重現的停車錄影回放中接入新版來源、比較 YOLO11n/s 與 YOLOX Nano/S、量測 M4 CPU/Core ML，並檢查 Jetlink 主模型延遲。不應直接替換車輛控制輸入。

顯示器目前用距離格線與簡化立體車身，並非原生 HUD 的實際車道幾何或 IONIQ5 車模。方向箭頭表示來源提供的估計移動方向，不等同車頭方向。原生 HUD 保持不變。
