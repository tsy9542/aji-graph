"""獨立匯入交通部觀光署餐飲資料，與 OSM、人工名單及停用候選交叉檢查。"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import math
import re
import unicodedata
import urllib.request
import zipfile
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

import build as tw
import source

URL = "https://media.taiwan.net.tw/XMLReleaseAll_public/v2.0/Zh_tw/Restaurant-json.zip"
DATASET = "https://data.gov.tw/dataset/7779"
LICENSE = "https://data.gov.tw/license"
MAX_ZIP = 8_000_000
MAX_JSON = 32_000_000
ID = re.compile(r"Restaurant_([A-Za-z0-9]{10})_([A-Za-z0-9]{6})")
# 《觀光資料標準 V2.1》餐飲料理類型代碼。絕不由分類推斷過敏原與宗教認證。
CLASSES = {
    1: "台式料理",
    2: "中式料理",
    3: "港式料理",
    4: "日式料理",
    5: "韓式料理",
    96: "南亞料理",
    97: "東南亞料理",
    98: "歐美料理",
    99: "異國料理",
    100: "夜市小吃",
    101: "甜點冰品",
    102: "麵包糕點",
    103: "飲品",
    104: "酒類",
    105: "燒烤與鐵板燒",
    106: "火鍋",
    107: "海鮮",
    108: "牛排",
    109: "速食",
    110: "連鎖餐飲",
    111: "吃到飽",
    112: "便當與自助餐",
    113: "牛肉麵",
    114: "粥品",
    115: "地方特產",
    116: "伴手禮",
    200: "植物料理",
    201: "蔬食",
}
UNSUITABLE = re.compile(
    r"(?i)社區$|發展協會|別墅|石硯|(?:super)?mart\b|農產$|百貨|度假|合作社|牧場$|運銷|文化村|藝術園區|產銷第|中央廚房|補給站$|"
    "工業|直銷站|超市|鐵鍋|酒廠|農漁產品|展銷中心|生技|文化館|禮盒|木盒|金雞母組|觀光果園|加工室|美食廣場|刺繡|手工皂|香氛|棉襪|襪禮|手作皂|香皂|製皂|工藝|木作|毛巾|香水|家具|傢俱|文創|藝術館|文物館|"
    "機能生活館|床墊|博物館|門神系列|購物中心|百貨公司|家具店|生技館|中心展售站|公有市場|產銷班|"
    "休閒園區|農場體驗|建材|檜木|農會超市|物流中心|觀光工廠|自行車|洗髮精|保養品|飾品|工作坊"
)
FOOD = re.compile(
    "餐|食|麵|飯|圓|粽|茶|飲|咖啡|珈琲|湯|餅|豆|粉|糖|雞|鴨|鵝|肉|蛋|牛|鍋|糕|芋|菓|餃|煎|冰|酒|醬|鮮|炒|烤|炸|燒|羹|粿|奶|菜|點心|甜|麻糬|仙草|魚|水產|鮑|蝦|烘焙|烘培|包子|麥|米香|糰|羔|排骨|小吃|豆腐|魚丸|肉丸|餛飩|愛玉|廚|海產|香腸|羊肉|蚵|涼麵|壽司|果汁|咖哩|湯圓|蜜餞|蜂蜜|乳酪|咖哩|豬腳|果乾|麻糬|coffee|café|cafe|pizza|bakery|steak|pasta|kitchen|dessert|juice|bar\\b|burger",
    re.IGNORECASE,
)
STOPPED = re.compile(
    r"暫停|暫時停|店休中|暫不營業|已撤|已停止|裝修|整修|停業|歇業|收攤了|遷址|搬遷|已搬|結束營業|尚未開幕|永久關閉|暫時關閉|已歇|暫休|已關店|停運|已遷|籌備中|permanently closed|temporarily closed",
    re.IGNORECASE,
)
WEEK = "一二三四五六日"
DAYS = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("觀光署來源意外重新導向")


def download(path=None):
    """固定下載網址。可改用已取得的壓縮檔，不接受使用者提供的任意 URL。"""
    if path is None:
        req = urllib.request.Request(
            URL,
            headers={
                "User-Agent": "AJI-FoodAtlas/1.0 (+https://tsy9542.github.io/aji-graph/)"
            },
        )
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=60) as r:
            blob = r.read(MAX_ZIP + 1)
    else:
        path = Path(path)
        if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_ZIP:
            raise ValueError("來源壓縮檔異常")
        blob = path.read_bytes()
    if not 0 < len(blob) <= MAX_ZIP:
        raise ValueError("來源壓縮檔大小異常")
    return blob


def strict_json(items):
    if len(dict(items)) != len(items):
        raise ValueError("重複 JSON 欄位")
    return dict(items)


def utc(value):
    parsed = dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("時間戳缺少時區")
    return parsed.astimezone(dt.UTC)


def read_feed(blob):
    if not 0 < len(blob) <= MAX_ZIP:
        raise ValueError("壓縮檔大小異常")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if len(z.infolist()) > 32 or z.namelist().count("RestaurantList.json") != 1:
            raise ValueError("非預期封裝")
        item = z.getinfo("RestaurantList.json")
        if item.file_size > MAX_JSON or item.compress_type not in (
            zipfile.ZIP_STORED,
            zipfile.ZIP_DEFLATED,
        ):
            raise ValueError("解壓縮大小或格式異常")
        with z.open(item) as member:
            raw = member.read(MAX_JSON + 1)
        if len(raw) != item.file_size:
            raise ValueError("資料不完整")
    data = json.loads(raw, object_pairs_hook=strict_json)
    snap = utc(data["UpdateTime"])
    if not dt.timedelta(0) <= dt.datetime.now(dt.UTC) - snap <= dt.timedelta(days=7):
        raise ValueError("來源快照早於七天或在未來")
    if data["ProviderID"] != "A15010000H" or data["Language"].lower() != "zh_tw":
        raise ValueError("機關或語言變動")
    records = data["Restaurants"]
    if not 1000 <= len(records) <= 30000 or len(
        {r["RestaurantID"].lower() for r in records}
    ) != len(records):
        raise ValueError("來源規模異常或重複 ID")
    if any(
        not ID.fullmatch(r["RestaurantID"])
        or type(r["ServiceStatus"]) is not int
        or r["ServiceStatus"] not in (0, 1, 2, 3, 9)
        for r in records
    ):
        raise ValueError("餐飲資料編碼或狀態異常")
    for r in records:
        if any(
            type(r[k]) not in (int, float) or not math.isfinite(r[k])
            for k in ("PositionLat", "PositionLon")
        ):
            raise ValueError("座標格式異常")
        if not isinstance(r["CuisineClasses"], list) or not all(
            type(k) is int for k in r["CuisineClasses"]
        ):
            raise ValueError("料理類型異常")
    return snap, records


def ref(r):
    return "tw-tour-" + "-".join(ID.fullmatch(r["RestaurantID"]).groups()).lower()


def plain(text):
    return " ".join(
        unicodedata.normalize("NFKC", text or "")
        .replace("臺", "台")
        .replace("恒春", "恆春")
        .split()
    )


def clean_name(r):
    name = plain(r["RestaurantName"])
    name = re.sub(r"【[^】]{1,6}[市區鎮鄉縣]】$", "", name)
    name = re.sub(r"^.{2,5}[縣市鄉鎮區] */ *", "", name)
    name = re.sub(r"\(獲選參加[0-9]+台灣美食展特色餐廳\)$", "", name)
    return tw.safe(name, 90)


def phone(r):
    for item in r["Telephones"][:3]:
        raw = re.sub(r"[ ()-]", "", plain(item.get("Tel")))
        if re.fullmatch("0[0-9]{8,9}", raw) and not re.search(r"(\d)\1{4}$", raw):
            valid = tw.tw_phone({"phone": raw})
            if valid:
                return valid
    return ""


def hours(raw):
    """僅接受七天明確列出的時段、每日明示時段或 24 小時。未註明日期的文字保持未知。"""
    text = plain(raw).replace("–", "-").replace("~", "-").replace("至", "-")
    if text in ("24小時營業", "每日24小時營業", "24/7", "全天24小時營業"):
        return "24/7"

    def span(s):
        if s in {"休息", "公休", "休息中"}:
            return "off"
        parts = []
        for part in s.split(","):
            result = re.fullmatch(
                r"\s*([0-2]?\d):([0-5]\d)\s*-\s*([0-2]?\d):([0-5]\d)\s*", part
            )
            if not result:
                return ""
            h, m, i, n = map(int, result.groups())
            if (
                len(parts) >= 4
                or h >= 24
                or i > 24
                or (i == 24 and n)
                or (h, m) == (i, n)
            ):
                return ""
            parts.append(f"{h:02}:{m:02}-{i:02}:{n:02}")
        return ",".join(parts)

    if text.startswith("每日"):
        value = span(text[2:].removeprefix("開放").strip())
        return value if value != "off" else ""
    groups = re.split(r"星期([一二三四五六日]):\s*", text)
    if len(groups) != 15 or groups[0] or "".join(groups[1::2]) != WEEK:
        return ""
    values = [span(part.strip()) for part in groups[2::2]]
    if not all(values) or set(values) == {"off"}:
        return ""
    result = []
    start = 0
    for i in range(1, 8):
        if i == 7 or values[i] != values[start]:
            key = DAYS[start] if start == i - 1 else DAYS[start] + "-" + DAYS[i - 1]
            result.append(key + " " + values[start])
            start = i
    return "; ".join(result)


def address(r):
    addr = r["PostalAddress"]
    city, district = plain(addr.get("City")), plain(addr.get("Town"))
    text = plain(addr.get("StreetAddress"))
    if city not in source.CITIES or not re.fullmatch(
        r"[一-龥]{1,8}[市區鄉鎮]", district
    ):
        return city, district, "", ""
    if city in text[:12]:
        text = text[text.find(city) + len(city) :]
    text = text.removeprefix(district).strip()
    text = re.sub(r"號號(?:No)?$", "號", text)
    text = re.sub(r"號\d{3}$", "號", text)
    text = re.sub(r"鄰號(?=\d)", "鄰", text)
    text = re.sub(r"村村", "村", text)
    text = re.sub(r"^([一-龥]{2,4}村)\1", r"\1", text)
    text = re.sub(r"\(google導航[^()]+\)$", "", text, flags=re.IGNORECASE)
    if text.count("(") != text.count(")") or re.search(
        r"號第號|號之\d+號|^\d+(?:-\d+)?號[一-龥]|^[一-龥]{1,5}鄉[^村里]|https?:|@",
        text,
    ):
        return city, district, "", ""
    if (
        city in text
        or district in text
        or re.search(r"[县镇乡区]|寄賣|/|^No\.|^[里村]|^\d+(-\d+)?號?$", text)
    ):
        return city, district, "", ""
    if (
        not tw.safe(text, 90)
        or not re.search(r"\d|號|路|街|巷|大道", text)
        or re.search(r"(?:[市區鄉鎮縣])(?:[一-龥]{1,5})[市區鄉鎮]", text[:7])
    ):
        return city, district, "", ""
    full = city + district + text
    partial = re.sub(r"^[一-龥]{1,5}[村里](?:\d+鄰)?", "", text)
    partial = re.sub(r"^\d+鄰", "", partial)
    m = tw.ROAD.match(partial)
    street = m[1] if m and not re.search("[縣區鎮]", m[1]) else ""
    return city, district, street, full


def labels(name, codes):
    if re.search(r"咖啡|珈琲|coffee|café|cafe", name, re.IGNORECASE):
        kind = "cafe"
    elif re.search("冰淇淋|刨冰|剉冰|雪花冰|冰店|冰舖|冰品", name):
        kind = "ice_cream"
    elif re.search("麵包|烘焙|烘培|餅店|餅舖", name) or 102 in codes:
        kind = "bakery"
    elif re.search("糕點|蛋糕|甜點|豆花|甜湯|麻糬|鳳梨酥", name) or 101 in codes:
        kind = "pastry"
    elif 103 in codes or re.search("茶飲|咖啡|果汁|飲料", name):
        kind = "beverages"
    elif 104 in codes:
        kind = "alcohol"
    elif 109 in codes or 100 in codes:
        kind = "fast_food" if 109 in codes else "deli"
    elif set(codes) <= {115, 116}:
        kind = "deli"
    else:
        kind = "restaurant"
    tags = [CLASSES[k] for k in codes if k in CLASSES]
    _, other = tw.cues({}, kind, name)
    labels = list(dict.fromkeys(other + tags))[:10]
    return kind, ";".join(tags[:6]), labels


def key(s):
    return tw.norm(plain(s).translate(str.maketrans("臺裏鷄餠滷麪", "台裡雞餅魯麵")))


def door(s):
    text = key(s)
    match = re.search(
        r"(.{1,5}?(?:路|街|大道)(?:[一二三四五六七八九十0-9]+段)?(?:\d+巷)?(?:\d+弄)?\d+(?:之\d+)?號)",
        text,
    )
    if match:
        return match[1][-8:]
    return text[-8:] if text.endswith("號") else ""


def telephone(s):
    digits = re.sub(r"\D", "", s)
    if digits.startswith("886"):
        digits = "0" + digits[3:].lstrip("0")
    return digits if len(digits) >= 9 else ""


class Index:
    """電話、同區正規化名稱、局部網格三路比對。歷史停用標記優先處理。"""

    def __init__(self):
        self.grid = defaultdict(list)
        self.tel = defaultdict(list)
        self.names = defaultdict(list)

    def add(self, p, group):
        key_name = key(p["name"])
        if len(key_name) < 2:
            return
        x, y = p["lon"], p["lat"]
        tel = telephone(p["phone"])
        obj = (group, p["id"], key_name, tel, door(p.get("address", "")), x, y)
        self.grid[int(x * 200), int(y * 200)].append(obj)
        if tel:
            self.tel[tel].append(obj)
        if p.get("city"):
            self.names[p["city"], key_name].append(obj)

    def matches(self, p):
        name = key(p["name"])
        tel = telephone(p["phone"])
        where = door(p["address"])
        x, y = p["lon"], p["lat"]
        hits = set()
        for row in self.names.get((p["city"], name), []):
            if abs(x - row[5]) < 0.018 and abs(y - row[6]) < 0.018:
                hits.add((row[0], row[1], "name"))
        if tel:
            for row in self.tel.get(tel, []):
                hits.add((row[0], row[1], "phone"))
        for i in range(int(x * 200) - 1, int(x * 200) + 2):
            for j in range(int(y * 200) - 1, int(y * 200) + 2):
                for group, idx, other, number, addr, a, b in self.grid.get((i, j), ()):
                    d = math.hypot((x - a) * 101000, (y - b) * 111200)
                    if d > 400:
                        continue
                    overlap = min(len(name), len(other)) >= 2 and (
                        name in other or other in name
                    )
                    same_door = (
                        where
                        and addr
                        and len(addr) >= 4
                        and len(where) >= 4
                        and (addr.endswith(where) or where.endswith(addr))
                    )
                    if name == other or overlap and d <= 250:
                        hits.add((group, idx, "name"))
                    elif same_door and d < 120:
                        hits.add((group, idx, "address"))
                    elif d < 125 and not set(name).isdisjoint(other):
                        ratio = SequenceMatcher(None, name, other).ratio()
                        if ratio >= 0.62 or d <= 35 and ratio >= 0.48:
                            hits.add((group, idx, "similar"))
                    if d <= 10 and group == "suspended":
                        hits.add((group, idx, "proximity"))
        return hits


def index_base(rows, osm_records, closed_ids, guide, hold):
    suspended = set(closed_ids) | set(hold)
    candidates = Index()
    for p in osm_records:
        candidates.add(p, "suspended" if p["id"] in suspended else "osm")
    for p in guide:
        if p["country"] == "TW":
            candidates.add(p, "suspended" if p["id"] in suspended else "guide")
    for idx, lat, lon, _, tags in rows:
        if idx not in suspended:
            continue
        names = {
            v
            for k, v in tags.items()
            if k == "name" or k.endswith(":name") or k in ("old_name", "was:name")
        }
        for n in names:
            candidates.add(
                {
                    "id": idx,
                    "name": n,
                    "lat": lat,
                    "lon": lon,
                    "phone": tw.tw_phone(tags),
                    "address": tags.get("addr:full", ""),
                },
                "suspended",
            )
    return candidates


def extract(blob, areas, rows, osm_records, closed_ids, guide, hold=()):
    snap, records = read_feed(blob)
    frequencies = Counter(phone(r) for r in records)
    index = index_base(rows, osm_records, closed_ids, guide, hold)
    missing = Counter()
    closed = set()
    conflicts = set()
    hold = set(hold)
    incoming = []
    addresses = defaultdict(set)
    for r in records:
        if (
            r["ServiceStatus"] == 1
            and 0 <= (snap.date() - utc(r["UpdateTime"]).date()).days <= 730
        ):
            _, _, _, a = address(r)
            if a:
                addresses[round(r["PositionLat"], 6), round(r["PositionLon"], 6)].add(a)
    locations = source.locate(
        areas,
        [(ref(r), r["PositionLat"], r["PositionLon"], None, None) for r in records],
    )
    for r, region in zip(records, locations, strict=True):
        idx = ref(r)
        city, district, street, addr = address(r)
        name = clean_name(r)
        tel = phone(r)
        if frequencies[tel] >= 3:
            tel = ""
        changed = utc(r["UpdateTime"])
        age = (snap.date() - changed.date()).days
        base = {
            "id": idx,
            "name": name,
            "lat": round(float(r["PositionLat"]), 6),
            "lon": round(float(r["PositionLon"]), 6),
            "country": "TW",
            "city": city,
            "district": district,
            "street": street,
            "address": addr,
            "phone": tel,
        }
        flags = plain(
            " ".join(
                str(r.get(k) or "")
                for k in ("RestaurantName", "Remarks", "ServiceTimeInfo", "Description")
            )
        )
        if (
            r["ServiceStatus"] != 1
            or STOPPED.search(flags)
            or tw.closure({"name": name})
        ):
            if r["ServiceStatus"] in (0, 3) or STOPPED.search(
                plain(r["RestaurantName"])
            ):
                closed.add(idx)
                if name and region:
                    for group, other, reason in index.matches(base):
                        if group in ("osm", "guide") and reason in ("phone", "name"):
                            conflicts.add(other)
                    index.add(base, "suspended")
            missing["not_active_or_conflict"] += 1
            continue
        if idx in hold:
            missing["on_hold"] += 1
            index.add(base, "suspended")
            continue
        if not 0 <= age <= 730 or changed > snap:
            missing["stale_or_future"] += 1
            continue
        if len(addresses[base["lat"], base["lon"]]) > 1:
            missing["shared_coordinates_different_addresses"] += 1
            continue
        if not region or tuple(region) != (city, district) or not addr:
            missing["address_or_boundary_conflict"] += 1
            continue
        codes = r["CuisineClasses"]
        if (
            len(key(name)) < 2
            or tw.norm(name) in tw.DROP
            or name.isdigit()
            or UNSUITABLE.search(name)
            or (set(codes) <= {115, 116, 254} and not FOOD.search(name))
            or re.search(
                "廠$|公司$|農園|渡假|農莊|會館|溫泉|茶廠|民宿|旅館|飯店|酒店|旅店|農場|山莊|莊園|休閒農|旅社|遊樂園|展售|旅遊|市集|商圈|旅遊中心|遊客中心|度假村|市集",
                name,
            )
            and not re.search(
                "餐廳|餐坊|咖啡|料理|小吃|茶坊|食堂|簡餐|酒吧|餐館|廚房|烘焙|茶行|茶館|茶舖|茶店|製茶|海鮮|宴會|豆花|冰品|門市",
                name,
            )
        ):
            missing["nonfood_or_ambiguous"] += 1
            continue
        schedule = hours(r["ServiceTimeInfo"])
        if not tel and not schedule:
            missing["no_reliable_contact_or_schedule"] += 1
            continue
        kind, cuisine, tags = labels(name, codes)
        p = {
            **base,
            "kind": kind,
            "cuisine": cuisine,
            "hours": schedule,
            "web": "",
            "tags": tags,
            "source": DATASET,
            "checked": snap.date().isoformat(),
            "edited": changed.date().isoformat(),
        }
        incoming.append(p)
    neighbors = defaultdict(set)
    for p in incoming:
        neighbors[p["address"]].add(key(p["name"]))
    ambiguous = set()
    for a, names in neighbors.items():
        if len(names) < 2:
            continue
        head = min(names, key=lambda s: (len(s), s))
        if any(
            head not in n and SequenceMatcher(None, head, n).ratio() < 0.65
            for n in names
        ):
            ambiguous.add(a)
    taken = set()
    places = []
    for p in sorted(
        incoming,
        key=lambda x: (x["edited"], bool(x["phone"]) + bool(x["hours"]), x["id"]),
        reverse=True,
    ):
        if p["address"] in ambiguous:
            missing["ambiguous_address"] += 1
            continue
        if p["address"] in taken:
            missing["match_tourism"] += 1
            continue
        groups = {g for g, _, _ in index.matches(p)}
        excluded = next(
            (g for g in ("suspended", "guide", "osm", "tourism") if g in groups), None
        )
        if excluded:
            missing["match_" + excluded] += 1
            continue
        taken.add(p["address"])
        places.append(p)
        index.add(p, "tourism")
    places.sort(key=lambda p: p["id"])
    if (
        len(places) < 500
        or len({p["city"] for p in places}) < 10
        or len(places) + sum(missing.values()) != len(records)
    ):
        raise ValueError("餐飲候選不足或統計有誤")
    stats = {
        "url": URL,
        "timestamp": snap.isoformat().replace("+00:00", "Z"),
        "sha256": hashlib.sha256(blob).hexdigest(),
        "dataset": DATASET,
        "license": LICENSE,
        "inputCount": len(records),
        "total": len(places),
        "status": dict(
            sorted(Counter(str(r["ServiceStatus"]) for r in records).items())
        ),
        "excluded": dict(sorted(missing.items())),
        "byCity": dict(sorted(Counter(p["city"] for p in places).items())),
        "districts": len({(p["city"], p["district"]) for p in places}),
        "counts": {
            k: sum(bool(p[k]) for p in places)
            for k in ("address", "street", "hours", "phone")
        },
        "closedCandidates": len(closed),
        "reviewCount": len(conflicts),
    }
    return {
        "places": places,
        "closed": sorted(closed),
        "report": stats,
        "conflicts": sorted(conflicts),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pbf", required=True, type=Path)
    parser.add_argument("--feed", type=Path)
    parser.add_argument("--guide", type=Path, required=True)
    parser.add_argument("--hold", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    blob = download(args.feed)
    areas, rows, stamp, digest = source.read_pbf(args.pbf)
    osm = tw.catalog(rows, source.locate(areas, rows), stamp, digest)
    guide = json.loads(args.guide.read_bytes())
    hold = json.loads(args.hold.read_bytes())
    result = extract(blob, areas, rows, osm["places"], osm["closed"], guide, hold)
    tw.publish(result, args.output)


if __name__ == "__main__":
    main()
