# Overture Maps 台灣餐飲點位

[Overture Maps Places](https://docs.overturemaps.org/guides/places/) 補充開放街圖與觀光署尚未收錄的餐飲地點。只使用 Meta 為主來源，且全部欄位來源均為 Meta 或 Overture、逐項標示 CDLA-Permissive-2.0 的資料。© Overture Maps Foundation · Meta。散布時請附上[完整授權](../../assets/CDLA-Permissive-2.0.txt)。中文道路索引與行政界使用 © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)，衍生資料庫依 [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 提供。

## 日期與證據

- `checked` 記錄官方月版發行日，`edited` 取主要來源的更新日。兩者都無法證實當天有開店。[信心分數（confidence）](https://docs.overturemaps.org/guides/places/)是地點存在的線索，與網友評價、營業狀態或推薦分數分開處理。
- 只接受無狀態或標為開放的候選。拒絕其餘狀態、停業或搬遷文字、資料衝突、非公開店面、過舊或未來日期。缺少可靠的店家時段時，保留空白，顯示待確認。
- 只取台灣、餐飲分類、落在唯一行政界內、具門牌及區碼相符市話或通過[稅籍核對](REGISTRY.md)的紀錄。來源更新距月版最長 120 天。信心分數至少 0.90，或至少 0.85 且在 60 天內更新並經同批 OSM 道路名稱與位置核對。這些是編目門檻，未用作正確率估計。
- 英文路名須在 120 公尺內找到唯一中英對照，方向、路型與段號均須相符，才加入中文搜尋別名。保留來源門牌，無法對應時不推測路名。
- 優先比對停用清單、精選店家、開放街圖與觀光署資料。排除同電話異址、同址異名、同點異址、已收錄門牌、近距離相似名稱及其他疑義。後續用信心分數、地點識別碼決定固定順序。大型商場、共用電話和無店面攤販可能因此少收。
- 公開識別碼使用 `tw-ov-` 加上全球實體參照系統（Global Entity Reference System, GERS）的識別碼。網站不轉載上游社群連結、信箱、評論或圖片，不將行動電話當作這批點位的聯絡電話。

## 取得與重建

由[區域更新工具](../MAINTAIN.md)執行。`overture_fetch.py` 從[官方目錄](https://stac.overturemaps.org/catalog.json)查詢最新版本，依台灣邊界篩選資料分區。下載上限 512 MiB。僅保留所需列群和檔尾，依伺服器回應驗證範圍、長度、版本與內容摘要。離線重建需要完整下載目錄，稀疏檔案不能當作完整 Parquet 使用。

`data/tw-sources.json` 的 Overture 摘要以各分區來源網址、大小、列群、檔案區間及逐段 SHA-256 組成的規範化證據清單計算。相同版本如有不同摘要，應先確認上游是否重發。下載失敗、版本超過 45 天、格式改變或既有來源不全時，整批不發布，保留舊版日期。

另可用以下指令在專案外保留原始資料供離線重驗，限定在隔離的維護環境執行。

```sh
PYTHONPATH=tools/taiwan python -B -c "import overture_fetch as o; print(o.fetch('../archive/overture')[1])"
```

## 人工核對紀錄

- 來義鄉的孔雀山莊以[屏東縣商業登記資料，第 40 頁](https://serv.gcis.nat.gov.tw/moeadsBF/cmpy/reportAction.do?fileName=376530000Asetup11310.pdf&method=report&reportClass=bmsItem&subPath=11310#page=40)的中文地址為準，另由在籍稅籍資料、地圖門牌與市話核對。登記不代表現場仍對外營業。
- 卓溪鄉的嗡嗡私廚以[花蓮縣政府](https://tribal-tourism.hl.gov.tw/13-16/)公布的門牌為準，參考[教育部數位機會中心](https://itaiwan.moe.gov.tw/sup/local_info.php?id=5069&team=7)的預約資訊。請先聯絡確認位置。

上列兩筆皆以獨立選店收錄，座標使用 Overture，對應識別碼見 `overture.py` 的 `GUIDE_GERS`。重建若發現停用、改名、位置偏移逾 120 公尺或來源缺失，會停止並要求複核。

第五版另核對 11 個 Overture 點位與 2 個莒光鄉 OSM 節點。每家參考的餐飲介紹、公所名錄或商業登記連結可見 `data/guide.json`。新來義聚落與山菜野寮採行政界及在地來源標示的鄉別。地圖仍有疑義的門牌不自動改寫。上述選店保留各自的查核日期，地圖核對不會延長選店的查核日期。
