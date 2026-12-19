"""從同一份 OSM 區域檔讀取食店點位及行政區界，不查詢地理編碼服務。"""

import datetime as dt
import hashlib
import re
from collections import defaultdict

import osmium as osm
import shapely as shp

AMENITY = {
    "restaurant",
    "cafe",
    "fast_food",
    "ice_cream",
    "pub",
    "bar",
    "food_court",
    "biergarten",
    "bubble_tea",
    "juice_bar",
}
SHOP = {
    "bakery",
    "pastry",
    "tea",
    "chocolate",
    "confectionery",
    "beverages",
    "coffee",
    "deli",
    "ice_cream",
    "alcohol",
    "wine",
    "cheese",
    "pasta",
}
# 這些標籤只是讀檔條件。綜合食品店、攤位及作坊仍須通過 build 的額外審核。
AMENITY_ALIASES = {
    "tea_house": "tea",
    "juice": "juice_bar",
    "icecream": "ice_cream",
    "coffee_shop": "coffee",
}
SHOP_ALIASES = {
    "bubble_tea": "bubble_tea",
    "juice_bar": "juice_bar",
    "juice": "juice_bar",
    "icecream": "ice_cream",
    "coffee_shop": "coffee",
    "patisserie": "pastry",
    "cake": "pastry",
    "fast_food": "fast_food",
}
SPECIALTY = {
    "food",
    "kiosk",
    "stall",
    "food_stall",
    "snack",
    "local_food",
    "bbq",
    "butcher",
    "seafood",
    "dairy",
    "greengrocer",
    "farm",
    "yes",
}
CRAFT = {"bakery", "confectionery"}
STALL = {"streetkitchen", "food_stall", "street_food"}
# 只有店名直接點出熟食或糕點的商店、餐飲攤位才可能入選。
# 不能因為紀念品店、雜貨店或外燴有營業時段，就視為可直接購買餐點。
REVIEW_SHOP = {"gift", "grocery"}
REVIEW_CRAFT = {"caterer"}
REVIEW_WORDS = re.compile(
    "餅|糕|糖|甜|麵包|烘焙|麻糬|豆花|蛋捲|蛋黃酥|巧克力|蜜餞|肉乾|肉脯|肉鬆|豆干|豆乾|"
    "飯糰|便當|餐盒|熟食|茶葉蛋|水餃|鍋貼|小籠包|牛肉麵|鹽酥雞|鹹酥雞|滷味|雞排"
)
PREPARED_DISH = {
    "curry",
    "beef_noodle",
    "beef_noodles",
    "rice_ball",
    "ramen",
    "sushi",
    "takoyaki",
    "fried_chicken",
    "bento",
    "pizza",
    "teppanyaki",
    "gyoza",
}


def food_amenity(value):
    # 有多個用途時，每一項均須是明確的餐飲類別。
    if not value:
        return ""
    parts = [part.strip() for part in value.split(";")]
    if all(part in AMENITY or part in AMENITY_ALIASES for part in parts):
        return AMENITY_ALIASES.get(parts[0], parts[0])
    return ""


def candidate(field, value):
    if field == "amenity":
        return bool(food_amenity(value)) or value in STALL
    if field == "shop":
        return value in SHOP or value in SHOP_ALIASES or value in SPECIALTY
    return field == "craft" and value in CRAFT


def special_candidate(tags):
    if tags.get("shop") in REVIEW_SHOP or tags.get("craft") in REVIEW_CRAFT:
        return any(
            REVIEW_WORDS.search(tags.get(field, ""))
            for field in (
                "name",
                "name:zh",
                "name:zh-Hant",
                "name:zh-TW",
                "name:zh-Hant-TW",
            )
        )
    return bool(
        tags.get("cuisine") in PREPARED_DISH
        and tags.get("opening_hours")
        and not any(tags.get(k) for k in FIELDS)
    )


FIELDS = ("amenity", "shop", "craft")
INACTIVE = {
    "disused",
    "abandoned",
    "removed",
    "demolished",
    "closed",
    "was",
    "vacant",
    "destroyed",
    "former",
    "razed",
    "previous",
}
ADMIN = ("7", "8", "9")

# 地圖開啟時的市區視角，非行政區幾何中心。歸屬一律由下方行政區多邊形判定。
CITIES = {
    "基隆市": (25.129, 121.741, "Keelung"),
    "台北市": (25.043, 121.532, "Taipei"),
    "新北市": (25.012, 121.464, "New Taipei"),
    "桃園市": (24.993, 121.301, "Taoyuan"),
    "新竹縣": (24.826, 121.014, "Hsinchu County"),
    "新竹市": (24.805, 120.970, "Hsinchu City"),
    "苗栗縣": (24.563, 120.821, "Miaoli"),
    "台中市": (24.149, 120.668, "Taichung"),
    "彰化縣": (24.079, 120.54, "Changhua"),
    "南投縣": (23.911, 120.685, "Nantou"),
    "雲林縣": (23.709, 120.543, "Yunlin"),
    "嘉義縣": (23.459, 120.292, "Chiayi County"),
    "嘉義市": (23.48, 120.45, "Chiayi City"),
    "台南市": (22.994, 120.208, "Tainan"),
    "高雄市": (22.633, 120.301, "Kaohsiung"),
    "屏東縣": (22.674, 120.49, "Pingtung"),
    "宜蘭縣": (24.755, 121.755, "Yilan"),
    "花蓮縣": (23.98, 121.604, "Hualien"),
    "台東縣": (22.757, 121.146, "Taitung"),
    "澎湖縣": (23.567, 119.57, "Penghu"),
    "金門縣": (24.433, 118.319, "Kinmen"),
    "連江縣": (26.158, 119.951, "Lienchiang Matsu"),
}


def centers():
    return [
        ["TW", name, lat, lon, "Asia/Taipei", alias]
        for name, (lat, lon, alias) in CITIES.items()
    ]


def read_pbf(path):
    """只收錄有座標的節點和可組裝的面。對面取內部代表點以避免凹多邊形的重心落在店外。"""
    if not 0 < path.stat().st_size <= 550_000_000:
        raise ValueError("無效的區域檔大小")
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    districts, subareas = geography(path)
    keys = ["admin_level", "cuisine"] + [
        prefix + field
        for prefix in ["", *(k + ":" for k in sorted(INACTIVE))]
        for field in FIELDS
    ]
    geom = osm.geom.WKBFactory()
    proc = (
        osm.FileProcessor(path)
        .with_locations("sparse_mem_array")
        .with_areas(osm.filter.KeyFilter(*keys))
        .with_filter(osm.filter.EntityFilter(osm.osm.NODE | osm.osm.AREA))
        .with_filter(osm.filter.KeyFilter(*keys))
    )
    stamp = proc.header.get("osmosis_replication_timestamp")
    day = dt.date.fromisoformat(stamp[:10])
    if not 0 <= (dt.datetime.now(dt.UTC).date() - day).days <= 7:
        raise ValueError("快照已超過七天或日期在未來")
    shapes, rows = {}, []
    for item in proc:
        keys = item.tags
        if (
            keys.get("boundary") == "administrative"
            and keys.get("admin_level") in ADMIN
        ):
            if item.is_area() and not item.from_way():
                try:
                    shape = shp.from_wkb(geom.create_multipolygon(item))
                except (RuntimeError, shp.errors.GEOSException):
                    continue
                if shape.is_valid and not shape.is_empty:
                    shapes[item.orig_id()] = shape
            continue
        active = any(candidate(k, keys.get(k, "")) for k in FIELDS)
        if not active:
            active = special_candidate(keys)
        if not active and not any(
            k.partition(":")[0] in INACTIVE and candidate(k.rpartition(":")[2], v)
            for k, v in dict(keys).items()
        ):
            continue
        if item.is_area():
            try:
                shape = shp.from_wkb(geom.create_multipolygon(item))
            except (RuntimeError, shp.errors.GEOSException):
                continue
            if shape.is_empty:
                continue
            point = shape.representative_point()
            entity = "way" if item.from_way() else "relation"
            key = f"{entity}/{item.orig_id()}"
            lat, lon = point.y, point.x
        else:
            key = f"node/{item.id}"
            if not item.location.valid():
                continue
            lat, lon = item.location.lat, item.location.lon
        rows.append((key, lat, lon, item.timestamp.date().isoformat(), dict(item.tags)))
    areas = []
    for idx, (city, district) in districts.items():
        if idx in shapes:
            area = shapes[idx]
        else:
            # 例如旗津區含遠洋島礁，區域檔可能截斷外圈。僅使用可在本檔組出的下轄里界。
            children = [shapes[k] for k in subareas[idx] if k in shapes]
            if not children:
                raise ValueError(f"{city}{district}缺少界線")
            area = shp.union_all(children)
        areas.append((idx, city, district, area))
    return areas, rows, stamp, digest


def geography(path):
    """行政區隸屬依 relation 的 subarea 成員。避免同名東、西區錯配。"""
    parents, names, subareas = {}, {}, defaultdict(list)
    rels = osm.FileProcessor(path, osm.osm.RELATION).with_filter(
        osm.filter.TagFilter(("boundary", "administrative"))
    )
    for rel in rels:
        level = rel.tags.get("admin_level")
        if level not in ("4", "7", "8"):
            continue
        name = (rel.tags.get("name:zh") or rel.tags.get("name", "")).replace("臺", "台")
        if level == "4":
            if name in CITIES:
                for m in rel.members:
                    if m.type == "r" and m.role == "subarea":
                        if m.ref in parents and parents[m.ref] != name:
                            raise ValueError("行政區隸屬衝突")
                        parents[m.ref] = name
        else:
            names[rel.id] = name
            subareas[rel.id] = [
                m.ref for m in rel.members if m.type == "r" and m.role == "subarea"
            ]
    regions = {i: (city, names[i]) for i, city in parents.items() if names.get(i)}
    if (
        any(
            not re.fullmatch(r"[一-龥]{1,8}[市區鄉鎮]", district)
            for _, district in regions.values()
        )
        or len(set(regions.values())) != 368
        or len(regions) != 368
        or set(parents.values()) != set(CITIES)
    ):
        raise ValueError("行政區數量變動，請複核縣市與鄉鎮區界")
    return regions, subareas


def locate(areas, rows):
    """以 WGS84 點位和完整區界做空間交集。沒有唯一歸屬的資料留待人工複核。"""
    geometries = [s for _, _, _, s in areas]
    shp.prepare(geometries)
    points = shp.points([(lon, lat) for _, lat, lon, _, _ in rows])
    tree = shp.STRtree(points)
    matches = tree.query(geometries, predicate="covers")
    result = {}
    for i, j in zip(*matches):
        if j in result:
            result[j] = None
        else:
            _, city, district, _ = areas[i]
            result[j] = city, district
    return [result.get(i) for i in range(len(rows))]
