"""取得一個地區的完整快照，交由 Rust 與 SQLite 驗證後準備發布。"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
EXE = ".exe" if os.name == "nt" else ""


def read(path):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 8_000_000:
        raise ValueError(f"清單檔案異常 {path.name}")
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(*argv, env=None, quiet=False):
    # 子程式只能在標準錯誤輸出寫紀錄，stdout 保留給最後一行 JSON。
    subprocess.run(
        [str(v) for v in argv],
        cwd=ROOT,
        check=True,
        env=env,
        stdout=subprocess.DEVNULL if quiet else sys.stderr,
        timeout=5400,
    )


def collector(args, work):
    if args.collector:
        binary = args.collector.resolve(strict=True)
    else:
        env = os.environ.copy()
        cargo = shutil.which("cargo")
        if not cargo:
            home = Path(env.get("CARGO_HOME", Path.home() / ".cargo")) / "bin"
            cargo = home / ("cargo" + EXE)
            if not cargo.is_file():
                raise RuntimeError("找不到 Cargo，請依 tools/MAINTAIN.md 安裝 Rust 或指定 --collector")
            env["PATH"] = str(home) + os.pathsep + env.get("PATH", "")
        target = work / "target"
        flags = []
        if args.raw:
            env["RUSTUP_AUTO_INSTALL"] = "0"
            flags = ["--offline"]
        run(
            cargo,
            "build",
            "--release",
            "--locked",
            "--manifest-path",
            ROOT / "collector/Cargo.toml",
            "--target-dir",
            target,
            *flags,
            env=env,
        )
        binary = target / "release" / ("aji-collector" + EXE)
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise ValueError("找不到可執行的 aji-collector")
    return binary


def region_keys(scope):
    if scope == "tw":
        return {"Taiwan", "Tourism", "Overture", "Registry"}
    keys = set()
    for line in (TOOLS / "world/regions.tsv").read_text(encoding="utf-8").splitlines():
        key, country, *_ = line.split("\t")
        if country != "TW" and (country == "JP") == (scope == "jp"):
            keys.add(key)
    return keys


def preflight(scope, local):
    if scope == "tw":
        pbf = local if local.is_file() else local / "Taiwan.osm.pbf"
        folder = pbf.parent / "overture"
        if folder.is_symlink():
            raise ValueError("離線模式不接受 overture 符號連結")
        required = [pbf, pbf.parent / "Restaurant-json.zip", folder / "manifest.json", pbf.parent / "BGMOPEN1.zip"]
    else:
        required = [local / (key + ".osm.pbf") for key in sorted(region_keys(scope))]
    for path in required:
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"離線模式缺少有效檔案 {path.name}")


def extract(args, work):
    scope = args.scope
    incoming = work / "inputs"
    raw = args.raw.resolve(strict=True) if args.raw else work / "raw"
    if scope == "tw":
        local = raw / "Taiwan.osm.pbf" if raw.is_dir() else raw
        flags = ["--pbf", local, "--tourism", local.parent / "Restaurant-json.zip",
                 "--registry", local.parent / "BGMOPEN1.zip", "--overture", local.parent / "overture"] if args.raw else []
        if args.hold:
            flags.extend(["--hold", args.hold.resolve(strict=True)])
        flags.extend(["--guide", args.previous.resolve(strict=True) / "guide.json"])
        run(sys.executable, "-B", TOOLS / "taiwan/combined.py", "--output", incoming, *flags)
        sources = [
            dict(read(incoming / "report.json"), key="Taiwan"),
            dict(read(incoming / "tourism.json"), key="Tourism"),
            read(incoming / "overture.json"),
            read(incoming / "registry.json"),
        ]
        places = incoming / "places.json"
    else:
        flags = [] if args.raw else ["--fetch"]
        run(
            sys.executable,
            "-B",
            TOOLS / "world/rebuild.py",
            "--scope",
            scope,
            "--out",
            incoming,
            "--raw",
            raw,
            *flags,
        )
        sources = read(incoming / "snapshots.json")
        places = incoming / (scope + ".json")
    return places, incoming / "centers.json", incoming / "closed.json", sources


def source_manifest(scope, previous, records):
    keys = region_keys(scope)
    if len(keys) != len(records) or keys != {r["key"] for r in records}:
        raise ValueError("來源缺漏、重複或不屬於本區")
    before = {}
    if previous.exists():
        report = read(previous)
        if report["scope"] != scope or report["schema"] != 1:
            raise ValueError("舊版來源清單格式不符")
        if digest(previous.with_name(scope + ".json")) != report["catalogSha256"]:
            raise ValueError("舊版發布清單與來源紀錄不一致")
        before = {r["key"]: r for r in report["sources"]}
        if len(before) != len(report["sources"]) or before.keys() - keys:
            raise ValueError("來源重複或刪除，請先人工審查清單變更")
    now = dt.datetime.now(dt.UTC)
    result = []
    for r in sorted(records, key=lambda item: item["key"]):
        link = urlsplit(r["url"])
        max_days = 7 if scope == "tw" else 14
        if scope == "tw" and r["key"] == "Overture":
            if r["url"] != "https://stac.overturemaps.org/catalog.json":
                raise ValueError("Overture 來源網址有誤")
            max_days = 45
        elif scope == "tw" and r["key"] == "Registry":
            if r["url"] != "https://eip.fia.gov.tw/data/BGMOPEN1.zip":
                raise ValueError("稅籍來源網址有誤")
        elif scope == "tw" and r["key"] == "Tourism":
            if r["url"] != "https://media.taiwan.net.tw/XMLReleaseAll_public/v2.0/Zh_tw/Restaurant-json.zip":
                raise ValueError("觀光署來源網址有誤")
        elif link.scheme != "https" or link.netloc not in {
            "download.geofabrik.de",
            "download.bbbike.org",
        }:
            raise ValueError("不接受此來源網址")
        if not re.fullmatch("[a-f0-9]{64}", r["sha256"]):
            raise ValueError("缺少原始檔 SHA-256")
        stamp = dt.datetime.fromisoformat(r["timestamp"])
        if (
            stamp.tzinfo is None
            or stamp > now
            or not 0 <= (now.date() - stamp.astimezone(dt.UTC).date()).days <= max_days
        ):
            raise ValueError(f"來源日期異常或已過期 {r['key']}")
        old = before.get(r["key"])
        if old:
            last = dt.datetime.fromisoformat(old["timestamp"])
            if (
                old["url"] != r["url"]
                or stamp < last
                or (stamp == last and old["sha256"] != r["sha256"])
            ):
                raise ValueError(f"來源更換、日期倒退或同時戳檔案不同 {r['key']}")
        result.append({k: r[k] for k in ("key", "url", "timestamp", "sha256")})
    return result


def stage(args, work, output, previous):
    scope = args.scope
    binary = collector(args, work)
    places, centers, closed, records = extract(args, work)
    receipt = scope + "-sources.json"
    snapshots = source_manifest(scope, previous / receipt, records)
    staged = work / "publish"
    flags = []
    if scope == "tw" and not closed.is_file():
        raise ValueError("台灣快照缺少停用候選名單")
    if closed.exists():
        flags.extend(["--closed", closed])
    if args.hold:
        flags.extend(["--hold", args.hold.resolve(strict=True)])
    run(
        sys.executable,
        "-B",
        TOOLS / "refresh.py",
        "--scope",
        scope,
        "--places",
        places,
        "--centers",
        centers,
        "--collector",
        binary,
        "--previous",
        previous,
        "--out",
        staged,
        *flags,
        quiet=True,
    )
    catalog = scope + ".json"
    manifest = read(staged / catalog)
    if scope == "tw":
        manifest["registryDate"] = next(r["timestamp"][:10] for r in snapshots if r["key"] == "Registry")
        (staged / catalog).write_text(json.dumps(manifest, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    parts = [item["file"] for item in manifest["parts"]]
    if not parts or any(not re.fullmatch(scope + r"-[0-9]+\.bin", name) for name in parts):
        raise ValueError("區域分檔名稱有誤")
    files = [catalog, *parts]
    if len(set(files)) != len(files) or {p.name for p in staged.iterdir()} != set(files):
        raise ValueError("發布區內有多餘檔案或缺少分檔")
    for name in files:
        path = staged / name
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"發布區包含無效檔案 {name}")

    report = {
        "schema": 1,
        "scope": scope,
        "catalogSha256": digest(staged / catalog),
        "sources": snapshots,
    }
    # 以來源本身的時間戳為準。重跑同一批快照不會虛增查核日期。
    (staged / receipt).write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    files.append(receipt)
    summary = {
        "scope": scope,
        "sourceCount": len(snapshots),
        "oldest": min(row["timestamp"] for row in snapshots),
        "newest": max(row["timestamp"] for row in snapshots),
        "counts": {
            "total": manifest["count"],
            "cities": len(manifest["centers"]),
            **manifest["summary"],
        },
    }
    # 新舊版差異每次執行都會重算，不應製造只有摘要改變的提交。
    if (previous / receipt).exists():
        earlier = read(previous / catalog)
        old_sources = read(previous / receipt)["sources"]
        static = ("scope", "version", "count", "checked", "latest", "centers", "fields", "parts")
        if snapshots == old_sources and all(earlier[k] == manifest[k] for k in static):
            return dict(summary, status="unchanged", files=[])
    if output.exists():
        output.rmdir()  # 僅接受空目錄，絕不遞迴覆寫既有輸出。
    staged.rename(output)
    return dict(summary, status="updated", files=files)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scope", required=True, choices=["tw", "jp", "world"])
    p.add_argument("--out", type=Path, required=True, help="專案外的新目錄或空目錄")
    p.add_argument("--previous", type=Path, default=ROOT / "data", help="前一版公開資料")
    p.add_argument("--raw", type=Path, help="只讀本機快照，台灣需要 PBF、Restaurant-json.zip、BGMOPEN1.zip 和 overture/manifest.json")
    p.add_argument("--collector", type=Path, help="可信任的 aji-collector 執行檔")
    p.add_argument("--hold", type=Path, help="維護者停用清單")
    args = p.parse_args()
    try:
        previous = args.previous.resolve(strict=True)
        output = args.out.resolve()
        if args.hold is None and (previous / "hold.json").is_file():
            args.hold = previous / "hold.json"
        if not previous.is_dir() or not any(
            (previous / f).is_file() for f in (args.scope + ".json", "shards.json")
        ):
            raise ValueError("找不到前版區域清單或舊版 shards.json")
        published = previous / (args.scope + ".json")
        receipt = previous / (args.scope + "-sources.json")
        if published.is_file() != receipt.is_file() or published.is_symlink() or receipt.is_symlink():
            raise ValueError("區域清單與來源紀錄須同時存在且為一般檔案")
        if args.raw:
            preflight(args.scope, args.raw.resolve(strict=True))
        if output.is_relative_to(ROOT) or output.is_relative_to(previous) or args.out.is_symlink():
            raise ValueError("輸出須位於專案與前一版資料之外")
        if output.exists() and (not output.is_dir() or any(output.iterdir())):
            raise ValueError("請使用新目錄或空目錄")
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent, prefix=".aji-") as tmp:
            summary = stage(args, Path(tmp).resolve(), output, previous)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as e:
        print(
            json.dumps(
                {"scope": args.scope, "status": "failed", "files": [], "error": str(e)},
                ensure_ascii=False,
            )
        )
        return 1
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
