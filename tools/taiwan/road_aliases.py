"""以開放街圖雙語道路核對英文地址。只回傳查詢別名，不補寫店址。"""

import math
import re
import unicodedata
from array import array
from functools import lru_cache
from pathlib import Path

import osmium

# 經緯各 0.004 度，在台灣一格約 400 公尺。查詢固定掃描本格及相鄰八格。
_GRID = 250
_DISTANCE = 120
_ROAD_TYPES = {
    "rd": "road",
    "road": "road",
    "st": "street",
    "street": "street",
    "ave": "avenue",
    "avenue": "avenue",
    "blvd": "boulevard",
    "boulevard": "boulevard",
}
_DIRECTIONS = {"n": "north", "s": "south", "e": "east", "w": "west"}
_TYPES = "|".join(_ROAD_TYPES)
_SECTION = re.compile(r"\bsec(?:tion)?\.?\s*([1-9][0-9]?)\b")
_STREET = re.compile(rf"([a-z0-9][a-z0-9. '\-]{{0,67}}?)\s+({_TYPES})\.?")
_ENDINGS = re.compile(rf"\b(?:{_TYPES})\b")
_ZH = re.compile(
    r"([一-龥0-9]{1,21}?(?:大道|路|街))([一二三四五六七八九十0-9]{1,3}段)?"
)
_CJK_ROAD = re.compile(r"[一-龥]{1,20}(?:路|街|大道)(?:[一二三四五六七八九十0-9]+段)?")
_CHINESE_NUMBERS = {
    "": 0,
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_SKIP = {
    "proposed",
    "construction",
    "abandoned",
    "disused",
    "demolished",
    "razed",
    "removed",
    "planned",
}
_ALLOWED = {
    "primary",
    "secondary",
    "tertiary",
    "residential",
    "unclassified",
    "service",
    "trunk",
    "living_street",
    "pedestrian",
    "road",
}


def _number(section):
    if not section:
        return 0
    text = section[:-1]
    if text.isdigit():
        return int(text) or -1
    if "十" in text:
        before, _, after = text.partition("十")
        if before in _CHINESE_NUMBERS and after in _CHINESE_NUMBERS:
            return (_CHINESE_NUMBERS[before] or 1) * 10 + _CHINESE_NUMBERS[after]
    return _CHINESE_NUMBERS.get(text, -1)


def _english(text, *, address=False):
    """保留方向、數字、路型與段號，不做部分字串或相似讀音比對。"""
    if not isinstance(text, str) or not 1 <= len(text) <= 320:
        return None
    text = unicodedata.normalize("NFKD", text.casefold().replace("’", "'"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    if any(c in text for c in ";/&<>|\n\r\0"):
        return None
    if len(_ENDINGS.findall(text)) != 1:
        return None
    sections = _SECTION.findall(text)
    if len(sections) > 1 or len(re.findall(r"\bsec(?:tion)?\b", text)) != len(sections):
        return None
    section = int(sections[0]) if sections else 0
    # 段號可在前或後，須與街名相連。分隔符可為逗點、空格或兩者。
    parts = [p.strip() for p in text.split(",") if p.strip()]
    roads = [i for i, p in enumerate(parts) if _ENDINGS.search(p)]
    if len(roads) != 1:
        return None
    i = roads[0]
    chunk = parts[i]
    if section:
        if _SECTION.search(chunk):
            if not (
                _SECTION.match(chunk) or re.search(r"\bsec(?:tion)?\.?\s*\d+$", chunk)
            ):
                return None
            chunk = _SECTION.sub("", chunk).strip()
        elif not any(
            _SECTION.fullmatch(parts[j]) for j in (i - 1, i + 1) if 0 <= j < len(parts)
        ):
            return None
    if not address and any(
        j != i and not _SECTION.fullmatch(p) for j, p in enumerate(parts)
    ):
        return None
    road = _STREET.fullmatch(chunk)
    if not road:
        return None
    words = road[1].replace(".", "").replace("'", "").replace("-", "").split()
    if len(words) > 1 and words[-1] in _DIRECTIONS:
        words[-1] = _DIRECTIONS[words[-1]]
    if not words or not any(c.isalpha() for c in words[0]):
        return None
    return "".join(words), _ROAD_TYPES[road[2]], section


@lru_cache(maxsize=32768)
def _pair(chinese, english):
    zh = unicodedata.normalize("NFKC", chinese).strip().replace("臺", "台")
    m = _ZH.fullmatch(zh)
    if not m or any(c in zh for c in "巷弄衖"):
        return None
    key = _english(english)
    if not key or key[2] != _number(m[2]):
        return None
    # 社群資料偶有同一條道路中英路型對不上。捨棄衝突，不進行補譯。
    if (
        (m[1].endswith("街") and key[1] != "street")
        or (m[1].endswith("路") and key[1] != "road")
        or (m[1].endswith("大道") and key[1] not in {"avenue", "boulevard"})
    ):
        return None
    return key, zh


def _scales(lat):
    # WGS84 橢球的子午圈半徑及卯酉圈半徑，供短距離點到線段量測。
    phi = math.radians(lat)
    q = 1 - 0.00669437999014 * math.sin(phi) ** 2
    a = 6378137 * math.pi / 180
    return a * math.cos(phi) / math.sqrt(q), a * (1 - 0.00669437999014) / q**1.5


class Roads:
    def __init__(self):
        self.cells = {}
        self.segments = array("d")
        self.names = []
        self._ids = {}
        self.by_name = {}

    def _add(self, key, zh, points):
        self.by_name.setdefault(zh, set()).add(key)
        label = self._ids.get(zh)
        if label is None:
            label = self._ids[zh] = len(self.names)
            self.names.append(zh)
        previous = None
        for lon, lat in points:
            first, previous = previous, (lon, lat)
            if first is None or first == previous:
                continue
            x, y = first
            # 跳過行政區外或異常長的跨區段，避免無界的格網擴張。
            if not (
                117 <= x <= 123
                and 19 <= y <= 27
                and 117 <= lon <= 123
                and 19 <= lat <= 27
            ):
                continue
            if max(abs(lon - x), abs(lat - y)) > 0.025:
                continue
            idx = len(self.segments)
            self.segments.extend((x, y, lon, lat))
            i1, i2 = sorted((int(x * _GRID), int(lon * _GRID)))
            j1, j2 = sorted((int(y * _GRID), int(lat * _GRID)))
            for i in range(i1, i2 + 1):
                for j in range(j1, j2 + 1):
                    self.cells.setdefault((key, i, j), {}).setdefault(
                        label, array("I")
                    ).append(idx)

    def lookup(self, freeform, lat, lon):
        """只回傳 120 公尺內唯一相符的中文路名，沒有明確對照時回傳空字串。"""
        if not (
            isinstance(lat, (int, float))
            and isinstance(lon, (int, float))
            and 19 <= lat <= 27
            and 117 <= lon <= 123
        ):
            return ""
        key = _english(freeform, address=True)
        if not key:
            return ""
        return self._nearby(key, lat, lon, freeform)

    def confirms(self, street, lat, lon):
        """中文門牌以相同路名及段號核對，不由附近道路反推街道。"""
        return any(
            self._nearby(key, lat, lon, "") == street
            for key in self.by_name.get(street, ())
        )

    def _nearby(self, key, lat, lon, freeform):
        sx, sy = _scales(lat)
        gridx, gridy = int(lon * _GRID), int(lat * _GRID)
        answer = None
        segments = self.segments
        for i in range(gridx - 1, gridx + 2):
            for j in range(gridy - 1, gridy + 2):
                candidates = self.cells.get((key, i, j))
                if not candidates:
                    continue
                for label, offsets in candidates.items():
                    if label == answer:
                        continue
                    for offset in offsets:
                        x, y, u, v = segments[offset : offset + 4]
                        dx, dy = (u - x) * sx, (v - y) * sy
                        px, py = (lon - x) * sx, (lat - y) * sy
                        t = max(0, min(1, (px * dx + py * dy) / (dx * dx + dy * dy)))
                        if (px - t * dx) ** 2 + (py - t * dy) ** 2 <= _DISTANCE**2:
                            if answer is not None:
                                return ""
                            answer = label
                            break
        if answer is None:
            return ""
        result = self.names[answer]
        if any(
            not value.endswith(result)
            for value in _CJK_ROAD.findall(freeform.replace("臺", "台"))
        ):
            return ""
        return result


def build(pbf_path):
    """以與店家同一批的 OSM 來源建索引。暫用磁碟保存節點，僅雙語段常駐記憶體。"""
    path = Path(pbf_path)
    if not 0 < path.stat().st_size <= 550_000_000:
        raise ValueError("無效的區域檔大小")
    roads = Roads()
    ways = (
        osmium.FileProcessor(path, osmium.osm.NODE | osmium.osm.WAY)
        .with_locations("sparse_file_array")
        .with_filter(osmium.filter.EntityFilter(osmium.osm.WAY))
        .with_filter(osmium.filter.KeyFilter("name:en"))
    )
    for way in ways:
        tags = way.tags
        if tags.get("highway") not in _ALLOWED:
            continue
        pair = _pair(tags.get("name", ""), tags.get("name:en", ""))
        if not pair or any(k.partition(":")[0] in _SKIP and v != "no" for k, v in tags):
            continue
        if not all(n.location.valid() for n in way.nodes):
            continue
        roads._add(*pair, ((n.lon, n.lat) for n in way.nodes))
    _pair.cache_clear()
    return roads
