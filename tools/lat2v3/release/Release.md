**Mac JetLink 0.11.2 離線測試模型**。請在下方 Assets 下載兩個 ZIP。GitHub 自動產生的 Source code 壓縮檔不含模型。

1. 將 `Lat2V3-Mac-1.zip` 與 `Lat2V3-Mac-2.zip` 放在同一個資料夾，保留檔名。可用 `shasum -a 256 -c SHA256SUMS.txt` 核對兩包。
2. 只解壓第一包，執行裡面的 `Assemble.command`。工具會合併兩包並驗證 `Lat2V3-JetLink.onnx` 的 SHA-256。
3. 如需 Tony 原始 R3，合併後再執行 `Restore-R3.command`。需要 Python 3，會在本機還原 `Lat2V3-R3.onnx` 並核對原始指紋。
4. 先拔除 C4，在 Mac JetLink 的 **Models → Add Model File…** 匯入模型。請維持離線，不要切換車機使用的模型。

Linux 已完成模型結構與合成資料的離線比對。Mac M4 的 Core ML、ANE、20 Hz 持續推論及 C4 實車控制均尚未驗證。本包不會更新 HUD 主程式或 C4。

[移植與驗證說明](https://github.com/FANHAOHSIANG/carrotMAC-HUD/blob/72be6959d2992c42d0a7091404661877ad5b8d43/docs/Lat2V3-Mac.md) · [Tony R3](https://github.com/TonyBinheWu/sunnypilot/releases/tag/lat2v-3-gfx1200-r1) · [sunnypilot ETCW](https://huggingface.co/datasets/sunnypilot/sunnypilot_models_v1/tree/e0530d6d123cee62fa08775c698620ba8a72acc3/models/onnx)

完整授權與來源見第一包的 `NOTICE.txt` 和 `licenses/`。

This software is licensed under a custom license requiring permission for use.

This project uses software from Haibin Wen and SUNNYPILOT LLC and is licensed under a custom license requiring permission for use.
