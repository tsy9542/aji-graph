"""以合成店家驗證稅籍核對及手機排除。"""
import tempfile
import unittest
import zipfile
from pathlib import Path

import registry
import overture as ov
from test_overture import DAY, REGION, candidate
from road_aliases import Roads, _pair


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.index = {}
        self.addr = "臺北市大安區永安里０１２鄰永安街２６號１樓"
        registry.add(self.index, self.addr, "虛構湯麵館", "561113")
        self.roads = Roads()
        self.roads._add(*_pair("永安街", "Yongan Street"), [(121.539, 25.03), (121.541, 25.03)])

    def shop(self, **kwargs):
        row = candidate(**dict({"c11": "", "c8": "永安街26號"}, **kwargs))
        return ov.classify(row, REGION, DAY, self.roads, self.index)[0]

    def test_no_private_contact_or_hours(self):
        for phone in ["", "+886912345678"]:
            p = self.shop(c11=phone)
            self.assertEqual((p["source"], p["phone"], p["web"], p["hours"]),
                             (registry.DATASET, "", "", ""))
        self.assertIsNone(self.shop(c11="+886412345678"))
        self.assertIsNone(self.shop(c6=0.89))

    def test_alias_requires_unique_local_road_and_door(self):
        self.assertIsNotNone(self.shop(c8="No. 26號, Yongan St"))
        for addr in ["No. 26, Lane 1, Yongan St", "永安街2巷6號", "永安街26-1號",
                     "永安街26號2樓", "永安街26號旁", "No. 26, Xinyi St"]:
            self.assertIsNone(self.shop(c8=addr), addr)

    def test_do_not_guess_merchant(self):
        self.assertIsNone(self.shop(c1="虛構湯麵館二店"))
        self.assertIsNone(self.shop(c4="wine_bar"))
        registry.add(self.index, self.addr, "另一家店", "561115")
        self.assertIsNone(self.shop())

    def test_incomplete_or_unexpected_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ["BGMOPEN1.csv", "../BGMOPEN1.csv"]:
                p = Path(tmp) / "file.zip"
                with zipfile.ZipFile(p, "w") as z:
                    z.writestr(name, ",".join(registry.HEADER) + "\n")
                with self.assertRaises(ValueError):
                    registry.load(p)
        with self.assertRaises(ValueError):
            registry.FixedURL().redirect_request(None, None, 302, "", {}, "https://example.com")
