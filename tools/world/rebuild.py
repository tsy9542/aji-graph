"""離線重建日本、其他各國的味旅開放街圖樣本。輸出不含台灣資料。"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import math
import re
import sys
import tempfile
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import osmium
import phonenumbers as pn

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "osm"))
import make_catalog as osm

# 所有下載來源都由版本控制中的地區清單定義，不能由參數指定 URL。
for name in ("Hokkaido", "Chubu", "Tohoku", "Chugoku", "Shikoku"):
    osm.GEOFABRIK[name] = f"japan/{name.lower()}/{name.lower()}"

EXTRA = {
    "coffee": "咖啡",
    "cheese": "起司",
    "alcohol": "酒類",
    "wine": "葡萄酒",
    "beverages": "飲料",
    "deli": "熟食",
    "food_court": "美食街",
    "bubble_tea": "手搖飲",
    "juice_bar": "果汁",
    "biergarten": "啤酒花園",
}
osm.KINDS.update(EXTRA)
osm.FOODS.update(
    {
        "unagi": "鰻魚飯",
        "eel": "鰻魚",
        "katsu": "炸豬排",
        "wagashi": "和菓子",
        "kaiseki": "懷石料理",
        "japanese_noodle": "麵食",
        "teppanyaki": "鐵板燒",
        "kushikatsu": "炸串",
        "onigiri": "飯糰",
        "rice_ball": "飯糰",
        "gyudon": "牛丼",
        "tsukemen": "沾麵",
        "shabu_shabu": "涮涮鍋",
        "sukiyaki": "壽喜燒",
        "bento": "便當",
        "tonkotsu": "豚骨拉麵",
        "okinawan": "沖繩料理",
        "fugu": "河豚",
        "oyster": "牡蠣",
        "sake": "清酒",
        "matcha": "抹茶",
        "crepe": "可麗餅",
        "crepes": "可麗餅",
        "toast": "吐司",
        "korean_bbq": "韓式燒肉",
        "churros": "吉拿棒",
        "thai_curry": "泰式咖哩",
        "poke": "夏威夷生魚飯",
        "filipino": "菲律賓料理",
        "ethiopian": "衣索比亞料理",
        "pakistani": "巴基斯坦料理",
        "caribbean": "加勒比料理",
        "bavarian": "巴伐利亞料理",
        "georgian": "喬治亞料理",
        "belgian": "比利時料理",
        "persian": "波斯料理",
        "moroccan": "摩洛哥料理",
        "australian": "澳洲料理",
        "polish": "波蘭料理",
        "swedish": "瑞典料理",
        "british": "英式料理",
        "swiss": "瑞士料理",
    }
)
POINTS = [
    ("amenity", x)
    for x in [
        "restaurant",
        "cafe",
        "fast_food",
        "ice_cream",
        "pub",
        "bar",
        "food_court",
        "bubble_tea",
        "juice_bar",
        "biergarten",
    ]
]
POINTS += [
    ("shop", x)
    for x in [
        "bakery",
        "pastry",
        "tea",
        "chocolate",
        "confectionery",
        "coffee",
        "deli",
        "cheese",
        "beverages",
        "wine",
        "alcohol",
        "ice_cream",
    ]
]
INVALID_TEXT = re.compile(
    r"[\x00-\x1f\x7f-\x9f<>\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ufeff]|https?:|www\.|\d{8,}|\+\d[\d ().-]{7,}\d|\S+@\S+\."
)
CLOSURES = re.compile(
    r"\b(?:closed|fermé|fermée|cerrad[oa]|vacant|disused|ruins|relocated|inactive|shuttered|"
    r"gesloten|geschlossen|chius[ao]|zamknięt[aeoy]|stängt|fechad[ao]|encerrad[oa]|"
    r"закрыт[оа]?|зачинено|закрито|затворен|suljettu|lukket|stengt|đóng cửa|مغلق)\b"
    r"|結業|撤退|結束營業|休店|倒閉|已關閉|已关闭|執笠|閉鎖|暫停營業|廃業|移転|営業終了|閉業|休館|폐점|영업종료|ปิดถาวร",
    re.IGNORECASE,
)
INACTIVE = {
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
    "previous",
    "closed_date",
    "demolished_date",
    "decommissioned",
    "inactive",
}
BAD_NAME = osm.DROP_NAME | {
    "fastfood",
    "fast_food",
    "barbershop",
    "unknown",
    "n/a",
    "unnamed",
    "nameless",
    "none",
    "café",
    "未命名",
    "無名",
    "不明",
    "名称不明",
    "店名不明",
    "無題",
    "飲食店",
    "そば",
    "ラーメン",
    "居酒屋",
    "喫茶店",
    "パン屋",
    "카페",
    "식당",
    "餐馆",
    "咖啡店",
}


def read_config(scope, only):
    result = collections.defaultdict(list)
    cities = set()
    for row in (HERE / "regions.tsv").read_text(encoding="utf-8").splitlines():
        key, cc, city, lat, lon, radius, limit, tz, alias = row.split("\t")
        if (
            not re.fullmatch(r"[A-Za-z]+", key)
            or not re.fullmatch(r"[A-Z]{2}", cc)
            or cc == "TW"
            or key == "Taiwan"
            or (cc, city) in cities
        ):
            raise ValueError(f"invalid region: {row!r}")
        cities.add((cc, city))
        if scope != "all" and (cc == "JP") != (scope == "jp"):
            continue
        if only and key not in only:
            continue
        ZoneInfo(tz)
        if not (1 <= float(radius) <= 25 and 1 <= int(limit) <= 8000):
            raise ValueError("invalid region bounds")
        result[key].append(
            ([cc, city, float(lat), float(lon), tz, alias], float(radius), int(limit))
        )
    if not result or (only and set(only) != set(result)):
        raise ValueError("unknown source or source outside scope")
    return result


def usable(tags, day, cc):
    """缺時間與錯誤時間採不同規則。錯誤時間不可降級成缺時間。"""
    name, hours = tags.get("name", "").strip(), tags.get("opening_hours", "")
    if not 2 <= len(name) <= 80 or INVALID_TEXT.search(name + hours):
        return False
    if name.casefold() in BAD_NAME or not any(c.isalpha() for c in name):
        return False
    if tags.get("addr:country", cc).strip().upper() != cc:
        return False
    if (
        tags.get("access", "").strip().lower()
        in osm.NO_SERVICE | {"customers_only_private", "delivery"}
        or tags.get("seasonal", "no") != "no"
    ):
        return False
    if CLOSURES.search(name):
        return False
    for k, val in tags.items():
        v = val.strip().lower()
        key = k.partition(":")[0].lower()
        if key in INACTIVE and v not in {"no", "false"}:
            return False
        if key in {
            "status",
            "business_status",
            "operational_status",
            "amenity",
            "shop",
            "building",
        } and (v in INACTIVE or "closed" in v or "inactive" in v):
            return False
        if key in {
            "name",
            "description",
            "note",
            "status",
            "branch",
        } and CLOSURES.search(v):
            return False
        if key in {
            "name",
            "description",
            "opening_hours",
            "note",
            "status",
            "branch",
        } and osm.SUSPENDED.search(v):
            return False
    start = tags.get("start_date", "")
    if re.fullmatch(r"\d{4}(-\d{2}){0,2}", start) and start > day.isoformat():
        return False
    if "opening_hours" not in tags:
        return True
    return osm.allowed(tags) and osm.has_service(hours, day, cc)


def component(value, maxlen=160):
    text = value.strip()
    if len(text.encode("utf-8")) > maxlen or INVALID_TEXT.search(text):
        return ""
    return text


def location(v, t):
    """只使用節點本身的地址欄位，不把鄰近街道或行政區猜成店址。"""

    def first(*keys):
        return next((s for k in keys if (s := component(t.get("addr:" + k, "")))), "")

    street = first("street")
    district = first("district", "city_district", "suburb", "borough")
    if v["country"] == "JP":
        city = first("city")
        if city.endswith("区") and not district:
            district = city
        quarter = first("quarter", "place")
        block = first("neighbourhood")
        if block.isdecimal() and quarter and first("block_number"):
            block += "丁目"
        if not block.startswith(quarter):
            block = quarter + block
        if not any(c.isalpha() for c in block):
            block = ""
        if not t.get("addr:full") and (block or street):
            area = "".join(
                dict.fromkeys(
                    [first("province", "state"), city, district, street, block]
                )
            )
            number = "-".join(
                x for x in (first("block_number"), first("housenumber")) if x
            )
            v["address"] = area + number
    else:
        district = district or first("neighbourhood", "quarter")
    v["address"] = component(v["address"], 320)
    if street:
        v["street"] = street
    if district:
        v["district"] = district


def specific(v, tags, day):
    """沒有表定營業時間時要求近期且附其他可供辨認的資訊。"""
    if v["hours"]:
        return True
    if v["phone"] or v["address"] or v["cuisine"]:
        return True
    try:
        check = dt.date.fromisoformat(tags.get("check_date", ""))
    except ValueError:
        return False
    return 0 <= (day - check).days <= 365 and len(v["tags"]) > 1


def distance(x, y, a, b):
    return 111.2 * math.hypot(x - a, (y - b) * math.cos(math.radians(a)))


def known_copy(item, previous):
    for v in previous:
        if v.get("geoSource") == item["source"]:
            return True
        if distance(item["lat"], item["lon"], v["lat"], v["lon"]) > 0.16:
            continue
        key, other = osm.normalize(item["name"]), osm.normalize(v["name"])
        if key and (key in other or other in key):
            return True
        if v.get("phone") and v["phone"] == item["phone"]:
            return True
    return False


def process(path, regions, known, expected_hash=None):
    if not 0 < path.stat().st_size <= 550_000_000:
        raise ValueError(f"unexpected file size: {path}")
    with path.open("rb") as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
    if expected_hash and sha != expected_hash:
        raise ValueError(f"snapshot mismatch: {path}")
    source = osmium.FileProcessor(path, osmium.osm.NODE).with_filter(
        osmium.filter.TagFilter(*POINTS)
    )
    stamp = source.header.get("osmosis_replication_timestamp")
    day = dt.date.fromisoformat(stamp[:10])
    age = (dt.datetime.now(dt.UTC).date() - day).days
    if age < 0 or (age > 14 and not expected_hash):
        raise ValueError(f"stale or future snapshot: {path}")
    buckets = collections.defaultdict(list)
    for n in source:
        if not n.location.valid() or not n.tags.get("name"):
            continue
        elapsed = (day - n.timestamp.date()).days
        if not 0 <= elapsed <= 730:
            continue
        x, y = n.location.lat, n.location.lon
        nearby = [
            (distance(x, y, a, b), r, cc, city)
            for (cc, city, a, b, *_), r, _ in regions
            if abs(x - a) <= r / 111
        ]
        area = min((f for f in nearby if f[0] <= f[1]), default=None)
        if area is None:
            continue
        d, radius, cc, city = area
        t = dict(n.tags)
        if not usable(t, day, cc):
            continue
        t.setdefault("opening_hours", "")
        v = osm.prepare(n, t, cc, city, day)
        location(v, t)
        if (
            v["phone"]
            and pn.number_type(pn.parse(v["phone"])) == pn.PhoneNumberType.MOBILE
        ):
            v["phone"] = ""
        if not specific(v, t, day) or known_copy(v, known.get((cc, city), [])):
            continue
        # 同名分店如有公開分店名才區分。其餘同城只選一筆。
        branch = component(t.get("branch", ""))
        if (
            branch
            and len(branch) <= 32
            and branch not in v["name"]
            and len(v["name"] + branch) < 79
        ):
            v["name"] += " " + branch
        quality = (
            4 * bool(v["hours"])
            + 2 * bool(v["address"])
            + 1.5 * bool(v["phone"])
            + 2 * bool(v["cuisine"])
            + min(len(v["tags"]), 4) * 0.4
            - elapsed / 365
            - d / radius * 0.4
        )
        buckets[city].append((-quality, n.id, osm.normalize(t.get("brand", "")), v))
    return stamp, sha, buckets


def edition_limit(limit, source_day):
    """Expand the cap with the date of each new source, never the time of a rerun."""
    weeks = max(0, (source_day - dt.date(2026, 12, 18)).days // 7)
    return min(8000, limit * (100 + min(weeks, 50) * 2) // 100)


def sample(rows, quota):
    # 先為少數種類留位置，再依資訊完整度補足。品牌上限防止連鎖店壟斷。
    order = sorted(rows)
    by_kind = collections.defaultdict(list)
    for row in order:
        by_kind[row[-1]["kind"]].append(row)
    candidates = [t for group in by_kind.values() for t in group[: max(1, quota // 26)]]
    names, phones = set(), set()
    brands = collections.Counter()
    output = []
    for _, _, brand, item in sorted(candidates) + order:
        name = osm.normalize(item["name"])
        if not name or name in names or item["phone"] in phones:
            continue
        if brand and brands[brand] >= max(2, min(12, quota // 30)):
            continue
        brands[brand] += 1
        names.add(name)
        if item["phone"]:
            phones.add(item["phone"])
        output.append(item)
        if len(output) == quota:
            break
    return output


def save(output, payload):
    output.mkdir(parents=True, exist_ok=True)
    # 全部資料驗證成功才產生檔案。使用者端以本次成功退出為準才可發布。
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        for key, data in payload.items():
            (Path(tmp) / key).write_text(
                json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )
        for key in payload:
            (Path(tmp) / key).replace(output / key)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--scope", choices=["all", "jp", "world"], default="all")
    parser.add_argument("--only", nargs="+", metavar="SOURCE")
    parser.add_argument(
        "--guide", type=Path, default=HERE.parents[1] / "data" / "guide.json"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--fetch",
        action="store_true",
        help="refresh selected PBF files even when cached",
    )
    mode.add_argument(
        "--replay",
        type=Path,
        metavar="SNAPSHOTS",
        help="rebuild from hash-verified local archives",
    )
    args = parser.parse_args()
    regions = read_config(args.scope, args.only)
    hashes = (
        {
            r["key"]: r["sha256"]
            for r in json.loads(args.replay.read_text(encoding="utf-8"))
        }
        if args.replay
        else {}
    )
    known = collections.defaultdict(list)
    for item in json.loads(args.guide.read_text(encoding="utf-8")):
        if item["country"] != "TW":
            known[item["country"], item["city"]].append(item)
    selected, centers, manifests = [], [], []
    for key, zones in regions.items():
        path = args.raw / (key + ".osm.pbf")
        if args.fetch:
            args.raw.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=args.raw) as tmp:
                incoming = Path(tmp) / path.name
                osm.fetch(key, incoming)
                stamp, digest, buckets = process(incoming, zones, known)
                if not all(buckets.get(center[1]) for center, _, _ in zones):
                    raise ValueError(f"incomplete feed: {key}")
                incoming.replace(path)
            time.sleep(1)
        else:
            stamp, digest, buckets = process(
                path, zones, known, hashes[key] if args.replay else None
            )
        results = []
        for center, _, limit in zones:
            cc, city = center[:2]
            source_day = dt.date.fromisoformat(stamp[:10])
            picks = sample(buckets[city], edition_limit(limit, source_day))
            if not picks:
                raise ValueError(f"empty city: {key} {city}")
            centers.append(center)
            selected.extend(picks)
            results.append([cc, city, len(picks)])
        print(key, sum(x[2] for x in results), flush=True)
        manifests.append(
            {
                "key": key,
                "url": osm.download_url(key),
                "timestamp": stamp,
                "sha256": digest,
                "cities": results,
            }
        )
    if not selected or len({p["id"] for p in selected}) != len(selected):
        raise ValueError("duplicate node across source files or empty selection")
    selected.sort(key=lambda x: (x["country"], x["city"], x["id"]))
    data = {"centers.json": centers, "snapshots.json": manifests}
    for name, match in [("jp", True), ("world", False)]:
        records = [p for p in selected if (p["country"] == "JP") == match]
        if records:
            data[name + ".json"] = records
            print(name, len(records), "hours", sum(bool(p["hours"]) for p in records))
    save(args.out, data)


if __name__ == "__main__":
    main()
