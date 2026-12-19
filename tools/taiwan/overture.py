"""只從 Overture 的餐飲類別擷取在台灣有店面、核對證據與門牌的 Meta 點位。"""

import datetime as dt
import math
import re
import struct
from collections import Counter, defaultdict

import build as tw
import restaurant as tour
import source
import registry

SOURCE = "https://docs.overturemaps.org/guides/places/"
MIN_CONFIDENCE = 0.85
# 由政府資料補正門牌的精選店家。每月重建再核對其 GERS 位址與停用標記。
GUIDE_GERS = {
    "tw-dapu-jiaxiang": "14107abb-cf22-46be-a9eb-5a1b941b470a",
    "tw-longci-182": "b2ad69a8-c39e-4e08-ac47-d17829ab9934",
    "tw-haiduan-lidao": "c13b345c-5e01-4be5-8e79-b24d95f563e1",
    "tw-daren-vuvu": "e5b04cf2-36e2-4353-858f-8f656ac8604c",
    "tw-yanping-yeti": "b6629811-130c-4a2a-8726-823b57a69e9e",
    "tw-laiyi-185": "22708d10-2d03-47cc-ae60-46ce7ac9ec21",
    "tw-laiyi-nawa": "757a050b-2307-4fb1-9a32-4929716d00a3",
    "tw-majia-mathariri": "0f10966c-e9c0-44c4-952a-bfb5f086e66a",
    "tw-namaxia-bread": "ed9fd551-5b3a-4e61-a190-c657174dd5cb",
    "tw-wanrong-shanglaya": "b58e0590-0c1d-4506-9a9b-29fa125a2b2d",
    "tw-maolin-sisige": "d88fcbca-b83c-4b02-bb13-d3ae3abf09cf",
    "tw-laiyi-kongque": "bf429a9e-b91f-4fa5-ad04-acc6833bf3fa",
    "tw-zhuoxi-wengweng": "5c98854a-ee8f-47fb-96e5-e2582e0697aa",
}
GERS = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
BAD = re.compile(
    r"(?i)暫歇|臨休|已休|已停|已結|已關|關閉|停止|公休中|盤讓|頂讓|轉讓|遷移|搬家|歇|停[業賣開]|結束|不營業|暫不|暫無|整修|裝潢|準備中|未開|倒閉|舊址|改名|移至|休業|休店|停運|搬至|收攤|收店|店休中|休息中|售罄|永久|暫時|已撤|營業中止|閉店|關店|closed|relocat|moved|no longer|"
    r"有限公司|分公司|股份公司|企業社|行銷|行旅$|烹飪教室|料理課|設備|宅配|照明|設計工作室|餐飲管理|茶業行|飲食顧問|\d{7,}|0\d[\s().-]*\d(?:[\s().-]*\d){7,}|代購|團購|微商|批發|宅配限定|純宅配|網路商店|限網購|無實體|網拍|代訂|食譜|料理教室|餐旅系|餐飲科|食品工廠|食品公司|食品有限公司|旅遊網|部落格|粉絲團|二手|美食地圖|食記|美食推薦|租賃|招募|求職|徵才|教學|總公司|管理處|辦公室|工業社|美髮|按摩|醫院|月子中心|婚紗|婚禮企劃|停車場|待售|買賣|廚具|餐具|器材|食材行|外燴|協會|卡拉OK|美容|搬運|健身房|超商|超市|便利商店|全家便利|7-?eleven|幼兒園|國民小學|國民中學|大學校|基金會|台灣彩券|投注站|五金|汽車修|台灣中油|服飾|童裝|寵物用品|旅館$|民宿$|假日飯店$|大飯店$|hotel$|銷售|包棟|住宿|office|marketing|test account|facebook|@|#|(?:^|\D)09\d{8}(?!\d)|\+886|[電話聯絡]{2}[:：]"
)
GENERIC = tw.DROP | {
    "無",
    "沒有",
    "無無",
    "未命名",
    "測試",
    "店家",
    "商店",
    "小吃店",
    "小吃部",
    "早午餐",
    "中西式早餐",
    "美而美",
    "下午茶",
    "西餐廳",
    "冰品",
    "火鍋店",
    "熱炒店",
    "素食",
    "餐飲店",
    "雞排",
    "飲料店",
    "蛋糕店",
    "糕餅店",
    "烘焙坊",
    "鮮果汁",
    "飲料",
    "茶飲",
    "麵包店",
    "手搖飲",
    "手搖飲料",
    "酒吧",
    "夜市",
    "市場",
    "咖啡",
    "咖啡館",
    "茶坊",
    "無名",
    "牛肉麵",
    "古早味",
    "家庭料理",
    "美食",
    "餐飲",
    "好吃",
    "早餐店",
    "拉麵",
    "food",
    "bar",
    "cafe",
    "bakery",
    "restaurant",
    "unknown",
    "test",
    "home",
    "coffee",
    "coffeeshop",
}
KINDS = {
    "bakery": "bakery",
    "bagel_shop": "bakery",
    "donut_shop": "pastry",
    "dessert_shop": "pastry",
    "cupcake_shop": "pastry",
    "ice_cream_shop": "ice_cream",
    "gelato_shop": "ice_cream",
    "shaved_ice_shop": "ice_cream",
    "frozen_yogurt_shop": "ice_cream",
    "delicatessen": "deli",
    "sandwich_shop": "deli",
    "breakfast_and_brunch_restaurant": "deli",
    "chocolatier": "chocolate",
    "candy_store": "confectionery",
    "cafe": "cafe",
    "coffee_shop": "cafe",
    "tea_room": "tea",
    "bubble_tea_shop": "bubble_tea",
    "smoothie_juice_bar": "juice_bar",
    "bar": "bar",
    "pub": "pub",
    "wine_bar": "bar",
    "cocktail_bar": "bar",
    "beer_bar": "bar",
    "sports_bar": "bar",
    "beer_garden": "biergarten",
    "fast_food_restaurant": "fast_food",
    "burger_restaurant": "fast_food",
    "diner": "restaurant",
    "cafeteria": "restaurant",
    "steakhouse": "restaurant",
}
LABELS = {
    "breakfast_and_brunch_restaurant": "早午餐",
    "sandwich_shop": "三明治",
    "sushi_restaurant": "壽司",
    "seafood_restaurant": "海鮮",
    "pizza_restaurant": "披薩",
    "steakhouse": "牛排",
    "burger_restaurant": "漢堡",
    "bbq_restaurant": "燒烤",
    "barbecue_restaurant": "燒烤",
    "buffet_restaurant": "自助餐",
    "smoothie_juice_bar": "果汁",
    "hot_pot_restaurant": "火鍋",
    "shaved_ice_shop": "剉冰",
    "donut_shop": "甜甜圈",
    "bagel_shop": "貝果",
    "cocktail_bar": "調酒",
    "wine_bar": "葡萄酒",
    "beer_bar": "啤酒",
    "dim_sum_restaurant": "港式點心",
}
CUISINES = set(
    [
        "taiwanese",
        "chinese",
        "japanese",
        "korean",
        "thai",
        "vietnamese",
        "italian",
        "american",
        "french",
        "indian",
        "mexican",
        "indonesian",
        "malaysian",
        "spanish",
    ]
)
BAD_ADDRESS = re.compile(
    r"(?i)附近|路口|旁邊|隔壁|斜對|前面|對面|交叉|交接|市場內|未定|地址|台灣省|外送|歇業|搬遷|停業|暫停|宅配|私訊|訂購|聯絡|電話|行動|閉店|住家|自宅|號碼|@|#|[<>]|(?:^|\D)09\d{8}|[0-9]{7,}"
)
EN_ROAD = re.compile(
    r"(?i)(?:[a-z][a-z' -]*|\d+(?:st|nd|rd|th))\s+(?:rd|road|st|street|ave|avenue|blvd|boulevard|way|lane|ln|alley|aly)\b"
)
UNSUITABLE_AREA = re.compile(r"^(?:\d{3,6})?[\u3400-\u9fff]{1,4}?(?:鄉|鎮|區|縣|市)")
LINES = {
    "台北市": "2",
    "基隆市": "2",
    "新北市": "2",
    "桃園市": "23",
    "新竹市": "3",
    "新竹縣": "3",
    "苗栗縣": "34",
    "台中市": "4",
    "南投縣": "4",
    "彰化縣": "4",
    "雲林縣": "5",
    "嘉義市": "5",
    "嘉義縣": "5",
    "台南市": "6",
    "高雄市": "7",
    "屏東縣": "8",
    "澎湖縣": "6",
    "花蓮縣": "3",
    "宜蘭縣": "3",
    "台東縣": "8",
    "金門縣": "8",
    "連江縣": "8",
}


def read_rows(files):
    """串流取地理資料欄位，先由 Arrow 篩選，忽略社群、信箱、網站與個人識別欄位。"""
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    def first(a):
        a = a.combine_chunks()
        idx = pc.if_else(
            pc.greater(pc.list_value_length(a), 0), a.offsets.slice(0, len(a)), None
        )
        return pc.take(a.values, idx)

    for path, indices in files:
        f = pq.ParquetFile(path)
        for i in indices:
            if (
                f.metadata.row_group(i).num_rows > 150000
                or f.metadata.row_group(i).total_byte_size > 160_000_000
            ):
                raise ValueError("點位分組超過上限")
            t = f.read_row_group(
                i,
                columns=[
                    "id",
                    "geometry",
                    "taxonomy",
                    "confidence",
                    "operating_status",
                    "addresses",
                    "sources",
                    "phones",
                    "names.primary",
                ],
            )
            a = first(t["addresses"])
            h = first(pc.struct_field(t["taxonomy"], "hierarchy"))
            mask = pc.and_(
                pc.equal(a.field("country"), "TW"), pc.equal(h, "food_and_drink")
            )
            for r in t.filter(mask).to_pylist():
                parts = r["sources"] or []
                if (
                    not parts
                    or parts[0]["dataset"] != "meta"
                    or parts[0]["property"] != ""
                    or not all(
                        v["license"] == "CDLA-Permissive-2.0"
                        and v["dataset"] in ("meta", "Overture")
                        for v in parts
                    )
                ):
                    continue
                if not GERS.fullmatch(r["id"]):
                    raise ValueError("Overture GERS 格式異常")
                geom = r["geometry"]
                if len(geom) != 21 or geom[:5] != b"\x01\x01\x00\x00\x00":
                    raise ValueError("預期 WGS84 Point 資料")
                x, y = struct.unpack("<dd", geom[5:])
                if not (118 <= x <= 122.2 and 21.7 <= y <= 26.5):
                    continue
                a = r["addresses"][0]
                yield (
                    r["id"],
                    (r["names"] or {}).get("primary"),
                    x,
                    y,
                    r["taxonomy"]["primary"],
                    r["taxonomy"]["hierarchy"],
                    r["confidence"],
                    r["operating_status"],
                    a["freeform"],
                    a["locality"],
                    a["region"],
                    (r["phones"] or [""])[0],
                    parts[0]["update_time"],
                )


def address(raw, city, district, locality, region, roads, lat, lon):
    for label in (locality, region):
        place = tour.plain(label)
        if (
            place
            and place not in (city, district, "台灣")
            and re.fullmatch(r"[\u3400-\u9fff]{1,5}[鄉鎮區市縣]", place)
        ):
            return None
    raw = tour.plain(raw)
    if not raw or not tw.safe(raw, 96) or BAD_ADDRESS.search(raw):
        return None
    raw = re.sub(r"^(?:台灣)?(?:\d{3,6}\s*)?(?:台灣)?", "", raw)
    raw = raw.removeprefix(city).strip().removeprefix(district).strip()
    if (
        raw.startswith(tuple(source.CITIES))
        or UNSUITABLE_AREA.match(raw)
        and not re.match(r".{1,4}[路街巷村里]", raw)
    ):
        return None
    if EN_ROAD.search(raw):
        if not re.search(r"(?i)\bno\.?\s*\d+|\d+號|^\d+[- ,]", raw):
            return None
        alias = roads.lookup(raw, lat, lon) if roads else ""
        return alias, city + district + " " + raw
    raw = re.sub(r"\s+", "", raw)
    if re.search(r"[縣區鄉鎮]", raw[:5]) and not tw.ROAD.match(raw):
        return None
    if not re.search(r"[\u3400-\u9fff]{1,15}\d+(?:[-之]\d+)?號", raw):
        if re.fullmatch(r".+(?:路|街|巷|弄|段)\d+(-\d+)?", raw):
            return "", city + district + raw
        return None
    if raw.count("號") != 1 or re.search(r"號.{0,4}(?:路|街|巷)", raw):
        return None
    street, _ = tw.street_and_address(
        {"addr:full": city + district + raw}, city, district
    )
    return street, city + district + raw


def classify(row, region, day, roads=None, tax=None):
    ref, raw, x, y, cat, hierarchy, c, _status, addr, locality, area, number, date = row
    if not region:
        return None, "boundary"
    city, district = region
    name = tw.safe(tour.plain(raw), 65)
    if (
        not name
        or len(tw.norm(name)) < 2
        or tw.norm(name) in GENERIC
        or not re.search(r"[A-Za-z\u3400-\u9fff]", name)
    ):
        return None, "name"
    if BAD.search(name) or tour.UNSUITABLE.search(name) or tw.NONRETAIL.search(name):
        return None, "unsuitable"
    if not date or not 0 <= (day - dt.date.fromisoformat(date[:10])).days <= 120:
        return None, "age"
    fixed = not (
        not number
        or not re.fullmatch(r"\+886[2-8]\d{7,8}", number)
        or number[4] not in LINES[city]
        or re.search(r"(\d)\1{5}$", number)
    )
    if not fixed and (not tax or c < 0.90 or (number and not re.fullmatch(r"\+8869\d{8}", number))):
        return None, "non_fixed_or_invalid"
    kind = KINDS.get(cat)
    if not kind and "restaurant" in hierarchy and cat.endswith("restaurant"):
        kind = "restaurant"
    if not kind:
        return None, "non_storefront"
    where = address(addr, city, district, locality, area, roads, y, x)
    if not where:
        return None, "address"
    phone = tw.tw_phone({"phone": number}) if fixed else ""
    if not fixed:
        confirmed = where[1]
        if EN_ROAD.search(addr):
            # 英文門牌僅用唯一匹配的路網中文別名。不能略過巷弄或樓層。
            number_match = re.match(r"(?i)^(?:no\.?\s*)?(\d+(?:[-之]\d+)?)號?\s*,", tour.plain(addr))
            if not where[0] or not number_match or re.search(
                r"(?i)\b(?:lane|ln|alley|aly|fl|floor|room|unit|suite|basement)\b|樓|巷|弄|\d+f\b", addr
            ):
                return None, "ambiguous_number"
            confirmed = city + district + where[0] + number_match[1] + "號"
        if not registry.matches(tax, name, confirmed, kind):
            return None, "unconfirmed_registry"
    if fixed and not phone:
        return None, "invalid_phone"
    street, full = where
    # 較低信心只接受近期更新、且能從獨立路網核對位置的門市。
    if c < 0.90 and (
        not street
        or not roads
        or not (EN_ROAD.search(addr) or roads.confirms(street, y, x))
        or (day - dt.date.fromisoformat(date[:10])).days > 60
    ):
        return None, "no_road_confirmation"
    base = cat.removesuffix("_restaurant")
    # 不由第三方分類聲稱過敏原、宗教認證或精確菜單。
    cuisine = base if base in CUISINES else ""
    _, tags = tw.cues({"cuisine": cuisine}, kind, name)
    if cat in LABELS and LABELS[cat] not in tags:
        tags.append(LABELS[cat])
    if re.search("預約制|需預約|須預約", name):
        tags.append("需預約")
    return {
        "id": "tw-ov-" + ref,
        "country": "TW",
        "name": name,
        "lat": round(y, 6),
        "lon": round(x, 6),
        "city": city,
        "district": district,
        "street": street,
        "address": full,
        "kind": kind,
        "cuisine": cuisine,
        "tags": list(dict.fromkeys(tags))[:12],
        "hours": "",
        "phone": phone,
        "source": SOURCE if fixed else registry.DATASET,
        "web": "",
        "checked": day.isoformat(),
        "edited": date[:10],
    }, None


def excluded(row, hold, tax=None):
    ref, name, _x, _y, _cat, _hierarchy, c, status, addr, _, _, number, _date = row
    if "tw-ov-" + ref in hold:
        return "held"
    if (
        status not in (None, "open")
        or tour.STOPPED.search(name or "")
        or tw.closure({"name": name or ""})
    ):
        return "suspended"
    if c is None or not math.isfinite(c) or not MIN_CONFIDENCE <= c <= 1:
        return "confidence"
    if not addr or (not number and not tax):
        return "no_contact_or_address"
    return ""


def address_key(p):
    """將已對準的門牌用於去重。原始地址不變，不把巷弄門牌合併至主要道路。"""
    addr = p.get("address", "")
    street = p.get("street")
    if street and p.get("district") and EN_ROAD.search(addr):
        n = re.search(r"(?i)\bno\.?\s*(\d+(?:[-之]\d+)?)號?\s*,", addr)
        if n and not re.search(
            r"(?i)\b(?:lane|ln|alley|aly|fl|floor)\b|樓|巷|弄", addr
        ):
            addr = p["city"] + p["district"] + street + n[1] + "號"
    return tour.key(re.sub(r"(?<=\d)[-之](?=\d)", "之", addr))


def extract(files, receipt, areas, rows, existing, closed, guide, hold, feed, roads, tax=None):
    day = dt.date.fromisoformat(receipt["timestamp"][:10])
    index = tour.index_base(rows, existing, closed, guide, hold)
    suspended = set(hold) | set(closed)
    for r in tour.read_feed(feed)[1]:
        if tour.ref(r) not in suspended:
            continue
        city, _, _, addr = tour.address(r)
        index.add(
            {
                "id": tour.ref(r),
                "name": tour.clean_name(r),
                "lat": r["PositionLat"],
                "lon": r["PositionLon"],
                "city": city,
                "address": addr,
                "phone": tour.phone(r),
            },
            "suspended",
        )

    used = {
        address_key(p)
        for group in (existing, guide)
        for p in group
        if p.get("country") == "TW"
        and p.get("address")
        and re.search(r"\d+號", p["address"])
    }
    pending = []
    removed = set()
    reasons = Counter()
    seen = set()
    manual = {GUIDE_GERS[p["id"]]: p for p in guide if p["id"] in GUIDE_GERS}
    for row in read_rows(files):
        (
            ref,
            name,
            x,
            y,
            _cat,
            _hierarchy,
            _c,
            _status,
            addr,
            _loc,
            _area,
            number,
            _date,
        ) = row
        if not GERS.fullmatch(ref) or ref in seen:
            raise ValueError("GERS 格式或唯一性異常")
        seen.add(ref)
        reason = excluded(row, suspended, tax)
        if ref in manual:
            g = manual[ref]
            if (
                reason in ("suspended", "held")
                or math.hypot((x - g["lon"]) * 101000, (y - g["lat"]) * 111200) > 120
                or tour.key(g["name"]) != tour.key(name or "")
            ):
                raise ValueError("精選店家月版狀態、名稱或座標衝突，須人工複核")
            reason = "match_guide"
        if reason:
            reasons[reason] += 1
            if reason in ("suspended", "held"):
                idx = "tw-ov-" + ref
                removed.add(idx)
                index.add(
                    {
                        "id": idx,
                        "name": name or "",
                        "lat": y,
                        "lon": x,
                        "phone": number or "",
                        "address": addr or "",
                    },
                    "suspended",
                )
            continue
        pending.append(row)
    if manual.keys() - seen:
        raise ValueError("精選店家位置來源缺失，須人工複核")
    if not pending:
        raise ValueError("Overture 沒有台灣餐飲候選")
    regions = source.locate(areas, [(r[0], r[3], r[2], None, None) for r in pending])
    candidates = []
    coords = defaultdict(set)
    doors = defaultdict(set)
    numbers = defaultdict(set)
    for row, region in zip(pending, regions, strict=True):
        p, reason = classify(row, region, day, roads, tax)
        if reason:
            reasons[reason] += 1
            continue
        addr = address_key(p)
        if addr in used:
            reasons["existing_address"] += 1
            continue
        pt = (p["lat"], p["lon"])
        coords[pt].add(addr)
        doors[addr].add(tour.key(p["name"]))
        if p["phone"]:
            numbers[p["phone"]].add(addr)
        candidates.append((-row[6], p["id"], p, addr, pt))
    del pending, regions
    places = []
    for _, _, p, addr, pt in sorted(candidates):
        if addr in used:
            reasons["repeated_door"] += 1
            continue
        if len(coords[pt]) > 1 or len(doors[addr]) > 1 or (p["phone"] and len(numbers[p["phone"]]) > 1):
            reasons["ambiguous_contact_or_location"] += 1
            continue
        tel = tour.telephone(p["phone"])
        if index.tel.get(tel):
            reasons["phone_match"] += 1
            continue
        hits = index.matches(p)
        if hits:
            reasons["match_" + min(x[0] for x in hits)] += 1
            continue
        used.add(addr)
        places.append(p)
        index.add(p, "overture")
    places.sort(key=lambda p: p["id"])
    if len(places) + sum(reasons.values()) != len(seen):
        raise ValueError("Overture 筆數核對失敗")
    stats = {
        **receipt,
        "license": "CDLA-Permissive-2.0",
        "inputCount": len(seen),
        "excluded": dict(sorted(reasons.items())),
        "total": len(places),
        "closedCandidates": len(removed),
        "registryMatches": sum(p["source"] == registry.DATASET for p in places),
        "byCity": dict(sorted(Counter(p["city"] for p in places).items())),
        "districts": len({(p["city"], p["district"]) for p in places}),
        "counts": {
            k: sum(bool(p[k]) for p in places)
            for k in ("phone", "street", "address", "hours")
        },
    }
    return {"places": places, "closed": sorted(removed), "report": stats}
