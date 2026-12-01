# 雙機 NAS 離線研究證據交換

此工具只交換既有 Mac 權重盤點及 Windows 通用容量 JSON，無須重跑模型。兩邊可同時執行，分角色目錄寫入，使用 SHA256 與原子置換，保留舊的內容定址報告。latest.json 為該角色最近一次發布。狀態檢查不會等待另一台或自動執行其他工作。沒有背景服務。兩台必須選擇同一個 NAS 共用資料夾，路徑可因 OS 不同；先在 Finder / 檔案總管確認已掛載、可讀寫。只允許使用現有目錄；程式不會掛載 NAS 或猜測其位址，也不會自動搜尋其他私人檔案。只上傳指定 JSON 至使用者選擇的共用目錄，不上傳至 GitHub。SHA256 僅驗證檔案完整性，不是簽章或來源認證。

Mac：從 Lat2VResearch 根目錄執行 python3 tools/lat2v-student-research/dual_host.py --role mac。
Windows：從 CarrotDistill 根目錄執行 py -3.12 tools/lat2v-student-research/dual_host.py --role windows。
兩端會提示 NAS 路徑。若報告不在預設路徑則提示報告路徑。
重新查詢：上述命令加 --status-only。可直接指定 --share 和 --report 避免提示。
共用資料夾下生成 lat2v-offline-evidence-v1/mac 與 windows；不刪除任何既有報告。請勿同時開啟多個同角色發布程序。
這是已完成實驗的證據協作工具，不是 Lat2V 蒸餾程式，未啟動訓練、沒有學生模型、沒有車輛控制功能。不宣稱兩台電腦已經連上或正在訓練。實際 NAS 測試待使用者執行。
