Android 12 以上的獨立測試版。請下載 **Carrot-Bridge-wide103-SR-TW.apk**，安裝後開啟 **CarrotSR103.0**。使用獨立套件和測試簽章，可保留 wide100，測試時請先關掉其他 Bridge。這個發行版不會更新 Mac HUD 或 C4。

### 先在停車時預覽

- 選「SR 3D → 城市預覽」，使用「換城市」查看台北、新竹市、竹北、台中、台南、高雄和花蓮。道路與建物來自離線圖資，車流、速度和引導均為模擬。
- 「關導航」保留自車、周車與彩虹預測帶。「開導航」疊加藍色路線和轉向提示。可切換深色 HUD。
- 離開模擬後，連到 C4 所在的可信任區域網路，填入 C4 IP。需要支援 compact_state 的 C4 版本。高德車機版須與 Bridge 在同一台 Android 裝置，Bridge 的導航來源選「高德車機版」。
- 實際顯示取決於 C4 傳入的定位、模型預測、雷達目標和導航資料。藍線需通過路名與距離核對，琥珀色虛線表示路網推估。未收到有效預測或目標時不以模擬資料補上。

已完成離線圖資、模擬封包、導航切換與 APK 簽章檢查。尚未以實車、JetLink 或實體 Android 車機驗證，僅供停車測試，請勿依據預覽或推估畫面駕駛。

### 離線圖資

台灣建物圖層共 638,570 個建物量體，涵蓋程度因地區而異。高度含樓層換算及示意值。台北另有道路面和標線等資料。
© [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) · [Geofabrik Taiwan](https://download.geofabrik.de/asia/taiwan.html) · Overture Maps Foundation · 臺北市政府 · [taipei-city-3d](https://github.com/hanku652/taipei-city-3d)
衍生圖資依 [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 提供，解壓 APK 即可取出 assets/sr103.dat、assets/sr103.idx 及格式與來源說明 assets/sr103.txt。
