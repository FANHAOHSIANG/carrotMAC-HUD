Tony Lat2V-3 R3 • Mac JetLink 0.11.2 離線測試

兩個 ZIP 放在同一個資料夾。解壓縮第一包，執行 Assemble.command 即可還原模型並核對 SHA-256。第二包可保持 ZIP 格式。
本檔為影像輸入已適配 JetLink 的 FP32 運算版。保留 Tony 原本的 512 個 R3 係數。
僅供離線評估。C4 長期 test 尚未收錄此模型，不要用於車輛控制。

先拔除 C4，確認 Mac 上的 JetLink 未連接車機。進入 Models，按 Add Model File…
選取 Lat2V3-JetLink.onnx。只匯入檔案，不要切換車機使用的模型。
如該版介面不支援匯入，請勿替換快取內任何檔案或冒用其他模型名稱。

Jetlink 相容檔共 768835510 位元組，SHA-256 為
eaa9ced0ec733f4cb79b105ff5ac8c02f6fa87d86c5ad69734c36dbc94c76f2c

原始 ONNX 和未適配的 FP32 版指紋不同。兩者的完整重建程式置於
https://github.com/FANHAOHSIANG/carrotMAC-HUD/tree/test/lat2v3-mac-jetlink-20261228/tools/lat2v3

目前只在 Linux 執行 JetLink 建置及離線推論。M4 / Core ML / ANE 的速度、
誤差、USB 和車機連續推論均尚未驗證。另請閱讀 NOTICE.txt 和 licenses。

另外取得 Tony 原始 R3
執行 Assemble.command 後，再執行 Restore-R3.command。需要 Python 3，無需安裝任何套件或連網。
工具將以同一份權重還原 Lat2V3-R3.onnx 並核對 Tony 公布的原始 SHA-256。
原版共 768748863 位元組，SHA-256 為
346bbacddbf466d11821a3c315871ab4b5a62b78791f06690a0f4506705027b2

Mac 若要測試視覺網路與決策網路分開執行，先評估原始 R3。相容版用來對照 FP32 輸出。
兩個檔案的 JetLink 識別碼不同，請分開匯入。不要將測試結果視為實車驗證。
