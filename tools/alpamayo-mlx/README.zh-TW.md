# Tony Lat2V BF16 / Apple Silicon 離線相容候選

[lat2v-3 R3 與 JetLink 離線比對](LAT2V3.zh-TW.md)另有獨立工具。下文的 BF16 測試數據屬於原版 Alpamayo 2 Edge。

## 滑動視窗快取及推測解碼比較

停車、拔除 C4 USB、退出 JetLink 和 HUD 後，執行 `bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --rolling-audit`。只產生非道路圖樣，不連車、不匯出路徑。沿用原始固定版本的 Lat2V BF16 權重和 MLX。結果寫入 `rolling/rolling-audit.json`。

每顆相機的五張影像取自相對時間 −2000、−1000、−500、−100、0 毫秒。依相機編號和拍攝時間產生圖樣，避免把任意移動一格當作真實時間步進。在理想時間點下，滑動 100、500、1000 毫秒時，與緊鄰上一批 10 張輸入分別重複 2、4、4 張。這是輸入交集，實際快取也可能保留更早批次，需另看 cache_misses。

針對三種步進，各跑無快取、視覺快取、視覺快取加推測解碼三組，每組四次，排除首次，總計 36 次。比較每批輸出的第一個不同 token 位置、64 點座標最大絕對差和旋轉矩陣最大差。若讀不到 token，無法判定完全一致。時間包含輸入處理與取樣，不含讀取相機或車機傳輸。此處只驗證工具、樣本重用及誤差計算，未量得新的 M4 延遲或道路表現。

本分支的啟動器預設嘗試載入 karelnagel 原始合併微調權重，不使用 Safman 基礎 Q4 冒充 Lat2V。固定原始 checkpoint 34c8c070b1557c8df79ebf3688ed0ff840f339a0，排除 AMD cache，MLX strict=True，停用 remote code。採用原作者的 greedy、兩步 Euler、零初始噪聲設定。模型權重與實機推論尚未驗證；若模型配置、權重、processor 或 MLX sanitize 不相容，直接報錯，不降級、不輸出假結果。

使用方式：停車、拔除 C4、退出 HUD/JetLink，再執行 `bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --load-only`。輸入 OFFLINE 後僅下載及嚴格載入權重，不需要任何行車資料，不執行推論。無參數也預設此模式。若有完整本機雙鏡頭 segment（rlog.zst、fcamera.hevc、ecamera.hevc），以資料夾路徑取代 --load-only 可執行離線回放。原始 BF16 權重約 5.3 GB；請保留足夠磁碟及統一記憶體。結果記錄模型 ID、revision、取樣參數、延遲與 Metal 峰值記憶體。原 Q4 baseline 可手動呼叫 replay.py 不加 --lat2v。這不是即時 JetLink 模型，也未啟用控車。

以下為原分支基礎 Q4 文件（啟動器行為以上方新說明為準）：

# Alpamayo 2 Edge MLX：Mac 離線研究候選版

基於既有 CarrotVLA-Jetlink 離線分支，獨立工具不修改正式 Jetlink、HUD 或 C4。禁止在行駛或駕駛輔助啟用時測試；先停車、退出 Jetlink/HUD 並拔除 C4 USB。沒有車輛控制、即時訊息、CAN、USB 發送或控制器介面。

## 第一階段
- 固定 SMJD11/mlx-vla 43893667449fd5cdc621a8c8da3624ce014f202f。
- 使用 Safman 公開 Q4 模型，首次解析並固定 Hugging Face revision；下一次以 --revision 指定 summary.json 所列 SHA。不是 Tony lat2v 微調權重，不宣稱兩者等效。
- 匯出固定 Tony 980a186 的雙鏡頭幾何及測得的兩秒運動歷史，不使用未來資料推論；未來 1.5 秒只在可用時作參考評分。與 Tony 的 learned bicycle history 不完全等同。
- 十張完整雙鏡頭、64 點軌跡、推理文字、p50/p95 延遲、Metal 峰值記憶體及可用的測得軌跡誤差。基線不啟用剪枝或 ANE 近似，不與 N16/RL Nav 同時執行。
- 未驗證 Mac 硬體、實際模型、錄檔 schema 或權重轉換。只用於研究。

## Mac 安裝
在儲存庫根目錄執行（Python 3.12 建議）：

    python3.12 -m venv .venv-alpamayo
    source .venv-alpamayo/bin/activate
    python -m pip install --upgrade pip
    python -m pip install numpy scipy av pycapnp zstandard huggingface_hub
    python -m pip install 'git+https://github.com/SMJD11/mlx-vla.git@43893667449fd5cdc621a8c8da3624ce014f202f'
    python -m unittest discover -s tools/alpamayo-mlx -p 'test_*.py' -v

另外取得固定 Tony 來源（唯讀研究用，非安裝到 C4）：

    git clone --filter=blob:none --no-checkout https://github.com/TonyBinheWu/sunnypilot.git "$HOME/tony-alpamayo-source"
    git -C "$HOME/tony-alpamayo-source" checkout --detach 980a186d4b63d6f0a62ab2b487dbdfe3f2939127
    git -C "$HOME/tony-alpamayo-source" submodule update --init opendbc_repo

若 opendbc_repo 是普通目錄而非 submodule，只須確認 car.capnp 存在。不要執行 Tony 的安裝器。若來源記錄使用不同 schema 或 camera index 不完整，匯出會停止。需要完整本機 C4 segment 資料夾（名稱末尾 --段號），含 rlog.zst、fcamera.hevc、ecamera.hevc；qcamera 不支援。若 clone 檔案過大可使用已有的同一 commit 完整 checkout。

    python tools/alpamayo-mlx/export_segment.py --segment "/path/to/route--13" --tony-root "$HOME/tony-alpamayo-source" --output "$HOME/alpamayo-samples" --max-samples 6
    python tools/alpamayo-mlx/replay.py --offline-bench --samples "$HOME/alpamayo-samples" --output "$HOME/alpamayo-results" --max-samples 6

每次使用新輸出資料夾。results.jsonl 每個樣本一行；summary.json 為效能總結。首次需下載 Q4 權重及依賴。無法找到相容模型、GPU、輸入、歷史或完整影片則報錯，不以 CPU 或假資料取代。輸出只留在本機；不發送行車資料。

## 下一階段
Tony lat2v 使用不同微調 checkpoint 和 AMD 專用 FP8/INT4 cache；不能把 weights.bin 或 gfx1200 圖直接當成 MLX 權重。需從完整原始 safetensors 驗證 config/tokenizer/模型結構後另行轉換；與公開 Q4 在同一批雙鏡頭資料上比較，才評估 Mac 影子觀察。尚未加入即時 HUD 或 Jetlink 同時推論。

來源：
- https://github.com/SMJD11/mlx-vla/tree/43893667449fd5cdc621a8c8da3624ce014f202f
- https://huggingface.co/Safman/Alpamayo2-Edge-MLX-q4
- https://github.com/TonyBinheWu/sunnypilot/tree/980a186d4b63d6f0a62ab2b487dbdfe3f2939127/openpilot/selfdrive/alpamayo
- https://huggingface.co/karelnagel/alpamayo2-edge-lat2v/tree/34c8c070b1557c8df79ebf3688ed0ff840f339a0

## 一鍵啟動（候選版）

停車、退出 Jetlink/HUD 並拔除 C4 後，在分支根目錄執行：

    bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command

也可以將完整本機 segment 路徑作為第一個參數。工具建立獨立 venv，執行單元測試、匯出雙鏡頭資料並進行 Q4 推論，結果留在 ~/Library/Application Support/CarrotMacHUD/Alpamayo-MLX-Offline/run.*。未驗證實體 Mac；首次下載模型與來源需要網路。

## 無行車紀錄的第二階段

`bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --synthetic-smoke`：兩次純離線張量/API 推論，使用非道路合成色彩圖樣。只保存輸出形狀、有限值檢查、耗時和 Metal 記憶體，不輸出軌跡數值，不宣稱通過真實駕駛精度或控制測試。停車、拔除 C4 並退出 JetLink/HUD 後執行。

## BF16 / Q8 / Q4 合成輸入離線效能比較

`bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --benchmark-precision`：原始 Lat2V BF16 嚴格載入後，在獨立 Python 程序內進行 Q8/Q4 暫時量化（不儲存、不部署權重），保留視覺塔、投影器及 action in/out 投影原始精度。每種精度測試四次相同非道路色彩圖樣，第一筆為冷啟動，其餘比較暖機 p50/p95、輸入準備及取樣耗時、Metal 峰值、量化耗時、相對 BF16 加速比。停車、拔除 C4、退出 HUD/JetLink。上傳 `precision-summary.json`；若失敗，提供對應 `.log`。未驗證道路精度或實車控制，不提供任何即時車輛介面。

## 分段診斷

`bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --profile-lat2v`。停車、拔除 C4、退出 HUD/JetLink。執行 BF16 非道路合成資料分段計時及相同圖樣的快取探測，輸出 profile/summary.json 與 cache-probe/summary.json。各階段包含同步開銷，decode_plus_expert 包含 expert，不能直接全部相加。重複完全相同影像只用於探測快取是否生效，不代表道路實際吞吐或可安全使用。未實作 Core ML ANE，未改動模型參數或控制程式。

## Prefill 分段比較（非道路離線）

`bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --benchmark-prefill`。比較 BF16 256/512/1024/2048 分段，保持原始取樣策略、影像尺寸、模型權重，不做 token 剪枝。每組獨立程序、一次冷啟動兩次完全相同合成影像快取命中。報告 `prefill-summary.json`，只記錄耗時、記憶體、生成 token 數及輸出雜湊。雜湊相同只證明此次合成輸出的位元一致，雜湊不同不代表道路精度差；不得據此部署。Core ML ANE 尚未移植：固定 mlx-vla 來源提供 external vision encoder hook，但未找到對應完整轉換工具或同一 Lat2V 的 ANE 權重。停車、拔除 C4、退出 JetLink/HUD。

## Core ML 視覺特徵離線可行性探測

`bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --coreml-vision-probe`。停車、拔除 C4、退出 JetLink/HUD。安裝 PyTorch 2.7.0/Core ML Tools 9.0 至既有研究 venv，從固定 Lat2V 原始權重重建固定單張 patch grid 的 SigLIP2 視覺塔與 projector。只用非道路合成色彩圖樣，測量 MLX 與 Core ML FP16 的單張特徵延遲及 RMSE/relative L2/cosine；CPU_AND_NE 允許 CPU fallback，不證明 ANE 實際執行。報告 `coreml/coreml-vision-summary.json` 及 `coreml.log`。轉換和實機尚未驗證，可能因算子、記憶體或數值精度失敗。沒有保存可部署模型、沒有把 Core ML 特徵接入下游軌跡推論或 JetLink，無實車用途。

## Core ML / MLX 合成輸出 A/B

`bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --coreml-output-ab`。停車、拔除 C4、退出 JetLink/HUD。原始 BF16 權重、相同取樣策略、兩組非道路圖樣，逐次比較 MLX 與暫時 Core ML FP16 特徵對離線輸出的聚合誤差及耗時，不保存軌跡、權重或可部署模型。Core ML Compute Plan 記錄預計裝置及可用裝置，並非實際 ANE 執行追蹤。任何不支援的 grid 直接失敗，不回退。報告 coreml/coreml-vision-summary.json 和 coreml-ab.log。未驗證實車精度、未做即時整合。

## 合成影像快取與獨立硬體負載重疊測試

`bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --coreml-overlap-probe`：停車、拔除 C4、退出 JetLink/HUD。四組固定十張非道路合成圖樣，每輪移動舊影像並加入兩張變化影像，以 patch 內容雜湊及 grid 作為快取鍵，比較命中數、特徵誤差及耗時。另比較 Core ML 兩張圖樣與 MLX 已備妥特徵的獨立合成推論工作負載，依序與重疊各三輪；不代表即時管線吞吐，也不證明實際 ANE 執行。無車輛介面、不保存模型或軌跡。提供 coreml-overlap.log 或 coreml/coreml-vision-summary.json。未在 M4 實測。

## 語言模型獨立算子診斷

`bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --language-operator-probe`：停車、拔除 C4、退出 HUD/JetLink。僅以隨機張量測量第一層 RMSNorm、無 KV cache 的 causal attention、MLP、完整單層耗時（128/512/1024 tokens），另用獨立陣列運算估計有效讀寫吞吐。嘗試將獨立 MLP 轉為 Core ML FP16，比較特徵誤差及 CPU_AND_NE 耗時。這不是完整 Prefill 量測，不能外推即時駕駛效能；不改動原模型、不保存模型、無軌跡推論、無即時介面。報告 language/language-probe-summary.json 或 language-probe.log。尚未在 M4 實測。

## 一次完成離線研究總驗證

`bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --final-audit`：完整 28 層語言模型獨立隨機張量診斷、Core ML/MLX 合成 A/B、滾動快取與獨立負載重疊、固定 Tony 原始來源基準，彙整 `audit/final-audit.json`。可在命令後附加已下載完整本機 segment 路徑，額外執行既有離線回放；未提供或缺少影片即標記未執行，不以合成資料代替。停車、拔除 C4、退出 HUD/JetLink。此程序不含車輛控制或即時介面；研究結果不等同道路安全驗證。未在 M4 實測。

## Metal 通用算術微基準（非模型）

`bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --metal-arithmetic-probe`：以固定種子隨機矩陣比較 BF16、FP16、affine INT8/INT4、MXFP8、MXFP4，以及 eager、MLX compile 和自訂 Metal ReLU²。報告冷啟動、暖機 p50/p95、相對 L2/最大誤差、壓縮權重大小及不支援項目。MXFP8 格式成功不證明原生 FP8 硬體運算，也不是 Tony AMD 數值配方。未載入或改動模型、未匯出算子、不接車輛。結果 `metal/metal-arithmetic-summary.json`，失敗時提供 `metal-arithmetic.log`。未在 M4 實測。停車、拔除 C4、退出 JetLink/HUD。

## 一次完成獨立語言網路混合精度與融合算子診斷

`bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --mixed-language-audit`。停車、拔除 C4、退出 JetLink/HUD。固定 Lat2V 原始權重、隨機 hidden states，比較完整 28 層語言網路的原始 BF16、手動 BF16 參考與 MLX compile ReLU²，分別測量 128/512/1024 token 無快取 prefill。固定 1024 隨機 prefix 的單 token hidden state 診斷另外比較暫時 INT8/INT4 MLP 權重、融合 ReLU²，attention 保持原精度。記錄耗時、隱藏狀態誤差、暫時量化大小及失敗項目；不存權重或 hidden states、不做 token/軌跡生成、不載入道路資料、不更改原模型參數或車輛介面。結果 `mixed-language/mixed-language-summary.json`，錯誤時 `mixed-language.log`。非完整駕駛模型混合推論，未在 M4 實測，真實道路及 JetLink 整合仍未驗證。

## 固定合成資料完整模型 Shadow A/B

`bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --fixed-shadow-audit`。停車、拔除 C4、退出 JetLink/HUD。固定兩組非道路圖樣、原始 BF16 權重及 1024 prefill，依序比較 MLX BF16、Core ML BF16、Core ML 加上 upstream INT8/INT4 shadow decoder。影像特徵準備單獨計時，模型耗時使用已備妥特徵，不含影像編碼或前處理。shadow 量化範圍是 upstream 合格 Linear/Embedding，與之前單獨 MLP 量化不同；未額外覆寫融合算子。報告暖機耗時、聚合數值差異、生成 ID 是否一致、Metal 峰值與失敗項目。無真實資料、無權重或軌跡輸出、無車輛介面，非道路驗證；未在 M4 實測。提供 `coreml/coreml-vision-summary.json`；若失敗另有 `fixed-shadow-audit.log`。

## Prefill 剩餘研究範圍

固定 MLX 來源 `43893667449fd5cdc621a8c8da3624ce014f202f` 的 `alpamayo2_edge.py` 每次 sample_trajectories 都建立 make_prompt_cache；prefix_cache_reserve 只是容量預留，並非跨呼叫重用。原始碼已有 speculative_cot，只有符合 greedy、batch 1、無 padding 條件才使用，且須核對草稿；不能以此保證總耗時改善。不得直接用相同 image token ID 當作影像特徵相同。

`bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --prefix-scope-audit`：固定合成圖樣比較相同輸入、全部影像變更、兩張最新影像變更及導航文字變更的連續相同前綴；同時檢查 token ID、attention mask、embedding 與 M-RoPE position。僅記錄長度及數值相同範圍，無 KV 重用、無軌跡生成、無道路資料或控車接口。報告 `prefix-scope/prefix-scope-summary.json`。此為必要條件診斷，不代表可直接使用快取，未在 M4 實測。先前固定合成 A/B 中 INT4 最快但只減少約 7.9% 的已備妥特徵模型耗時；不能把語言模型局部算子改善視為實車即時效能。

## 最後一輪離線可行性診斷

`bash tools/alpamayo-mlx/Run-Alpamayo-Offline.command --feasibility-closeout`：一次收集合成輸入的前綴一致性（含八張影像人工移動至其他時間槽）、原生 BF16 greedy decode 與 upstream speculative_cot 的相同合成輸入比較。固定原始權重、同一合成資料、相同影像特徵快取設定、1024 prefill；比較暖機耗時、接受草稿數與輸出 SHA256，僅記錄聚合結果。不是實際道路時間序列，未使用跨呼叫語言 KV 快取、不刪減視覺 token、不改推理方式或控車介面。既有 prefill 分段測試不重跑。尚無完整真實雙鏡頭片段，路測離線回放未做。結果 `closeout/feasibility-closeout.json`，錯誤另有各子項 log。未在 M4 實測。
