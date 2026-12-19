"""下載 Overture Places 與臺灣相交的 Parquet 列群，離線重驗範圍與雜湊。

稀疏檔未下載的部分不含資料，只能讀取 open_snapshot 回傳的列群。
"""

from __future__ import annotations

import datetime as dt
import hashlib
import http.client
import json
import math
import re
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

STAC = "https://stac.overturemaps.org/"
URL = STAC + "catalog.json"
S3 = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/release/"
RELEASE = r"20[0-9]{2}-[0-9]{2}-[0-9]{2}\.[0-9]{1,2}"
UUID = r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}"
ITEM = r"([0-9]{5})/\1\.json"
TW = (118, 21.7, 122.2, 26.5)
MIB = 1 << 20
FOOT = 4 * MIB
TARGET = 12 * MIB
MAX_JSON = 2 * MIB
MAX_FILE = 2048 * MIB
MAX_DOWNLOAD = 512 * MIB
MAX_AGE = 45
REQUIRED = {
    "id",
    "geometry",
    "confidence",
    "operating_status",
    "names.primary",
    "basic_category",
    "taxonomy.primary",
    "taxonomy.hierarchy.list.element",
    "addresses.list.element.country",
    "addresses.list.element.freeform",
    "addresses.list.element.locality",
    "addresses.list.element.region",
    "sources.list.element.property",
    "sources.list.element.dataset",
    "sources.list.element.license",
    "sources.list.element.update_time",
    "phones.list.element",
}
BBOX = ["bbox.xmin", "bbox.ymin", "bbox.xmax", "bbox.ymax"]


def _check(ok, message):
    if not ok:
        raise ValueError("Overture " + message)


def _json(raw):
    def unique(pairs):
        data = dict(pairs)
        _check(len(data) == len(pairs), "重複 JSON 欄位")
        return data

    def invalid(_):
        raise ValueError("Overture 不接受非有限數字")

    _check(0 < len(raw) <= MAX_JSON, "JSON 大小異常")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def _pack(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Overture 不接受重新導向")


def _allowed(url, binary):
    if binary:
        pattern = (
            re.escape(S3)
            + RELEASE
            + r"/theme=places/type=place/part-[0-9]{5}-"
            + UUID
            + r"-c000\.zstd\.parquet"
        )
    else:
        if url == URL:
            return True
        pattern = (
            re.escape(STAC)
            + RELEASE
            + r"/places/place/(?:collection\.json|"
            + ITEM
            + ")"
        )
    return re.fullmatch(pattern, url) is not None


def _get(url, span=None, size=None, tag=None):
    """所有網路連線都經過此處。區間為半開 [start, end)，HTTP 尾端改用 end-1。"""
    _check(_allowed(url, span is not None), "網址不在允許清單")
    headers = {
        "User-Agent": "AJI-FoodAtlas/1.0 (+https://tsy9542.github.io/aji-graph/)",
        "Accept-Encoding": "identity",
    }
    if span is not None:
        start, end = span
        _check(
            0 <= start < end <= size <= MAX_FILE and end - start <= 2 * TARGET,
            "請求區間無效",
        )
        headers["Range"] = f"bytes={start}-{end - 1}"
        if tag:
            headers["If-Match"] = tag
    for attempt in range(3):
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.build_opener(_NoRedirect()).open(
                request, timeout=90
            ) as r:
                _check(
                    r.url == url
                    and r.headers.get("Content-Encoding", "identity") == "identity",
                    "網址或內容編碼異常",
                )
                if span is None:
                    _check(r.status == 200, "目錄回應異常")
                    return _json(r.read(MAX_JSON + 1))
                expected = f"bytes {start}-{end - 1}/{size}"
                _check(
                    r.status == 206
                    and r.headers.get_all("Content-Range") == [expected]
                    and r.headers.get_all("Content-Length") == [str(end - start)],
                    "HTTP 範圍或長度不符",
                )
                etag = r.headers.get("ETag", "")
                _check(
                    re.fullmatch(r'"[a-f0-9]{32}(?:-[0-9]{1,6})?"', etag)
                    and (not tag or tag == etag),
                    "物件版本變動或未提供 ETag",
                )
                body = r.read(end - start + 1)
                _check(len(body) == end - start, "區間截短")
                return body, etag
        except (
            urllib.error.URLError,
            TimeoutError,
            ConnectionError,
            http.client.IncompleteRead,
        ) as exc:
            if attempt == 2 or (
                isinstance(exc, urllib.error.HTTPError)
                and exc.code not in (429, 500, 502, 503, 504)
            ):
                raise
            time.sleep(2**attempt)


def _date(version):
    _check(re.fullmatch(RELEASE, version), "版本格式變動")
    day = dt.date.fromisoformat(version[:10])
    _check(
        0 <= (dt.datetime.now(dt.UTC).date() - day).days <= MAX_AGE, "版本過期或在未來"
    )
    return day.isoformat() + "T00:00:00Z"


def _links(stac, rel):
    return [x["href"] for x in stac["links"] if x["rel"] == rel]


def _latest(root):
    version = root["latest"]
    _date(version)
    _check(
        root["type"] == "Catalog"
        and root["id"] == "Overture Releases"
        and _links(root, "self") == [URL]
        and [
            x["href"]
            for x in root["links"]
            if x["rel"] == "child" and x.get("latest") is True
        ]
        == [STAC + version + "/catalog.json"],
        "最新版本與目錄不一致",
    )
    return version


def _intersects(bounds):
    _check(
        len(bounds) == 4
        and all(type(x) in (int, float) and math.isfinite(x) for x in bounds),
        "範圍座標格式異常",
    )
    a, b, c, d = bounds
    _check(-180 <= a <= c <= 180 and -90 <= b <= d <= 90, "範圍座標超界")
    return a <= TW[2] and b <= TW[3] and c >= TW[0] and d >= TW[1]


def _collection_url(version):
    return STAC + version + "/places/place/collection.json"


def _items(version, collection):
    url = _collection_url(version)
    boxes = collection["extent"]["spatial"]["bbox"]
    links = _links(collection, "item")
    _check(
        collection["type"] == "Collection"
        and collection["id"] == "place"
        and _links(collection, "self") == [url]
        and 1 <= len(links) <= 128
        and len(links) == collection["partition:file_count"] == len(boxes) - 1
        and _intersects(boxes[0]),
        "資料集或檔案數目不一致",
    )
    selected = {}
    for i, (link, box) in enumerate(zip(links, boxes[1:], strict=True)):
        key = f"{i:05d}"
        _check(
            link == url.removesuffix("collection.json") + f"{key}/{key}.json",
            "分區順序或路徑異常",
        )
        if _intersects(box):
            selected[key] = (link, box)
    _check(1 <= len(selected) <= 4, "交集檔案數量異常")
    return selected


def _asset(version, key, link, box, item):
    prop = item["properties"]
    _check(
        item["type"] == "Feature"
        and item["collection"] == "place"
        and item["id"] == key
        and item["bbox"] == box
        and _links(item, "self") == [link]
        and _links(item, "collection") == [_collection_url(version)]
        and prop["datetime"] == _date(version),
        "分區中繼資料不符",
    )
    aws = item["assets"]["aws"]
    prefix = f"{S3}{version}/theme=places/type=place/part-{key}-"
    url, size = aws["href"], aws["file:size"]
    _check(
        aws["type"] == "application/vnd.apache.parquet"
        and url.startswith(prefix)
        and _allowed(url, True)
        and type(size) is int
        and FOOT + 4 < size <= MAX_FILE,
        "S3 路徑、資料類別或檔案長度不符",
    )
    return url, size


def _plan(footer, size, prop):
    """按各欄實際頁面起點、壓縮長度及統計值決定需要的位元組區間。"""
    _check(len(footer) == FOOT and footer[-4:] == b"PAR1", "Parquet 尾碼異常")
    n = int.from_bytes(footer[-8:-4], "little")
    _check(0 < n <= FOOT - 8, "Parquet 中繼資料過大或缺漏")
    with pq.ParquetFile(
        pa.BufferReader(footer),
        thrift_string_size_limit=FOOT,
        thrift_container_size_limit=1_000_000,
        arrow_extensions_enabled=False,
    ) as reader:
        m = reader.metadata
    _check(
        m.serialized_size == n
        and m.num_row_groups == prop["num_row_groups"]
        and 1 <= m.num_row_groups <= 2048
        and m.num_rows == prop["num_rows"]
        and 1 <= m.num_rows <= 20_000_000
        and 4 <= m.num_columns <= 128,
        "Parquet 筆數或結構異常",
    )
    fields = [m.row_group(0).column(i).path_in_schema for i in range(m.num_columns)]
    _check(
        len(set(fields)) == len(fields) and REQUIRED.union(BBOX) <= set(fields),
        "Parquet 缺少必要欄位",
    )
    coords = [fields.index(name) for name in BBOX]
    groups, blocks = [], []
    previous = 4
    for i in range(m.num_row_groups):
        group = m.row_group(i)
        _check(
            0 < group.num_rows <= 100_000 and 0 < group.total_byte_size <= 64 * MIB,
            "列群大小異常",
        )
        columns = [group.column(j) for j in range(m.num_columns)]
        for j, col in enumerate(columns):
            data, dictionary = col.data_page_offset, col.dictionary_page_offset
            start = data if dictionary is None else min(data, dictionary)
            end = start + col.total_compressed_size
            _check(
                not col.file_path
                and col.compression == "ZSTD"
                and col.path_in_schema == fields[j]
                and 0 < col.total_uncompressed_size <= 64 * MIB
                and previous <= start <= data < end <= size - n - 8
                and (dictionary is None or start <= dictionary < end),
                "列群欄位偏移或壓縮格式異常",
            )
            if j == 0:
                first = start
            previous = end
        stats = [columns[j].statistics for j in coords]
        _check(
            all(s and s.has_min_max and s.num_values == group.num_rows for s in stats),
            "缺少完整的座標範圍統計",
        )
        if not _intersects([stats[0].min, stats[1].min, stats[2].max, stats[3].max]):
            continue
        groups.append(i)
        stop = min(end, size - FOOT)
        if first >= stop:
            continue
        _check(stop - first <= 2 * TARGET, "單列群過大")
        if blocks and first - blocks[-1][1] < 65536 and stop - blocks[-1][0] <= TARGET:
            blocks[-1][1] = stop
        else:
            blocks.append([first, stop])
    _check(len(blocks) <= 128, "區間數量過多")
    return groups, [[0, 4], *blocks, [size - FOOT, size]]


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _chunks(f, url, size, tag, spans):
    if tag is None:
        for start, end in spans:
            f.seek(start)
            yield start, end, f.read(end - start)
        return

    def take(span):
        return _get(url, span, size, tag)[0]

    # 保持區間順序，同時最多保留四段內容。
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i in range(0, len(spans), 4):
            batch = spans[i : i + 4]
            for (start, end), data in zip(batch, pool.map(take, batch), strict=True):
                yield start, end, data


def _process(folder, version, collection, items, online, expected=None):
    stamp = _date(version)
    selected = _items(version, collection)
    if not online:
        _check(
            set(items) == set(selected) and len(expected) == len(selected),
            "分區清單不符",
        )
    files, proof, total = [], [], 0
    for ordinal, (key, (link, box)) in enumerate(selected.items()):
        if online:
            items[key] = _get(link)
        item = items[key]
        url, size = _asset(version, key, link, box, item)
        path = folder / f"part-{key}.parquet"
        if not online:
            _check(
                path.is_file()
                and not path.is_symlink()
                and path.stat().st_size == size,
                "離線檔案大小或路徑異常",
            )
        with path.open("xb" if online else "rb") as f:
            if online:
                footer, tag = _get(url, (size - FOOT, size), size)
            else:
                tag = None
                f.seek(size - FOOT)
                footer = f.read(FOOT)
                _check(
                    expected[ordinal]["ranges"][-1]
                    == [size - FOOT, size, _digest(footer)],
                    "離線 Parquet 尾段摘要不符",
                )
            groups, spans = _plan(footer, size, item["properties"])
            total += sum(end - start for start, end in spans)
            _check(total <= MAX_DOWNLOAD, "下載範圍超過安全上限")
            hashes = []

            for start, end, data in _chunks(f, url, size, tag, spans[:-1]):
                _check(
                    len(data) == end - start and (start != 0 or data == b"PAR1"),
                    "檔頭或資料長度異常",
                )
                if online:
                    f.seek(start)
                    f.write(data)
                hashes.append([start, end, _digest(data)])
            if online:
                f.seek(size - FOOT)
                f.write(footer)
            hashes.append([size - FOOT, size, _digest(footer)])
        proof.append({"url": url, "size": size, "groups": groups, "ranges": hashes})
        if groups:
            files.append((path, groups))
    _check(files, "沒有相交列群")
    report = {
        "key": "Overture",
        "url": URL,
        "timestamp": stamp,
        "sha256": _digest(_pack(proof)),
    }
    return files, proof, report


def open_snapshot(output_dir):
    """離線重新推導列群及區間，校驗全部已下載內容，不讀取其他區間。"""
    folder = Path(output_dir)
    manifest = folder / "manifest.json"
    _check(
        not folder.is_symlink()
        and not manifest.is_symlink()
        and manifest.is_file()
        and manifest.stat().st_size <= MAX_JSON,
        "缺少有效清單",
    )
    data = _json(manifest.read_bytes())
    _check(data["schema"] == 1, "清單格式變更")
    _check(_digest(_pack(data["proof"])) == data["report"]["sha256"], "清單摘要不符")
    files, proof, report = _process(
        folder, data["version"], data["collection"], data["items"], False, data["proof"]
    )
    _check(data["proof"] == proof and data["report"] == report, "區間或摘要核對失敗")
    return files, report


def fetch(output_dir):
    """將資料存入新目錄，完成離線重驗後再就位，不覆寫已有快照。"""
    folder = Path(output_dir)
    _check(
        not folder.is_symlink()
        and (not folder.exists() or folder.is_dir() and not any(folder.iterdir())),
        "目的地須為新的或空白目錄",
    )
    folder.parent.mkdir(parents=True, exist_ok=True)
    version = _latest(_get(URL))
    collection = _get(_collection_url(version))
    items = {}
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".overture-") as tmp:
        stage = Path(tmp) / "snapshot"
        stage.mkdir()
        _, proof, report = _process(stage, version, collection, items, True)
        manifest = {
            "schema": 1,
            "version": version,
            "collection": collection,
            "items": items,
            "proof": proof,
            "report": report,
        }
        (stage / "manifest.json").write_bytes(_pack(manifest) + b"\n")
        files, verified = open_snapshot(stage)
        stage.rename(folder)
    return [(folder / path.name, groups) for path, groups in files], verified
