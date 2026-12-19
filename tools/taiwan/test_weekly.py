"""台灣餐飲時段、品項與門牌區分的迴歸測試。"""

import datetime as dt
import unittest

import build
import source
import weekly

DAY = dt.date(2026, 12, 18)


def classify(age=1, **tags):
    item = ("node/123", 25.04, 121.53, (DAY - dt.timedelta(days=age)).isoformat(), tags)
    return build.classify(item, ("台北市", "大安區"), DAY)


class WeeklyHours(unittest.TestCase):
    def test_unambiguous_weekly_forms(self):
        for raw, normalized in (
            ("Mo-Su,PH 08:00-20:00", "Mo-Su 08:00-20:00"),
            ("PH,Mo-Su 08:00-13:00,15:00-20:00", "Mo-Su 08:00-13:00,15:00-20:00"),
            ("Mo-Su 08:00-20:00; PH 08:00-20:00", "Mo-Su 08:00-20:00"),
            (
                "Mo-Fr 08:00-18:00,Sa-Su 09:00-17:00",
                "Mo-Fr 08:00-18:00; Sa-Su 09:00-17:00",
            ),
            ("We-Mo 10:30-21:30, Tu10:30-21:00", "We-Mo 10:30-21:30; Tu 10:30-21:00"),
            ("週二至週日", ""),
            ("Tu-Su 11:30–14:00、17:00–20:00", "Tu-Su 11:30-14:00,17:00-20:00"),
            ("Mo-Su 8:00–12:00 14:00–20:00", "Mo-Su 08:00-12:00,14:00-20:00"),
            ("24小時營業", "24/7"),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(weekly.normalize(raw), normalized)
                self.assertEqual(
                    build.checked_hours({"opening_hours": raw}, DAY), normalized
                )

    def test_does_not_flatten_exceptions_or_guess_hours(self):
        for raw in (
            "Mo-Su 09:00-18:00; PH off",
            "Mo-Su 09:00-18:00; PH 09:00-13:00",
            "PH,Sa-Su 12:00-16:00",
            "PH Mo-Su 09:00-18:00",
            "Mo-Su 17:30-01:00,Tu 17:30-02:00",
            "Fr 20:00-03:00,Sa 20:00-21:00",
            "Mo-Fr 12:00-20:00,Fr-Su 11:00-18:00",
            "Mo-Su 11:00-12:00,10:00-13:00",
            "Mo-Su 12:00-12:00",
            "PH,Mo-Su 10:00-22:00+",
            "Mo-Su 08:00-12:00; SH off",
            "Mo-Su 10:00-25:60",
            "Mo-Su 08:00",
            "8hr",
            "不定時",
            "06:00-售完為止",
            "Mo-Su 10:00-11:00 <script>",
        ):
            with self.subTest(raw=raw):
                self.assertEqual(weekly.normalize(raw), "")

    def test_only_valid_hours_count_for_age(self):
        tags = {"name": "範例小吃店", "amenity": "restaurant"}
        self.assertIsNotNone(
            classify(731, **tags, opening_hours="Mo-Su,PH 08:00-18:00")[0]
        )
        self.assertIsNone(
            classify(1826, **tags, opening_hours="Mo-Su,PH 08:00-18:00")[0]
        )
        for value in (
            "Mo-Su 08:00-18:00; PH off",
            "休業",
            "24/7 off",
            "Mo-Su,PH 08:00-18:00\u202e",
        ):
            self.assertIsNone(classify(731, **tags, opening_hours=value)[0])


class PreparedFood(unittest.TestCase):
    def test_prepared_and_retail_evidence(self):
        for tags in (
            {"shop": "gift", "name": "範例鳳梨酥"},
            {"shop": "grocery", "name": "範例肉乾"},
            {"craft": "caterer", "name": "範例豆花"},
        ):
            self.assertIsNone(classify(**tags)[0])
            self.assertIsNotNone(classify(**tags, takeaway="only")[0])
            self.assertIsNotNone(classify(**tags, opening_hours="Tu-Su 11:00-17:00")[0])
            self.assertIsNone(
                classify(**tags, opening_hours="24/7", access="private")[0]
            )
            self.assertIsNone(
                classify(**tags, opening_hours="24/7", **{"disused:name": "舊攤位"})[0]
            )
        self.assertTrue(source.special_candidate({"shop": "gift", "name": "範例餅店"}))
        self.assertFalse(
            source.special_candidate({"shop": "gift", "name": "範例玩具店"})
        )
        self.assertIsNotNone(classify(shop="gift", amenity="cafe", name="範例咖啡")[0])
        for name in (
            "台灣鳳梨酥",
            "各種蜜餞",
            "範例糕餅器材店",
            "範例茶葉故事館",
            "範例名產中心",
        ):
            self.assertIsNone(classify(shop="gift", name=name, opening_hours="24/7")[0])
        self.assertIsNone(
            classify(amenity="marketplace", name="範例夜市", opening_hours="24/7")[0]
        )

    def test_cuisine_only_needs_matched_name_schedule_and_number(self):
        self.assertTrue(source.PREPARED_DISH <= build.FOODS.keys())
        tags = {
            "name": "範例咖哩",
            "cuisine": "curry",
            "addr:street": "和平路",
            "addr:housenumber": "20",
            "opening_hours": "Mo-Sa 10:00-20:00",
        }
        self.assertEqual(classify(**tags)[0]["kind"], "deli")
        for key in tags:
            self.assertIsNone(
                classify(**{k: v for k, v in tags.items() if k != key})[0]
            )
        for other in (
            {"highway": "bus_stop"},
            {"amenity": "vending_machine"},
            {"shop": "supermarket"},
            {"tourism": "hotel"},
            {"name": "範例商號"},
        ):
            self.assertIsNone(classify(**{**tags, **other})[0])

    def test_only_explicit_services(self):
        tags = {
            "name": "測試餐坊",
            "amenity": "restaurant",
            "cuisine": "牛肉麵;水餃;<script>;unknowntext",
        }
        p = classify(**tags, takeaway="only", indoor_seating="yes", reservation="no")[0]
        self.assertEqual(p["cuisine"], "牛肉麵;水餃;unknowntext")
        self.assertTrue({"可外帶", "牛肉麵", "水餃"} <= set(p["tags"]))
        self.assertNotIn("可內用", p["tags"])
        self.assertNotIn("可訂位", p["tags"])
        self.assertNotIn("unknowntext", p["tags"])
        p = classify(**tags, indoor_seating="yes", reservation="yes")[0]
        self.assertTrue({"可內用", "可訂位"} <= set(p["tags"]))

    def test_service_tags_survive_menu_terms(self):
        _, tags = build.cues(
            {
                "cuisine": "breakfast;sandwich;burger;tea;curry;bagel;fries",
                "takeaway": "yes",
                "reservation": "yes",
            },
            "restaurant",
            "範例早午餐",
        )
        self.assertTrue({"薯條", "可外帶", "可訂位"} <= set(tags))

    def test_nearby_stores_must_be_distinct(self):
        a = classify(
            name="範例西點",
            shop="bakery",
            opening_hours="10:00-18:00",
            phone="02 2345 6789",
            **{"addr:street": "和平路", "addr:full": "台北市大安區和平路1號1樓"},
        )[0]
        b = dict(
            a,
            id="node/456",
            name="範例西點咖啡",
            kind="cafe",
            hours="11:00-19:00",
            phone="+886 2 2345 6790",
            address="台北市大安區和平路3號2樓",
            lat=25.04004,
        )
        self.assertEqual(len(list(build.dedup([a, b]))), 2)
        for key in ("hours", "phone", "kind", "name", "address"):
            self.assertEqual(len(list(build.dedup([a, {**b, key: a[key]}]))), 1)
        for addr in (
            "台北市大安區和平路1號2樓",
            "台北市大安區和平路3號1樓",
            "台北市大安區和平路3號",
        ):
            self.assertEqual(len(list(build.dedup([a, {**b, "address": addr}]))), 1)
