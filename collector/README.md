# 店家資料採集與審核

在維護者電腦上執行 Rust。把來源檔案匯入 SQLite，審核後按地區匯出 JSON。GitHub Pages 只需讀取審核過的公開資料。資料庫、暫存檔、停用原因、下載紀錄都留在本機。工具不需要金鑰，也不會爬取 Google 或食べログ評論。

## 先離線試跑

安裝 [Rust 穩定版](https://rustup.rs/) 及系統的 C 編譯器。進入本目錄後執行以下命令。初次編譯需連網下載依賴，SQLite 隨程式編譯，不必另裝服務。

```sh
cargo test --locked
cargo build --release --locked
cargo run --release --locked -- curated guide.sqlite ../data/guide.json
cargo run --release --locked -- export guide.sqlite > guide-check.json
```

`export` 以 UTF-8 輸出 JSON，執行摘要送到標準錯誤輸出。Windows 建議用 PowerShell 7.4 以上或 cmd.exe。第一次執行時，若隨附資料已超過 30 天，可能得到空陣列。請用新來源重新核對，保留原始日期。

## 更新區域店家

每個地區輸入國家或地區的兩碼大寫代碼、城市名稱、南西北東四個邊界的十進位經緯度。城市和地區由維護者指定，程式沒有行政區邊界資料。跨界地區須另行確認。採集資料和人工整理資料建議各用一個資料庫，分開授權與發布。

| 命令 | 使用時機 | 更新方式 |
| --- | --- | --- |
| `pbf` | 從 [Geofabrik](https://download.geofabrik.de/) 等取得當期區域檔 | 讀取本機 OSM 二進位檔，更新相同邊界和城市的候選名單 |
| `fetch` | 偶爾查核一個街區 | 從固定的 Overpass 公共服務讀取小範圍資料 |
| `overpass` | 匯入符合相同查詢條件的完整 Overpass JSON | 與 `fetch` 共用區域識別碼 |
| `snapshot` | 匯入已整理的 OSM 店家陣列 | 只新增或更新傳入的 ID |
| `curated` | 匯入已人工核對的名單 | 只新增或更新傳入的 ID |

例如，取得臺灣區域檔後，從本機擷取臺北的一小塊範圍。

```sh
cargo run --release --locked -- pbf osm.sqlite TW 台北 25.02 121.50 25.06 121.56 taiwan-latest.osm.pbf
cargo run --release --locked -- export osm.sqlite TW 台北 > taipei-review.json
```

其他輸入方式如下。依資料來源選一種，並避免讓不同來源反覆更新同一區域。

```sh
cargo run --release --locked -- fetch block.sqlite TW 台北 25.043 121.511 25.048 121.518
cargo run --release --locked -- overpass block.sqlite TW 台北 25.043 121.511 25.048 121.518 block.json
cargo run --release --locked -- snapshot osm.sqlite osm-sample.json
```

同一區域成功重跑完整採集時，從結果消失的項目會停止匯出，保留歷史記錄供查核。若發生 HTTP 錯誤、格式錯誤、回傳空集合或超量，舊版資料保留，程式回傳失敗。請暫停該區的發布，檢查失敗原因與上次來源日期。輸出時先寫新檔，確認退出碼為 0、筆數和地區符合預期，且和既有名單核對過，才替換公開檔案。

**公開 Overpass 僅供少量查核。** 每個資料庫最短間隔 60 秒、每 24 小時最多 20 次，失敗也計入。請共用同一個查核資料庫。遇到 429 或 503 先停止。批次作業改讀區域檔或使用自行維護的資料服務。請勿用連續小範圍查詢拼接全球資料。參考 [Overpass 公共資源說明](https://dev.overpass-api.de/overpass-doc/en/preface/commons.html)。

## 營業狀態與停用

`checked` 在 OSM 資料中表示來源快照日期，`edited` 是單筆物件的最後編輯日期。人工資料的 `checked` 由維護者填入查核日。日期採 UTC 的 YYYY-MM-DD。這些日期都無法保證當下有營業，節慶臨休、最後點餐與臨時搬遷需要查原站、公告或聯絡分店。

- 原始 OSM 採集要求名稱、飲食類別和可辨識的時段字樣。排除已標記撤除、停業、施工、私人、限會員、季節性或未來開業的候選店，並比對部分多語言停業文字。若 PBF 包含上次編輯日，另排除超過 730 天未更新的候選店。這些規則可能漏掉仍營業的店家，也無法涵蓋所有語言和時段格式。
- 整理過的 `snapshot` 和 `curated` 已無原始標籤，維護者需在匯入前完成上述查核。工具會拒絕明確的停業時段值、未來日期、來源與 OSM 物件 ID 不符、同批重複 ID 或時間倒退的更新。
- 不同 ID 的相似店名、重複分店、同址餐廳與攤位須分辨，避免把兩個獨立商戶誤合併。若同店有多個識別碼，分別停用每個識別碼。
- `export` 預設排除快照超過 30 天、已移出名單及人工停用的資料。已發布的靜態檔需重新匯出、審核和部署才會更新。

以下示範如何處理停業疑慮。請換成查核對象的實際 ID。重新匯入不會解除停用。只有重新取得可靠的分店證據後才執行最後一行。

```sh
cargo run --release --locked -- hold osm.sqlite node/123 "分店公告與地圖記載不一致，待確認"
cargo run --release --locked -- export osm.sqlite TW 台北 > taipei-review.json
cargo run --release --locked -- release osm.sqlite node/123
```

## 輸入格式與容量

人工資料與 OSM 快照使用 JSON 陣列。每一筆都要有 `id`、`name`、`country`、`city`、`lat`、`lon`、`kind`、`cuisine`、`address`、`hours`、`phone`、`web`、`tags`、`source`、`checked`。座標為數值，標籤為字串陣列，其餘為字串。無資料的聯絡方式留空。選填 `district`、`street`、`edited`、`note`、`geoSource`、`tabelog`，不接受額外欄位。OSM 的識別碼為 `node/123`、`way/123` 或 `relation/123` 形式，`source` 必須對應同一物件的完整 www.openstreetmap.org HTTPS 網址。

- 每批 JSON 上限 12 MiB、20,000 筆。Overpass 回應若有錯誤備註或超過 3,000 個物件即拒絕，網路查詢每邊最多 0.05 度。
- PBF 每邊最多 1 度，保留最多約 200 萬個區內節點。僅使用有同步時間、節點排在路徑之前的可信任當期區域檔。支援點與所有節點都在界內的路徑。路徑使用外接矩形中心，非入口位置。PBF 關係物件及跨界路徑會略過。
- `venue` 用來源識別碼當主鍵，按城市及日期建索引。每批一次交易，使用參數化查詢。完整區域以來源類別、城市、國家與邊界為單位，重疊區域的相同 ID 只保留最後成功寫入的版本。建議固定劃分、避免重疊。可從 `batch` 查核該次匯入筆數與整個區域未列出筆數。

## 安全與授權

- Rust 只會連線至固定 HTTPS 端點，不追蹤重新導向，不探訪店家填寫的網址。連線逾時 8 秒，整體逾時 50 秒。爬蟲省略未核對的網站連結。匯入的人工連結仍須檢查歸屬，HTTPS 格式無法保證內容可信。前端請以純文字呈現、避免將動態值直接當 HTML。
- 限制本機資料夾權限，不要開放訪客指定來源網址、資料庫或檔案路徑。資料庫未加密。SQLite 使用 [預寫式日誌（WAL）](https://www.sqlite.org/wal.html) 與 [trusted_schema=OFF](https://sqlite.org/pragma.html#pragma_trusted_schema)。請使用本機磁碟，備份時使用 SQLite 備份工具或先關閉所有連線。勿發布資料庫本體、WAL、SHM 或維護者備註。
- OSM 資料標示 © OpenStreetMap contributors。對外發布時保留[資料來源與 ODbL 授權](https://www.openstreetmap.org/copyright)。人工店家筆記與第三方評論分開處理。此工具不儲存第三方星等、評論、照片或使用者身分。

測試可執行 `cargo test --locked` 與 `cargo clippy --locked --all-targets -- -D warnings`。測試不向外部服務發送查詢。
