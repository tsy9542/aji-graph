# 味旅的台灣店家目錄

[Geofabrik 台灣區域檔](https://download.geofabrik.de/asia/taiwan.html)提供店家和行政界。資料 © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)。含這些點位的衍生資料庫依 [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 發布。請保留來源與授權連結。此工具不收集評論平台的星等、文字或帳號。

正式更新請從專案根目錄依[維護說明](../MAINTAIN.md)執行 `python tools/maintain.py --scope tw --out ../tw-publish`，同時查核 OSM 與[觀光署餐飲來源](TOURISM.md)。兩者資料以 `combined.py` 交叉檢核後才匯入 Rust 與 SQLite。以下命令僅供獨立檢查 OSM。

## 如何重建

在專案根目錄使用 Python 3.12 和獨立虛擬環境。預留 2 GB 記憶體和 1 GB 暫存空間。將下列命令的輸出放在專案外，先檢查資料再交給 SQLite 匯入程序。

```sh
python -m pip install -r tools/taiwan/requirements.txt
python -m unittest discover -s tools/taiwan
python tools/taiwan/build.py --output ../tw-stage
```

預設從固定的 HTTPS 來源下載最新檔案，只接受同主機轉址，上限 550 MB。以 `--pbf ../Taiwan.osm.pbf` 可改用既有的台灣檔。只接受最近七天的來源時間戳。相同的輸入、相同的套件版本和建置規則會產生相同輸出。

| 輸出檔 | 用途 |
| --- | --- |
| `places.json` | 店家、分店、位置、地址、電話、時間表、標籤及個別 OSM 連結。缺漏文字留空。 |
| `centers.json` | 22 個縣市的地圖起始視角、時區與英文別名。 |
| `closed.json` | 內部複查清單。停業、搬遷、施工、舊用途與現有標記衝突等都可能列入。不得視為已證實歇業。 |
| `report.json` | 來源網址、快照時間、原始檔 SHA-256、各縣市筆數、欄位覆蓋與排除數。 |

## 店家怎麼入選

1. 直接使用節點座標。面狀店家取多邊形內部的一個代表點，可能與入口有距離。依同一份檔案中的行政界多邊形及所屬關係（subarea）辨別同名鄉鎮。若行政界外圈被截斷，如旗津區，僅合併可組出的下轄村里界。未落在唯一行政區、地址與區界有明顯衝突的店家不入選。
2. 僅收有具體名稱和餐飲類別的店家。排除停業或用途衝突、未開幕、季節性、限制進入與待修正地點。保留最近 730 天內編輯的項目。第 731 到 1,825 天的項目須另有可解析的營業時間或通過台灣格式檢查的電話。更久的紀錄一律排除。
3. `checked` 是資料快照日期，`edited` 是該地圖物件的編輯日期。編輯可能只修正座標或拼字。所有收錄店家實際營業狀態均待確認，無法保證臨時店休、額滿、售完或電話仍屬該店。時間欄只保留可解析且在快照後兩週內至少有一段表定時段的資料。解析器無法處理的假日例外留空。
4. 以地址欄位為準，有完整地址時可從中抽出路名，不用最近的路猜測住址。以店型、菜系、店名裡直接出現的品項和明示服務建立中文標籤。標籤只供搜尋，無法代表完整菜單、食安、飲食限制或評價。
5. 同座標、同門牌而店名相衝的項目先留待確認。其餘比較相鄰網格的名稱、距離、電話與門牌，重複點優先保留資訊較完整、較新的紀錄。不同地址的同品牌分店可分開出現。只輸出標準化欄位，不帶入來源中的任意網站網址、備註、信箱或社群帳號。

行政區結構與 22 縣市、368 鄉鎮市區不符，或總量低於 20,000 筆、店家 ID 重複、候選停業名單混入目錄時，重建會中止。各地社群編輯密度不一，沒有店家入選的地區仍可能有餐飲服務。請在發布前查看本次 `report.json`，任何異常都應先檢查來源。

## 台灣攤位與專賣店的判定

- 優先取 `name`、`name:zh-Hant`、`name:zh`、`name:zh-TW`、`name:zh-Hant-TW`。只有 `name:en` 時須另有通過格式檢查的電話，或可解析的時段加路名與門牌。主要名稱不安全或含停業訊息時，不能改用其他名稱。品牌、業主、舊店名與品項都不能補成店名。
- 以 `amenity` 或 `shop` 的明確餐飲用途優先。同時標記多個 `amenity` 時須全部符合餐飲類別。另收[麵食專賣店](https://wiki.openstreetmap.org/wiki/Tag:shop%3Dpasta)，不推定可內用或供應熟麵。排除便利商店、超市及自動販賣機。
- [攤位](https://wiki.openstreetmap.org/wiki/Tag:shop%3Dkiosk)、一般食品店、肉舖和農產商店等須有店名直接點出品項，如飯糰、滷味、豆花或果汁。只有品項或只有 `cuisine` 不收錄。供應原料或器具、批發等名稱另排除。店名線索只用來分類，不能證明今日有貨。
- 單獨標記[糖果甜點作坊](https://wiki.openstreetmap.org/wiki/Tag:craft%3Dconfectionery)或[烘焙作坊](https://wiki.openstreetmap.org/wiki/Tag:craft%3Dbakery)時，還須有可解析的時段、外帶標記或店名明載專賣店等字樣。排除工業生產設施。這些線索無法保證可直接到場購買，出發前請向業者確認。
