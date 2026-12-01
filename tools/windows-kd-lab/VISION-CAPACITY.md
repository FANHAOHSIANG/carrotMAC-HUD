# 第二階段：通用視覺蒸餾與 CUDA 容量

沿用第一階段已建立的 CUDA venv。獨立 CIFAR-10 影像分類資料（不是車輛影像），固定 45,000 訓練／5,000 驗證／10,000 官方測試樣本、相同學生初始化和批次順序。教師、一般學生、兩個蒸餾組（T=2 alpha=.25；T=4 alpha=.5）各 8 epochs，依驗證集選擇蒸餾候選。記錄測試準確率、單張及 batch32 延遲、訓練時間和 CUDA 峰值配置。兩組同時改變 T 和 alpha，因此不能獨立歸因。單 seed，不是統計顯著性證明。

訓練完成後，使用隨機輸入的獨立 FP32 dense 網路測試 25/50/100/250/500M 近似參數規模，AdamW 三步；先按 CUDA 可用記憶體及保守預算跳過不足者，記錄 OOM／失敗／跳過，不强制配置。這不是 VLM 訓練上限、也不是 Lat2V 蒸餾。沒有車輛資料或接口，不匯出駕駛權重。關閉不必要的大型程式可增加可用 VRAM，但工具不會替你終止任何程式。

PowerShell 執行：Set-ExecutionPolicy -Scope Process Bypass -Force；.\\Run-Vision-Capacity.ps1（文件中的路徑請使用單一反斜線）。中斷後使用相同 Epochs/Batch 加 -Resume，從已完成 epoch 續跑。新結果在 vision-results/vision-capacity-summary.json，原 results 不變。不自動上傳資料或權重。第一次需下載 CIFAR10，尚未在實體 RTX4060 實測。
