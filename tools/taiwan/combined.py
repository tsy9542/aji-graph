"""一次讀取全臺圖資，交叉比對觀光署與既有選店。任一來源失敗就停止。"""

import argparse
import json
import tempfile
from pathlib import Path

import build
import restaurant
import source
import overture
import overture_fetch
import road_aliases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pbf", type=Path)
    parser.add_argument("--tourism", type=Path)
    parser.add_argument("--overture", type=Path)
    parser.add_argument("--guide", type=Path, required=True)
    parser.add_argument("--hold", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if len(set(map(bool, (args.pbf, args.tourism, args.overture)))) != 1:
        parser.error("離線模式必須同時提供台灣 PBF、觀光署 ZIP 與 Overture 目錄")
    guide = json.loads(args.guide.read_bytes())
    hold = json.loads(args.hold.read_bytes()) if args.hold else []
    feed = restaurant.download(args.tourism)
    with tempfile.TemporaryDirectory() as tmp:
        path = args.pbf or Path(tmp) / "Taiwan.osm.pbf"
        if not args.pbf:
            build.osm.fetch("Taiwan", path)
        areas, rows, stamp, digest = source.read_pbf(path)
        catalog = build.catalog(rows, source.locate(areas, rows), stamp, digest)
        extra = restaurant.extract(
            feed, areas, rows, catalog["places"], catalog["closed"], guide, hold
        )
        # 觀光署停用且與既有點位高度吻合者，暫時隱藏，保留人工複核的空間。
        conflicts = set(extra["conflicts"])
        if conflicts & {row["id"] for row in guide}:
            raise ValueError("選店與觀光署狀態衝突，須先人工查證")
        catalog["places"].extend(extra["places"])
        catalog["closed"] = sorted(
            set(catalog["closed"]) | set(extra["closed"]) | conflicts
        )
        catalog["tourism"] = extra["report"]
        print(json.dumps(extra["report"], ensure_ascii=False))
        files, receipt = (
            overture_fetch.open_snapshot(args.overture)
            if args.overture
            else overture_fetch.fetch(Path(tmp) / "overture")
        )
        result = overture.extract(
            files,
            receipt,
            areas,
            rows,
            catalog["places"],
            catalog["closed"],
            guide,
            hold,
            feed,
            road_aliases.build(path),
        )
        if len(result["places"]) < 10000 or len(result["report"]["byCity"]) < 20:
            raise ValueError("Overture 台灣餐飲來源疑似不全")
        catalog["places"].extend(result["places"])
        catalog["closed"] = sorted(set(catalog["closed"]) | set(result["closed"]))
        catalog["overture"] = result["report"]
        print(json.dumps(result["report"], ensure_ascii=False))
    build.publish(catalog, args.output)


if __name__ == "__main__":
    main()
