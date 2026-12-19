"""以暫存快照測試維護流程，不連外也不修改正式目錄。"""

import datetime as dt
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __package__:
    from . import maintain
else:
    import maintain


def timestamp(age):
    return (dt.datetime.now(dt.UTC).date() - dt.timedelta(days=age)).isoformat() + "T00:00:00Z"


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.receipt = self.root / "tw-sources.json"
        self.osm = dict(key="Taiwan", url="https://download.geofabrik.de/asia/taiwan-latest.osm.pbf",
                        timestamp=timestamp(7), sha256="a" * 64)
        self.tour = dict(key="Tourism", timestamp=timestamp(6), sha256="b" * 64,
                         url="https://media.taiwan.net.tw/XMLReleaseAll_public/v2.0/Zh_tw/Restaurant-json.zip")
        self.tax = dict(key="Registry", url="https://eip.fia.gov.tw/data/BGMOPEN1.zip",
                        timestamp=timestamp(1), sha256="d" * 64)
        self.ov = dict(key="Overture", url="https://stac.overturemaps.org/catalog.json",
                       timestamp=timestamp(45), sha256="c" * 64)

    def previous(self, sources):
        manifest = self.root / "tw.json"
        manifest.write_text("{}", encoding="utf-8")
        doc = dict(scope="tw", schema=1, catalogSha256=maintain.digest(manifest), sources=sources)
        self.receipt.write_text(json.dumps(doc), encoding="utf-8")

    def test_upgrade_from_two_sources_and_replay(self):
        self.previous([self.osm, self.tour])
        rows = [self.osm, self.tour, self.ov, self.tax]
        validated = maintain.source_manifest("tw", self.receipt, rows)
        self.assertEqual(validated, [self.ov, self.tax, self.osm, self.tour])
        self.previous(validated)
        self.assertEqual(maintain.source_manifest("tw", self.receipt, rows), validated)
        with self.assertRaises(ValueError):
            maintain.source_manifest("tw", self.receipt, [*rows[:2], dict(self.ov, sha256="d" * 64), self.tax])
        self.previous([self.osm, self.tour, dict(self.ov, timestamp=timestamp(30))])
        with self.assertRaises(ValueError):
            maintain.source_manifest("tw", self.receipt, rows)

    def test_each_source_is_required_and_keeps_its_own_limits(self):
        for tax in [None, dict(self.tax, timestamp=timestamp(8)), dict(self.tax, url=self.tour["url"])]:
            with self.assertRaises(ValueError):
                maintain.source_manifest("tw", self.receipt, [self.osm, self.tour, self.ov] + ([tax] if tax else []))
        for rows in (
            [self.osm, self.tour], [self.ov, self.tour, self.ov],
            [self.osm, self.tour, dict(self.ov, timestamp=timestamp(46))],
            [self.osm, self.tour, dict(self.ov, timestamp=timestamp(-1))],
            [self.osm, self.tour, dict(self.ov, timestamp="2026-12-16")],
            [self.osm, self.tour, dict(self.ov, sha256="XYZ")],
            [self.osm, self.tour, dict(self.ov, url=self.osm["url"])],
            [self.osm, self.tour, dict(self.ov, url=self.ov["url"] + "?extra")],
            [self.osm, dict(self.tour, timestamp=timestamp(8)), self.ov],
            [dict(self.osm, timestamp=timestamp(8)), self.tour, self.ov],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                maintain.source_manifest("tw", self.receipt, [*rows, self.tax])

    def test_offline_preflight_and_combined_arguments(self):
        raw = self.root / "raw3"
        folder = raw / "overture"
        folder.mkdir(parents=True)
        pbf = raw / "Taiwan.osm.pbf"
        pbf.touch()
        (raw / "Restaurant-json.zip").touch()
        for path in [raw, pbf]:
            with self.assertRaisesRegex(ValueError, "manifest.json"):
                maintain.preflight("tw", path)
        (folder / "manifest.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "BGMOPEN1"):
            maintain.preflight("tw", raw)
        (raw / "BGMOPEN1.zip").touch()
        maintain.preflight("tw", raw)
        maintain.preflight("tw", pbf)
        incoming = self.root / "inputs"
        incoming.mkdir()
        for name, data in (("registry", self.tax), ("report", self.osm), ("tourism", self.tour), ("overture", self.ov)):
            (incoming / (name + ".json")).write_text(json.dumps(data), encoding="utf-8")
        for local in (raw, pbf, None):
            args = SimpleNamespace(scope="tw", raw=local, previous=self.root, hold=None)
            with patch.object(maintain, "run") as run:
                *_, sources = maintain.extract(args, self.root)
            self.assertEqual(sources, [self.osm, self.tour, self.ov, self.tax])
            argv = run.call_args.args
            for flag, expected in (("--registry", raw / "BGMOPEN1.zip"), ("--overture", folder), ("--pbf", pbf),
                                   ("--tourism", raw / "Restaurant-json.zip")):
                if local:
                    self.assertEqual(argv[argv.index(flag) + 1], expected)
                else:
                    self.assertNotIn(flag, argv)


if __name__ == "__main__":
    unittest.main()
