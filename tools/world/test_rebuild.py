"""不需下載來源的區域建置測試。"""

import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import rebuild as m

DAY = dt.date(2026, 12, 18)


class WorldBuild(unittest.TestCase):
    def test_edition_limit_depends_on_snapshot_and_is_bounded(self):
        self.assertEqual(m.edition_limit(3700, DAY - dt.timedelta(days=14)), 3700)
        self.assertEqual(m.edition_limit(3700, DAY + dt.timedelta(days=6)), 3700)
        self.assertEqual(m.edition_limit(3700, DAY + dt.timedelta(days=7)), 3774)
        self.assertEqual(m.edition_limit(120, DAY + dt.timedelta(days=550)), 240)
        self.assertEqual(m.edition_limit(6000, DAY + dt.timedelta(days=550)), 8000)

    def test_regions_are_disjoint_and_explicit(self):
        jp = m.read_config("jp", None)
        world = m.read_config("world", None)
        self.assertFalse(jp.keys() & world.keys())
        self.assertFalse("Taiwan" in jp or "Taiwan" in world)
        self.assertEqual(set(m.read_config("jp", ["Kansai"])), {"Kansai"})
        for invalid in ["Tokyo", "../Tokyo", "Taiwan", "https://example.test"]:
            with self.assertRaises(ValueError):
                m.read_config("world", [invalid])

    def test_offline_never_downloads_missing_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            argv = ["rebuild.py", "--raw", tmp, "--out", tmp, "--only", "Tokyo"]
            with patch.object(sys, "argv", argv), patch.object(m.osm, "fetch") as fetch:
                with self.assertRaises(FileNotFoundError):
                    m.main()
                fetch.assert_not_called()
                self.assertFalse((Path(tmp) / "jp.json").exists())

    def test_failed_fetch_keeps_previous_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_file = Path(tmp) / "Tokyo.osm.pbf"
            old_file.write_bytes(b"prior extract")
            argv = [
                "rebuild.py",
                "--raw",
                tmp,
                "--out",
                tmp,
                "--only",
                "Tokyo",
                "--fetch",
            ]
            with (
                patch.object(sys, "argv", argv),
                patch.object(m.osm, "fetch", side_effect=TimeoutError()),
                self.assertRaises(TimeoutError),
            ):
                m.main()
            self.assertEqual(old_file.read_bytes(), b"prior extract")
            self.assertFalse((Path(tmp) / "jp.json").exists())

    def test_missing_hours_not_equivalent_to_malformed_or_closed(self):
        base = {"name": "南街茶屋", "amenity": "cafe"}
        self.assertTrue(m.usable(base, DAY, "JP"))
        self.assertTrue(
            m.usable(
                {**base, "opening_hours": "Mo-Fr 10:00-17:00; Su closed"}, DAY, "JP"
            )
        )
        for hours in [
            "",
            "not parsed",
            "24/7 off",
            "closed",
            "off",
            "permanently closed",
        ]:
            self.assertFalse(m.usable({**base, "opening_hours": hours}, DAY, "JP"))
        row = {
            "hours": "",
            "phone": "",
            "cuisine": "",
            "address": "",
            "tags": ["咖啡館"],
        }
        self.assertFalse(m.specific(row, {}, DAY))
        self.assertTrue(m.specific({**row, "cuisine": "tea"}, {}, DAY))

    def test_reject_conflicting_info_and_unsafe_input(self):
        base = {"name": "甲乙茶屋", "amenity": "cafe", "opening_hours": "24/7"}
        for flag in [
            {"disused:amenity": "restaurant"},
            {"access": "private"},
            {"addr:country": "TW"},
            {"seasonal": "summer"},
            {"start_date": "2028-01"},
            {"note": "営業終了"},
            {"status": "CLOSED_TEMPORARILY"},
            {"name": "Galeto (permanentemente fechado)"},
            {"name": "甲乙茶屋（閉店）"},
            {"name": "<img src=x>"},
            {"name": "https://example.net/"},
        ]:
            self.assertFalse(m.usable({**base, **flag}, DAY, "JP"), flag)
        self.assertEqual(m.component("+12345678901 Main St"), "")
        self.assertEqual(m.component("one\u202etwo"), "")

    def test_japanese_numbering(self):
        row = {"country": "JP", "address": ""}
        tags = {
            "addr:province": "大阪府",
            "addr:city": "大阪市",
            "addr:suburb": "西区",
            "addr:quarter": "九条南",
            "addr:neighbourhood": "1",
            "addr:block_number": "12",
            "addr:housenumber": "33",
        }
        m.location(row, tags)
        self.assertEqual(row["address"], "大阪府大阪市西区九条南1丁目12-33")
        self.assertEqual(row["district"], "西区")
        self.assertNotIn("street", row)

    def test_dedup(self):
        a = {"name": "Corner Café", "phone": "", "kind": "cafe"}
        b = {**a, "name": "CORNER café"}
        self.assertEqual(m.sample([(1, 1, "", a), (2, 2, "", b)], 10), [a])


if __name__ == "__main__":
    unittest.main()
