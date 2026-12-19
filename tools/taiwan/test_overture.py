"""合成店名與電話。測試不讀取正式來源，也不連線。"""

import datetime as dt
import unittest
from unittest.mock import patch

import overture as ov
from road_aliases import Roads, _pair

DAY = dt.date(2026, 12, 16)
REGION = ("台北市", "大安區")
ROW = [
    "12345678-1234-4234-8234-1234567890ab",
    "虛構湯麵館",
    121.54,
    25.03,
    "taiwanese_restaurant",
    ["food_and_drink", "restaurant"],
    0.95,
    None,
    "No. 26號, Yongan St",
    "大安區",
    "台北市",
    "+886223451827",
    "2026-12-07T00:00:00Z",
]


def candidate(**fields):
    row = ROW.copy()
    for i, value in fields.items():
        row[int(i[1:])] = value
    return row


class Storefront(unittest.TestCase):
    def setUp(self):
        self.roads = Roads()
        self.roads._add(
            *_pair("永安街", "Yongan Street"), [(121.539, 25.03), (121.541, 25.03)]
        )

    def classify(self, **fields):
        return ov.classify(candidate(**fields), REGION, DAY, self.roads)

    def test_match_does_not_create_hours_or_external_links(self):
        p, reason = self.classify()
        self.assertIsNone(reason)
        self.assertEqual(p["street"], "永安街")
        self.assertTrue(p["address"].endswith(ROW[8]))
        self.assertEqual(
            (p["hours"], p["web"], p["checked"], p["edited"]),
            ("", "", "2026-12-16", "2026-12-07"),
        )

    def test_edges(self):
        for c in [None, 0.849, float("nan"), 1.01]:
            self.assertEqual(ov.excluded(candidate(c6=c), set()), "confidence")
        for status in ["permanently_closed", "temporarily_closed", "unknown"]:
            self.assertEqual(ov.excluded(candidate(c7=status), set()), "suspended")
        self.assertEqual(ov.excluded(ROW, {"tw-ov-" + ROW[0]}), "held")
        self.assertEqual(
            ov.excluded(candidate(c1="虛構湯麵館 已歇業"), set()), "suspended"
        )
        for date in ["2026-12-17", "2026-08-17", None]:
            self.assertEqual(self.classify(c12=date)[1], "age")

    def test_contact_and_boundary(self):
        for n in ["+886912345678", "+886412345678", "+886211111111", ""]:
            self.assertIsNone(self.classify(c11=n)[0])
        for a in [
            "台北市信義區永安街26號",
            "永安街口",
            "永安街",
            "Yongan St",
            "市政府附近",
            "宅配自宅26號",
        ]:
            self.assertIsNone(self.classify(c8=a)[0], a)
        for name in [
            "餐廳",
            "虛構有限公司",
            "虛構餐廳 0912-345-678",
            "<svg>",
            "網路商店",
        ]:
            self.assertIsNone(self.classify(c1=name)[0], name)
        self.assertIsNone(self.classify(c9="信義區")[0])

    def test_lower_confidence_requires_recent_nearby_named_road(self):
        self.assertIsNotNone(self.classify(c6=0.85)[0])
        self.assertIsNotNone(self.classify(c6=0.89, c8="永安街26號")[0])
        for changes in [
            {"c3": 25.032},
            {"c8": "永安路26號"},
            {"c12": "2026-10-16"},
            {"c8": "No. 26, Yongan Road"},
        ]:
            self.assertIsNone(self.classify(c6=0.89, **changes)[0])

    def test_no_assumptions_for_ambiguous_or_different_sections(self):
        self.assertFalse(_pair("永安街", "Yongan Road"))
        self.assertFalse(_pair("永安路二段", "Section 1, Yongan Road"))
        self.roads._add(
            *_pair("永岸街", "Yongan Street"), [(121.539, 25.03), (121.541, 25.03)]
        )
        self.assertEqual(self.classify()[0]["street"], "")
        self.assertIsNone(self.classify(c6=0.86)[0])

    def test_same_door_across_languages(self):
        p = self.classify()[0]
        for s in ["永安街26號", "臺北市大安區永安街26號"]:
            self.assertEqual(ov.address_key(p), ov.address_key(self.classify(c8=s)[0]))
        for s in ["No. 26, Lane 1, Yongan St", "永安街2之6號", "永安街2巷26號"]:
            self.assertNotEqual(
                ov.address_key(p), ov.address_key(self.classify(c8=s)[0])
            )

    def batch(self, rows, guide=(), existing=()):
        with (
            patch.object(ov, "read_rows", return_value=iter(rows)),
            patch.object(ov.tour, "read_feed", return_value=(None, [])),
            patch.object(
                ov.source, "locate", side_effect=lambda _, pts: [REGION] * len(pts)
            ),
        ):
            return ov.extract(
                [],
                {"timestamp": "2026-12-16T00:00:00Z"},
                [],
                [],
                existing,
                [],
                guide,
                [],
                None,
                self.roads,
            )

    def test_conflict_and_prior_closure(self):
        other = candidate(
            c0="12345678-1234-4234-8234-1234567890ac", c2=121.541, c8="永安街99號"
        )
        self.assertEqual(self.batch([ROW, other])["places"], [])
        other[7] = "permanently_closed"
        self.assertEqual(self.batch([other, ROW])["places"], [])
        with self.assertRaises(ValueError):
            self.batch([ROW, ROW])
        old = self.classify()[0]
        self.assertEqual(self.batch([ROW], existing=[old])["places"], [])

    def test_manual_source_conflict_stops_update(self):
        g = self.classify()[0]
        g["id"] = next(iter(ov.GUIDE_GERS))
        ref = ov.GUIDE_GERS[g["id"]]
        for fields in [{"c7": "closed"}, {"c2": 121.6}, {"c1": "其他名稱"}]:
            with self.assertRaisesRegex(ValueError, "精選店家"):
                self.batch([candidate(c0=ref, **fields)], [g])


if __name__ == "__main__":
    unittest.main()
