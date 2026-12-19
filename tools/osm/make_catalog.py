"""產生味旅的開放街圖區域樣本。資料 © OpenStreetMap contributors，依 ODbL 1.0 發布。"""

import collections
import datetime as dt
import hashlib
import json
import math
import re
import sys
import unicodedata
import urllib.request
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import opening_hours
import osmium
import phonenumbers as pn

REGION_FILE = Path(__file__).with_name("regions.tsv")
CACHE = Path("raw")
GEOFABRIK = {
    "Taiwan": "taiwan",
    "HongKong": "china/hong-kong/hong-kong",
    "Macau": "china/macau/macau",
    "Kansai": "japan/kansai/kansai",
    "Kyushu": "japan/kyushu/kyushu",
}
KINDS = {
    "restaurant": "餐廳",
    "cafe": "咖啡館",
    "fast_food": "速食",
    "ice_cream": "冰品",
    "pub": "酒館",
    "bar": "酒吧",
    "bakery": "麵包",
    "pastry": "甜點",
    "confectionery": "甜點",
    "chocolate": "巧克力",
    "tea": "茶飲",
}
FOODS = dict(
    row.split(":")
    for row in [
        "coffee_shop:咖啡",
        "coffee:咖啡",
        "espresso:咖啡",
        "bakery:麵包",
        "bread:麵包",
        "bagel:貝果",
        "bubble_tea:手搖飲",
        "tea:茶飲",
        "pancake:鬆餅",
        "waffles:鬆餅",
        "donut:甜甜圈",
        "doughnut:甜甜圈",
        "pastry:甜點",
        "patisserie:甜點",
        "cake:蛋糕",
        "dessert:甜點",
        "desserts:甜點",
        "chocolate:巧克力",
        "gelato:義式冰淇淋",
        "ice_cream:冰品",
        "juice:果汁",
        "breakfast:早餐",
        "brunch:早午餐",
        "sandwiches:三明治",
        "sandwich:三明治",
        "salad:沙拉",
        "japanese:日式料理",
        "japanese_curry:日式咖哩",
        "sushi:壽司",
        "sashimi:生魚片",
        "ramen:拉麵",
        "noodle:麵食",
        "soba:蕎麥麵",
        "udon:烏龍麵",
        "tempura:天婦羅",
        "tonkatsu:炸豬排",
        "yakitori:串燒",
        "yakiniku:燒肉",
        "okonomiyaki:大阪燒",
        "izakaya:居酒屋",
        "takoyaki:章魚燒",
        "donburi:丼飯",
        "gyoza:餃子",
        "korean:韓式料理",
        "taiwanese:台式料理",
        "hotpot:火鍋",
        "hot_pot:火鍋",
        "cantonese:粵菜",
        "chinese:中式料理",
        "dim_sum:港點",
        "dumplings:餃子",
        "noodles:麵食",
        "rice:米飯",
        "fried_chicken:炸雞",
        "thai:泰式料理",
        "vietnamese:越式料理",
        "asian:亞洲料理",
        "vietnam:越式料理",
        "indonesian:印尼料理",
        "malaysian:馬來西亞料理",
        "indian:印度料理",
        "curry:咖哩",
        "international:各國料理",
        "regional:在地料理",
        "local:在地料理",
        "fish:魚料理",
        "fish_and_chips:炸魚薯條",
        "seafood:海鮮",
        "seafood_restaurant:海鮮",
        "italian:義式料理",
        "pasta:義大利麵",
        "pizza:披薩",
        "french:法式料理",
        "spanish:西班牙料理",
        "tapas:西班牙小點",
        "mediterranean:地中海料理",
        "greek:希臘料理",
        "mexican:墨西哥料理",
        "peruvian:秘魯料理",
        "german:德式料理",
        "austrian:奧地利料理",
        "turkish:土耳其料理",
        "lebanese:黎巴嫩料理",
        "arab:阿拉伯料理",
        "middle_eastern:中東料理",
        "brazilian:巴西料理",
        "portuguese:葡萄牙料理",
        "african:非洲料理",
        "argentinian:阿根廷料理",
        "russian:俄式料理",
        "american:美式料理",
        "british:英式料理",
        "european:歐式料理",
        "burger:漢堡",
        "burger_restaurant:漢堡",
        "hamburger:漢堡",
        "kebab:烤肉",
        "falafel:炸鷹嘴豆丸",
        "tacos:墨西哥捲餅",
        "taco:墨西哥捲餅",
        "grill:燒烤",
        "steak:牛排",
        "steak_house:牛排",
        "barbecue:燒烤",
        "bbq:燒烤",
        "chicken:雞肉料理",
        "vegan:植物料理",
        "vegetarian:蔬食",
        "beer:啤酒",
        "wine:葡萄酒",
        "cocktails:調酒",
        "cocktail:調酒",
    ]
)
SUSPENDED = re.compile(
    r"\b(?:permanently closed|temporarily closed|vacant|abandoned|disused|demolished|under construction|"
    r"closed down|shut down|no longer exists|fermé définitivement|dauerhaft geschlossen|cerrado permanentemente)\b"
    r"|歇業|歇业|閉店|停業|停业|停止營業|休業|結束營業|永久關閉|폐업|휴업|закрыто",
    re.IGNORECASE,
)
UNSAFE_TEXT = re.compile(r"[\x00-\x1f\x7f<>\u202a-\u202e\u2066-\u2069]")
DROP_NAME = {
    "restaurant",
    "bar",
    "coffee",
    "cafe",
    "café",
    "pub",
    "bakery",
    "unnamed",
    "unknown",
    "餐廳",
    "咖啡廳",
    "食堂",
    "咖啡",
    "レストラン",
}
NO_SERVICE = {"no", "private", "employees", "members", "permit", "restricted"}


def download_url(key):
    if key in GEOFABRIK:
        return f"https://download.geofabrik.de/asia/{GEOFABRIK[key]}-latest.osm.pbf"
    return f"https://download.bbbike.org/osm/bbbike/{key}/{key}.osm.pbf"


class DownloadRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urlsplit(newurl)
        if u.scheme != "https" or u.netloc != urlsplit(req.full_url).netloc:
            raise ValueError("unexpected redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(key, path):
    """僅使用內建來源和本機區域清單，未完成的下載不予採用。"""
    if not re.fullmatch("[A-Za-z]+", key):
        raise ValueError("invalid region")
    req = urllib.request.Request(
        download_url(key),
        headers={"User-Agent": "AJI-Catalog/1.0 (+https://tsy9542.github.io/)"},
    )
    tmp = path.with_suffix(".partial")
    opener = urllib.request.build_opener(DownloadRedirect())
    with opener.open(req, timeout=90) as r, tmp.open("wb") as out:
        total = 0
        while chunk := r.read(1024 * 512):
            total += len(chunk)
            if total > 550_000_000:
                raise ValueError("region larger than 550 MB")
            out.write(chunk)
        if total != int(r.headers.get("Content-Length", total)):
            raise ValueError("incomplete download")
    tmp.replace(path)


def allowed(tags):
    # 即使同時保留原本的 amenity，也排除已經標為拆除、暫停或待確認的節點。
    if any(
        k.split(":")[0]
        in {
            "disused",
            "abandoned",
            "removed",
            "demolished",
            "closed",
            "vacant",
            "was",
            "construction",
            "proposed",
            "razed",
            "destroyed",
            "former",
            "planned",
            "ruins",
            "end_date",
            "fixme",
            "check_me",
        }
        and v.lower() != "no"
        for k, v in tags.items()
    ):
        return False
    if tags.get("access") in NO_SERVICE or tags.get("seasonal", "no") != "no":
        return False
    name, hours = tags.get("name", "").strip(), tags.get("opening_hours", "")
    if not (
        2 <= len(name) <= 80 and len(hours) <= 160 and name.casefold() not in DROP_NAME
    ):
        return False
    if not re.search(r"24/7|\d{1,2}:\d\d\s*[-~]\s*\d{1,2}:\d\d", hours):
        return False
    notes = " ".join(
        v
        for k, v in tags.items()
        if k.startswith(("name", "description", "note", "opening_hours"))
    )
    return not (
        UNSAFE_TEXT.search(name + hours)
        or SUSPENDED.search(notes)
        or re.search(r"\b(?:closed|fermé|cerrado)\b", name, re.IGNORECASE)
    )


@lru_cache(maxsize=16384)
def has_service(hours, day, country):
    """只確認時間表在快照後兩週內有時段，不能證明實際開門。"""
    start = dt.datetime.combine(day, dt.time())
    try:
        try:
            schedule = opening_hours.OpeningHours(
                hours, country=country, max_interval_days=31
            )
        except opening_hours.UnknownCountryError:
            if re.search(r"\b(?:PH|SH)\b", hours):
                return False
            schedule = opening_hours.OpeningHours(hours, max_interval_days=31)
        slots = schedule.intervals(start, start + dt.timedelta(days=14))
        return any(status == opening_hours.State.OPEN for _, _, status, _ in slots)
    except (
        opening_hours.ParserError,
        opening_hours.UnknownCountryError,
        ValueError,
        OverflowError,
    ):
        return False


def valid_phone(phone, country):
    """僅保留格式、區碼與國別相符的普通電話，不保留付費專線。"""
    if not re.fullmatch(r"\+[1-9][0-9. ()-]{7,24}", phone):
        return ""
    try:
        number = pn.parse(phone, country)
    except pn.NumberParseException:
        return ""
    if not pn.is_valid_number_for_region(number, country):
        return ""
    if pn.number_type(number) not in (
        pn.PhoneNumberType.FIXED_LINE,
        pn.PhoneNumberType.MOBILE,
        pn.PhoneNumberType.FIXED_LINE_OR_MOBILE,
        pn.PhoneNumberType.VOIP,
    ):
        return ""
    return pn.format_number(number, pn.PhoneNumberFormat.INTERNATIONAL)


def address(t, country):
    if t.get("addr:full"):
        return t["addr:full"]
    street = t.get("addr:street") or t.get("addr:place")
    if not street:
        return ""
    number = t.get("addr:housenumber", "")
    if country in ("TW", "CN"):
        return street + number + ("號" if number and number[-1].isdigit() else "")
    return (
        f"{street} {number}".strip()
        if country in {"DE", "CH", "AT", "NL", "IT", "SE", "DK", "FI", "CZ"}
        else f"{number} {street}".strip()
    )


def prepare(n, t, country, city, date):
    kind = t.get("amenity") if t.get("amenity") in KINDS else t["shop"]
    cuisine = t.get("cuisine", "").lower()
    cuisine = ";".join(
        x.strip() for x in cuisine.split(";") if re.fullmatch("[a-z0-9_ -]{2,32}", x)
    )[:96]
    labels = [KINDS[kind]] + list(
        dict.fromkeys(FOODS[x] for x in cuisine.split(";") if x in FOODS)
    )
    if kind in ("ice_cream", "chocolate", "pastry", "confectionery"):
        labels.append("甜點")
    if t.get("outdoor_seating") == "yes":
        labels.append("戶外座位")
    if t.get("takeaway") == "yes":
        labels.append("可外帶")
    phone = t.get("phone") or t.get("contact:phone", "")
    phone = valid_phone(phone, country)
    addr = address(t, country)
    if UNSAFE_TEXT.search(addr) or len(addr) > 90:
        addr = ""
    # 任意網站連結可能含有惡意重導或不再屬於該店，僅保留節點網址。
    return {
        "id": f"node/{n.id}",
        "name": t["name"].strip(),
        "country": country,
        "city": city,
        "lat": round(n.location.lat, 6),
        "lon": round(n.location.lon, 6),
        "kind": kind,
        "cuisine": cuisine,
        "tags": list(dict.fromkeys(labels))[:6],
        "address": addr,
        "phone": phone,
        "hours": t["opening_hours"],
        "web": "",
        "source": f"https://www.openstreetmap.org/node/{n.id}",
        "checked": date.isoformat(),
        "edited": n.timestamp.date().isoformat(),
    }


def normalize(s):
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", s).casefold())


def extract(path, regions):
    filter_tags = [
        ("amenity", k)
        for k in ("restaurant", "cafe", "bar", "fast_food", "ice_cream", "pub")
    ]
    filter_tags.extend(
        ("shop", k) for k in ("bakery", "pastry", "tea", "chocolate", "confectionery")
    )
    nodes = osmium.FileProcessor(path, osmium.osm.NODE).with_filter(
        osmium.filter.TagFilter(*filter_tags)
    )
    stamp = nodes.header.get("osmosis_replication_timestamp")
    date = dt.date.fromisoformat(stamp[:10])
    if (
        not 0 <= (dt.datetime.now(dt.UTC).date() - date).days <= 30
        and "--replay" not in sys.argv
    ):
        raise ValueError(f"{path} stale or future-dated feed")
    buckets = collections.defaultdict(list)
    for n in nodes:
        if not n.location.valid() or not 0 <= (date - n.timestamp.date()).days <= 730:
            continue
        if not n.tags.get("name") or not n.tags.get("opening_hours"):
            continue
        t = dict(n.tags)
        if not allowed(t):
            continue
        start = t.get("start_date", "")
        if re.fullmatch(r"\d{4}(-\d{2}){0,2}", start) and start > date.isoformat():
            continue
        for country, city, lat, lon, radius, _ in regions:
            d = 111.2 * math.hypot(
                n.location.lat - lat,
                (n.location.lon - lon) * math.cos(math.radians(lat)),
            )
            if d > radius or t.get("addr:country", country).upper() != country:
                continue
            if not has_service(t["opening_hours"], date, country):
                continue
            record = prepare(n, t, country, city, date)
            # 內容完整性只決定離線樣本的抽選順序，不是評論或店家分數。
            score = (
                3 * bool(record["address"])
                + 1.5 * bool(record["phone"])
                + 2 * bool(record["cuisine"])
                + min(len(record["tags"]), 4) * 0.45
                - 0.6 * bool(t.get("brand"))
                - (date - n.timestamp.date()).days / 365
                - d / radius * 0.6
            )
            brand = normalize(t.get("brand") or record["name"])
            buckets[city].append((-score, n.id, brand, record))
            break
    return stamp, buckets


def sample(rows, quota):
    """同城名稱與品牌去重，先照顧小類別，再依完整度補足。"""
    names, brands, selected = set(), set(), []
    by_kind = collections.defaultdict(list)
    for row in sorted(rows):
        by_kind[row[-1]["kind"]].append(row)
    short_list = [
        row for items in by_kind.values() for row in items[: max(2, quota // 14)]
    ]
    for _, _, brand, item in sorted(short_list) + sorted(rows):
        key = normalize(item["name"])
        if not key or key in names or brand in brands:
            continue
        names.add(key)
        brands.add(brand)
        selected.append(item)
        if len(selected) >= quota:
            break
    return selected


def main():
    if sys.argv[1:] not in ([], ["--replay"]):
        raise SystemExit("python make_catalog.py [--replay]")
    CACHE.mkdir(exist_ok=True)
    places, centers, files = [], [], []
    if "--replay" in sys.argv:
        approved = {
            row["url"]: row["sha256"]
            for row in json.loads(Path("snapshots.json").read_text())
        }
    geographies = collections.defaultdict(list)
    for line in REGION_FILE.read_text(encoding="utf-8").splitlines():
        key, country, city, lat, lon, radius, quota = line.split()
        if not re.fullmatch("[A-Za-z]+", key) or not re.fullmatch("[A-Z]{2}", country):
            raise ValueError("invalid city definition")
        geographies[key].append(
            (country, city, float(lat), float(lon), float(radius), int(quota))
        )
    for key, regions in geographies.items():
        path = CACHE / f"{key}.osm.pbf"
        if not path.exists():
            if "--replay" in sys.argv:
                raise ValueError(f"missing local snapshot: {path}")
            fetch(key, path)
        with path.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        if "--replay" in sys.argv and approved.get(download_url(key)) != digest:
            raise ValueError(f"checksum mismatch: {key}")
        stamp, buckets = extract(path, regions)
        files.append({"url": download_url(key), "timestamp": stamp, "sha256": digest})
        for country, city, lat, lon, _, quota in regions:
            rows = sample(buckets[city], quota)
            if rows:
                centers.append([country, city, lat, lon])
                places.extend(rows)
            print(key, city, len(rows), "/", len(buckets[city]), flush=True)
    if len(places) != len({p["id"] for p in places}):
        raise ValueError("Duplicate node across regions")
    for filename, data in (
        ("osm.json", places),
        ("centers.json", centers),
        ("snapshots.json", files),
    ):
        Path(filename).write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
    print(
        len(places),
        "筆，",
        len(centers),
        "城市，",
        len({row[0] for row in centers}),
        "國家與地區。",
    )


if __name__ == "__main__":
    main()
