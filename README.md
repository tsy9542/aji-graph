# 味旅 AJI ｜ 世界美食地圖

[支持這個專案](https://sponsor.madebyseren.com/support?project=aji)

[開啟味旅](https://tsy9542.github.io/aji-graph/) · [找地區](https://tsy9542.github.io/aji-graph/#map) · [試看風味關係](https://tsy9542.github.io/aji-graph/#graph) · [雙店比較](https://tsy9542.github.io/aji-graph/#graph/fr-flore/jp-ginza-kimuraya/taste) · [資料維護](tools/MAINTAIN.md) · [安全設計](SECURITY.md)

從一間喜歡的店出發，沿著共同的餐點、用餐情境或距離找下一站。互動方式延續[餘韻](https://tsy9542.github.io/yoin-graph/)的雙起點、偏好標籤與逐條解釋。

## 獨立部署

程式、地圖、店家資料、Rust 採集器與更新工具均位於 [tsy9542/aji-graph](https://github.com/tsy9542/aji-graph) 的根目錄。GitHub Pages 使用 `main` 分支的 `/ (root)`，不需要後端、私人金鑰或跨專案建置。作品集僅用一般超連結展示，部署與資料更新只應寫入此儲存庫。

## 怎麼找到附近感興趣的店

1. 從「找地區」依序選台灣、台北市、大安區、永康街。也可以輸入「大安區 永康街」。只要選到想看的層級就能開始。沒有街道資料的店仍可由縣市、行政區、餐點和店名找到。
2. 按「看這區的關聯」以清單第一家為起點，或按任一家店旁的「看關聯」。點候選店會顯示理由、分項得分、兩家各自的特色與來源。虛線代表僅靠距離或店型補足的候選。分數無法解讀為星等或喜愛機率。
3. 選「相似口味」「附近 3 公里」或指定共同標籤。關係圖可限定剛才的清單、同街、同區、同市、其他國家。加入第二間店會同時顯示兩邊的連線與分數。
4. 開啟店家資訊，查原始資料、一般營業時段、可用電話、地址與交通。Google 地圖、食べログ、愛食記、Naver、OpenRice、Yelp 等提供外部查詢。部分日本店家有食べログ直達頁，其餘多為站內或限定網站搜尋。請核對分店。沒有抓取、重製或混算外站星等與評論。
5. 按「找我附近」才請求一次定位。拒絕定位仍可從地區選單查詢。要清除本次條件，按「清除本次位置與搜尋」或回首頁。開啟線上街區地圖前會詢問是否同意下載圖磚。

## 資料涵蓋

下表為 2026-12-20（台灣時間）第五版的建置結果。即時版本請看網站頁尾「資料更新紀錄」或各區發布清單。

|區域|公開資料|選店|合計|範圍|
|---|---:|---:|---:|---|
|[台灣](data/tw.json)|92,532|22|92,554|22 縣市，367 個鄉鎮市區|
|[日本](data/jp.json)|12,901|8|12,909|72 個搜尋中心|
|[其他國家與地區](data/world.json)|16,867|22|16,889|50 國家與地區，54 個搜尋中心|
|總計|122,300|52|122,352|52 國家與地區|

台灣收錄 27,445 筆開放街圖（OpenStreetMap）、1,910 筆觀光署、63,177 筆 Overture Maps（Meta）及 22 家選店。Overture 之中有 1,217 筆透過[財政部稅籍](tools/taiwan/REGISTRY.md)核對。相較第四版，公開資料新增 1,257 筆、移除 76 筆，另增加 13 家人工選店，合計淨增 1,194 筆。未再收錄的店家可能是來源暫缺或資料衝突，無法據此認定歇業。

台灣共 86,044 筆有地址、71,944 筆有街道、74,578 筆有電話、9,781 筆有時段文字。全台 368 個鄉鎮市區中有 367 個至少收錄一家，尚缺金門縣烏坵鄉。有 5 個鄉鎮市區只收錄一至兩家。這項指標只衡量行政區涵蓋情形，無法估計全台店家收錄比例。時段文字可能含例外或欠缺收店時間。其他國家的搜尋中心依採樣半徑劃分，可能跨行政界。即時圖層可查看更廣的區域，未核對的圖層點位不計入目錄。

### 營業狀態怎麼判讀

- [台灣建置](tools/taiwan/)涵蓋整份區域檔的餐飲點、建物輪廓與關係物件。檢查行政界、重複地址、撤店、施工、限制進入、時間與資料衝突。台灣同步讀取[觀光署餐飲資料](tools/taiwan/TOURISM.md)，排除超過兩年未更新、地址與座標不一致或缺少電話且無明確時段的紀錄。以門牌、電話、店名、座標交叉核對。來源的正常狀態可能是預設值，仍須另行確認。
- [Overture Maps 餐飲點](tools/taiwan/OVERTURE.md)須具門牌、近期來源，以及市話或[稅籍核對](tools/taiwan/REGISTRY.md)，缺乏可判讀時段的店家不標示營業中。月版有效期限為 45 天。手機或電腦可從「資料更新紀錄」展開台灣各縣市的實際收錄數，點選縣市查看店家。
- 兩年內未編輯的台灣地圖紀錄須有可用電話或時段，且編輯距快照不超過五年。這類舊紀錄暫不參與「符合一般時段」篩選。[日本與其他地區](tools/world/)採兩年內的大致範圍，另有品質檢查、分店去重與取樣上限。
- 來源快照、地圖編輯、店家公告與現場營業是不同證據。來源日期超過 30 天、例外規則不明、缺時區或有爭議的資料不推定現在營業。選店查核有獨立日期。查詢店家公開資訊時，地圖紀錄消失或網站暫時無法連線均不足以斷定停業。
- [資料來源憑證](data/tw-sources.json)記錄各份區域檔的日期與 SHA-256。另見[日本](data/jp-sources.json)、[各國](data/world-sources.json)與[選店來源](data/guide.json)。三區按各自更新進度發布。

## 關聯分數怎麼算

[評分程式](engine.mjs)依據店家與料理欄位產生標籤，店名的字面線索另行標記。具體菜色權重 1，品類、菜系與店名線索 0.65，用餐情境 0.45，店型 0.35，服務選項 0。兩家共同詞取較低權重。設定偏好會先篩選，再將符合的共同權重與兩側分母對應項目加倍。

- 加權戴斯相似係數（weighted Dice coefficient）為共同權重乘二，除以兩側權重總和，分母下限 2.2。僅有情境、菜系、品類或店名線索時，相似度上限依序為 35%、45%、65%。沒有菜色、菜系或情境交集時口味為零。
- 以直線距離估算鄰近度 `1 / (1 + 公里數 / 1.5)`。綜合口味與距離各占 68、32 分，附近模式為 24、76 分並限第一起點 3 公里，純口味為 100、0 分。同街與同區只做解釋和篩選。
- 無共同特色時，僅限 3 公里內按距離連線。綜合模式在單一起點只有店型、且無其他適合候選時才可補遠距同型備選，最高 10 分。雙起點以兩側分數的調和平均（harmonic mean）排序，僅保留兩側皆有分數的店。每次保留前五名。
- 例如第二版永康街清單中，思慕昔本館與小茶栽堂永康門市有甜點和台式料理兩個共同線索，直線距離約 59 公尺。綜合分數為口味 18.2 分與距離 30.8 分，合計約 49 分。店名或品類不能證明精確的菜單和口感。

## 資料流與維護

1. 排程在維護端取得 [Geofabrik](https://download.geofabrik.de/) 與 [BBBike](https://download.bbbike.org/osm/bbbike/) 的 OpenStreetMap（OSM）區域檔。台灣另需交通部觀光署的完整 ZIP、財政部 BGMOPEN1.zip 與 Overture 月版相交分區。[Python 工具](tools/maintain.py)處理區域界線、資料正規化及品質篩選。[Rust 採集器](collector/)可直接處理 OSM 擷取與 PBF 匯入，正式整區批次由 Rust 負責驗證、寫入 SQLite、匯出與回讀核對。
2. [差異與發布工具](tools/refresh.py)會跟前次的店家識別碼、城市範圍和來源日期比較。縮減異常、損毀、來源缺失、匯入與回讀不一致都會阻擋更新。無變更時不寫入。保留 Git 歷史以便回查及回復特定批次。
3. GitHub Pages 僅託管靜態檔。每份 `data/{tw,jp,world}.json` 提供欄位順序與 `parts` 清單。依序以 gzip 解開各 `.bin` 的 JSON 陣列，再用 `fields` 對應欄位。可用[讀取器](catalog.mjs)或建立本機 SQLite。新舊快取混用會被 SHA-256 及筆數檢查擋下。
4. 瀏覽器取得相同的三區店家資料，在本機建立[分層地名索引](localities.mjs)並計算推薦，不按定位下載分區。每筆搜尋、距離計算與重新排名都在頁面中處理。只保存使用者主動收藏的店家 ID。外部圖磚、分享與評價入口的資料界線見[安全說明](SECURITY.md)。
5. 定期更新由獨立的排程服務執行，複製此專案不會自動啟動排程。現行規劃採台北時間週日處理台灣、週二處理日本、週四處理其他地區。每次完整重建指定區域並輪查選店。數量可能因停業、資訊異動和品質檢查增減。

## 首頁與載入

地圖與國界預先寫入首頁，選擇器於地圖下方獨立排版。相簿採延遲載入（lazy loading）。瀏覽照片區或開啟有照片的店家時，瀏覽器才下載同一份縮圖包，請求網址不含店家代碼或地區。無法載入時仍可看店名、文字與來源。原始 JPEG 供重建使用，不會由首頁直接下載。

- 更動首頁地圖或按鈕時先修改 `tools/atlas.mjs`，執行 `node tools/atlas.mjs` 重新產生 `index.html` 內的地圖。
- 更動授權照片時先更新 `data/photos.json`，安裝 ImageMagick 7 並執行 `node tools/album.mjs`，以 WebP 建立 `assets/album.json`。變更照片內容時同步調整 `app.mjs` 內的相簿版本。

## 在自己的電腦執行

在本目錄啟動本機伺服器，瀏覽 `http://127.0.0.1:8080/`。需支援 DecompressionStream 和 Web Crypto 的現代瀏覽器。部署時請使用 HTTPS。

```sh
python -m http.server 8080 --bind 127.0.0.1
```

編譯、更新和建立工作副本的詳細流程見[定期更新說明](tools/MAINTAIN.md)。本地資料庫可查詢 `places`、`place_tags`、`city_summary`、`district_summary`、`publication`、`sources`、`parts`。產物只能寫入新的檔案。

```sh
cargo build --release --locked --manifest-path collector/Cargo.toml
python tools/snapshot.py --collector collector/target/release/aji-collector --out ../aji.sqlite
node --test tests/*.test.mjs
cargo test --locked --manifest-path collector/Cargo.toml
python -m unittest discover -s tools
python -m unittest discover -s tools/taiwan
python -m unittest discover -s tools/world
python -m unittest discover -s tools/osm
```

安裝 Playwright 與 Chromium 後執行 `python tests/browser.py`，可檢查手機、桌面、網路中斷、位置遭拒、重新整理與記錄清除。

## 授權

- 財政部財政資訊中心（2026）[全國營業（稅籍）登記資料集](https://data.gov.tw/dataset/9400)，依[政府資料開放授權條款第 1 版](https://data.gov.tw/license)整理比對。
- © Overture Maps Foundation · Meta，[Places](https://docs.overturemaps.org/guides/places/)。[CDLA Permissive 2.0 完整授權](assets/CDLA-Permissive-2.0.txt)。
- 交通部觀光署（2026），[餐飲 - 觀光資訊資料庫](https://data.gov.tw/dataset/7779)，觀光資料標準 V2.1。資料依[政府資料開放授權條款第 1 版（Open Government Data License）](https://data.gov.tw/license)公開，使用者遵守條款後得利用。已篩選、整理與去重。
- 店家地圖資料與相關座標 © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)，衍生資料庫依 [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 提供。可依各區清單讀取本目錄 data/ 中的壓縮分檔。地圖參照 [OSM 圖磚政策](https://operations.osmfoundation.org/policies/tiles/)、[OpenFreeMap](https://openfreemap.org/)、[OpenMapTiles](https://openmaptiles.org/)。
- [GeoNames](https://download.geonames.org/export/dump/) cities15000 與 countryInfo 依 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用，重排、取代部分城市名稱並簡化欄位。首頁國界為 [Natural Earth](https://www.naturalearthdata.com/) 1:110m 公共領域地理資料的簡化投影。首頁跨國虛線示意探索方向，與兩店實際評分分開。
- Wikimedia Commons 八張原站 JPEG 縮圖以[逐張列明的授權](data/photos.json)提供。保留檔案、作者、標題、原始頁面與授權。網站使用等比例縮小與轉檔的 WebP 版本。
- 套件與字型授權見 assets 目錄的 LICENSE 檔。包含 Leaflet 1.9.4、Lucide 0.468.0、向量圖磚解析器、源泉圓體月 TW 2.100、Bebas Neue 和 Noto Serif CJK TC 字型子集。以上素材各自保留原授權。

