"""財政部在籍資料只供核對，絕不以登記地址單獨建立地圖點。"""
import csv
import datetime as dt
import hashlib
import io
import re
import unicodedata
import urllib.request
import zipfile

URL = "https://eip.fia.gov.tw/data/BGMOPEN1.zip"
DATASET = "https://data.gov.tw/dataset/9400"
LIMIT = 100 * 1024**2
FOOD = {"restaurant", "fast_food", "deli", "cafe", "pastry", "ice_cream"}
DRINK = {"tea", "bubble_tea", "juice_bar", "cafe", "ice_cream", "pastry"}
BAKED = {"bakery", "pastry", "chocolate", "confectionery"}
CODES = {
    **dict.fromkeys(("561111","561112","561113","561114","561115","561200"), FOOD),
    **dict.fromkeys(("563111","563112","563115","563199","563200"), DRINK),
    "563114": {"bar", "pub", "biergarten"},
    "472922": BAKED, "472921": BAKED,
}
HEADER = "營業地址,統一編號,總機構統一編號,營業人名稱,資本額,設立日期,組織別名稱,使用統一發票,行業代號,名稱,行業代號1,名稱1,行業代號2,名稱2,行業代號3,名稱3".split(",")


def text(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value).casefold()).translate(
        str.maketrans("臺裏鷄餠麪", "台裡雞餅麵"))


def door(address):
    # 只有路街明確才移除里鄰。保留巷、弄、之號及非一樓樓層。
    raw = text(address)
    m = re.fullmatch(r"(.{2}[市縣].{1,4}?[區鄉鎮市])(.+)", raw)
    if not m:
        return ""
    local = re.sub(r"^.{1,5}?[里村](?:\d+鄰)?(?=.+(?:街|路|大道))", "", m[2])
    local = re.sub(r"^\d+鄰", "", local)
    local = re.sub(r"(?<=[村里])\d+鄰", "", local)
    local = re.sub(r"([路街段巷弄])([0-9]+(?:[-之][0-9]+)?)$", r"\1\2號", local)
    local = re.sub(r"(?<=號)(?:1|一)樓$", "", local)
    local = re.sub(r"(?<=\d)[-－―](?=\d)", "之", local)
    local = re.sub(r"(\d+)號之(\d+)$", r"\1之\2號", local)
    local = re.sub(r"([1-9])段", lambda m: "一二三四五六七八九"[int(m[1])-1]+"段", local)
    if not re.fullmatch(r"[\u3400-\u9fff0-9]{1,36}?\d+(?:之\d+)?號(?:\d+樓(?:之\d+)?)?", local):
        return ""
    return m[1]+local


def matches(index, name, address, kind):
    record = index.get(door(address))
    if not record or kind not in CODES[record[1]]:
        return False
    label = text(name)
    if len(label) < 3 or not re.search(r"[a-z\u3400-\u9fff]", label):
        return False
    # 店名中的空白與分隔符號不改變店家身分，保留分店名稱與數字。
    canonical = lambda s: re.sub(r"[·・.｜|_()－—-]", "", s)
    label, legal = canonical(label), canonical(record[0])
    if len(label) < 3:
        return False
    if legal == label:
        return True
    # 核心名稱須逐字相同，不以編輯距離或局部關鍵字猜測。
    return len(label) >= 3 and legal in {label+s for s in (
        "店", "商行", "商店", "小吃", "小吃部", "小吃店", "飯館", "食堂", "餐飲", "企業社", "工作室", "飲料店", "餐飲店", "早餐店", "麵店", "餐館", "餐廳", "咖啡店", "烘焙坊")}


def add(index, address, name, code):
    if code in CODES and (key := door(address)):
        index[key] = None if key in index else (text(name), code)


class FixedURL(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("不接受稅籍資料重新導向")


def load(path=None):
    if path and path.is_symlink():
        raise ValueError("稅籍檔案不得為符號連結")
    with (path.open("rb") if path else urllib.request.build_opener(FixedURL).open(URL, timeout=120)) as f:
        blob = f.read(LIMIT+1)
    if len(blob) > LIMIT:
        raise ValueError("稅籍 ZIP 過大")
    index = {}
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if z.namelist() != ["BGMOPEN1.csv"] or z.infolist()[0].file_size > 500*1024**2:
            raise ValueError("稅籍 ZIP 內容異常")
        stamp = dt.datetime(*z.infolist()[0].date_time, tzinfo=dt.timezone(dt.timedelta(hours=8))).astimezone(dt.UTC)
        if not 0 <= (dt.datetime.now(dt.UTC)-stamp).total_seconds() <= 7*86400:
            raise ValueError("稅籍來源日期異常")
        with io.TextIOWrapper(z.open("BGMOPEN1.csv"), encoding="utf-8-sig", newline="") as f:
            rows = csv.reader(f, strict=True)
            if next(rows, []) != HEADER:
                raise ValueError("稅籍格式異動")
            count = 0
            for row in rows:
                if len(row) != len(HEADER):
                    raise ValueError("稅籍欄位數目異常")
                count += 1
                add(index, row[0], row[3], row[8])
    if count < 1_000_000 or len(index)<120_000:
        raise ValueError("稅籍紀錄不完整")
    return index, dict(key="Registry", url=URL, timestamp=stamp.isoformat().replace("+00:00","Z"),
                       sha256=hashlib.sha256(blob).hexdigest())
