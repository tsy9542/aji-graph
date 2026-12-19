# 定期更新區域店家

`maintain.py` 一次處理一區，完成資料下載、篩選、Rust 匯入、SQLite 回讀比對和分檔驗證。只會在指定位置建立待發布目錄，不會寫回網站、提交 Git 或修改排程。台灣、日本與其他地區可各自更新。一區失敗不影響另一區。

## 建立執行環境

以下從含 `tools/`、`collector/` 與 `data/` 的網站專案目錄執行。請使用 Python 3.12 以上、附時區資料的作業系統、Rust 與系統 C 編譯器。新環境建議預留至少 10 GB 可用磁碟空間。建議分區依序執行，避免同時耗用下載頻寬和記憶體。

```sh
python3 -m venv "$HOME/.venvs/aji"
"$HOME/.venvs/aji/bin/python" -m pip install -r tools/taiwan/requirements.txt
cargo build --release --locked --manifest-path collector/Cargo.toml
```

Windows 或缺少 IANA 時區資料的環境可在虛擬環境內執行 `python -m pip install tzdata`。若只更新日本或其他國家，可改裝 `tools/osm/requirements.txt`。台灣的相依套件已包含這份清單。只使用受信任原始碼編譯的 `aji-collector`。沒有預編譯執行檔時，省略 `--collector` 會以 Cargo.lock 鎖定版本，在暫存目錄執行 release 編譯。

### 缺少 Rust 時

若已有 [rustup](https://rust-lang.github.io/rustup/installation/other.html)，可安裝此次驗證使用的工具鏈，將執行檔路徑提供給維護程式。

```sh
rustup toolchain install 1.100.1 --profile minimal
cargo +1.100.1 build --release --locked --manifest-path collector/Cargo.toml
```

全新的 Linux x86-64 GNU 環境若沒有 rustup，可使用以下獨立安裝方式。這些版本與校驗值來自 [Rust 官方 1.100.1 發行清單](https://static.rust-lang.org/dist/2026-11-27/channel-rust-stable.toml)。使用專屬暫存目錄，檔案全部通過 SHA-256 驗證後才安裝。無需系統管理員權限，不會修改使用者的登入設定。其他作業系統請依 [官方安裝說明](https://rust-lang.org/tools/install/) 取得正確的發行版本。

```sh
set -eu
export AJI_RUST="$(mktemp -d)"
(
  cd "$AJI_RUST"
  for component in rustc cargo rust-std
  do
    file="$component-1.100.1-x86_64-unknown-linux-gnu.tar.xz"
    curl --proto '=https' --tlsv1.2 --fail --show-error --silent --max-time 240 \
      "https://static.rust-lang.org/dist/2026-11-27/$file" --output "$file"
  done
  sha256sum --check - <<'SHA256'
e8e8f0a79da23a7526aea34f2da59e96ea8f51e4ef5e5a3831f71f41e63a495e  rustc-1.100.1-x86_64-unknown-linux-gnu.tar.xz
f0a81f7ea2e3238e85fadb3b9f5bc03111ed368697a04dd350567f6ed836d638  cargo-1.100.1-x86_64-unknown-linux-gnu.tar.xz
27c6ff8ce7d6a968dc98c74e0c214a92a1e7b61d7c2b027189040bc649a4bdc1  rust-std-1.100.1-x86_64-unknown-linux-gnu.tar.xz
SHA256
  for component in rustc cargo rust-std
  do
    stem="$component-1.100.1-x86_64-unknown-linux-gnu"
    tar -xJf "$stem.tar.xz"
    "./$stem/install.sh" --disable-ldconfig --prefix="$AJI_RUST/toolchain"
  done
)
export PATH="$AJI_RUST/toolchain/bin:$PATH"
cargo build --release --locked --manifest-path collector/Cargo.toml
```

## 執行

每次使用全新的輸出目錄。程式預設從專案的 `data/` 取得前版。前版必須包含該區的清單、來源紀錄與全部分檔，首次從舊格式移轉則讀取 `shards.json` 與原有的 JSON 分檔。若在其他目錄檢查舊資料，改用 `--previous /path/to/previous-data`。請保留前版目錄的 `guide.json`，提供人工店家去重所需的資料。

```sh
PY="$HOME/.venvs/aji/bin/python"
BIN="$PWD/collector/target/release/aji-collector"
STAGE="$(mktemp -d)"
"$PY" tools/maintain.py --scope tw    --collector "$BIN" --out "$STAGE/tw"
"$PY" tools/maintain.py --scope jp    --collector "$BIN" --out "$STAGE/jp"
"$PY" tools/maintain.py --scope world --collector "$BIN" --out "$STAGE/world"
```

不帶 `--raw` 會重新從 [Geofabrik](https://download.geofabrik.de/) 或 [BBBike](https://download.bbbike.org/osm/bbbike/) 下載該區的完整來源檔，只接受指定的 HTTPS 主機。台灣另由[觀光署](taiwan/TOURISM.md)下載餐飲 ZIP、從[財政部](taiwan/REGISTRY.md)取得稅籍 ZIP，並依 [Overture 月版清單](taiwan/OVERTURE.md)擷取與台灣相交的餐飲點位。`taiwan/combined.py` 使用同一份台灣區域檔查行政界、店家與雙語路網，四個來源都成功後才產生完整候選名單。交叉比對發現的停用爭議列為暫停顯示。與人工選店衝突時停止該批、交由維護者查證。每次使用獨立的暫存目錄。網路中斷、原始檔不完整或新舊版本衝突時，會停止該批發布。

| 區域 | 離線來源 | 最舊可接受的來源日期 |
| --- | --- | --- |
| `tw` | 同一資料夾的 `Taiwan.osm.pbf`、`Restaurant-json.zip`、`BGMOPEN1.zip` 和 `overture/` 目錄（含 `manifest.json` 及其稀疏分區檔） | OSM、觀光署與稅籍往前 7 天，Overture 月版往前 45 天，均以 UTC 為準 |
| `jp` | `world/regions.tsv` 中第二欄為 JP 的所有第一欄代號，各對應一份 `代號.osm.pbf` | UTC 今日往前 14 天 |
| `world` | 同一清單中扣除 JP、TW 的所有代號及對應檔案 | UTC 今日往前 14 天 |

離線重建範例如下。離線模式不補下載缺檔，仍檢查資料日期。請先備好 Rust 執行檔，或確保已安裝工具鏈且 Cargo 的離線快取完整。

```sh
"$PY" tools/maintain.py --scope tw --raw /archive/Taiwan.osm.pbf \
  --collector "$BIN" --out "$STAGE/tw-replay"
"$PY" tools/maintain.py --scope jp --raw /archive/raw \
  --collector "$BIN" --out "$STAGE/jp-replay"
```

公開的 data/hold.json 只存需排除的 OSM、觀光署或 Overture 店家識別碼陣列，程式預設讀取前版的這份清單。若有額外私下停用項目，請將兩方識別碼合併到專案外的暫存清單，再透過 `--hold` 指定。不可上傳私人名單和審核理由。

## 判讀與發布

標準輸出為單行 JSON，進度與錯誤詳情寫到標準錯誤輸出。參數錯誤會由命令列解析器顯示用法並回傳非零退出碼。後續發布工作須同時檢查退出碼和 `status`。

| 結果 | 如何處理 |
| --- | --- |
| 退出碼 0，`updated` | 核對 `counts` 和最早、最新來源日期後，以單一提交將 `files` 中的同名檔案放入獨立儲存庫 `tsy9542/aji-graph` 的 `data/`。 |
| 退出碼 0，`unchanged` | 所有來源、店家分檔與清單內容相同，略過提交。 |
| 非零退出碼、`failed` 或無有效摘要 | 保留前版，檢查錯誤原因。不得取用未完成的目錄，也不得直接修改快照日期。 |

- `counts` 含總筆數、城市數、新增、異動、移除、缺少時間表等統計。區域或單一來源筆數縮減超過 20%、任一既有 OSM 城市消失、原有 10 筆以上的 OSM 城市剩不到 60%、日期倒退或同一時戳的來源雜湊改變，都會阻擋該批更新。地區清單確實需要移除來源時，應另行人工檢查遷移。
- `removedClosed` 僅表示舊版紀錄被本次停用候選清單排除。未再入選的 `missing` 可能源於標籤變動、排序、配額或地址調整。日本與其他地區以完整新清單替代前版，沒有提供停用清單時無法從消失紀錄推論歇業。所有日期均為來源資料時間，不證明當下仍營業。
- 每區有一份 `<scope>.json` 記錄欄位及各分檔大小、筆數與校驗值。另一份 `<scope>-sources.json` 保存該清單的 SHA-256、來源網址、快照時間戳、原始 PBF 或 ZIP 校驗值及 Overture 下載範圍的證據摘要。所有分檔先經 Rust 和 SQLite 讀回驗證。重跑相同版本只重新計算差異，不會為零差異更新查核日。
- 以同一份前版提交為基準。如果遠端分支已前進，需先確定該區前版與工具未變更，否則以最新版本重跑。發布後再核對公開清單與分檔 SHA-256。如果分檔數減少，只有舊版清單明確列出且新版不再使用的同區檔案才是待清理候選。
- 原始檔、SQLite、工具鏈、暫存檔、Git 憑證與人工停用名單均不得發布。保留 [CDLA 2.0 完整授權](../assets/CDLA-Permissive-2.0.txt)與 Overture Maps Foundation、Meta、財政部財政資訊中心、觀光署的來源標示。公開資料保留 © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) 與 [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 標示。此流程不讀取第三方評論或調整人工店家筆記。

## 選店複核

- 核對店家網站時檢查店名、分店和完整地址。優先查最近公告及最新時刻表。只有能核對的欄位可以改。維護日期不取代上游資料日期。不得僅因頁面能下載而延長時效。
- `data/status.json` 是用店家 ID 作為鍵的公開查核結果。值採 `{"state":"uncertain","date":"YYYY-MM-DD","url":"https://…"}`。限原先已核驗的店家 HTTPS 網站，禁止私人聯絡資料或審查筆記。`uncertain` 保留店家但停用時段推估，`closed`、`temporary` 與 `moved` 從清單與關係圖隱藏。恢復收錄需要重新檢查同一地址與公告。`listed` 只表示在店家官網找到該分店，仍不代表現正營業。
- 原本沒有公告，或僅遇到逾時，請保留原始核對日期與既有狀態。確認移轉舊址時同步核對地圖識別碼。不得將評論服務的查詢結果當成可批次保存的資料集。
- 測試時把候選檔覆蓋到臨時網站副本，只刪同區舊清單有列、這版已未使用的分檔。執行 `node --test tests/*.test.mjs`。若測試未通過，不發布。前端、排程和相關部署權限須分開管理，例行資料更新只允許改動資料檔。


## 台灣地區統計

每次執行 `node --test tests/catalog.test.mjs` 都會從預計發布的資料重算實際可見店家數、已收錄的行政區數、尚無資料的地區（`missing`）和只有 1–2 家的地區（`sparse`）。若有新缺口，優先檢查是否源於停業、行政區改名、來源缺漏或重複資料等因素。行政區名單由 2026-12-18 版 OSM 台灣區界整理，按縣市與鄉鎮市區配對。遇到無法對應的區名時，請核實來源並更新 `catalog.mjs` 的名單再發布，不可歸入附近行政區。
