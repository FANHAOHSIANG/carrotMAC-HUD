# Windows RTX 4060 — 通用知識蒸餾實驗

完全獨立的 MNIST 手寫數字分類研究，**不是 Lat2V 蒸餾**。不讀車輛資料、駕駛模型、攝影機或控制介面。固定 512 寬教師與 64 寬學生，對照一般學生訓練及 soft-target 蒸餾，使用相同初始權重及資料順序、獨立官方測試集。選用小模型先驗證 CUDA 與訓練流程，不能據此推論大型多模態模型可訓練性。

先安裝 Python 3.12 x64、Git、相容的 NVIDIA 驅動。以官方 PyTorch CUDA 12.6 wheel 建立專用 venv，第一次下載 PyTorch 和 MNIST 需網路。沒有 CUDA 就停止，不會默默轉 CPU。

在 PowerShell 進入此資料夾，執行：

`powershell -NoProfile -ExecutionPolicy Bypass -File .\Run-Windows.ps1`

中斷後用同一參數加 `-Resume`，從已完成 epoch 的本機 checkpoint 繼續（僅載入自己產生的檔案）。不是從中斷的 batch 繼續。每個 epoch 記錄 loss、耗時、峰值配置記憶體、nvidia-smi 瞬時取樣（不是整段平均），最後測試準確率及單張同步延遲。回傳 results/summary.json 即可。資料及模型保留本機，不自動上傳。

固定 5 epochs、batch 128；可指定 -Epochs，續跑須使用相同設定。GPU 尚未實測，沒有宣稱加速或準確率結果。若要重新開始，保留原 results 資料夾並改名後再執行。原 Lat2V 分支及 C4 不變。

參考：https://docs.pytorch.org/tutorials/beginner/knowledge_distillation_tutorial.html
