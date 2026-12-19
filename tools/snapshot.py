"""將三區公開目錄與人工選店重建為一份可攜 SQLite 檔。

python -B tools/snapshot.py --data data --collector collector/target/release/aji-collector \
    --out ../AJI.sqlite

只讀本機已發布的分片、清單與來源紀錄。選填 --status，預設採 data/status.json。
資料目錄內的 hold.json 也會套用。兩份排除名單本身及審核備註不隨資料庫匯出。
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile
from urllib.parse import urlsplit

if __package__:
    from . import refresh
else:
    import refresh

SCOPES = ("tw", "jp", "world")
SKIP = {"temporary", "closed", "moved", "temporarily_closed", "permanently_closed",
        "closed_temporarily", "closed_permanently", "relocated", "suspended", "hold"}
SCHEMA = """
PRAGMA user_version=2;
CREATE TABLE about(key TEXT PRIMARY KEY, value TEXT NOT NULL) STRICT;
CREATE TABLE publication (
 scope TEXT PRIMARY KEY, manifest TEXT NOT NULL, sha256 TEXT NOT NULL,
 oldest_date TEXT NOT NULL, latest_date TEXT NOT NULL,
 input_count INTEGER NOT NULL, excluded_count INTEGER NOT NULL,
 included_count INTEGER NOT NULL, summary TEXT NOT NULL CHECK(json_valid(summary)),
 CHECK(input_count=excluded_count+included_count)
) STRICT;
CREATE TABLE parts (
 filename TEXT PRIMARY KEY, scope TEXT NOT NULL REFERENCES publication,
 gzip_bytes INTEGER NOT NULL, raw_bytes INTEGER NOT NULL,
 sha256 TEXT NOT NULL, records INTEGER NOT NULL
) STRICT;
CREATE TABLE sources (
 scope TEXT NOT NULL REFERENCES publication, source_key TEXT NOT NULL,
 url TEXT NOT NULL, snapshot_time_utc TEXT NOT NULL, sha256 TEXT NOT NULL,
 PRIMARY KEY(scope,source_key)
) STRICT;
CREATE TABLE centers (
 scope TEXT NOT NULL REFERENCES publication, country TEXT NOT NULL, city TEXT NOT NULL,
 lat REAL NOT NULL, lon REAL NOT NULL, timezone TEXT NOT NULL, alias TEXT NOT NULL,
 PRIMARY KEY(country,city)
) STRICT;
CREATE VIEW places AS SELECT v.id, v.country, v.city,
 nullif(json_extract(v.data,'$.district'),'') AS district,
 nullif(json_extract(v.data,'$.street'),'') AS street,
 json_extract(v.data,'$.name') AS name,
 json_extract(v.data,'$.kind') AS kind,
 json_extract(v.data,'$.cuisine') AS cuisine,
 json_extract(v.data,'$.tags') AS tags,
 json_extract(v.data,'$.address') AS address,
 v.lat, v.lon, json_extract(v.data,'$.hours') AS hours,
 json_extract(v.data,'$.phone') AS phone,
 json_extract(v.data,'$.web') AS website,
 json_extract(v.data,'$.note') AS note,
 json_extract(v.data,'$.tabelog') AS tabelog,
 json_extract(v.data,'$.source') AS source,
 json_extract(v.data,'$.geoSource') AS coordinate_source,
 v.checked AS snapshot_date,
 CASE WHEN v.region='snapshot' THEN nullif(json_extract(v.data,'$.edited'),'') END AS map_edit_date,
 nullif(json_extract(v.data,'$.edited'),'') AS source_edit_date,
 CASE WHEN v.id GLOB 'tw-tour-*' OR v.id GLOB 'tw-ov-*' THEN 'tw'
      WHEN v.region='curated' THEN 'guide' WHEN v.country='TW' THEN 'tw'
      WHEN v.country='JP' THEN 'jp' ELSE 'world' END AS scope,
 CASE WHEN v.id GLOB 'tw-tour-*' THEN '交通部觀光署'
      WHEN v.id GLOB 'tw-ov-*' THEN 'Overture Maps（Meta）'
      WHEN v.region='curated' THEN '人工選店' ELSE '開放街圖' END AS origin,
 '請向店家確認' AS operating_status
 FROM venue v WHERE v.listed=1 AND NOT EXISTS (SELECT 1 FROM hold h WHERE h.id=v.id);
CREATE VIEW place_tags AS SELECT p.id, t.value AS tag FROM places p,json_each(p.tags) t;
CREATE VIEW city_summary AS SELECT country,city,count(*) AS places,
 count(DISTINCT district) AS districts, count(DISTINCT street) AS streets,
 count(nullif(phone,'')) AS with_phone, count(nullif(hours,'')) AS with_hours
 FROM places GROUP BY country,city;
CREATE VIEW district_summary AS SELECT country,city,district,count(*) AS places,
 count(DISTINCT street) AS streets,count(nullif(hours,'')) AS with_hours
 FROM places WHERE district IS NOT NULL GROUP BY country,city,district;
"""


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def blocked_ids(data, status):
    hold = data / "hold.json"
    excluded = refresh.excludes(hold, allow_tw=True) if hold.exists() else set()
    if not status and not (data / "status.json").exists():
        return excluded
    decisions = refresh.read(status or data / "status.json", 16_000_000)
    refresh.require(isinstance(decisions, dict), "status.json must be keyed by id")
    for ref, decision in decisions.items():
        if isinstance(decision, dict):
            decision = decision.get("status", decision.get("state"))
        refresh.require(isinstance(decision, str), "invalid status")
        if decision.strip().lower().replace("-", "_").replace(" ", "_") in SKIP:
            excluded.add(ref)
    return excluded


def receipt(data, scope, checksum):
    path = data / (scope + "-sources.json")
    if not path.exists():
        return []
    doc = refresh.read(path, 8_000_000)
    refresh.require(doc["schema"] == 1 and doc["scope"] == scope and
                    doc["catalogSha256"] == checksum, f"invalid source receipt for {scope}")
    result = []
    for source in doc["sources"]:
        link = urlsplit(source["url"])
        if source["key"] in refresh.TW_ARCHIVES:
            allowed = scope == "tw" and source["url"] == refresh.TW_ARCHIVES[source["key"]]
        else:
            allowed = (link.scheme == "https" and link.netloc in
                       {"download.geofabrik.de", "download.bbbike.org"} and
                       not link.query and not link.fragment)
        refresh.require(allowed and
                        re.fullmatch("[a-f0-9]{64}", source["sha256"]),
                        "invalid archive metadata")
        stamp = datetime.fromisoformat(source["timestamp"])
        refresh.require(stamp.tzinfo is not None, "missing time zone on archive timestamp")
        result.append((scope, source["key"], source["url"],
                       stamp.astimezone(timezone.utc).isoformat(), source["sha256"]))
    refresh.require(result, "empty source receipt")
    refresh.require(len(set(r[1] for r in result)) == len(result), "duplicate source receipt")
    return result


def gather(data, excluded):
    records, publications, parts, sources, centers = {}, [], [], [], []
    seen = set()
    for scope in (*SCOPES, "guide"):
        path = data / (scope + ".json")
        sha = digest(path)
        manifest = refresh.read(path, 12_000_000)
        if scope == "guide":
            refresh.require(isinstance(manifest, list) and manifest, "empty guide")
            rows = manifest
            summary = {}
        else:
            rows = refresh.part_rows(data, scope, manifest)
            summary = manifest["summary"]
            receipts = receipt(data, scope, sha)
            sources.extend(receipts)
            for part in manifest["parts"]:
                parts.append((part["file"], scope, part["bytes"], part["rawBytes"],
                              part["sha256"], part["count"]))
            centers.extend((scope, *c) for c in manifest["centers"])
        dates = Counter()
        countries = Counter()
        providers = Counter()
        overture_dates = set()
        matches = 0
        kept = 0
        for row in rows:
            ref = row["id"]
            refresh.require(ref not in seen, f"duplicate catalog ID: {ref}")
            seen.add(ref)
            if scope != "guide":
                refresh.require(refresh.in_scope(row["country"], scope), f"wrong scope at {ref}")
                provider = refresh.provider(row)
                providers[provider] += 1
                if provider == "Overture":
                    overture_dates.add(row["checked"])
                    matches += row["source"] == refresh.REGISTRY_DATASET
            else:
                refresh.require("/" not in ref and not ref.startswith(("tw-tour-", "tw-ov-")),
                                "guide uses a reserved catalog ID")
            dates[row["checked"]] += 1
            countries[row["country"]] += 1
            if ref not in excluded:
                records[ref] = row
                kept += 1
        total = sum(dates.values())
        if scope != "guide":
            refresh.require(dict(providers) == summary["bySource"], f"wrong source counts for {scope}")
            refresh.require(matches == summary.get("registryMatches", 0), "invalid registry match count")
            if matches:
                providers["Registry"] = matches
                refresh.require({manifest.get("registryDate")} == {r[3][:10] for r in receipts if r[1] == "Registry"},
                                "invalid registry date")
            for key in refresh.TW_ARCHIVES:
                refresh.require((key in providers) == any(r[1] == key for r in receipts),
                                f"{key} source receipt and records must agree")
            refresh.require(overture_dates == {r[3][:10] for r in receipts if r[1] == "Overture"},
                            "Overture release date does not agree with source receipt")
            refresh.require(total == manifest["count"] > 0 and dict(countries) == summary["byCountry"]
                            and dict(dates) == summary["byDate"] and min(dates) == manifest["checked"]
                            and max(dates) == manifest["latest"], f"invalid totals for {scope}")
        refresh.require(digest(path) == sha, "manifest changed during snapshot")
        publications.append((scope, path.name, sha, min(dates), max(dates),
                             total, total - kept, kept, refresh.encode(summary).decode()))
    return records, publications, parts, sources, centers


def add_metadata(con, publications, parts, sources, centers):
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO publication VALUES(?,?,?,?,?,?,?,?,?)", publications)
    con.executemany("INSERT INTO parts VALUES(?,?,?,?,?,?)", parts)
    con.executemany("INSERT INTO sources VALUES(?,?,?,?,?)", sources)
    con.executemany("INSERT INTO centers VALUES(?,?,?,?,?,?,?)", centers)
    con.executemany("INSERT INTO about VALUES(?,?)", [
        ("版本", "AJI 2"),
        ("建立時間 UTC", datetime.now(timezone.utc).isoformat(timespec="seconds")),
        ("使用方式", "從 places 查店家。place_tags 對應標籤，city_summary 和 district_summary 統計各地資料。"),
        ("查核限制", "未即時確認店家營業。snapshot_date 為來源快照日，source_edit_date 為來源紀錄更新日，map_edit_date 僅適用 OSM。請查原站與店家公告。"),
        ("範圍", "收錄三區公開目錄與人工選店，排除狀態清單中停業、暫停或搬遷的店家。線上地圖點不在此資料庫。"),
        ("地區欄位", "district 與 street 僅在有資料時提供。centers 是區域查詢的地圖起點，無法代表行政界線。"),
        ("核對方式", "publication、parts 記錄清單及壓縮分片的 SHA-256。sources 保留發布時的上游檔案雜湊，未重新下載原始檔。"),
        ("資料來源", "© OpenStreetMap contributors https://www.openstreetmap.org/copyright"),
        ("授權", "OSM 衍生資料庫依 ODbL 1.0 提供 https://opendatacommons.org/licenses/odbl/1-0/"),
        ("專案", "https://github.com/tsy9542/aji-graph"),
        ("網站", "https://tsy9542.github.io/aji-graph/"),
    ])
    if any(r[1] == "Registry" for r in sources):
        con.executemany("INSERT INTO about VALUES(?,?)", [
            ("稅籍核對", "財政部財政資訊中心（2026）全國營業（稅籍）登記資料集 " + refresh.REGISTRY_DATASET),
            ("稅籍授權", "政府資料開放授權條款－第1版 https://data.gov.tw/license"),
            ("稅籍限制", "source 指向 9400 的 Overture 點位經店名、門牌與主業核對。僅供辨識店面，不代表現場營業。"),
        ])
    if any(r[1] == "Tourism" for r in sources):
        con.executemany("INSERT INTO about VALUES(?,?)", [
            ("觀光署資料來源", "交通部觀光署「餐飲 - 觀光資訊資料庫」 " + refresh.TOURISM_DATASET),
            ("觀光署資料授權", "政府資料開放授權條款－第1版 https://data.gov.tw/license"),
            ("觀光署資料範圍", "places.origin 為「交通部觀光署」的店家由資料集篩選整理。店家來源網址連至資料集，非分店網頁。"),
        ])
    if any(r[1] == "Overture" for r in sources):
        con.executemany("INSERT INTO about VALUES(?,?)", [
            ("Overture 資料來源", "Overture Maps（Meta） © Overture Maps Foundation " + refresh.OVERTURE_DATASET),
            ("Overture 資料授權", "CDLA Permissive 2.0 https://cdla.dev/permissive-2-0/"),
            ("CDLA-Permissive-2.0", (Path(__file__).resolve().parents[1] / "assets/CDLA-Permissive-2.0.txt").read_text(encoding="utf-8")),
            ("Overture 查核限制", "snapshot_date 是月版日期，source_edit_date 是地圖點位來源的更新日期。未經電話或現場查核，無即時營業狀態。"),
            ("Overture 核對方式", "sources.url 指向上游目錄，sha256 記錄建置時所讀資料範圍的雜湊摘要。"),
        ])
    con.commit()


def verify(con, records):
    refresh.require(con.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                    and not con.execute("PRAGMA foreign_key_check").fetchall(), "SQLite integrity failed")
    # Independently compare all public JSON fields and SQLite columns after Rust import.
    for ref, country, city, lat, lon, checked, data in con.execute(
            "SELECT id,country,city,lat,lon,checked,data FROM venue"):
        row = records[ref]
        fields = json.loads(data)
        refresh.require((country, city, lat, lon, checked) ==
                        tuple(row[k] for k in ("country", "city", "lat", "lon", "checked"))
                        and all(row.get(k, "") == fields.get(k, "") for k in fields.keys() | row.keys()),
                        f"record mismatch at {ref}")
    scopes = dict(con.execute("SELECT scope, count(*) FROM places GROUP BY scope"))
    counts = dict(con.execute("SELECT scope,included_count FROM publication WHERE included_count>0"))
    refresh.require(scopes == counts and sum(scopes.values()) == len(records), "scope count mismatch")
    n_tags = con.execute("SELECT count(*) FROM place_tags").fetchone()[0]
    refresh.require(n_tags == sum(len(row["tags"]) for row in records.values()), "tag count mismatch")
    regions, hours, districts, streets = con.execute("""
        SELECT count(DISTINCT country), count(nullif(hours,'')), count(district), count(street)
        FROM places
    """).fetchone()
    refresh.require([regions, hours, districts, streets] == [
        len({r["country"] for r in records.values()}),
        *(sum(bool(row.get(key)) for row in records.values()) for key in ("hours","district","street"))
    ], "location or hours count mismatch")
    return {"places": len(records), "byScope": scopes, "countries": regions,
            "cities": con.execute("SELECT count(*) FROM city_summary").fetchone()[0],
            "districts": con.execute("SELECT count(*) FROM district_summary").fetchone()[0],
            "withHours": hours, "withDistrict": districts, "withStreet": streets, "tags": n_tags,
            "sources": con.execute("SELECT count(*) FROM sources").fetchone()[0],
            "excluded": con.execute("SELECT sum(excluded_count) FROM publication").fetchone()[0]}


def create(data, collector, output, status=None):
    collector = collector.resolve(strict=True)
    refresh.require(not output.exists() and not output.is_symlink(), "output must be a fresh file")
    records, *metadata = gather(data, blocked_ids(data, status))
    catalog, guide = [], []
    for row in records.values():
        ref = row["id"]
        target = catalog if (refresh.IDENTIFIER.fullmatch(ref) or refresh.TOURISM_ID.fullmatch(ref)
                             or refresh.OVERTURE_ID.fullmatch(ref)) else guide
        target.append(row)
    refresh.require(catalog, "empty regional catalog")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".aji-db-") as tmp:
        work = Path(tmp).resolve()
        db = refresh.run_collector(collector, work, catalog)
        for i in range(0, len(guide), 500):
            chunk = work / "guide.json"
            chunk.write_bytes(refresh.encode(guide[i:i+500]))
            subprocess.run([collector, "curated", db, chunk], cwd=work,
                           stdin=subprocess.DEVNULL, check=True, timeout=120)
        con = sqlite3.connect(db)
        try:
            con.execute("PRAGMA foreign_keys=ON")
            mode = con.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
            refresh.require(mode == "delete", "database still needs external WAL")
            add_metadata(con, *metadata)
        finally:
            con.close()
        con = sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True)
        try:
            result = verify(con, records)
        finally:
            con.close()
        result["sha256"] = digest(db)
        result["bytes"] = db.stat().st_size
        # Create-if-absent on the same volume. No shell, no overwriting existing files.
        os.link(db, output)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    p.add_argument("--collector", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--status", type=Path)
    args = p.parse_args()
    print(json.dumps(create(args.data, args.collector, args.out, args.status), ensure_ascii=False))
