"""Compile one complete regional catalog into deterministic public files.

    python tools/refresh.py --scope tw --places build/places.json \
        --centers build/centers.json --closed build/closed.json \
        --collector collector/target/release/aji-collector --previous data --out stage

Run after downloading and verifying source extracts. This command makes no
network requests. Use an empty output directory for each run. Only publish the
files named by parts[].file followed by the scope manifest, in a single commit.
The temporary SQLite database and manual hold reasons are never published.
"""
import argparse
from collections import Counter
from datetime import date, datetime, timezone
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
from zoneinfo import ZoneInfo

FIELDS = ["id", "name", "lat", "lon", "country", "city", "district", "street",
          "kind", "cuisine", "address", "hours", "phone", "web", "tags",
          "source", "checked", "edited"]
OPTIONAL = {"district", "street", "edited"}
OSM = "https://www.openstreetmap.org/"
IDENTIFIER = re.compile(r"(node|way|relation)/[1-9][0-9]{0,18}")
TOURISM_ID = re.compile(r"tw-tour-[a-z0-9]{10}-[a-z0-9]{6}")
TOURISM_DATASET = "https://data.gov.tw/dataset/7779"
TOURISM_ARCHIVE = "https://media.taiwan.net.tw/XMLReleaseAll_public/v2.0/Zh_tw/Restaurant-json.zip"
OVERTURE_ID = re.compile(r"tw-ov-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
OVERTURE_DATASET = "https://docs.overturemaps.org/guides/places/"
OVERTURE_ARCHIVE = "https://stac.overturemaps.org/catalog.json"
REGISTRY_DATASET = "https://data.gov.tw/dataset/9400"
TW_ARCHIVES = {"Registry": "https://eip.fia.gov.tw/data/BGMOPEN1.zip", "Tourism": TOURISM_ARCHIVE, "Overture": OVERTURE_ARCHIVE}
OVERTURE_MAX_DAYS = 45
UNSAFE = re.compile(r"[<>\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ufeff]")
MAX_RAW = 6_900_000
MAX_GZIP = 500 * 1024
TARGET = 405 * 1024
COUNTRIES = set("""AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS XK YE YT ZA ZM ZW""".split())
RENAMED = {"新竹": "新竹市", "嘉義": "嘉義市", "宜蘭": "宜蘭縣", "花蓮": "花蓮縣",
           "台北": "台北市", "台中": "台中市", "高雄": "高雄市", "台南": "台南市"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parse(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "duplicate JSON object key")
    return result


def read(path, limit=256 * 1024 * 1024):
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= limit,
            f"invalid input size or file: {path.name}")
    return json.loads(path.read_bytes(), object_pairs_hook=parse)


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def in_scope(cc, scope):
    return cc not in ("TW", "JP") if scope == "world" else cc == scope.upper()


def text(s):
    return isinstance(s, str) and not UNSAFE.search(s)


def coords(lat, lon):
    return (type(lat) in (int, float) and type(lon) in (int, float)
            and -90 <= lat <= 90 and -180 <= lon <= 180)


def centers_from(path, scope):
    centers = {}
    data = read(path, 2_000_000)
    require(isinstance(data, list) and data, "missing centers")
    for entry in data:
        require(isinstance(entry, list) and len(entry) == 6, "expected six center fields")
        cc, city, lat, lon, zone, alias = entry
        require(cc in COUNTRIES, "invalid region")
        if scope == "world" and not in_scope(cc, scope):
            continue
        require(in_scope(cc, scope) and coords(lat, lon) and text(city) and
                city.strip() and text(alias) and len(city.encode()) <= 160
                and len(alias) <= 300, "invalid city center")
        require(text(zone) and re.fullmatch(r"[A-Za-z_+-]+(?:/[A-Za-z_0-9+-]+){1,2}", zone),
                "bad time zone")
        ZoneInfo(zone)
        if scope != "world":
            require(zone == {"tw": "Asia/Taipei", "jp": "Asia/Tokyo"}[scope],
                    "wrong region time zone")
            if scope == "tw":
                require(19 <= lat <= 27 and 117 <= lon <= 123, "center outside Taiwan")
            else:
                require(20 <= lat <= 46 and 122 <= lon <= 154, "center outside Japan")
        require((cc, city) not in centers, "duplicate city center")
        centers[cc, city] = entry
    require(centers, "no centers in scope")
    return centers


def provider(row):
    """Keep each source's identity, geography and URL checks inseparable."""
    ref = row["id"]
    require(isinstance(ref, str) and row["web"] == "", "invalid identifier or website")
    if IDENTIFIER.fullmatch(ref):
        require(row["source"] == OSM + ref, f"untrusted OSM source at {ref}")
        return "OpenStreetMap"
    if TOURISM_ID.fullmatch(ref):
        require(row["country"] == "TW" and row["source"] == TOURISM_DATASET,
                f"untrusted Tourism source at {ref}")
        require(isinstance(row.get("edited"), str) and row["edited"],
                f"missing Tourism edit date at {ref}")
        age = date.fromisoformat(row["checked"]) - date.fromisoformat(row["edited"])
        require(0 <= age.days <= 730, f"old or future Tourism record at {ref}")
        return "Tourism"
    if OVERTURE_ID.fullmatch(ref):
        tax = row["source"] == REGISTRY_DATASET
        require(row["country"] == "TW" and (tax or row["source"] == OVERTURE_DATASET),
                f"untrusted Overture source at {ref}")
        require(row["hours"] == "" and text(row.get("phone"))
                and (row["phone"] == "" if tax else bool(row["phone"].strip())) and all(
            text(row.get(k)) and row[k].strip() for k in ("district", "address")),
            f"invalid Overture contact or hours at {ref}")
        require(text(row.get("checked")) and text(row.get("edited")) and row["edited"],
                f"missing Overture dates at {ref}")
        checked, edited = date.fromisoformat(row["checked"]), date.fromisoformat(row["edited"])
        require(checked.isoformat() == row["checked"] and edited.isoformat() == row["edited"]
                and 0 <= (checked - edited).days <= 120, f"old or future Overture record at {ref}")
        return "Overture"
    raise ValueError("unsupported source identifier")


def excludes(path, *, allow_tw=False):
    if not path:
        return set()
    ids = read(path, 32 * 1024 * 1024)
    require(isinstance(ids, list) and all(
        isinstance(i, str) and (IDENTIFIER.fullmatch(i) or
                                allow_tw and (TOURISM_ID.fullmatch(i) or OVERTURE_ID.fullmatch(i)))
        for i in ids), "unexpected exclusion identifier")
    require(len(ids) == len(set(ids)), "duplicate excluded identifier")
    return set(ids)


def validate(row, centers, today):
    ref = row["id"]
    require(set(FIELDS) - OPTIONAL <= row.keys() <= set(FIELDS), f"unexpected columns at {ref}")
    source = provider(row)
    require(all(text(s) for key, s in row.items() if key not in {"tags", "lat", "lon"})
            and isinstance(row["tags"], list) and all(text(t) for t in row["tags"]),
            f"invalid text at {ref}")
    pair = row["country"], row["city"]
    require(pair in centers, f"missing center at {ref}: {pair}")
    lat, lon = row["lat"], row["lon"]
    require(coords(lat, lon), f"invalid coordinates at {ref}")
    _, _, clat, clon, _, _ = centers[pair]
    # This catches swaps and mismatched locations. It does not assert a boundary.
    delta_lon = (lon - clon + 180) % 360 - 180
    radius = math.hypot(lat - clat, delta_lon * math.cos(math.radians(clat))) * 111.2
    require(radius <= 250, f"coordinate too far from center at {ref}")
    checked = date.fromisoformat(row["checked"])
    max_days = OVERTURE_MAX_DAYS if source == "Overture" else 30
    require(checked.isoformat() == row["checked"] and 0 <= (today - checked).days <= max_days,
            f"stale or future source date at {ref}")
    if row.get("edited"):
        edited = date.fromisoformat(row["edited"])
        require(edited <= checked, f"future edit at {ref}")


def part_rows(base, scope, manifest):
    """Verify each prior chunk before using it as the comparison baseline."""
    require(manifest["version"] == 1 and manifest["scope"] == scope and manifest["fields"] == FIELDS,
            "unsupported previous manifest")
    for i, part in enumerate(manifest["parts"]):
        name = f"{scope}-{i:02d}.bin"
        require(part["file"] == name, "unexpected part name")
        path = base / name
        require(path.is_file() and not path.is_symlink() and
                path.stat().st_size == part["bytes"] <= MAX_GZIP, "invalid prior part size")
        packed = path.read_bytes()
        require(sha(packed) == part["sha256"], f"hash mismatch: {name}")
        with gzip.GzipFile(fileobj=io.BytesIO(packed)) as reader:
            raw = reader.read(MAX_RAW + 1)
        require(len(raw) == part["rawBytes"] <= MAX_RAW, "invalid decompressed size")
        rows = json.loads(raw)
        require(isinstance(rows, list) and len(rows) == part["count"] > 0, "bad part count")
        for values in rows:
            require(isinstance(values, list), "invalid prior row")
            yield dict(zip(FIELDS, values, strict=True))


def prior_rows(base, scope):
    if not base:
        return
    require(base.is_dir(), "previous data directory is unavailable")
    path = base / f"{scope}.json"
    if path.exists():
        manifest = read(path, 8_000_000)
        sources = Counter()
        for row in part_rows(base, scope, manifest):
            require(in_scope(row["country"], scope), "wrong previous scope")
            sources[provider(row)] += 1
            yield row
        require(sum(sources.values()) == manifest["count"] > 0, "previous count mismatch")
        require(dict(sources) == manifest["summary"]["bySource"], "previous source mismatch")
        return
    # Initial migration only. Legacy shards include all three regions.
    index = base / "shards.json"
    if not index.exists():
        require(not any(base.glob(f"{scope}-*.bin")), "previous manifest is missing")
        return
    shards = read(index, 64_000)
    require(isinstance(shards, list) and shards, "invalid legacy manifest")
    for name in shards:
        require(re.fullmatch(r"places-[0-9]{2,4}", name), "unsafe legacy filename")
        for row in read(base / (name + ".json"), 12 * 1024 * 1024):
            if in_scope(row["country"], scope):
                yield row


def values(row):
    return [row.get(field, "") for field in FIELDS]


def signature(row):
    # Refreshing a file date or an unrelated OSM edit alone is not a store change.
    cc, city = row["country"], row["city"]
    if cc == "TW":
        city = RENAMED.get(city, city)
    return row["id"], row["checked"], cc, city, sha(encode(values(row)[:-2])), provider(row)


def audit(db, scope, previous, current, closed, hold):
    db.executescript("""
        CREATE TEMP TABLE old(id TEXT PRIMARY KEY, checked TEXT, cc TEXT, city TEXT, datahash TEXT, provider TEXT);
        CREATE TEMP TABLE fresh(id TEXT PRIMARY KEY, checked TEXT, cc TEXT, city TEXT, datahash TEXT, provider TEXT);
        CREATE TEMP TABLE excluded(id TEXT PRIMARY KEY, reason TEXT);
    """)
    db.executemany("INSERT INTO old VALUES (?,?,?,?,?,?)",
                   (signature(r) for r in prior_rows(previous, scope)))
    db.executemany("INSERT INTO fresh VALUES (?,?,?,?,?,?)", map(signature, current))
    db.executemany("INSERT INTO excluded VALUES (?,?)",
                   ((ref, "closed" if ref in closed else "held") for ref in closed | hold))

    def count(sql):
        return db.execute(sql).fetchone()[0]

    prior = count("SELECT count(*) FROM old")
    require(len(current) >= prior * .8, "scope shrank by more than 20%")
    require(count("SELECT count(DISTINCT checked) FROM fresh WHERE provider='Overture'") <= 1,
            "mixed Overture release dates")
    # Growth from a new source must never conceal a damaged or stale existing feed.
    for key, n, updated, first, last in db.execute("""
        WITH a AS (SELECT provider,count(*) n,min(checked) stamp FROM old GROUP BY provider),
             b AS (SELECT provider,count(*) n,min(checked) stamp FROM fresh GROUP BY provider)
        SELECT a.provider,a.n,b.n,a.stamp,b.stamp FROM a LEFT JOIN b USING(provider)
    """):
        require(updated, f"missing prior source: {key}")
        require(5 * updated >= 4 * n, f"{key} shrank by more than 20%")
        require(last >= first, f"source date moved backwards: {key}")
    require(not count("SELECT count(*) FROM old JOIN fresh USING(id) WHERE fresh.checked<old.checked"),
            "an existing source date moved backwards")
    baseline = db.execute("""
        WITH a AS (SELECT cc,city,provider,count(*) n,min(checked) stamp
                   FROM old GROUP BY cc,city,provider),
             b AS (SELECT cc,city,provider,count(*) n,min(checked) stamp
                   FROM fresh GROUP BY cc,city,provider)
        SELECT a.cc,a.city,a.provider,a.n,b.n,a.stamp,b.stamp
        FROM a LEFT JOIN b USING(cc,city,provider)
    """)
    for cc, city, source, old_n, new_n, old_day, new_day in baseline:
        if source == "OpenStreetMap":
            require(new_n and (old_n < 10 or new_n >= .6 * old_n), f"city coverage loss: {cc} {city}")
        if new_n:
            require(new_day >= old_day, f"source date moved backwards: {source} {cc} {city}")
    common = count("SELECT count(*) FROM fresh JOIN old USING(id)")
    changed = count("SELECT count(*) FROM fresh JOIN old USING(id) WHERE fresh.datahash<>old.datahash")
    removed_closed = count("SELECT count(*) FROM old JOIN excluded USING(id) WHERE reason='closed'")
    removed_hold = count("SELECT count(*) FROM old JOIN excluded USING(id) WHERE reason='held'")
    return {
        "previous": prior, "added": len(current) - common, "changed": changed,
        "unchanged": common - changed, "removed": prior - common,
        "removedClosed": removed_closed, "removedHeld": removed_hold,
        "missing": prior - common - removed_closed - removed_hold,
        "explicitClosed": len(closed), "held": len(hold - closed),
        "registryMatches": sum(row["source"] == REGISTRY_DATASET for row in current),
        "unknownHours": sum(not row["hours"].strip() for row in current),
        "bySource": dict(db.execute("SELECT provider,count(*) FROM fresh GROUP BY provider ORDER BY provider")),
        "byObject": dict(db.execute("""
            SELECT CASE WHEN provider='OpenStreetMap' THEN substr(id,1,instr(id,'/')-1)
                        ELSE lower(provider) END AS kind, count(*)
            FROM fresh GROUP BY kind ORDER BY kind
        """)),
        "byCountry": dict(sorted(Counter(r["country"] for r in current).items())),
        "byDate": dict(sorted(Counter(r["checked"] for r in current).items())),
    }


def run_collector(program, work, places):
    """Every chunk is additive in a fresh database, never the previously published DB."""
    db, chunk, output = work / "candidate.sqlite", work / "chunk.json", work / "checked.json"

    def run(*args, stdout=None):
        job = subprocess.run([str(program), *args], cwd=work, stdin=subprocess.DEVNULL,
                             stdout=stdout, stderr=subprocess.PIPE, timeout=600, check=False)
        if job.returncode:
            raise ValueError(job.stderr.decode("utf-8", "replace")[-800:])

    def store(operation, rows):
        index = 0
        while index < len(rows):
            end = min(index + 10_000, len(rows))
            block = encode(rows[index:end])
            while len(block) > 11 * 1024 * 1024 and end > index + 1:
                end = (index + end) // 2
                block = encode(rows[index:end])
            chunk.write_bytes(block)
            run(operation, db, chunk)
            index = end

    def compare(originals, returned):
        ordered = sorted(originals, key=lambda p: p["id"])
        for original, restored in zip(ordered, returned, strict=True):
            require(restored.keys() <= set(FIELDS) and values(original) == values(restored),
                    f"round-trip mismatch at {original['id']}")

    batches = {"OpenStreetMap": [], "Tourism": [], "Overture": []}
    for row in places:
        batches[provider(row)].append(row)
    standard = batches["OpenStreetMap"] + batches["Tourism"]
    if standard:
        store("snapshot", batches["OpenStreetMap"])
        store("curated", batches["Tourism"])
        with output.open("wb") as fd:
            run("export", db, stdout=fd)
        compare(standard, read(output))

    # Rust export has a fixed 30-day cutoff. Only the monthly Overture release
    # has a 45-day window. Keep Rust validation and compare its stored JSON
    # directly for this feed without changing any dates or other feeds' cutoff.
    monthly = batches["Overture"]
    if monthly:
        today = datetime.now(timezone.utc).date()
        stamps = {r["checked"] for r in monthly}
        require(len(stamps) == 1, "mixed Overture release dates")
        require(0 <= (today - date.fromisoformat(next(iter(stamps)))).days <= OVERTURE_MAX_DAYS,
                "stale or future Overture release")
        store("curated", monthly)
        con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
        try:
            stored = con.execute("""
                SELECT data FROM venue WHERE id GLOB 'tw-ov-*' AND region='curated' AND listed=1
                AND NOT EXISTS (SELECT 1 FROM hold WHERE hold.id=venue.id) ORDER BY id
            """)
            compare(monthly, (json.loads(data) for (data,) in stored))
        finally:
            con.close()
    return db


def write_parts(folder, scope, rows):
    parts = []
    buffer = io.BytesIO()
    writer = gzip.GzipFile(filename="", fileobj=buffer, mode="wb", mtime=0, compresslevel=6)
    writer.write(b"[")
    count, size = 0, 1

    def finish():
        writer.write(b"]")
        writer.close()
        packed = buffer.getvalue()
        require(len(packed) <= MAX_GZIP and size + 1 <= MAX_RAW, "part limit exceeded")
        name = f"{scope}-{len(parts):02d}.bin"
        (folder / name).write_bytes(packed)
        parts.append({"file": name, "bytes": len(packed), "rawBytes": size + 1,
                      "sha256": sha(packed), "count": count})

    for row in rows:
        data = encode(values(row))
        if count and (buffer.tell() >= TARGET or size + len(data) + 2 > MAX_RAW):
            finish()
            buffer = io.BytesIO()
            writer = gzip.GzipFile(filename="", fileobj=buffer, mode="wb", mtime=0, compresslevel=6)
            writer.write(b"[")
            count, size = 0, 1
        writer.write((b"," if count else b"") + data)
        size += len(data) + int(count > 0)
        count += 1
    finish()
    return parts


def build(args):
    scope = args.scope
    today = datetime.now(timezone.utc).date()
    centers = centers_from(args.centers, scope)
    closed = excludes(args.closed, allow_tw=scope == "tw")
    held = excludes(args.hold, allow_tw=True)
    if scope != "tw":
        held = {ref for ref in held if IDENTIFIER.fullmatch(ref)}
    omitted = closed | held
    ids, selected = set(), []
    inputs = read(args.places)
    require(isinstance(inputs, list), "expected an array of places")
    for row in inputs:
        require(isinstance(row, dict) and row.get("country") in COUNTRIES, "unknown country")
        if scope == "world" and not in_scope(row["country"], scope):
            continue
        require(in_scope(row["country"], scope), "unexpected country in scope")
        ref = row["id"]
        provider(row)
        require(ref not in ids, f"duplicate id: {ref}")
        ids.add(ref)
        if ref in omitted:
            continue
        validate(row, centers, today)
        selected.append(row)
    del inputs
    require(selected, "empty scope")
    selected.sort(key=lambda x: x["id"])
    present = {(r["country"], r["city"]) for r in selected}
    destination = args.out.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    require(not any(destination.iterdir()), "stage directory must be empty")
    with tempfile.TemporaryDirectory(prefix="aji-scope-") as tmp:
        work = Path(tmp).resolve()
        db = run_collector(args.collector.resolve(strict=True), work, selected)
        con = sqlite3.connect(db)
        try:
            require(con.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "SQLite integrity")
            summary = audit(con, scope, args.previous, selected, closed, held)
        finally:
            con.close()
        selected.sort(key=lambda x: (x["country"], x["city"], x["id"]))
        with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".aji-publish-") as stage:
            folder = Path(stage)
            parts = write_parts(folder, scope, selected)
            manifest = {
                "version": 1, "scope": scope, "count": len(selected),
                "checked": min(summary["byDate"]), "latest": max(summary["byDate"]),
                "centers": [entry for key, entry in centers.items() if key in present],
                "fields": FIELDS, "parts": parts, "summary": summary,
            }
            for original, rebuilt in zip(selected, part_rows(folder, scope, manifest), strict=True):
                require(values(original) == values(rebuilt), "compressed publication mismatch")
            name = scope + ".json"
            (folder / name).write_bytes(encode(manifest))
            for item in parts:
                (folder / item["file"]).replace(destination / item["file"])
            (folder / name).replace(destination / name)
            return manifest


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=("tw", "jp", "world"), required=True)
    for name in ("places", "centers", "collector", "out", "previous", "closed", "hold"):
        parser.add_argument("--" + name, type=Path, required=name in {"places", "centers", "collector", "out"})
    return build(parser.parse_args(argv))


if __name__ == "__main__":
    try:
        sys.stdout.buffer.write(encode(cli()) + b"\n")
    except (KeyError, TypeError, ValueError, OSError, sqlite3.Error, subprocess.SubprocessError,
            EOFError, OverflowError, RecursionError) as exc:
        print(f"refresh failed: {exc}", file=sys.stderr)
        sys.exit(1)
