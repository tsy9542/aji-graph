"""台灣 OSM 餐飲候選篩選的邊界條件。"""

import datetime as dt
import unittest

import build
import source


def check(age=1, **tags):
    day = dt.date(2026, 12, 18)
    row = "node/123", 25.04, 121.53, (day - dt.timedelta(days=age)).isoformat(), tags
    return build.classify(row, ("台北市", "大安區"), day)


class SpecialtyFood(unittest.TestCase):
    def test_candidate_and_output_kinds(self):
        for field, value, kind in (
            ("amenity", "cafe;restaurant", "cafe"),
            ("amenity", "tea_house", "tea"),
            ("shop", "bubble_tea", "bubble_tea"),
            ("shop", "juice_bar", "juice_bar"),
            ("shop", "patisserie", "pastry"),
            ("shop", "pasta", "pasta"),
        ):
            with self.subTest(field=field, value=value):
                self.assertTrue(source.candidate(field, value))
                self.assertEqual(
                    check(name="範例商行", **{field: value})[0]["kind"], kind
                )
        all_kinds = (
            source.SHOP
            | source.AMENITY
            | source.CRAFT
            | set(build.PREPARED)
            | set(source.SHOP_ALIASES.values())
            | set(source.AMENITY_ALIASES.values())
        )
        self.assertFalse(all_kinds - build.TYPES.keys())

    def test_named_stalls(self):
        for field, value, name, kind in (
            ("shop", "kiosk", "範例飯糰", "deli"),
            ("shop", "food", "範例豆花", "confectionery"),
            ("shop", "butcher", "範例肉鬆", "deli"),
            ("shop", "snack", "範例紅豆餅", "confectionery"),
            ("amenity", "streetkitchen", "範例烤玉米", "deli"),
            ("amenity", "food_stall", "範例果汁", "juice_bar"),
            ("shop", "stall", "範例奶茶", "tea"),
        ):
            with self.subTest(name=name):
                self.assertTrue(source.candidate(field, value))
                place, _ = check(name=name, **{field: value})
                self.assertEqual((place["kind"], place["name"]), (kind, name))
                self.assertFalse(place["cuisine"])
                self.assertNotIn("status", place)

    def test_generic_shops_and_conflicts(self):
        for tags in (
            {"shop": "yes", "name": "範例商號", "cuisine": "noodles"},
            {"shop": "kiosk", "name": "飯糰"},
            {"shop": "yes", "name": "手工水餃"},
            {"shop": "kiosk", "name": "範例檳榔飯糰"},
            {"shop": "food", "name": "範例豆花原料行"},
            {"shop": "butcher", "name": "範例生鮮肉品"},
            {"shop": "kiosk", "name": "範例紅茶", "vending": "drinks"},
            {"shop": "convenience", "name": "範例餐盒", "amenity": "cafe"},
            {"shop": "supermarket", "name": "範例餐盒"},
            {"amenity": "vending_machine", "shop": "tea", "name": "範例紅茶"},
            {"amenity": "restaurant;parking", "name": "範例餐廳"},
            {"amenity": "marketplace", "name": "範例飯糰"},
            {"name": "範例餃子", "cuisine": "dumplings"},
        ):
            with self.subTest(tags=tags):
                self.assertIsNone(check(**tags)[0])

    def test_craft_needs_public_service(self):
        tags = {"craft": "confectionery", "name": "範例甜點工坊"}
        self.assertTrue(source.candidate("craft", "confectionery"))
        for attrs in ({}, {"opening_hours": "unknown"}, {"phone": "02 2345 6789"}):
            self.assertEqual(check(**tags, **attrs)[1], "no_public_service")
        self.assertEqual(
            check(**tags, opening_hours="Mo-Fr 08:00-17:00")[0]["kind"], "confectionery"
        )
        self.assertIsNotNone(check(**tags, takeaway="only")[0])
        self.assertIsNone(check(**tags, takeaway="yes", man_made="works")[0])

    def test_secondary_names(self):
        for key in ("name:zh-TW", "name:zh-Hant", "name:zh-Hant-TW", "name:zh"):
            self.assertEqual(
                check(shop="tea", **{key: "範例茶莊"})[0]["name"], "範例茶莊"
            )
        en = {"name:en": "Example Coffee", "amenity": "cafe"}
        self.assertIsNone(check(**en, opening_hours="24/7")[0])
        self.assertEqual(check(**en, phone="02 2345 6789")[0]["name"], en["name:en"])
        self.assertEqual(
            check(
                **en,
                opening_hours="24/7",
                **{"addr:street": "和平路", "addr:housenumber": "15"},
            )[0]["name"],
            en["name:en"],
        )
        self.assertIsNone(check(**en, name="<script>", phone="02 2345 6789")[0])
        for value in (
            "Asian Food",
            "Tea Shop",
            "Pho Vietnamese Restaurant",
            "Example (Closed)",
            "javascript:alert(1)",
        ):
            self.assertIsNone(
                check(**{**en, "name:en": value}, phone="02 2345 6789")[0]
            )

    def test_new_sources_obey_all_previous_guards(self):
        tags = {"shop": "food", "name": "範例肉包"}
        self.assertEqual(check(age=731, **tags)[1], "older_without_phone_or_schedule")
        self.assertEqual(
            check(age=1826, opening_hours="24/7", **tags)[1], "outside_five_years"
        )
        for other in (
            {"disused:craft": "bakery"},
            {"closed_date": "2025-05-01"},
            {"operational_status": "CLOSED_PERMANENTLY"},
            {"business_status": "temporarily_closed"},
            {"opening_hours": "Mo-Su off"},
            {"name:zh-Hant": "範例肉包（已歇業）"},
            {"start_date": "2030-01"},
            {"access": "Private"},
            {"fixme": "check name"},
            {"addr:city": "台中市"},
        ):
            with self.subTest(other=other):
                self.assertIsNone(check(**tags, **other)[0])
        first = check(**tags)[0]
        second = {**check(amenity="restaurant", name=tags["name"])[0], "id": "way/10"}
        self.assertEqual(len(list(build.dedup([first, second]))), 1)
