# 日本及各國店家目錄

資料 © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)。衍生資料庫採 [開放資料庫授權條款（ODbL 1.0）](https://opendatacommons.org/licenses/odbl/1-0/)。每筆地點的 `source` 指向原始節點。地圖和資料下載頁請保留來源、授權與連結。

## 調整收錄範圍

`regions.tsv` 每行依序為來源代號、國家或地區代碼、繁體中文城市名、緯度、經度、半徑（公里）、筆數上限、IANA 時區和搜尋別名。欄位間使用 Tab，別名可含空白。城市代表附近的搜尋範圍，可能跨行政區。重疊範圍的點位歸入同一來源中最近的搜尋中心。表中沒有台灣，台灣採用獨立的行政區界處理流程。

- 日本有 6 個來源涵蓋 72 個搜尋中心。東京取自 [BBBike](https://download.bbbike.org/osm/bbbike/Tokyo/)，北海道、東北、中部、關西和九州取自 [Geofabrik](https://download.geofabrik.de/asia/japan.html)。收錄範圍以各檔實際邊界與搜尋半徑的交集為準。
- 其餘地區有 54 個搜尋中心。香港和澳門使用 [Geofabrik](https://download.geofabrik.de/)，其他來源使用 [BBBike 城市檔案](https://download.bbbike.org/osm/bbbike/)。
- 來源代號由清單限制，不接受任意網址。歸檔時請保留 `snapshots.json`，其中包含各檔網址、來源時間戳、SHA-256 和城市筆數。來源使用滾動更新的網址，要重現同一版，還需要相符的原始檔、程式版本、區域清單及 `data/guide.json`。

## 執行與抽查

從專案根目錄執行，使用 Python 3.11 以上版本和系統時區資料。請使用專案外的新目錄存放原始檔與建置結果。以下指令只產生候選清單，正式發布由 `tools/maintain.py` 另行驗證、比對前版並透過 Rust 與 SQLite 檢查。

```sh
python -m pip install -r tools/osm/requirements.txt
python -B -m unittest discover -s tools/world
python tools/world/rebuild.py --scope jp --raw ../raw --out ../check-jp --fetch
python tools/world/rebuild.py --scope world --raw ../raw --out ../check-world --fetch
```

使用 `--fetch` 會逐檔重新取得指定來源並置換其本機快取。單檔上限 550,000,000 位元組，僅准同主機 HTTPS 重新導向，轉存暫存區後再解析。任一來源缺失、日期異常、檔案不完整、指定城市無資料或節點 ID 重複，整次建置即失敗。不要發布失敗的結果。未傳 `--fetch` 時完全離線，每個檔名為 `<代號>.osm.pbf`，例如 `Tokyo.osm.pbf`。

```sh
python tools/world/rebuild.py --raw ../raw --out ../all
python tools/world/rebuild.py --raw ../raw --out ../check-source --only Tokyo Kansai
python tools/world/rebuild.py --raw ../raw --out ../replay --only Tokyo --replay ../all/snapshots.json
```

`--scope jp` 產生 `jp.json`，`--scope world` 產生其他國家與地區的 `world.json`，預設同時處理兩區。各次執行另寫入 `centers.json` 與 `snapshots.json`。`--only` 只匯出指定來源，適合抽查或更新本機快取。部分結果不能直接覆蓋完整的發布檔。正式發布前須以完整區域重新建置。`--replay` 以舊雜湊驗證歸檔資料，允許回放過期檔案，僅供重現研究。

## 收錄與查核規則

1. 只取具名的開放街圖節點，排除私人、季節性、標示歇業、施工、未開張、待修正或狀態衝突的紀錄。未涵蓋僅以多邊形標示的店家。快照限 14 天內，且節點須於快照前 730 天內編輯過。`checked` 是來源日期，`edited` 是最後編輯日，兩者都無法證明營業中。
2. 有營業時間的節點，須可解析且在快照起 14 天內至少有一段表定營業時段。時間資料有誤即排除。原始資料沒有時間時，需具備地址、合格電話、菜系其中一項，或有一年內的查核日期和額外標籤，匯出 `hours` 為空字串，營業狀態待查。臨時公休或店家搬遷仍需向店家確認。
3. 店家網頁留空，來源只連至固定格式的 OSM 節點。排除控制字元、疑似網址與誤填在地址中的電話。只保留符合國別與格式的公開聯絡電話，排除能辨識為純行動電話、付費專線等類型。部分國家無法從號碼區分市話和行動電話。電話與地址皆可能不完整，無法保證目前持有人。
4. 地址只組合同一節點公開欄位。日本街區以都道府縣、市區、町名、丁目、番地順序組合。沒有街名或行政區資料時省略對應欄位，無反向地理編碼推測。店名有明確分店名時附上分店資料。
5. 比對編輯選店的節點來源和鄰近名稱、電話，並於各城市按標準化店名與電話去重。每個品牌設上限，優先保留多樣店型，再依欄位完整度、更新時間和距離選樣。樣本偏向資料完整和活躍編輯地區，數量不能代表店家實際總數。選樣分數只用於資料整理，不代表店家評價。

此資料流程不複製 Google、食べログ或其他商業平台的星等、網友評論、圖片或帳號資料。

### 逐步擴充

第七欄為初始額度。以各份 PBF 的 UTC 快照日期為準，從 2026-12-18 起每滿七日增加原始額度的 2%，最多累計 50 次，每個搜尋中心上限 8,000 筆。相同來源日期重建的額度相同。此規則只擴大已通過檢查的店家取樣數量，沒有足夠資料時照實收錄，避免為了增加數量而放寬品質門檻。要新增國家、擴大半徑或新增來源，需先檢查搜尋中心、權利與記憶體成本後修改設定。

