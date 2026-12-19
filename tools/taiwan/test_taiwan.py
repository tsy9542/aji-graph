import datetime as dt
import unittest

import build
import source
from shapely.geometry import box

SNAPSHOT = dt.date(2026, 12, 18)


def record(age=1, **tags):
    return (
        "node/123",
        25.04,
        121.53,
        (SNAPSHOT - dt.timedelta(days=age)).isoformat(),
        {"amenity": "restaurant", "name": "範例水餃", **tags},
    )


def check(row):
    return build.classify(row, ("台北市", "大安區"), SNAPSHOT)


class Taiwan(unittest.TestCase):
    def test_geometry(self):
        areas = [
            (1, "新竹市", "東區", box(0, 0, 1, 1)),
            (2, "嘉義市", "東區", box(1, 0, 2, 1)),
        ]
        rows = [("", 0.5, x, None, {}) for x in (0.2, 1.2, 1, 3)]
        self.assertEqual(
            source.locate(areas, rows),
            [("新竹市", "東區"), ("嘉義市", "東區"), None, None],
        )
        self.assertEqual(len(source.centers()), 22)

    def test_closure_supersedes_current_tags(self):
        for info in (
            {"disused:amenity": "restaurant"},
            {"end_date": "2026-04-18"},
            {"note": "已歇業"},
            {"opening_hours": "Mo-Su off"},
            {"name": "範例（整修）"},
        ):
            self.assertEqual(check(record(**info))[1], "closure_or_conflict")

    def test_age(self):
        self.assertIsNotNone(check(record(730))[0])
        self.assertEqual(check(record(731))[1], "older_without_phone_or_schedule")
        self.assertIsNotNone(check(record(731, opening_hours="Mo-Fr 08:00-14:00"))[0])
        self.assertIsNotNone(check(record(731, phone="02 2345 6789"))[0])
        self.assertEqual(
            check(record(1826, opening_hours="24/7"))[1], "outside_five_years"
        )
        self.assertIsNone(check(record(age=-1))[0])

    def test_district_and_address(self):
        tags = {"addr:district": "文山區"}
        self.assertEqual(check(record(**tags))[1], "address_conflict")
        t = {"addr:full": "106臺北市大安區和平東路二段100號"}
        self.assertEqual(check(record(**t))[0]["street"], "和平東路二段")
        self.assertEqual(build.street_and_address({}, "嘉義市", "西區"), ("", ""))

    def test_unknown_and_tags(self):
        p = check(record(branch="和平店", website="https://example.org"))[0]
        self.assertEqual(p["name"], "範例水餃 和平店")
        self.assertEqual(p["hours"], "")
        self.assertEqual(p["web"], "")
        self.assertEqual(p["source"], "https://www.openstreetmap.org/node/123")
        self.assertIn("餃子", p["tags"])
        self.assertNotIn("status", p)
        for text in (
            "<script>",
            "javascript:alert(1)",
            "\u202e測試",
            "https://example.org",
        ):
            self.assertIsNone(check(record(name=text))[0])

    def test_dedup(self):
        item = check(record())[0]
        near = {**item, "id": "way/123", "lat": 25.04001}
        far = {**item, "id": "node/456", "lat": 25.050}
        self.assertEqual(
            {e["id"] for e in build.dedup([near, far, item])}, {"node/123", "node/456"}
        )
