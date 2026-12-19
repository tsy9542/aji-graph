"""Run python tools/test_refresh.py after building the local Rust collector.

Set AJI_COLLECTOR to use a different trusted executable. No external services.
"""
import hashlib
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

try:
    from . import refresh, snapshot
except ImportError:
    import refresh
    import snapshot


def binary():
    base = Path(__file__).resolve().parents[1] / "collector"
    executable = "aji-collector.exe" if os.name == "nt" else "aji-collector"
    if os.getenv("AJI_COLLECTOR"):
        return Path(os.environ["AJI_COLLECTOR"])
    for directory in ("target/release", "target/debug", ".tmp/target/debug"):
        path = base / directory / executable
        if path.is_file():
            return path
    raise RuntimeError("Build collector/ first or set AJI_COLLECTOR")


def day(offset=0):
    return (datetime.now(timezone.utc).date() + timedelta(days=offset)).isoformat()


def venue(index, **fields):
    ref = f"node/{index}"
    record = dict(
        id=ref, source=refresh.OSM + ref, name="試驗店", country="TW", city="台北市",
        district="大安區", street="信義路", lat=25.04, lon=121.53, kind="cafe",
        cuisine="coffee", address="", tags=["咖啡"], web="", phone="", hours="",
        checked=day(-1), edited=day(-5),
    )
    record.update(fields)
    return record


CENTER = ["TW", "台北市", 25.04, 121.53, "Asia/Taipei", "Taipei"]


def tourism(index, **fields):
    row = venue(index, id=f"tw-tour-a123456789-{index:06d}", source=refresh.TOURISM_DATASET,
                checked=day(-3), edited=day(-10))
    row.update(fields)
    return row


def overture(index, **fields):
    row = venue(index, id=f"tw-ov-1234abcd-fedc-4321-9abc-{index:012x}", source=refresh.OVERTURE_DATASET,
                checked=day(-45), edited=day(-165), phone="+886 2 2000 0000", address="信義路一段1號")
    row.update(fields)
    return row


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.folder = Path(self.root.name)
        self.collector = binary()

    def stage(self, rows, name="stage", previous=None, centers=None, closed=None, hold=None, scope="tw"):
        cmd = ["--scope", scope, "--collector", str(self.collector), "--out", str(self.folder / name)]
        for label, values in [("places", rows), ("centers", centers if centers is not None else [CENTER]),
                              ("closed", closed), ("hold", hold)]:
            if values is not None:
                f = self.folder / (label + ".json")
                f.write_bytes(refresh.encode(values))
                cmd.extend(["--" + label, str(f)])
        if previous:
            cmd.extend(["--previous", str(self.folder / previous)])
        return refresh.cli(cmd)

    def test_deterministic_membership_diff_and_no_private_db(self):
        rows = [venue(i) for i in range(1, 21)]
        first = self.stage(rows, "old")
        again = self.stage(rows[::-1], "again")
        self.assertEqual(first, again)
        self.assertEqual({x.name for x in (self.folder / "old").iterdir()}, {"tw.json", "tw-00.bin"})
        rows[0]["hours"] = "24/7"
        rows[1]["checked"] = day()
        rows.pop()
        rows.append(venue(21))
        manifest = self.stage(rows, previous="old", closed=["node/3", "way/2"], hold=["node/4"])
        s = manifest["summary"]
        self.assertEqual((s["added"], s["removed"], s["changed"], s["unchanged"]), (1, 3, 1, 16))
        self.assertEqual((s["removedClosed"], s["removedHeld"], s["missing"]), (1, 1, 1))
        self.assertEqual((s["explicitClosed"], s["held"], s["unknownHours"]), (2, 1, 17))
        self.assertEqual(s["byObject"], {"node": 18})
        self.assertEqual(manifest["checked"], day(-1))
        self.assertEqual(manifest["latest"], day())
        result = list(refresh.part_rows(self.folder / "stage", "tw", manifest))
        self.assertEqual(len(result), 18)
        self.assertEqual({(p["street"], p["district"]) for p in result}, {("信義路", "大安區")})
        self.assertNotIn("node/3", [p["id"] for p in result])
        self.assertNotIn("node/4", [p["id"] for p in result])

    def test_invalid_data_fails_before_publication(self):
        for batch in (
            [venue(1), venue(1)], [venue(2, country="JP")], [venue(3, longitude=1)],
            [venue(4, lat=0)], [venue(5, city="台中市")], [venue(6, checked=day(-31))],
            [venue(7, checked=day(1))], [venue(8, source="https://example.org")],
            [venue(9, web="https://example.org")], [venue(10, street="<invalid>")],
            [venue(11, district="\u202e")], [venue(12, checked=day(-10))], [],
        ):
            with self.subTest(batch=batch), self.assertRaises(ValueError):
                self.stage(batch)
        with self.assertRaises(ValueError):
            self.stage([venue(1)], centers=[CENTER, CENTER])
        with self.assertRaises(ValueError):
            self.stage([venue(1)], hold=["../1"])
        self.assertFalse(list((self.folder / "stage").glob("*")))

    def test_first_tourism_snapshot_supports_earlier_dates_and_closed_ids(self):
        self.stage([venue(1)], "old")
        new = [tourism(1), venue(1), tourism(2), tourism(3)]
        manifest = self.stage(new, previous="old", closed=[new[-1]["id"]])
        summary = manifest["summary"]
        self.assertEqual(summary["byObject"], {"node": 1, "tourism": 2})
        self.assertEqual(summary["bySource"], {"OpenStreetMap": 1, "Tourism": 2})
        self.assertEqual((summary["explicitClosed"], summary["added"]), (1, 2))
        self.assertEqual((manifest["checked"], manifest["latest"]), (day(-3), day(-1)))
        returned = list(refresh.part_rows(self.folder / "stage", "tw", manifest))
        self.assertEqual(sorted(new[:3], key=lambda x: x["id"]), returned)

    def test_tourism_does_not_weaken_osm_validation(self):
        t = tourism(1)
        for row in [tourism(1, country="JP"), tourism(1, web="https://example.org"),
                    tourism(1, source=refresh.TOURISM_DATASET + "?store=1111"),
                    tourism(1, id="tw-tour-a123456789-00000"), tourism(1, id="tw-tour-a123456789-000001x"),
                    tourism(1, id="tw-tour-A123456789-000001"), tourism(1, edited=day(-734)),
                    tourism(1, edited=""), tourism(1, edited=day(-2)),
                    tourism(1, source=refresh.OSM + t["id"]),
                    venue(2, source=refresh.TOURISM_DATASET), venue(2, id="tw-foo")]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.stage([venue(1),row])
        manifest = self.stage([venue(1),t], hold=[t["id"]])
        self.assertEqual(manifest["count"], 1)
        self.assertEqual(manifest["summary"]["bySource"], {"OpenStreetMap": 1})
        with self.assertRaises(ValueError):
            refresh.excludes(self.folder / "hold.json")

    def test_source_loss_and_date_regression_cannot_hide_behind_growth(self):
        osm = [venue(i) for i in range(1, 21)]
        gov = [tourism(i) for i in range(1, 21)]
        self.stage(osm[:10] + gov[:10], "base")
        for rows in [osm, gov, osm + gov[:7], gov + osm[:7],
                     osm + [tourism(i, checked=day(-4)) for i in range(11, 21)]]:
            with self.subTest(size=len(rows)), self.assertRaisesRegex(ValueError, "missing|shrank|backwards"):
                self.stage(rows, previous="base")
        allowed = self.stage(osm + gov[:8], previous="base")
        self.assertEqual(allowed["summary"]["bySource"]["Tourism"], 8)

    def test_monthly_overture_mixed_sources_and_withdrawals(self):
        existing = [venue(1), tourism(1)]
        self.stage(existing, "old")
        places = [overture(i) for i in range(10)]
        first = self.stage(existing + places, "all", previous="old")
        self.assertEqual(first["summary"]["bySource"], {"OpenStreetMap": 1, "Tourism": 1, "Overture": 10})
        self.assertEqual(first["summary"]["byObject"], {"node": 1, "tourism": 1, "overture": 10})
        self.assertEqual((first["checked"], first["latest"]), (day(-45), day(-1)))
        published = list(refresh.prior_rows(self.folder / "all", "tw"))
        self.assertEqual(published, sorted(existing + places, key=lambda x: x["id"]))
        second = self.stage(existing + places, previous="all", closed=[places[0]["id"]], hold=[places[1]["id"]])
        self.assertEqual(second["summary"]["removedHeld"], 1)
        self.assertEqual(second["summary"]["removedClosed"], 1)
        self.assertEqual(second["summary"]["bySource"]["Overture"], 8)
        with self.assertRaises(ValueError):
            refresh.excludes(self.folder / "hold.json")
        many = [venue(i) for i in range(1, 16)] + [tourism(1)]
        for subset in ([], places[:7]):
            with self.assertRaisesRegex(ValueError, "missing|shrank"):
                self.stage(many + subset, "loss", previous="all")

    def test_reject_invalid_overture_rows_and_inconsistent_releases(self):
        ref = overture(1)["id"]
        invalid = [
            {"id": ref.upper()}, {"id": ref[:-1]}, {"id": ref + "a"}, {"id": ref.replace("abcd", "abcg")},
            {"country": "JP"}, {"web": "https://example.org"}, {"hours": "24/7"},
            {"source": refresh.OVERTURE_DATASET + "?x=1"}, {"source": refresh.TOURISM_DATASET},
            {"phone": ""}, {"address": " "}, {"district": ""}, {"checked": day(-46)},
            {"checked": day(1), "edited": day()}, {"edited": ""}, {"edited": day(-166)},
            {"edited": day(-44)}, {"edited": day(-50).replace("-", "")},
        ]
        for change in invalid:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.stage([overture(1, **change)])
        with self.assertRaisesRegex(ValueError, "mixed Overture"):
            self.stage([overture(1), overture(2, checked=day(-40), edited=day(-80))])
        for row in [venue(1, source=refresh.OVERTURE_DATASET),
                    tourism(1, checked=day(-31), edited=day(-60)),
                    venue(1, checked=day(-31), edited=day(-60))]:
            with self.assertRaises(ValueError):
                self.stage([overture(2), row])
        self.assertEqual(self.stage([overture(1)])["summary"]["bySource"], {"Overture": 1})

    def test_overture_receipt_origin_status_and_attribution(self):
        rows = [overture(1), overture(2), overture(3), venue(1)]
        self.stage(rows)
        output = self.folder / "stage"
        for scope, center, index in [
            ("jp", ["JP", "東京", 35.68, 139.76, "Asia/Tokyo", "Tokyo"], 2),
            ("world", ["FR", "巴黎", 48.86, 2.35, "Europe/Paris", "Paris"], 3),
        ]:
            row = venue(index, country=center[0], city=center[1], lat=center[2], lon=center[3])
            self.stage([row], scope, centers=[center], scope=scope, hold=[rows[0]["id"]])
            for item in (self.folder / scope).iterdir():
                item.replace(output / item.name)
        guide = venue(5, id="tw-guide", source="https://example.org")
        (output / "guide.json").write_bytes(refresh.encode([guide]))
        (output / "hold.json").write_bytes(refresh.encode([rows[1]["id"]]))
        (output / "status.json").write_bytes(refresh.encode({rows[2]["id"]: "closed"}))
        archive = {"key": "Overture", "url": refresh.OVERTURE_ARCHIVE,
                   "sha256": "b" * 64, "timestamp": day(-45) + "T00:00:00Z"}
        digest = snapshot.digest(output / "tw.json")
        path = output / "tw-sources.json"
        receipt = {"scope": "tw", "schema": 1, "catalogSha256": digest, "sources": [archive]}
        path.write_bytes(refresh.encode(receipt))
        db = self.folder / "test.sqlite"
        info = snapshot.create(output, self.collector, db)
        self.assertEqual(info["byScope"], {"tw": 2, "jp": 1, "world": 1, "guide": 1})
        self.assertEqual(info["excluded"], 2)
        con = sqlite3.connect(db)
        try:
            row = con.execute("SELECT scope,origin,map_edit_date,source_edit_date,operating_status "
                              "FROM places WHERE id=?", [rows[0]["id"]]).fetchone()
            self.assertEqual(row, ("tw", "Overture Maps（Meta）", None, day(-165), "請向店家確認"))
            self.assertEqual(con.execute("SELECT source_key,url,sha256 FROM sources").fetchone(),
                             ("Overture", refresh.OVERTURE_ARCHIVE, "b" * 64))
            about = dict(con.execute("SELECT key,value FROM about"))
            self.assertIn("© Overture Maps Foundation", about["Overture 資料來源"])
            self.assertIn("https://cdla.dev/permissive-2-0/", about["Overture 資料授權"])
        finally:
            con.close()
        for sources in [[], [archive, archive], [dict(archive, sha256="!")],
                        [dict(archive, url=refresh.OVERTURE_ARCHIVE + "?x=1")],
                        [dict(archive, url=refresh.TOURISM_ARCHIVE)],
                        [dict(archive, timestamp=day(-44) + "T00:00:00Z")]]:
            path.write_bytes(refresh.encode(dict(receipt, sources=sources)))
            with self.subTest(sources=sources), self.assertRaises(ValueError):
                snapshot.gather(output, set())
        path.unlink()
        with self.assertRaisesRegex(ValueError, "Overture source receipt"):
            snapshot.gather(output, set())

    def test_tourism_receipt_and_database_origin(self):
        rows = [tourism(1), venue(1)]
        manifest = self.stage(rows)
        output = self.folder / "stage"
        archive = {"key": "Tourism", "url": refresh.TOURISM_ARCHIVE,
                   "sha256": "a" * 64, "timestamp": day(-3) + "T00:00:00Z"}
        digest = snapshot.digest(output / "tw.json")
        receipt = {"scope": "tw", "schema": 1, "catalogSha256": digest, "sources": [archive]}
        path = output / "tw-sources.json"
        path.write_bytes(refresh.encode(receipt))
        sources = snapshot.receipt(output, "tw", digest)
        db_path = refresh.run_collector(self.collector.resolve(), self.folder, rows)
        con = sqlite3.connect(db_path)
        try:
            publication = [("tw", "tw.json", digest, manifest["checked"], manifest["latest"], 2, 0, 2, "{}")]
            snapshot.add_metadata(con, publication, [], sources, [])
            counts = snapshot.verify(con, {r["id"]:r for r in rows})
            self.assertEqual(counts["byScope"], {"tw":2})
            self.assertEqual(con.execute("SELECT scope, origin, map_edit_date, source_edit_date FROM places WHERE id=?",
                                         [rows[0]["id"]]).fetchone(), ("tw","交通部觀光署",None,day(-10)))
            self.assertIn("https://data.gov.tw/license",
                          con.execute("SELECT value FROM about WHERE key='觀光署資料授權'").fetchone()[0])
        finally:
            con.close()
        for url in [refresh.TOURISM_ARCHIVE + "?x=1", "https://download.geofabrik.de/asia/taiwan-latest.osm.pbf"]:
            archive["url"] = url
            path.write_bytes(refresh.encode(receipt))
            with self.assertRaises(ValueError):
                snapshot.receipt(output, "tw", digest)

    def test_loss_regression_and_wrong_digest_fail_closed(self):
        rows = [venue(i) for i in range(1, 12)]
        self.stage(rows, "old")
        with self.assertRaisesRegex(ValueError, "shrank"):
            self.stage(rows[:4], previous="old")
        with self.assertRaisesRegex(ValueError, "backwards"):
            self.stage([venue(1, checked=day(-2)), *rows[1:]], previous="old")
        f = self.folder / "old" / "tw-00.bin"
        data = f.read_bytes()
        f.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.stage(rows, previous="old")
        self.assertFalse(list((self.folder / "stage").glob("*")))

    def test_legacy_shards_city_rename_and_safe_paths(self):
        old = self.folder / "old"
        old.mkdir()
        (old / "shards.json").write_bytes(refresh.encode(["places-00"]))
        (old / "places-00.json").write_bytes(refresh.encode([venue(1, city="台北")]))
        self.assertEqual(self.stage([venue(1)], previous="old")["summary"]["previous"], 1)
        (old / "shards.json").write_bytes(refresh.encode(["../places-00"]))
        with self.assertRaisesRegex(ValueError, "unsafe"):
            self.stage([venue(1)], name="bad", previous="old")

    def test_large_scope_multiple_rust_transactions_and_compressed_parts(self):
        rows = [venue(i, name=hashlib.sha256(str(i).encode()).hexdigest()) for i in range(1, 10003)]
        manifest = self.stage(rows)
        parts = manifest["parts"]
        self.assertGreaterEqual(len(parts), 2)
        self.assertEqual(sum(p["count"] for p in parts), len(rows))
        for p in parts:
            self.assertLessEqual(p["bytes"], 500 * 1024)
            self.assertLess(p["rawBytes"], 7_000_000)
            self.assertTrue(p["file"].startswith("tw-"))
        self.assertEqual(json.loads((self.folder / "stage" / "tw.json").read_bytes()), manifest)


if __name__ == "__main__":
    unittest.main()
