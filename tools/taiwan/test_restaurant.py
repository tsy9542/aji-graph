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
        # 同一門牌即使其中一家的時段明顯衝突，另一家仍應排除，避免將錯誤位置解讀為新開店。
        rows[13]["RestaurantName"] = "水餃小店"
        rows[25]["RestaurantName"] = "手作咖啡館"
        rows[25]["PostalAddress"] = rows[13]["PostalAddress"]
        rows[25]["ServiceTimeInfo"] = "每日11:00-07:00"
        rows[15]["Remarks"] = "本店採預約制"
        rows[15]["Telephones"] = [{"Tel": "(02)23456789"}]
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
        self.assertEqual(len(got), 987)
        self.assertNotIn(tour.ref(rows[13]), got)
        self.assertNotIn(tour.ref(rows[25]), got)
        booked = got[tour.ref(rows[15])]
        self.assertEqual(booked["hours"], "")
        self.assertIn("需預約", booked["tags"])
        self.assertIn("tw-tour-a00000000a-000006", got)
        p = got[tour.ref(rows[9])]
        self.assertEqual(p["source"], "https://data.gov.tw/dataset/7779")
        self.assertEqual(p["web"], "")
        self.assertNotIn("status", p)
        self.assertEqual(p["checked"], now.date().isoformat())
        self.assertEqual(set(got).intersection(hold), set())

    def test_chinese_hours(self):
        for raw, expected in (
            ("每日開放11:30－14:30；17:30–20:00", "11:30-14:30,17:30-20:00"),
            ("週一公休 每日 10:00～19:30", "Mo off; Tu-Su 10:00-19:30"),
            (
                "13:00-17:00 18:00-21:30（週日週一公休）",
                "Mo off; Tu-Sa 13:00-17:00,18:00-21:30; Su off",
            ),
            (
                "週二至週五11:00-19:00週六11:00-21:00週日、一11:00-18:00",
                "Mo 11:00-18:00; Tu-Fr 11:00-19:00; Sa 11:00-21:00; Su 11:00-18:00",
            ),
            (
                "週四至週二 10:00–18:30（週三休）",
                "Mo-Tu 10:00-18:30; We off; Th-Su 10:00-18:30",
            ),
            ("AM 06:30～PM 1:30 週日休息", "Mo-Sa 06:30-13:30; Su off"),
            ("每日 下午 05:00～晚上 09:00", "17:00-21:00"),
            (
                "每週一至五 07:00～17:00，週六、日 07:30～18:00",
                "Mo-Fr 07:00-17:00; Sa-Su 07:30-18:00",
            ),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(tour.hours(raw), expected)

    def test_hours_require_complete_unambiguous_data(self):
        for raw in (
            "每週三、六、日 AM 10：00~PM 16：00",
            "每週三、六、日 10：00~16：00",
            "10:00-17:00",
            "周一至周五09:00～18:00",
            "週一至週日09:00～18:00，週二公休",
            "每日10:00～17:30（僅供住客）",
            "每日10:00～17:30（採預約制）",
            "每日10:00～17:30（國定假日除外）",
            "每日10:00～17:30（每月第二週休）",
            "每日10:00～17:30（不定期公休）",
            "每日10:00～17:30（售完為止）",
            "每日10:00-16:00,14:00-17:00",
            "每日11:00-07:30",
            "每日12:00-14:0016:00-17:00",
            "每日12:00-16:00(週二公休",
            "週一至週日公休",
            "09:00–18:00，週一公休，週末另行公告",
            "週一~週五 09:00–17:30 週五至週日 09:00–15:00",
            "平日09:00-15:00，假日12:00-19:00",
        ):
            with self.subTest(raw=raw):
                self.assertEqual(tour.hours(raw), "")

    def test_description_requires_multiple_food_clues_and_contact(self):
        row = {"Description": "餐廳提供鳳梨酥與銅鑼燒"}
        self.assertTrue(tour.described_food(row, "範例館", "0223456789"))
        self.assertFalse(tour.described_food(row, "範例館", ""))
        self.assertFalse(tour.described_food(row, "範例農場", "0223456789"))
        self.assertFalse(
            tour.described_food({"Description": "甜點"}, "範例館", "0223456789")
        )
        self.assertTrue(tour._RESTRICTED.search("餐廳僅開放住客"))
        self.assertTrue(tour._APPOINTMENT.search("晚餐採預約制"))
