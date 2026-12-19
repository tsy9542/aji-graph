"""重建台灣店家目錄。資料 © OpenStreetMap contributors，依 ODbL 1.0 授權。"""

import argparse
import datetime as dt
import json
import math
import re
import sys
import tempfile
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import source
import weekly

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "osm"))
import make_catalog as osm

TYPES = osm.KINDS | {
    "coffee": "咖啡",
    "beverages": "飲料",
    "deli": "熟食",
    "pasta": "麵食",
    "cheese": "起司",
    "wine": "葡萄酒",
    "alcohol": "酒類",
    "food_court": "美食街",
    "biergarten": "啤酒花園",
    "juice_bar": "果汁",
    "bubble_tea": "手搖飲",
}
FOODS = osm.FOODS | {
    "beef_noodle": "牛肉麵",
    "beef_noodles": "牛肉麵",
    "teppanyaki": "鐵板燒",
    "buffet": "自助餐",
    "beef_bowl": "牛丼",
    "porridge": "粥",
    "congee": "粥",
    "rice_noodle": "米粉",
    "fried_food": "炸物",
    "rice_dumpling": "粽子",
    "dumpling": "餃子",
    "rice_ball": "飯糰",
    "bento": "便當",
    "taiwan": "台式料理",
    "japanese_noodle": "日式麵食",
    "shaved_ice": "剉冰",
    "soy_milk": "豆漿",
    "火鍋": "火鍋",
    "早餐": "早餐",
    "中式料理": "中式料理",
    "中式小吃": "小吃",
    "滷味": "滷味",
}
# 只擷取直接出現在店名的料理名稱。不由品牌推論菜單、飲食禁忌或口碑。
LABELS = {
    "牛肉麵": "牛肉麵",
    "肉羹": "肉羹",
    "牛肉湯": "牛肉湯",
    "豆花": "豆花",
    "豆漿": "豆漿",
    "涼麵": "涼麵",
    "米糕": "米糕",
    "碗粿": "碗粿",
    "鹹酥雞": "鹹酥雞",
    "鹽酥雞": "鹹酥雞",
    "滷肉飯": "滷肉飯",
    "魯肉飯": "滷肉飯",
    "雞肉飯": "雞肉飯",
    "火雞肉飯": "火雞肉飯",
    "水餃": "水餃",
    "鍋貼": "鍋貼",
    "小籠包": "小籠包",
    "小籠湯包": "小籠包",
    "燒餅": "燒餅",
    "雞排": "雞排",
    "炸雞": "炸雞",
    "燒肉": "燒肉",
    "鐵板燒": "鐵板燒",
    "滷味": "滷味",
    "蛋餅": "蛋餅",
    "鴨肉": "鴨肉",
    "烤鴨": "烤鴨",
    "羊肉爐": "羊肉爐",
    "肉圓": "肉圓",
    "臭豆腐": "臭豆腐",
    "章魚燒": "章魚燒",
    "米粉": "米粉",
    "海鮮": "海鮮",
    "海產": "海鮮",
    "蚵仔煎": "蚵仔煎",
    "麵線": "麵線",
    "飯糰": "飯糰",
    "便當": "便當",
    "自助餐": "自助餐",
    "咖啡": "咖啡",
    "烘焙": "烘焙",
    "麵包": "麵包",
    "糕餅": "糕餅",
    "蛋糕": "蛋糕",
    "鳳梨酥": "鳳梨酥",
    "太陽餅": "太陽餅",
    "冰淇淋": "冰淇淋",
    "冰品": "冰品",
    "雪花冰": "雪花冰",
    "剉冰": "剉冰",
    "刨冰": "剉冰",
    "甜點": "甜點",
    "甜湯": "甜湯",
    "湯圓": "湯圓",
    "果汁": "果汁",
    "紅茶": "紅茶",
    "奶茶": "奶茶",
    "手搖飲": "手搖飲",
    "早午餐": "早午餐",
    "小吃": "小吃",
    "鍋燒": "鍋燒",
    "火鍋": "火鍋",
    "涮涮鍋": "火鍋",
    "臭臭鍋": "火鍋",
    "早餐": "早餐",
    "燒烤": "燒烤",
    "串燒": "串燒",
    "牛排": "牛排",
    "漢堡": "漢堡",
    "壽司": "壽司",
    "拉麵": "拉麵",
    "日式": "日式料理",
    "日本料理": "日式料理",
    "居酒屋": "居酒屋",
    "義大利麵": "義大利麵",
    "義式": "義式料理",
    "泰式": "泰式料理",
    "越南": "越式料理",
    "韓式": "韓式料理",
    "披薩": "披薩",
    "咖哩": "咖哩",
    "啤酒": "啤酒",
    "酒吧": "酒吧",
    "丼飯": "丼飯",
}
TERMS = re.compile("|".join(sorted(LABELS, key=len, reverse=True)))
# 台灣的 cuisine 常用中文。只接受明確的對照詞，不原樣轉貼任意文字或從品牌猜菜單。
FOODS.update(LABELS)
FOODS.update(
    {
        "早餐店": "早餐",
        "便當店": "便當",
        "咖啡廳": "咖啡",
        "飲料店": "飲品",
        "飲料": "飲品",
        "甜品": "甜點",
        "麵包店": "麵包",
        "越南料理": "越式料理",
        "台菜": "台式料理",
        "港式": "港式料理",
        "中式": "中式料理",
        "中西式早點": "早餐",
        "螺獅粉": "螺螄粉",
        "hakka": "客家料理",
        "loumei": "滷味",
        "soup": "湯品",
        "lunch": "午餐",
        "cafe": "咖啡",
        "italian_pizza": "披薩",
        "teahouse": "茶飲",
        "waffle": "鬆餅",
        "fries": "薯條",
        "sausage": "香腸",
        "beef_noodle_soup": "牛肉麵",
        "tofupudding": "豆花",
        "frozen_yogurt": "冷凍優格",
        "katsudon": "炸豬排丼",
        "wonton": "餛飩",
    }
)
for label in [
    "炸物",
    "飲品",
    "中式小點",
    "麵食",
    "炒飯",
    "日式料理",
    "熱炒",
    "中式早餐",
    "北方麵食",
    "點心",
    "小火鍋",
    "合菜",
    "下午茶",
    "台式料理",
    "原住民料理",
    "西式早餐",
    "簡餐",
    "水煎包",
    "燴飯",
    "包子",
    "刈包",
    "燒臘",
    "台式麵食",
    "快炒",
    "炒麵",
    "鍋燒麵",
    "關東煮",
    "粥",
    "川菜",
    "麻油雞",
    "餛飩",
    "蒸餃",
    "肉粽",
    "烤肉",
    "客家料理",
    "豆干",
    "鹽水雞",
    "茶葉蛋",
    "肉鬆",
    "蘿蔔糕",
    "壽喜燒",
    "蔥油餅",
    "義式料理",
]:
    FOODS[label] = label
UNSAFE = re.compile(
    r"[<>\x00-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]|(?:https?://|www\.|javascript:|data:text|\.com\b)",
    re.IGNORECASE,
)
DROP = osm.DROP_NAME | {
    "早餐",
    "早餐店",
    "餐館",
    "unknowncafe",
    "unknowncafé",
    "民宿餐廳",
    "中餐廳",
    "西餐廳",
    "飯店餐廳",
    "飲食店",
    "美食小吃",
    "小吃",
    "小吃店",
    "小吃攤",
    "便當",
    "便當店",
    "外帶",
    "飲料",
    "飲料店",
    "素食",
    "牛肉麵",
    "便利商店",
    "未知",
    "未命名",
    "無名",
    "麵店",
    "麵攤",
    "冷飲店",
    "水果店",
    "美食街",
    "酒吧",
    "咖啡館",
    "路邊攤",
    "茶飲",
    "餐飲",
    "台菜",
    "測試",
    "暫無",
}
CLOSURE = re.compile(
    r"已遷|整修中|裝潢中|已歇|已撤|停止營業|永久停|[(（](?:整修|廢墟|關門|關店|倒閉|暫停|裝潢)[)）]|遷址|已搬|倒閉|永久關店|結束經營|停開|停止營運|已關閉|暫時關閉|暫停營業|結業|撤店|撤櫃|尚未開幕|籌備中|尚未營業|已不存在|不復存在|\b(?:shut down|moved away|out of business|defunct|no longer open)\b",
    re.IGNORECASE,
)
CLOSED_HOURS = {
    "off",
    "closed",
    "no",
    "24/7 off",
    "24/7 closed",
    "mo-su off",
    "mo-su closed",
    "temporarily closed",
    "permanently closed",
}
ROAD = re.compile(
    r"([\u3400-\u9fff０-９0-9]{1,12}?(?:大道|路|街)(?:[一二三四五六七八九十0-9]+段)?)"
)


def safe(s, limit=100):
    s = s.strip()
    return (
        s
        if len(s) <= limit and not UNSAFE.search(s) and not s.startswith(("=", "@"))
        else ""
    )


def norm(s):
    return osm.normalize(s.replace("臺", "台"))


def closure(t):
    if any(
        k.partition(":")[0]
        in source.INACTIVE | {"end_date", "closed_date", "demolished_date", "ruins"}
        and v.lower() not in ("no", "false", "0")
        for k, v in t.items()
    ):
        return True
    words = " ".join(
        v
        for k, v in t.items()
        if k.startswith(
            (
                "name",
                "branch",
                "description",
                "note",
                "opening_hours",
                "status",
                "business_status",
                "operational_status",
                "fixme",
            )
        )
    )
    return bool(
        osm.SUSPENDED.search(words)
        or CLOSURE.search(words)
        or any(
            re.search(r"\bclosed\b", v, re.IGNORECASE)
            for k, v in t.items()
            if k.split(":")[0] == "name"
        )
        or t.get("opening_hours", "").strip().casefold() in CLOSED_HOURS
        or any(
            t.get(k, "").strip().casefold().replace("_", " ")
            in (
                "vacant",
                "closed",
                "disused",
                "abandoned",
                "no",
                "empty",
                "permanently closed",
                "temporarily closed",
                "closed permanently",
                "closed temporarily",
                "proposed",
                "construction",
                "planned",
            )
            for k in (
                "amenity",
                "shop",
                "status",
                "business_status",
                "operational_status",
            )
        )
    )


NAME_FIELDS = (
    "name",
    "name:zh-Hant",
    "name:zh",
    "name:zh-TW",
    "name:zh-Hant-TW",
    "name:en",
)
GENERIC_EN = re.compile(
    r"(?:asian|chinese|japanese|thai|vietnamese|taiwanese|local|healthy|delicious|vegetarian|pho|ice|beef|milk|tea|coffee){0,3}"
    r"(?:food|coffee|tea|cafe|juice|whisky|noodles?|noodleswithsoup|bar|sushi|steak|hotpot|loungebar|"
    r"restaurant|vegetarian|breakfast|desserts?|chickenrice)(?:shop|store|spot)?"
)
# 廣泛的商店分類不能單獨證明供應餐點。採用明示品項，剔除原料、器材、場地等用法。
PREPARED = {
    "tea": "手搖飲|茶飲|珍珠奶茶|奶茶|紅茶|烏龍茶|茗茶|茶莊|茶行",
    "juice_bar": "果汁|鮮榨果汁",
    "beverages": "豆漿|鮮乳|冷飲|麵茶",
    "chocolate": "巧克力",
    "bakery": "麵包店|烘焙屋",
    "ice_cream": "冰淇淋|雪花冰|剉冰|刨冰|冰品|冰店",
    "pastry": "蛋糕|鳳梨酥|太陽餅|糕餅|餅店|餅舖|餅鋪|餅行|甜點|煎餅|蛋捲|蛋黃酥",
    "confectionery": "紅豆餅|雞蛋糕|地瓜球|豆花|麻糬|蕃薯椪|花生糖|牛軋糖|甜甜圈|蜜餞",
    "deli": (
        "飯糰|飯丸|刈包|割包|小籠包|包子|肉包|饅頭|蔥油餅|蔥抓餅|蛋餅|便當|餐盒|"
        "臭豆腐|肉圓|烤玉米|九層粿|水餃|鍋貼|關東煮|滷味|滷肉飯|烤鴨|燒臘|鹽水雞|"
        "鹽酥雞|鹹酥雞|雞排|炸雞|串燒|烤肉|鐵板燒|肉鬆|肉乾|豆干|豆乾|生魚片|"
        "茶葉蛋|油飯|排骨酥|肉羹|肉脯|即食烏魚子|海鮮燒物|早點|自助餐|烤地瓜|"
        "烤香腸|大腸包小腸|胡椒餅|牛肉麵|牛肉湯|小籠湯包|烤雞|鹽焗雞|薑母鴨"
    ),
}
NONRETAIL = re.compile(
    r"生鮮|原料|材料|供應商|批發|器材|器具|用品|機械|設備|課程|培訓|教室|補習班|模具|"
    r"博物館|故事館|停車|總部|工廠|代工|販賣機|檳榔|不賣|無售|不含|沒有|冷凍|調理包|福利社"
)
STOREFRONT = re.compile(
    r"專賣(?:店|$)|餅舖|餅鋪|餅店|餅行|甜點店|甜品店|冰店|門市|分店"
)


def store_name(t):
    # 僅選第一個有值的名稱。不可藉次要名稱繞過原名的安全或歇業檢查。
    for key in NAME_FIELDS:
        if t.get(key):
            name = safe(t[key], 85)
            if key == "name:en" and GENERIC_EN.fullmatch(norm(name)):
                return "", key
            return name, key
    return "", ""


def kind_of(t, name):
    am, shop = t.get("amenity", ""), t.get("shop", "")
    if (
        am == "vending_machine"
        or shop in {"supermarket", "convenience"}
        or "販賣機" in name
    ):
        return ""
    if kind := source.food_amenity(am):
        return kind
    if am and am not in source.STALL:
        return ""
    if shop in source.SHOP:
        return shop
    if shop in source.SHOP_ALIASES:
        return source.SHOP_ALIASES[shop]
    if (
        NONRETAIL.search(name)
        or name.startswith(("各種", "多種"))
        or "vending" in t
        or "industrial" in t
        or "office" in t
        or t.get("man_made") == "works"
        or t.get("building") in {"industrial", "warehouse"}
    ):
        return ""
    if (
        shop in source.SPECIALTY | source.REVIEW_SHOP
        or (am in source.STALL and not shop)
        or (not shop and t.get("craft") in source.REVIEW_CRAFT)
    ):
        for kind, pattern in PREPARED.items():
            if shop in source.REVIEW_SHOP and kind not in {
                "deli",
                "pastry",
                "confectionery",
                "chocolate",
                "bakery",
            }:
                continue
            # 「飯糰」只有品項，不能當作店名。
            if not re.search(pattern, name):
                continue
            remainder = norm(re.sub(pattern, "", name))
            if len(remainder) >= 2 and remainder not in {
                "夾餅",
                "手工",
                "現做",
                "專賣店",
                "手作",
                "現烤",
                "台灣",
                "台灣名產",
            }:
                return kind
    # 主要分類漏填時，只採用與名稱逐字吻合的餐點，另檢查時段及完整門牌。
    cuisine = t.get("cuisine", "")
    if (
        cuisine in source.PREPARED_DISH
        and not any(k in t for k in source.FIELDS)
        and not {
            "tourism",
            "leisure",
            "highway",
            "emergency",
            "club",
            "public_transport",
            "place",
            "landuse",
            "historic",
        }
        & t.keys()
    ):
        dish = FOODS[cuisine]
        if dish in name and norm(name.replace(dish, "")) not in {
            "",
            "店",
            "專賣店",
            "攤",
            "屋",
            "館",
        }:
            return "deli"
    if not shop and not am and t.get("craft") in source.CRAFT:
        return t["craft"]
    return ""


def street_and_address(t, city, district):
    full = safe(t.get("addr:full:zh") or t.get("addr:full", ""), 150).replace(
        "臺", "台"
    )
    street = safe(t.get("addr:street:zh") or t.get("addr:street", ""), 65).replace(
        "臺", "台"
    )
    number = safe(t.get("addr:housenumber", ""), 20)
    street = (
        re.sub(r"^[0-9０-９]{3,6}", "", street)
        .removeprefix(city)
        .removeprefix(district)
    )
    street = re.sub(r"^[0-9０-９]{3,6}", "", street)
    street = re.sub(r"[0-9之\-]+號.*$", "", street)
    if street.endswith("鄰"):
        street = ""
    if not street and full:
        partial = (
            re.sub(r"^[0-9０-９\s-]+", "", full)
            .removeprefix(city)
            .removeprefix(district)
        )
        partial = re.sub(r"^[\u3400-\u9fff]{1,5}[里村](?:[0-9]+鄰)?", "", partial)
        m = ROAD.match(partial)
        if m and not re.search("[縣市區鄉鎮]", m[1]):
            street = m[1]
    if full:
        if street and street not in full:
            return "", full
        return street, full
    if not street:
        return "", ""
    if number and number[-1].isdigit():
        number += "號"
    return street, city + district + street + number


def cues(t, kind, name):
    parts = [p.strip().lower() for p in t.get("cuisine", "").split(";")]
    parts = [p for p in parts if re.fullmatch(r"[a-z0-9_ -]{2,32}", p) or p in FOODS][
        :7
    ]
    tags = [TYPES[kind]] + [FOODS[p] for p in parts if p in FOODS]
    tags.extend(LABELS[w] for w in TERMS.findall(name))
    if any(s in tags for s in ("牛肉麵", "涼麵", "麵線", "米粉", "拉麵")):
        tags.append("麵食")
    if any(s in tags for s in ("水餃", "鍋貼")):
        tags.append("餃子")
    if any(
        s in tags
        for s in (
            "豆花",
            "湯圓",
            "鳳梨酥",
            "蛋糕",
            "巧克力",
            "甜湯",
            "剉冰",
            "冰品",
            "雪花冰",
            "冰淇淋",
            "太陽餅",
            "糕餅",
        )
    ):
        tags.append("甜點")
    if any(
        s in tags
        for s in (
            "滷肉飯",
            "雞肉飯",
            "滷味",
            "鹹酥雞",
            "雞排",
            "碗粿",
            "肉圓",
            "米糕",
            "臭豆腐",
            "蚵仔煎",
            "麵線",
            "飯糰",
        )
    ):
        tags.append("小吃")
    if any(s in tags for s in ("紅茶", "奶茶", "豆漿", "手搖飲", "果汁", "茶飲")):
        tags.append("飲品")
    if t.get("takeaway") in {"yes", "only"}:
        tags.append("可外帶")
    if t.get("outdoor_seating") == "yes":
        tags.append("戶外座位")
    if t.get("delivery") == "yes":
        tags.append("可外送")
    if t.get("indoor_seating") == "yes" and t.get("takeaway") != "only":
        tags.append("可內用")
    if t.get("reservation") == "yes":
        tags.append("可訂位")
    # 最多七個料理欄，還要保留店型、名稱裡的線索與明示服務。
    return ";".join(parts), list(dict.fromkeys(tags))[:15]


def tw_phone(t):
    phone = t.get("phone") or t.get("contact:phone", "")
    for raw in phone.split(";")[:3]:
        item = unicodedata.normalize("NFKC", raw).strip()
        if item.startswith("0"):
            item = "+886 " + item[1:]
        if valid := osm.valid_phone(item, "TW"):
            return valid
    return ""


def checked_hours(t, day):
    value = safe(t.get("opening_hours", ""), 170)
    if not value:
        return ""
    if re.search(r"24/7|\d{1,2}:\d{2}", value) and osm.has_service(value, day, "TW"):
        return value
    normalized = weekly.normalize(value)
    if normalized and len(normalized) <= 170 and osm.has_service(normalized, day, "TW"):
        return normalized
    return ""


def classify(row, region, day):
    key, lat, lon, edited, t = row
    if closure(t):
        return None, "closure_or_conflict"
    if not region:
        return None, "no_unique_boundary"
    city, district = region
    if t.get("addr:country", "TW").upper() not in (
        "TW",
        "TAIWAN",
        "台灣",
        "臺灣",
    ) or t.get("addr:city", "").replace("臺", "台") in source.CITIES.keys() - {city}:
        return None, "address_conflict"
    district_tag = (
        t.get("addr:district", "")
        .replace("臺", "台")
        .replace("恒春", "恆春")
        .replace("郷", "鄉")
    )
    if (
        district_tag
        and district_tag != district
        and re.fullmatch(r"[一-龥]{1,5}[鄉鎮市區]", district_tag)
    ):
        return None, "address_conflict"
    if (
        t.get("access", "").strip().casefold() in osm.NO_SERVICE
        or t.get("seasonal", "no") != "no"
        or any(
            k.partition(":")[0].lower()
            in ("construction", "proposed", "planned", "fixme", "check_me")
            and v != "no"
            for k, v in t.items()
        )
    ):
        return None, "uncertain_or_restricted"
    start = t.get("start_date", "")
    if re.fullmatch(r"\d{4}(-\d{2}){0,2}", start) and start > day.isoformat():
        return None, "future"
    name, field = store_name(t)
    kind = kind_of(t, name)
    if not kind or len(norm(name)) < 2 or norm(name) in DROP or name.isdigit():
        return None, "no_clear_name_or_kind"
    age = (day - dt.date.fromisoformat(edited)).days
    if not 0 <= age <= 1825:
        return None, "outside_five_years"
    phone = tw_phone(t)
    hours = checked_hours(t, day)
    if age > 730 and not (phone or hours):
        return None, "older_without_phone_or_schedule"
    if (
        not t.get("amenity")
        and (
            t.get("shop") in source.REVIEW_SHOP or t.get("craft") in source.REVIEW_CRAFT
        )
        and not (hours or t.get("takeaway") in {"yes", "only"})
    ):
        return None, "no_public_service"
    if (
        kind in source.CRAFT
        and not t.get("shop")
        and not t.get("amenity")
        and not (
            hours or t.get("takeaway") in {"yes", "only"} or STOREFRONT.search(name)
        )
    ):
        return None, "no_public_service"
    branch = safe(t.get("branch") or t.get("branch:zh", ""), 40)
    display = name + " " + branch if branch and norm(branch) not in norm(name) else name
    street, address = street_and_address(t, city, district)
    if not any(k in t for k in source.FIELDS) and not (
        hours and street and "號" in address
    ):
        return None, "no_public_service"
    if field == "name:en" and not (phone or (hours and street and "號" in address)):
        return None, "unconfirmed_secondary_name"
    if address:
        administrative = re.match(
            r"^\d{0,6}(.{2,3}?[市縣])(.{1,4}?[鄉鎮市區])", address
        )
        if (
            administrative
            and administrative[1] in source.CITIES
            and administrative[2].replace("恒春", "恆春").replace("郷", "鄉")
            != district
            and district not in address
        ):
            return None, "address_conflict"
    cuisine, tags = cues(t, kind, name)
    venue = {
        "id": key,
        "name": display,
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "country": "TW",
        "city": city,
        "district": district,
        "street": street,
        "kind": kind,
        "cuisine": cuisine,
        "address": address,
        "hours": hours,
        "phone": phone,
        "web": "",
        "tags": tags,
        "source": "https://www.openstreetmap.org/" + key,
        "checked": day.isoformat(),
        "edited": edited,
    }
    return venue, ""


def separate_counters(a, b):
    """相鄰店名互含時，須有不同門牌、樓層、電話、店型與時間表才分開保留。"""
    if not all(a[k] and b[k] and a[k] != b[k] for k in ("hours", "phone", "kind")):
        return False
    if not a["street"] or a["street"] != b["street"]:
        return False
    doors = [re.search(r"(\d+)號(\d+)樓$", x["address"]) for x in (a, b)]
    return bool(
        all(doors) and doors[0][1] != doors[1][1] and doors[0][2] != doors[1][2]
    )


def dedup(entries):
    """保留同品牌的不同分店，合併同名近點和同戶號近點。"""

    def priority(x):
        score = sum(bool(x[k]) for k in ("hours", "address", "phone", "cuisine"))
        return score, x["edited"], x["id"].startswith("node/"), x["id"]

    seen = defaultdict(list)
    for item in sorted(entries, key=priority, reverse=True):
        name = norm(item["name"])
        lat, lon = item["lat"], item["lon"]
        cell = (int(lat * 1000), int(lon * 1000))
        duplicate = False
        for i in range(cell[0] - 1, cell[0] + 2):
            for j in range(cell[1] - 1, cell[1] + 2):
                for other in seen.get((i, j), ()):
                    dist = math.hypot(
                        (lat - other["lat"]) * 111200, (lon - other["lon"]) * 101000
                    )
                    if dist > 80:
                        continue
                    address = item["address"]
                    shared_phone = item["phone"] and item["phone"] == other["phone"]
                    same_number = (
                        address and "號" in address and address == other["address"]
                    )
                    key = norm(other["name"])
                    if (name == key and (dist < 30 or same_number or shared_phone)) or (
                        min(len(name), len(key)) >= 2
                        and (name in key or key in name)
                        and (same_number or shared_phone or dist < 8)
                        and not separate_counters(item, other)
                    ):
                        duplicate = True
        if not duplicate:
            seen[cell].append(item)
            yield item


def catalog(rows, regions, stamp, digest):
    day = dt.date.fromisoformat(stamp[:10])
    accepted, closed, excluded = [], [], Counter()
    for row, region in zip(rows, regions, strict=True):
        venue, reason = classify(row, region, day)
        if venue:
            accepted.append(venue)
        else:
            excluded[reason] += 1
            if reason == "closure_or_conflict":
                closed.append(row[0])
    # 同一座標且同一門牌卻有不同店名，缺乏足夠資訊判斷是否已換店。
    doors = defaultdict(set)

    def doorstep(p):
        stem = re.sub(r"^\d{3,6}", "", p["address"]).partition("號")
        return p["lat"], p["lon"], stem[0] if stem[1] else ""

    for p in accepted:
        key = doorstep(p)
        if key[-1]:
            doors[key].add(norm(p["name"]))
    eligible = [p for p in accepted if len(doors.get(doorstep(p), ())) <= 1]
    excluded["conflicting_names_at_door"] = len(accepted) - len(eligible)
    result = sorted(
        dedup(eligible),
        key=lambda p: (p["city"], p["district"], p["street"], p["name"], p["id"]),
    )
    excluded["duplicate"] = len(eligible) - len(result)
    ids = {p["id"] for p in result}
    cities = Counter(p["city"] for p in result)
    if (
        set(cities) != set(source.CITIES)
        or len(result) < 20000
        or len(ids) != len(result)
        or ids.intersection(closed)
    ):
        raise ValueError("區域覆蓋或識別碼異常，保留先前版本")
    young = (day - dt.timedelta(days=730)).isoformat()
    counts = {
        k: sum(bool(p[k]) for p in result)
        for k in ("hours", "address", "phone", "street", "cuisine")
    }
    counts.update(
        recent=sum(p["edited"] >= young for p in result),
        older=sum(p["edited"] < young for p in result),
        unknownStatus=len(result),
    )
    report = {
        "url": osm.download_url("Taiwan"),
        "timestamp": stamp,
        "sha256": digest,
        "total": len(result),
        "counts": counts,
        "districts": len({(p["city"], p["district"]) for p in result}),
        "byCity": dict(cities),
        "excluded": dict(sorted(excluded.items())),
        "closedCandidates": len(closed),
    }
    return {
        "places": result,
        "closed": sorted(closed),
        "report": report,
        "centers": source.centers(),
    }


def publish(payload, folder):
    folder.mkdir(parents=True, exist_ok=True)
    for filename, data in payload.items():
        dest = folder / (filename + ".json")
        tmp = dest.with_suffix(".partial")
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            + "\n",
            encoding="utf-8",
        )
        tmp.replace(dest)
    print(json.dumps(payload["report"], ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pbf", type=Path, help="重用最近 7 天的 Geofabrik 台灣檔案")
    parser.add_argument("--output", type=Path, required=True, help="產生資料的暫存目錄")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmpdir:
        path = args.pbf or Path(tmpdir) / "Taiwan.osm.pbf"
        if not args.pbf:
            osm.fetch("Taiwan", path)
        areas, rows, stamp, digest = source.read_pbf(path)
        payload = catalog(rows, source.locate(areas, rows), stamp, digest)
        publish(payload, args.output)


if __name__ == "__main__":
    main()
