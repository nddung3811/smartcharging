import unittest
from dataclasses import replace

from demo import Request, Station, confirm_offer, find_offer


class ChargingDemoTest(unittest.TestCase):
    def setUp(self):
        self.request = Request(24, 60, "CCS2")
        self.station = Station("A", 12, 50, "CCS2")

    def test_invalid_request_and_station_inputs(self):
        for energy in (0, -1, float("inf"), float("nan")):
            with self.subTest(energy=energy), self.assertRaises(ValueError):
                Request(energy, 60, "CCS2")
        with self.assertRaises(ValueError):
            Request(24, 0, "CCS2")
        with self.assertRaises(ValueError):
            Request(24, 60, " ")
        with self.assertRaises(ValueError):
            Station("A", -1, 50, "CCS2")
        with self.assertRaises(ValueError):
            Station("A", 12, 0, "CCS2")

    def test_offer_excludes_wrong_connector_and_missed_deadline(self):
        stations = (
            Station("Wrong connector", 1, 100, "CHAdeMO"),
            Station("Too slow", 6, 22, "CCS2"),
        )
        self.assertIsNone(find_offer(self.request, stations))
        self.assertEqual(find_offer(self.request, (*stations, self.station)), "A")

    def test_confirmation_requires_acceptance_and_current_availability(self):
        self.assertFalse(confirm_offer(self.request, "A", (self.station,), accepted=False))
        self.assertTrue(confirm_offer(self.request, "A", (self.station,), accepted=True))
        unavailable = replace(self.station, available=False)
        self.assertFalse(confirm_offer(self.request, "A", (unavailable,), accepted=True))
