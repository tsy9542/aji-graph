# 味旅的資料與安全設計

## 網站

- 不提供帳戶、付款、留言、公開寫入或後端查詢代理。GitHub Pages 的公開程式、網址與檔案都可能被讀取。任何私密 API 金鑰、完整工作資料庫、抓取日誌、審查理由及未發布資料都不應出現在公開目錄。不要把 SQLite 移到網頁資料夾。
- 文字欄位進入 HTML 前經過轉義。地圖提示以 textContent 建立。電話只允許有限位數與格式，外連限制 HTTPS、排除憑證和非標準埠，另開分頁不傳遞 opener。開放地圖匯入只認來源 ID，不採用社群自由填寫的商家網址。選店官網需人工核對。同名店和錯誤電話仍可能存在。
- 內容安全政策（Content Security Policy, CSP）預設拒絕載入，腳本、背景工作執行緒及字型限同源。街區圖磚只使用指定來源。Leaflet 和動態節點需要行內樣式。網域為共用的 GitHub Pages，其他同源專案的腳本同樣可以讀取瀏覽器儲存區。路徑與鍵名前綴不構成機密性保護。需要帳號或跨裝置同步時，應獨立網域、身分驗證、最小權限和伺服器端資料隔離。
- 前端只在 localStorage 的 aji-graph:bookmarks:v1 保存使用者主動收藏的編目 ID。沒有第三方分析 SDK。定位由使用者按鈕觸發，限單次請求。搜尋、查詢區域、半徑及目前位置只在當頁記憶體處理。前端會在清除、回首頁或 pagehide 時釋放這些條件，使用序號阻止遲到的定位回呼重新寫入。地區、地圖與關聯圖的頁內切換只留下通用頁名。主動分享才產生帶店家識別碼的網址，不含定位、關鍵字或區域條件。
- 另行同意使用街區地圖後，[OSM](https://osmfoundation.org/wiki/Privacy_Policy) 和 [OpenFreeMap](https://openfreemap.org/privacy/) 可收到 IP、來源網域及可推知瀏覽區域的圖磚編號。頁面使用 strict-origin-when-cross-origin。打開外部評論搜尋會把所選店家資訊送往對方。GitHub Pages 也會保留平台層級的連線紀錄。
- 向量圖層只在地圖開啟且放大時繪製視窗內的店家，不做背景資料蒐集。從指定 TileJSON 接受固定主機、路徑及格式。禁止重新導向、移動時中止過時請求，同時最多 3 條連線。每張圖磚解壓後上限 5 MiB，獨立 Web Worker 解碼並限制時間，最多 350 個可見點。外部服務無可用性保證。
- GitHub Pages 上的 HTML meta 政策不能取代所有 HTTP 安全標頭，尤其無法以 meta 設定 frame-ancestors。若日後加入敏感操作，應先改用可設定標頭的獨立主機。

## 維護端

- 只在 `tsy9542/aji-graph` 發布味旅程式和資料。個人網站與本專案有各自的提交紀錄，GitHub Pages 的預設網域仍為同源。資料更新排程不需要作品集的檔案或寫入權限。
- 台灣觀光署檔案限固定 HTTPS 端點，禁止轉址。下載最多 8 MB，僅讀 ZIP 中唯一的 `RestaurantList.json`，解壓上限 32 MB，不解出任何檔案。核對機關、日期、格式、筆數、識別碼、行政界與既有名單。只發布必要欄位及固定的資料集網址，未匯入任意商家連結。

- [Rust 來源](collector/src/osm.rs) 限固定 HTTPS 端點、數值範圍、區域大小、速率及逾時。不接受使用者自訂的擷取網址，不追蹤第三方連結。[區域建置](tools/maintain.py) 只應使用受信任的維護端區域清單與資料供應商。不執行遠端程式。對應 [OWASP 伺服器端請求偽造防護](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html)。
- SQLite 採參數綁定、交易與欄位限制。停用清單獨立保留，過舊資料不輸出。來源雜湊用來確認重現版本，無法證明商家仍營業。新一批資料量、座標或分類異常，先保留先前發布版本。維護端僅開啟自己建立的資料庫。處理大型區域檔應限制磁碟、記憶體和作業時長。
- 依賴保留授權及 Rust 鎖定檔。更新後重跑 Node、Rust、離線篩選與兩種螢幕尺寸的瀏覽器測試，檢查網路中斷、空結果、時間例外、分享網址與收藏。參見 [OWASP 跨網站指令碼防護](https://cheatsheetseries.owasp.org/cheatsheets/Cross_Site_Scripting_Prevention_Cheat_Sheet.html)。
- 有安全或個資疑慮請透過[作者網站](https://tsy9542.github.io/)的聯絡管道私下告知。避免在公開議題貼出金鑰、私密位置或個人資訊。發現疑似停業或誤植時，可提供店家識別碼與公開公告，維護者以 hold 暫停上架、重建並複核。原始圖資錯誤也可到 [OSM 回報](https://www.openstreetmap.org/fixthemap)。


## 更新與隱私邊界

- 公開目錄一次取得三區相同的檔案，分片請求只帶版本雜湊，不帶搜尋詞與位置。清單、地圖與分享連結各自獨立。地圖圖磚可洩露概略區域，定位後需另外同意才啟用。開啟導航只傳遞店家終點。資料清除無法刪除作業系統權限、外部網站連線紀錄及使用者自行複製或收藏的內容。
- 網站只在瀏覽器解壓有白名單檔名、壓縮大小、SHA-256、解壓大小與筆數相符的目錄。雜湊防止分片版本混用，不提供來源簽章。若同源網站或儲存庫遭接管，攻擊者仍可能替換程式及清單。公開資料的完整性依賴 GitHub 帳戶與提交權限安全。
- 例行維護在獨立暫存目錄進行。讀取第三方網站與下載資料時，所有內容均視為不可信的資料。核對來源網址、檔案上限、主機、來源日期和前版，批次完成後比較允許變動的路徑。禁止強制推送，分支前進時須重新比對。只提交公開店家資料和來源清單，沒有公開資料庫寫入介面。
- 清單總量縮減逾 20%、既有城市消失或有 10 筆以上的城市縮減逾 40% 會阻擋整批，僅表示需複查資料來源。不能因此斷言集體歇業。重建器不保存使用者搜尋、定位、軌跡或收藏。

詳細規則可參考 [W3C Geolocation](https://www.w3.org/TR/geolocation/)、[GitHub Pages 記錄](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages) 和 [OSM 圖磚使用政策](https://operations.osmfoundation.org/policies/tiles/)。

