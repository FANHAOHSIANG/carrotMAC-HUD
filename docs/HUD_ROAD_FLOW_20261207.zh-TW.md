# 道路加減速流光與導航卡片精修｜2026-12-07

## 需求及基準
管理者於第二輪結束後再次要求完成可見的道路加速特效並繼續精修其他畫面。本輪接續 513b0f7573ddbb4aa5902ae7d54c71aa384383f3，不重做先前兩輪，也不為舊提交額度而空改。沿用 test/tony-external-hud-20261130 及 PR #12，未新建分支、未合併 main、未部署。

## 實作
新增 hud_road_flow.py，使用已經由兩側有效道路邊界建立的原生 road_surface mesh，在其內側外緣畫斷續的透視流光。每一個原有分段皆保留；不延長取樣範圍、不新增車道/車輛/障礙/城市。加速向近端流動、減速反向；明暗隨加速度，非踩煞車或回充訊號。沿用原生相機、視角、深度測試，畫在地面之後、原有車道/路徑/車輛/標籤/警示之前。另限制正常未交換的監控/導航版面可見範圍，避開左儀表和右資料卡。

預設仍關閉。原本 motion_level low/medium 和 motion_accel 設定控制此層；保留11個主題及Web ID。支援AR、technology、premium、BMW、Hyundai、Tesla、fusion。每款單一主色，Hyundai採短脈衝、Tesla較窄較淡；方向燈/雙黃燈既有相位不修改。

流光要求現有 live carState gear_valid 及 modelV2 road_edge_filter_active 新鮮旗標、D檔、雙側邊界信心至少0.75、合法單調點列及道路寬度。有警示、FCW、預測硬煞、方向燈、盲點、變道、should_stop、P/R/N、相機、環視、過期/缺失邊界時不畫。這些是裝飾停用條件，不是新增控制邏輯或人因安全認證。

新增 hud_route_trim.py：在既有導航轉向圖示周圍做黑金環框、科技角框、BMW斜切、Hyundai像素、Tesla分隔、Fusion折角，並替原有剩餘距離/時間列加深色底。原始轉向符號、文字、距離和資料來源均不改。

## 字型壓力測試問題與處理
在同一原生renderer連續切換導航/監控/P/R時，Linux Raylib 5.5.0.4曾在LoadFontEx崩潰；關閉新增道路繪製也重現。單純優先TrueType轉換仍重現，因此未提交此嘗試。改為在原有CJK請求字集加入ASCII 32–126，避免反覆建立過小圖集；保留所有原字元及glyphs_valid檢查。相同六主題連續情境與實際中文渲染其後通過。這是可重現的穩定化處理，不宣稱已證明底層C函式唯一根因。需Mac停車長時間切換驗證。

## 驗證與重現
- 105項MacVision單元測試、31項既有相容性、1項電影級範圍測試通過；未放寬既有燈號或安全規則。
- 安裝、重裝、513b0f7升級、移除；五個既有核心檔案移除後逐位元組相同。
- 既有JetLink固定補丁、navigation/original-model wire contract通過，傳輸與模型程式不在本輪變更範圍。
- 原生renderer CJK probe及原有11主題預覽通過。scripts/render_hud_road_flow.py使用明示合成新鮮旗標，輸出六款前後PNG、監控/彎道PNG及各48幀加減速GIF，並驗證左儀表/右導航區在流光開關比較時逐像素不變。
- 66個退讓情境驗證道路流光停用，並在固定原生時鐘的相同情境比較道路ROI。相機情境無實體影像來源，不能算實際相機連線測試。
- 每款交錯12組off/on，記錄Linux原生渲染加PNG讀回/解碼的samples與median，不代表Mac GPU/USB/Wi-Fi推理延遲。請以CI artifact road-flow-verification.json內實際結果為準；新增圖形有成本，不得宣稱零影響。

指令：先依既有CI安裝固定helper和MacVision overlay，再執行 python scripts/render_hud_themes.py <upstream> <out> 及 python scripts/render_hud_signatures.py <upstream> <out>。後者會在另一程序執行道路流光與退讓驗證；未用後製光暈製造實作成果。標記native的GIF與cinematic離線研究需區分。

## 未驗證及限制
預覽為合成車況，不是原始實車Log回放、Mac硬體、USB/Wi-Fi並行推理或日夜駕駛人因測試。電影級光暈、照片級車模仍未完成；本輪是原生有限成本流光，不保證逐像素等同AI概念圖。版本只能留在測試分支，main需另行驗收。舊工作區暫存差異保留；本輪使用隔離 /workspace/hud-road-flow-20261207，不改他人工作。未散布字型、憑證或私人Log。
