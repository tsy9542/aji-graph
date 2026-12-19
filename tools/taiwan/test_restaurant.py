"""測試僅用自行產生的資料，不需要連線。"""

import datetime as dt
import io
import json
import unittest
import zipfile
from unittest.mock import patch

import restaurant as tour


def packed(raw, name="RestaurantList.json"):
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(name, raw)
    return target.getvalue()


def example(i, now):
    return {
        "RestaurantID": f"Restaurant_A00000000A_{i:06}",
        "RestaurantName": f"測試豆花{i:06}",
        "PositionLat": 22.0 + i // 25 * 0.03,
        "PositionLon": 120.0 + i % 25 * 0.03,
        "PostalAddress": {
            "City": list(tour.source.CITIES)[i % 12],
            "Town": "東區",
            "StreetAddress": f"測試路{i + 1}號",
        },
        "Telephones": [],
        "CuisineClasses": [101],
        "ServiceTimeInfo": "每日10:00-17:00",
        "ServiceStatus": 1,
        "UpdateTime": now.isoformat(),
    }


class Restaurant(unittest.TestCase):
    def test_reject_duplicate_or_invalid_json(self):
        with self.assertRaises(ValueError):
            tour.read_feed(packed('{"a":1,"a":2}'))
        with self.assertRaises(ValueError):
            tour.read_feed(packed("{}", "../RestaurantList.json"))
        with self.assertRaises(ValueError):
            tour.read_feed(packed('{"UpdateTime":"2012-01-01T08:00:00+08:00"}'))
        with self.assertRaises(ValueError):
            tour.utc("2026-01-01")
        self.assertEqual(
            tour.utc("2026-01-01T05:00:00+08:00").date(), dt.date(2025, 12, 31)
        )

    def test_address_and_name(self):
        row = {
            "PostalAddress": {
                "City": "臺北市",
                "Town": "大安區",
                "StreetAddress": "106臺北市大安區和平東路二段１００號",
            }
        }
        self.assertEqual(
            tour.address(row),
            ("台北市", "大安區", "和平東路二段", "台北市大安區和平東路二段100號"),
        )
        for s in ("<script>", "https://example.org", "\u202e文字", "javascript:test()"):
            self.assertEqual(tour.clean_name({"RestaurantName": s}), "")

    def test_hours(self):
        self.assertEqual(tour.hours("每日 09:00~18:00"), "09:00-18:00")
        self.assertEqual(tour.hours("每日22:00-02:00"), "22:00-02:00")
        self.assertEqual(
            tour.hours(
                "星期一：公休 "
                + " ".join(f"星期{d}：09:00-18:00" for d in "二三四五六日")
            ),
            "Mo off; Tu-Su 09:00-18:00",
        )
        for s in (
            "",
            "09:00-18:00",
            "每日25:00-29:00",
            "每日公休",
            "星期三：15:00-18:00",
            "每日12:00-12:00",
            "每日10:00-24:01",
        ):
            self.assertEqual(tour.hours(s), "")

    def test_venue_matching(self):
        p = {
            "id": "node/1",
            "lat": 25.04,
            "lon": 121.53,
            "phone": "+886 2 2345 6789",
            "address": "",
            "name": "臺北滷肉飯",
            "city": "台北市",
        }
        index = tour.Index()
        index.add(p, "suspended")
        self.assertIn(
            ("suspended", "node/1", "phone"),
            index.matches({**p, "phone": "02 2345 6789", "name": "飯館", "lat": 23}),
        )
        self.assertIn(
            ("suspended", "node/1", "name"),
            index.matches({**p, "phone": "", "name": "台北魯肉飯 仁愛店"}),
        )
        self.assertIn(
            ("suspended", "node/1", "proximity"),
            index.matches({**p, "phone": "", "name": "台式美食"}),
        )
        self.assertFalse(index.matches({**p, "phone": "", "lat": 23}))

    def test_strict_import(self):
        now = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=5)
        rows = [example(i, now) for i in range(1000)]
        for i, status in enumerate((0, 2, 3, 9)):
            rows[i]["ServiceStatus"] = status
        rows[4]["RestaurantName"] = "範例咖啡(整修店休中)"
        rows[5]["UpdateTime"] = (now - dt.timedelta(days=731)).isoformat()
        rows[6]["UpdateTime"] = (now - dt.timedelta(days=730)).isoformat()
        rows[7]["ServiceTimeInfo"] = "依現場公告"
        rows[8]["RestaurantName"] = "物產博物館"
        rows[9]["WebsiteURL"] = "https://example.org"
        rows[10]["UpdateTime"] = (now + dt.timedelta(minutes=1)).isoformat()
        hold = {tour.ref(rows[11])}
        root = {
            "ProviderID": "A15010000H",
            "Language": "Zh_tw",
            "UpdateTime": now.isoformat(),
            "Restaurants": rows,
        }
        regions = [(r["PostalAddress"]["City"], "東區") for r in rows]
        regions[12] = None
        with patch.object(tour.source, "locate", return_value=regions):
            out = tour.extract(packed(json.dumps(root)), [], [], [], [], [], hold)
        self.assertEqual(set(out["closed"]), {tour.ref(rows[i]) for i in (0, 2, 4)})
        got = {p["id"]: p for p in out["places"]}
        self.assertEqual(len(got), 989)
        self.assertIn("tw-tour-a00000000a-000006", got)
        p = got[tour.ref(rows[9])]
        self.assertEqual(p["source"], "https://data.gov.tw/dataset/7779")
        self.assertEqual(p["web"], "")
        self.assertNotIn("status", p)
        self.assertEqual(p["checked"], now.date().isoformat())
        self.assertEqual(set(got).intersection(hold), set())
