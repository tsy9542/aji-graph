import datetime as dt
import unittest

import make_catalog as m


class Filters(unittest.TestCase):
    def test_hours(self):
        day = dt.date(2026, 12, 18)
        self.assertTrue(m.has_service("Mo-Su 18:00-01:00", day, "TW"))
        self.assertTrue(m.has_service("24/7", day, "JP"))
        self.assertFalse(m.has_service("not a schedule", day, "FR"))
        self.assertFalse(m.has_service("Mo-Su 10:00-22:00; Nov-Apr off", day, "JP"))
        self.assertFalse(m.has_service("Mo-Su 10:00-22:00; PH off", day, "TW"))

    def test_status(self):
        cafe = {"name": "Sample Coffee", "opening_hours": "Mo-Fr 08:00-17:00"}
        self.assertTrue(m.allowed(cafe))
        for patch in (
            {"closed": "yes"},
            {"disused:amenity": "cafe"},
            {"note": "Permanently closed"},
            {"name": "測試（已歇業）"},
            {"name": "<markup>"},
            {"access": "private"},
            {"opening_hours": "off"},
        ):
            self.assertFalse(m.allowed(cafe | patch))

    def test_phone(self):
        self.assertEqual(m.valid_phone("+1 212 555 0100", "US"), "+1 212-555-0100")
        self.assertFalse(m.valid_phone("+1 212 555 0100", "TW"))
        self.assertFalse(m.valid_phone("tel:+1 212 555 0100", "US"))

    def test_selection(self):
        rows = [
            (-2, 1, "cafe", {"name": "Coffee", "kind": "cafe"}),
            (-1, 2, "cafe", {"name": "Coffee North", "kind": "cafe"}),
            (-1, 3, "cafe3", {"name": "coffee", "kind": "cafe"}),
            (0, 4, "tea", {"name": "Tea", "kind": "tea"}),
        ]
        self.assertEqual([p["name"] for p in m.sample(rows, 10)], ["Coffee", "Tea"])
