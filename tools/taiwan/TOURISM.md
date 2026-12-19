# 台灣觀光餐飲補充資料

## 來源與授權

交通部觀光署（2026），[餐飲 - 觀光資訊資料庫](https://data.gov.tw/dataset/7779)，觀光資料標準 V2.1。資料依[政府資料開放授權條款第 1 版（Open Government Data License）](https://data.gov.tw/license)公開，使用者遵守條款後得利用。網站篩選、正規化及去除重複資料，保留來源與紀錄日期。每次出版請使用當期資料的年份並保留顯名聲明。

行政區界與重複比對採用 © [OpenStreetMap 貢獻者](https://www.openstreetmap.org/copyright)的資料，適用[開放資料庫授權條款（ODbL 1.0）](https://opendatacommons.org/licenses/odbl/1-0/)。補充清單僅輸出觀光署資料經清理後的欄位。行政區檢核排除有疑義的座標，不會用另一筆資料的地址或聯絡電話補值。

## 重建

使用與台灣 OSM 匯入器相同的 Python 環境。從專案根目錄執行下列指令，將 PBF 路徑替換為近期台灣地圖快照。輸出目錄須與 OSM 匯入目錄分開。

```sh
python -m unittest discover -s tools/taiwan
python tools/taiwan/restaurant.py --pbf /tmp/Taiwan.osm.pbf \
    --guide data/guide.json --hold data/hold.json --output /tmp/tw-tourism
```

預設從觀光署[繁中壓縮檔](https://media.taiwan.net.tw/XMLReleaseAll_public/v2.0/Zh_tw/Restaurant-json.zip)下載。傳入 `--feed /tmp/Restaurant-json.zip` 可重用近日下載檔。兩種方式均檢查來源快照時間。下載只接受固定 HTTPS 位址，拒絕重新導向。壓縮檔上限 8 MB，僅讀取指定的 `RestaurantList.json`，解壓後上限 32 MB，不將封裝路徑寫入磁碟。

已有台灣圖資與 OSM 名單的更新程序可直接呼叫 `restaurant.extract(restaurant.download(path), areas, rows, osm["places"], osm["closed"], guide, hold)`。其中 `path=None` 表示重新下載，`areas`、`rows` 取自 `source.read_pbf`，`guide` 與 `hold` 為已解析的 JSON 陣列。

## 審查原則

- 依[觀光資料標準 V2.1](https://media.taiwan.net.tw/Upload/觀光資料標準V2.1.pdf)解讀。僅考慮 `ServiceStatus=1`，此值可能由預設值產生，所有店家仍標記為待確認。永久或暫時停業、非營運時段、狀態不詳，以及文字指出停業、整修、搬遷等情形均排除。
- 來源標示每日更新。快照超過七天或時間在未來即停止匯入。來源快照日期 `checked` 與個別紀錄更新日 `edited` 使用 UTC，兩者都不能當作電話實查或店家即時回報。排除紀錄晚於快照或相距超過 730 天者。
- 檢查名稱、餐飲類別、地址，要求經緯度唯一落在來源填報的同一縣市及鄉鎮市區，排除共用座標卻有多個地址者。至少需有通過格式檢查的電話或明確的每日、完整一週時段。無可靠電話時還要有明確門牌。電話尚未實際撥打驗證，標準週表不反映節日或臨時店休。
- 時段接受逐日明列、跨週的連續星期、每天多時段，以及「10:00–18:00，週一公休」等明列固定週休的格式。單獨的時間區間、缺日、衝突、重疊、限量供應、假日例外及不定期公休等文字保留未知。疑似只開放會員或住客的店家先排除。註明需預約的店家加上提醒，並留空一般時段。
- 料理代碼只有地方特產、伴手禮或未分類時，需有明確餐飲店名線索。少數名稱不明者須有可用電話，並在原始介紹中找到多項餐飲線索。介紹僅用來檢查餐飲性質，不直接匯出或推論菜單。
- 依正規化店名、電話、門牌和鄰近座標比對人工名單、OSM 店家、停用候選，以及本次補充資料。已存在的店家以原紀錄為準，電話共用、同址多店與分店名稱類似可能導致漏收。有停業爭議的既有店家須人工覆核。
- 類別與標籤由料理代碼與名稱整理，不代表評論、評分、認證或過敏原安全保證。不匯出介紹文字、圖片、外部訂位網址與未驗證的商家連結。

## 輸出

| 檔案 | 用途 |
| --- | --- |
| `places.json` | 通過篩選的補充清單，識別碼格式為 `tw-tour-機關碼-序號`，英文字母轉小寫。 |
| `report.json` | 下載網址、UTC 時間、SHA-256、來源服務狀態、分縣市筆數、欄位覆蓋與逐筆主要排除原因。 |
| `closed.json` | 觀光署標記永久、暫時停業或店名帶有停用資訊的補充識別碼，供維護比對。 |
| `conflicts.json` | 與停用候選同電話或近距離同名的既有店家識別碼，供維護者覆核。舊紀錄或共用電話可能誤判，不宜據此直接宣稱歇業。 |
